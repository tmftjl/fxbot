"""B 站视频解析与登录。"""

from __future__ import annotations

import re
import json
import uuid
import shutil
import asyncio
import inspect
from typing import Any
from pathlib import Path
from datetime import datetime
from urllib.parse import urlencode
from collections.abc import Callable, Awaitable

import httpx
from loguru import logger

from .base import ParseError
from ..types import VideoResult
from .common import COMMON_HEADERS, get_text, redirect_url
from ..config import cfg_general
from ....utils.tz import SHANGHAI_TZ
from ..downloader import create_download_dir
from ....utils.paths import data_dir

COOKIE_PATH: Path = data_dir("video_parser") / "bilibili_cookies.json"
BILI_HEADERS = {
    **COMMON_HEADERS,
    "Referer": "https://www.bilibili.com/",
}
LIVE_ROOM_INFO_API = "https://api.live.bilibili.com/room/v1/Room/get_info"
LIVE_ANCHOR_INFO_API = "https://api.live.bilibili.com/live_user/v1/UserInfo/get_anchor_in_room"
LIVE_PLAY_INFO_API = "https://api.live.bilibili.com/xlive/web-room/v2/index/getRoomPlayInfo"
LIVE_HEADERS = {
    **BILI_HEADERS,
    "Referer": "https://live.bilibili.com/",
}
# ffmpeg 连接直播流可能比录制本身更久，超时留出余量。
LIVE_RECORD_TIMEOUT_PADDING = 45
BILI_MAX_VIDEO_QUALITY = 80
VIDEO_CODEC_RANK = {
    "avc": 3,
    "av01": 2,
    "hev": 1,
}

_qr_login: Any | None = None


def reset_qrcode() -> None:
    global _qr_login
    _qr_login = None


async def parse(url: str, *, workdir: Path | None = None) -> VideoResult:
    """解析 B 站视频、图文或直播间。"""
    if "b23.tv" in url or "bili2233.cn" in url:
        url = await redirect_url(url, headers=BILI_HEADERS)
    matched = re.search(r"(?P<bvid>BV[0-9A-Za-z]{10})", url)
    if matched:
        bvid = matched.group("bvid")
        page_num = 1
        page = re.search(r"[?&]p=(\d{1,3})", url)
        if page:
            page_num = max(1, int(page.group(1)))
        return await _parse_video(bvid=bvid, page_num=page_num, source=_clean_video_source(bvid, page_num))

    av = re.search(
        r"(?:bilibili\.com(?:/video)?/)?av(?P<avid>\d{6,})(?:.*?[?&]p=(?P<page>\d{1,3}))?",
        url,
        re.IGNORECASE,
    )
    if av:
        page_num = max(1, int(av.group("page") or 1))
        avid = int(av.group("avid"))
        return await _parse_video(avid=avid, page_num=page_num, source=_clean_av_source(avid, page_num))

    dynamic = re.search(r"(?:bilibili\.com/(?:opus|dynamic)/|t\.bilibili\.com/)(?P<id>\d+)", url)
    if dynamic:
        return await _parse_dynamic_or_opus(int(dynamic.group("id")), source=url)

    read = re.search(r"bilibili\.com/read/cv(?P<id>\d+)", url)
    if read:
        return await _parse_article(int(read.group("id")), source=url)

    if "live.bilibili.com/" in url:
        room = re.search(r"live\.bilibili\.com/(?:blanc/|h5/)?(?P<room>\d+)", url)
        if room is None:
            raise ParseError("无法识别 B 站直播间链接")
        return await _parse_live(int(room.group("room")), source=url, workdir=workdir)
    if "favlist" in url:
        raise ParseError("暂不支持 B 站收藏夹解析")

    raise ParseError("无法识别 B 站链接")


async def _parse_live(room_id: int, *, source: str, workdir: Path | None = None) -> VideoResult:
    """解析直播间：直播中录一段片段，未开播只返回房间信息。"""
    room = await _live_api(LIVE_ROOM_INFO_API, {"room_id": room_id})
    canonical_id = int(room.get("room_id") or 0) or room_id
    uid = int(room.get("uid") or 0)
    live_status = int(room.get("live_status") or 0)
    title = str(room.get("title") or "未设置直播标题").strip()
    area = str(room.get("area_name") or room.get("parent_area_name") or "未知分区").strip()
    cover = str(room.get("keyframe") or room.get("user_cover") or "").strip()
    live_time = str(room.get("live_time") or "").strip()

    anchor = await _live_anchor_name(canonical_id)
    lines = [f"主播：{anchor or (f'UID {uid}' if uid > 0 else '未知主播')}"]
    lines.append(f"状态：{'直播中' if live_status == 1 else '未开播'}")
    lines.append(f"分区：{area}")
    if live_status == 1 and (started_at := _live_started_at(live_time)):
        lines.append(f"开播时间：{started_at}")

    clip_path = None
    if live_status == 1:
        config = cfg_general()
        seconds = max(1, int(config.get("live_clip_seconds", 30)))
        clip_path = await _record_live(canonical_id, seconds=seconds, directory=workdir)
        if clip_path is None:
            lines.append("提示：本次直播录制失败，仅返回直播间信息")
        else:
            max_bytes = int(config.get("max_file_mb", 80)) * 1024 * 1024
            if clip_path.stat().st_size > max_bytes:
                clip_path.unlink(missing_ok=True)
                clip_path = None
                lines.append(f"提示：直播片段超过大小限制（{max_bytes // 1024 // 1024} MB），仅返回直播间信息")

    return VideoResult(
        platform="B站直播",
        title=title,
        cover_url=cover or None,
        source_url=source,
        headers=LIVE_HEADERS.copy(),
        local_video_path=clip_path,
        extra_lines=lines,
    )


def _live_started_at(value: str) -> str:
    """开播时间只展示到分钟；未开播或格式异常时返回空字符串。"""
    if not value or value.startswith("0000-00-00"):
        return ""
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return ""


async def _live_api(url: str, params: dict[str, Any]) -> dict[str, Any]:
    """请求 B 站直播接口并校验通用返回结构。"""
    text = await get_text(f"{url}?{urlencode(params)}", headers=LIVE_HEADERS)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParseError("B 站接口返回了无效数据") from exc
    if not isinstance(payload, dict):
        raise ParseError("B 站接口返回了无效数据")
    try:
        code = int(payload.get("code", -1))
    except (TypeError, ValueError) as exc:
        raise ParseError("B 站接口返回了无效状态码") from exc
    if code != 0:
        message = str(payload.get("message") or payload.get("msg") or "").strip()
        raise ParseError(f"B 站接口返回错误 {code}：{message}" if message else f"B 站接口返回错误 {code}")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ParseError("直播间不存在或暂时无法访问")
    return data


async def _live_anchor_name(room_id: int) -> str:
    """查询主播昵称；失败时返回空字符串，由调用方兜底。"""
    try:
        data = await _live_api(LIVE_ANCHOR_INFO_API, {"roomid": room_id})
    except (ParseError, httpx.HTTPError, ValueError):
        return ""
    info = data.get("info")
    return str(info.get("uname") or "").strip() if isinstance(info, dict) else ""


async def _live_stream_url(room_id: int) -> str:
    """获取直播间可录制的 http-flv 地址。"""
    data = await _live_api(
        LIVE_PLAY_INFO_API,
        {
            "room_id": room_id,
            "protocol": "0,1",
            "format": "0,1,2",
            "codec": "0",
            "qn": 10000,
            "platform": "web",
            "ptype": 8,
        },
    )
    url = _stream_url_from_play_info(data)
    if not url:
        raise ParseError("直播间没有可用的播放流")
    return url


def _stream_url_from_play_info(data: dict[str, Any]) -> str:
    """从 getRoomPlayInfo 返回中优先挑选 http-flv 播放地址。"""
    playurl_info = data.get("playurl_info")
    playurl = playurl_info.get("playurl") if isinstance(playurl_info, dict) else None
    streams = playurl.get("stream") if isinstance(playurl, dict) else None
    fallback = ""
    for stream in streams or []:
        if not isinstance(stream, dict):
            continue
        protocol = str(stream.get("protocol_name") or "")
        for fmt in stream.get("format") or []:
            if not isinstance(fmt, dict):
                continue
            format_name = str(fmt.get("format_name") or "")
            for codec in fmt.get("codec") or []:
                if not isinstance(codec, dict):
                    continue
                base_url = str(codec.get("base_url") or "")
                if not base_url:
                    continue
                codec_name = str(codec.get("codec_name") or "")
                for url_info in codec.get("url_info") or []:
                    if not isinstance(url_info, dict):
                        continue
                    host = str(url_info.get("host") or "")
                    if not host:
                        continue
                    url = _join_stream_url(host, base_url, str(url_info.get("extra") or ""))
                    if protocol == "http_stream" and format_name == "flv" and codec_name == "avc":
                        return url
                    fallback = fallback or url
    return fallback


def _join_stream_url(host: str, base_url: str, extra: str) -> str:
    """拼接播放地址：base_url 常以 ? 结尾，extra 是查询串。"""
    url = host + base_url
    if not extra:
        return url
    separator = "" if url.endswith(("?", "&")) else ("&" if "?" in url else "?")
    return url + separator + extra


async def _record_live(room_id: int, *, seconds: int, directory: Path | None) -> Path | None:
    """用 ffmpeg 录制直播流的前若干秒，失败时只记日志并返回 None。"""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        logger.warning("[video_parser] 未安装 ffmpeg，跳过直播录制 room={}", room_id)
        return None
    try:
        stream_url = await _live_stream_url(room_id)
    except (ParseError, httpx.HTTPError, ValueError) as exc:
        logger.warning("[video_parser] 直播流地址获取失败 room={}：{}", room_id, exc)
        return None

    output_dir = directory or create_download_dir()
    output = output_dir / f"live_{room_id}_{uuid.uuid4().hex}.mp4"
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-user_agent",
        LIVE_HEADERS["User-Agent"],
        "-headers",
        f"Referer: {LIVE_HEADERS['Referer']}\r\n",
        "-i",
        stream_url,
        "-t",
        str(seconds),
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        str(output),
    ]
    try:
        process = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
        )
    except (FileNotFoundError, OSError) as exc:
        logger.warning("[video_parser] 直播录制进程启动失败 room={}：{}", room_id, exc)
        return None

    try:
        try:
            _, stderr = await asyncio.wait_for(
                process.communicate(), timeout=seconds + LIVE_RECORD_TIMEOUT_PADDING
            )
        except TimeoutError:
            logger.warning("[video_parser] 直播录制超时 room={} seconds={}", room_id, seconds)
            return None
        if process.returncode != 0 or not output.exists() or output.stat().st_size == 0:
            detail = stderr.decode("utf-8", "ignore").strip()[-500:]
            logger.warning("[video_parser] 直播录制失败 room={} code={} {}", room_id, process.returncode, detail)
            output.unlink(missing_ok=True)
            return None
        return output
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


def _setup_client() -> None:
    """按原插件方式设置 bilibili_api HTTP 客户端。"""
    from bilibili_api import select_client, request_settings

    select_client("curl_cffi")
    request_settings.set("impersonate", "chrome131")


def _clean_video_source(bvid: str, page_num: int) -> str:
    """构造干净的视频源地址。"""
    return f"https://www.bilibili.com/video/{bvid}" + (f"?p={page_num}" if page_num > 1 else "")


def _clean_av_source(avid: int, page_num: int) -> str:
    """构造干净的 av 源地址。"""
    return f"https://www.bilibili.com/video/av{avid}" + (f"?p={page_num}" if page_num > 1 else "")


async def _parse_video(*, bvid: str | None = None, avid: int | None = None, page_num: int, source: str) -> VideoResult:
    """解析 B 站视频信息和下载流。"""
    try:
        from bilibili_api.video import (
            Video,
            AudioStreamDownloadURL,
            VideoStreamDownloadURL,
            VideoDownloadURLDataDetecter,
        )
    except Exception as exc:
        raise ParseError("缺少 bilibili-api-python 依赖，请先安装 requirements.txt") from exc

    _setup_client()
    credential = await load_credential()
    video = Video(bvid=bvid, aid=avid, credential=credential)
    info = await video.get_info()
    pages = info.get("pages") or []
    page_index = min(max(page_num - 1, 0), max(len(pages) - 1, 0))
    page_info = pages[page_index] if pages else {}
    base_title = str(info.get("title") or "B站视频")
    part_title = str(page_info.get("part") or "").strip()
    if len(pages) > 1 and part_title and part_title != base_title:
        title = f"{base_title} - {part_title}"
    else:
        title = base_title
    duration = float(page_info.get("duration") or info.get("duration") or 0) or None
    cover = page_info.get("first_frame") or info.get("pic")

    download_data = await video.get_download_url(page_index=page_index)
    if not isinstance(download_data, dict):
        raise ParseError(f"B 站下载接口返回格式异常：{type(download_data).__name__}")
    if not download_data.get("dash") and not download_data.get("durl"):
        response_code = download_data.get("code")
        response_message = str(download_data.get("message") or "").strip()
        logger.warning(
            "[video_parser] B站下载接口未返回流 bvid={} avid={} page={} keys={} code={} message={}",
            bvid,
            avid,
            page_num,
            sorted(str(key) for key in download_data),
            response_code,
            response_message,
        )
        if response_code is not None or response_message:
            detail = f"{response_code}: {response_message}".strip(": ")
            raise ParseError(f"B 站下载接口拒绝请求：{detail}")
        raise ParseError("B 站下载接口未返回 dash/durl 流")
    try:
        detector = VideoDownloadURLDataDetecter(download_data)
        video_url, audio_url, video_backups, audio_backups = _select_download_urls(
            detector, VideoStreamDownloadURL, AudioStreamDownloadURL
        )
    except ParseError:
        raise
    except Exception as exc:
        # 保留库的原始异常，便于区分接口错误响应、库版本不兼容和流为空。
        logger.opt(exception=True).warning(
            "[video_parser] B站下载流解析失败 bvid={} avid={} page={} error_type={} error={}",
            bvid,
            avid,
            page_num,
            type(exc).__name__,
            str(exc),
        )
        detail = str(exc).strip()
        if detail:
            raise ParseError(f"B 站下载流解析失败：{type(exc).__name__}: {detail}") from exc
        raise ParseError(f"B 站下载流解析失败：{type(exc).__name__}") from exc

    owner = info.get("owner") or {}
    return VideoResult(
        platform="B站",
        title=title,
        video_url=video_url,
        audio_url=audio_url,
        video_backup_urls=video_backups,
        audio_backup_urls=audio_backups,
        cover_url=cover,
        duration=duration,
        source_url=source,
        text=str(info.get("desc") or ""),
        author_name=str(owner.get("name") or ""),
        author_avatar=str(owner.get("face") or ""),
        published_at=_bili_time(info.get("pubdate")),
        headers=BILI_HEADERS.copy(),
    )


def _select_download_urls(
    detector: Any, video_stream_type: type[Any], audio_stream_type: type[Any]
) -> tuple[str, str | None, list[str], list[str]]:
    """从 bilibili_api 解析结果中选择可下载流及备用地址。"""
    from bilibili_api.video import VideoCodecs

    # 某些 bilibili-api-python 版本的默认 VideoCodecs.UNKNOWN.value
    # 是不可迭代对象；显式传入已知编码可避免库内部 TypeError。
    streams = detector.detect(
        codecs=[VideoCodecs.AV1, VideoCodecs.AVC, VideoCodecs.HEV],
        no_dolby_video=True,
        no_hdr=True,
    )
    video_streams = [stream for stream in streams if isinstance(stream, video_stream_type) and _stream_urls(stream)]
    if video_streams:
        preferred_video_streams = [
            stream
            for stream in video_streams
            if 0 < _enum_int(getattr(stream, "video_quality", None)) <= BILI_MAX_VIDEO_QUALITY
        ]
        video_stream = max(preferred_video_streams or video_streams, key=_video_stream_rank)
        video_urls = _preferred_urls(video_stream)
        if not video_urls:
            raise ParseError("B 站没有可下载的视频流")
        audio_streams = [stream for stream in streams if isinstance(stream, audio_stream_type) and _stream_urls(stream)]
        audio_stream = max(audio_streams, key=_audio_stream_rank) if audio_streams else None
        audio_urls = _preferred_urls(audio_stream) if audio_stream is not None else []
        return video_urls[0], audio_urls[0] if audio_urls else None, video_urls[1:], audio_urls[1:]

    merged_streams = [stream for stream in streams if _stream_urls(stream)]
    if merged_streams:
        merged_stream = max(merged_streams, key=_merged_stream_rank)
        merged_urls = _preferred_urls(merged_stream)
        if merged_urls:
            return merged_urls[0], None, merged_urls[1:], []
    raise ParseError("B 站没有可下载的视频流")


def _stream_urls(stream: Any) -> list[str]:
    """读取 bilibili_api 流对象的主地址和备用地址。"""
    values: list[str] = []
    primary = getattr(stream, "url", None)
    if primary:
        values.append(str(primary))
    backups = getattr(stream, "backup_url", None)
    if isinstance(backups, str):
        values.append(backups)
    elif isinstance(backups, (list, tuple)):
        values.extend(str(value) for value in backups if value)
    return list(dict.fromkeys(value for value in values if value))


def _preferred_urls(stream: Any) -> list[str]:
    """保持接口返回顺序：主地址优先，备用地址随后。"""
    return _stream_urls(stream)


def _video_stream_rank(stream: Any) -> tuple[int, int]:
    """给视频流排序，允许依赖返回未知编码。"""
    codec = getattr(stream, "video_codecs", None)
    raw = getattr(codec, "value", codec)
    values = raw if isinstance(raw, (list, tuple, set)) else (raw,)
    codec_rank = max((VIDEO_CODEC_RANK.get(str(value).lower(), 0) for value in values if value), default=0)
    return (_enum_int(getattr(stream, "video_quality", None)), codec_rank)


def _audio_stream_rank(stream: Any) -> tuple[int, int]:
    """给音频流排序。"""
    quality = getattr(stream, "audio_quality", None)
    quality_name = str(getattr(quality, "name", "") or "")
    special_rank = 2 if quality_name == "DOLBY" else 1 if quality_name == "HI_RES" else 0
    return special_rank, _enum_int(quality)


def _merged_stream_rank(stream: Any) -> int:
    """给 FLV/MP4 合并流排序。"""
    return _enum_int(getattr(stream, "video_quality", None))


def _enum_int(value: Any) -> int:
    """读取枚举或原始数值的整数值。"""
    raw = getattr(value, "value", value)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 0


def _bili_time(value: Any) -> datetime | None:
    """把 B 站 Unix 秒时间转为带时区时间。"""
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
        return None
    return datetime.fromtimestamp(value, SHANGHAI_TZ)


async def _parse_dynamic_or_opus(dynamic_id: int, *, source: str) -> VideoResult:
    """解析 B 站动态或图文。"""
    try:
        from bilibili_api.dynamic import Dynamic
    except Exception as exc:
        raise ParseError("缺少 bilibili-api-python 依赖，请先安装 requirements.txt") from exc

    _setup_client()
    dynamic = Dynamic(dynamic_id, await load_credential())
    try:
        if await dynamic.is_article():
            return await _parse_bili_opus(await _maybe_await(dynamic.turn_to_opus()), source=source)
        info = await dynamic.get_info()
    except Exception as exc:
        raise ParseError("B站动态解析失败") from exc
    return await _result_from_dynamic((info.get("item") or info), source=source)


async def _parse_article(read_id: int, *, source: str) -> VideoResult:
    """解析 B 站专栏转图文。"""
    try:
        from bilibili_api.article import Article
    except Exception as exc:
        raise ParseError("缺少 bilibili-api-python 依赖，请先安装 requirements.txt") from exc

    _setup_client()
    article = Article(read_id)
    return await _parse_bili_opus(await _maybe_await(article.turn_to_opus()), source=source)


async def _maybe_await(value: Any) -> Any:
    """兼容 bilibili_api 不同对象的同步/异步返回。"""
    if inspect.isawaitable(value):
        return await value
    return value


async def _parse_bili_opus(opus: Any, *, source: str) -> VideoResult:
    """解析 B 站图文动态。"""
    try:
        info = await opus.get_info()
    except Exception as exc:
        raise ParseError("B站图文解析失败") from exc
    item = info.get("item") or {}
    modules = item.get("modules") or []
    title = ((item.get("basic") or {}).get("title")) or "B站图文"
    text_parts: list[str] = []
    image_urls: list[str] = []
    author = ""
    avatar = ""
    published_at = None
    for module in modules:
        module_author = module.get("module_author") or {}
        if module_author:
            author = str(module_author.get("name") or "")
            avatar = str(module_author.get("face") or "")
            published_at = _bili_time(module_author.get("pub_ts"))
        content = module.get("module_content") or {}
        for paragraph in content.get("paragraphs") or []:
            text = paragraph.get("text") or {}
            nodes = text.get("nodes") or []
            words = "".join(str(((node.get("word") or {}).get("words")) or "") for node in nodes)
            if words.strip():
                text_parts.append(words.strip())
            pic = paragraph.get("pic") or {}
            for image in pic.get("pics") or []:
                if isinstance(image, dict) and image.get("url"):
                    image_urls.append(str(image["url"]))
    body = "\n".join(text_parts)
    if not image_urls and not body:
        raise ParseError("B站图文没有可发送的内容")
    return VideoResult(
        platform="B站",
        title=str(title or (body[:40] if body else "B站图文")),
        image_urls=image_urls,
        cover_url=image_urls[0] if image_urls else None,
        source_url=source,
        text=body,
        author_name=author,
        author_avatar=avatar,
        published_at=published_at,
        headers=BILI_HEADERS.copy(),
    )


async def _result_from_dynamic(item: dict[str, Any], *, source: str) -> VideoResult:
    """从 B 站动态结构构造解析结果。"""
    modules = item.get("modules") or {}
    author = modules.get("module_author") or {}
    dynamic = modules.get("module_dynamic") or {}
    major = dynamic.get("major") or {}
    archive = major.get("archive") or {}
    if archive.get("bvid"):
        return await _parse_video(bvid=str(archive["bvid"]), page_num=1, source=source)
    opus = major.get("opus") or {}
    pics = opus.get("pics") or []
    image_urls = [str(pic["url"]) for pic in pics if isinstance(pic, dict) and pic.get("url")]
    body = str(
        opus.get("title")
        or ((opus.get("summary") or {}).get("text"))
        or ((dynamic.get("desc") or {}).get("text"))
        or ""
    )
    orig = item.get("orig")
    if not image_urls and isinstance(orig, dict):
        result = await _result_from_dynamic(orig, source=source)
        if body:
            result.text = f"{body}\n\n{result.text}".strip()
        return result
    if not image_urls and not body:
        raise ParseError("B站动态没有可发送的媒体")
    return VideoResult(
        platform="B站",
        title=body[:40] or "B站动态",
        image_urls=image_urls,
        cover_url=image_urls[0] if image_urls else None,
        source_url=source,
        text=body,
        author_name=str(author.get("name") or ""),
        author_avatar=str(author.get("face") or ""),
        published_at=_bili_time(author.get("pub_ts")),
        headers=BILI_HEADERS.copy(),
    )


async def load_credential() -> Any | None:
    """加载 B 站登录凭据。"""
    if not COOKIE_PATH.exists():
        return None
    try:
        from bilibili_api import Credential

        cookies = json.loads(COOKIE_PATH.read_text(encoding="utf-8"))
        credential = Credential.from_cookies(cookies)
        if await credential.check_valid():
            return credential
    except Exception:  # noqa: BLE001 - 可选登录凭据失效时回退为未登录
        return None
    return None


async def create_qrcode() -> bytes:
    """创建 B 站登录二维码。"""
    global _qr_login
    try:
        from bilibili_api.login_v2 import QrCodeLogin
    except Exception as exc:
        raise ParseError("缺少 bilibili-api-python 依赖，请先安装 requirements.txt") from exc

    _qr_login = QrCodeLogin()
    await _qr_login.generate_qrcode()
    picture = _qr_login.get_qrcode_picture()
    return bytes(picture.content)


async def poll_qrcode(
    on_scanned: Callable[[str], Awaitable[None]] | None = None,
) -> str:
    """轮询 B 站二维码登录状态并保存凭据。"""
    if _qr_login is None:
        raise ParseError("请先生成 B 站登录二维码")

    confirmed = False
    for _ in range(30):
        state = await _qr_login.check_state()
        name = str(getattr(state, "name", state)).upper()
        if "DONE" in name:
            credential = _qr_login.get_credential()
            COOKIE_PATH.parent.mkdir(parents=True, exist_ok=True)
            COOKIE_PATH.write_text(
                json.dumps(credential.get_cookies(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return "B站登录成功，凭据已保存"
        if any(key in name for key in ("CONF", "SCAN")) and not confirmed:
            confirmed = True
            if on_scanned is not None:
                await on_scanned("二维码已扫描，请在手机上确认登录")
        if any(key in name for key in ("TIMEOUT", "EXPIRED")):
            return "二维码已过期，请重新发送 #B站登录"
        await asyncio.sleep(2)
    return "B站登录超时，请重新发送 #B站登录"
