"""Bot 操作台：发消息、群管理、成员与撤回。"""

from __future__ import annotations

import re
import json
import time
import base64
import socket
import asyncio
import secrets
import binascii
import ipaddress
import contextlib
from io import BytesIO
from typing import Any
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote, urlparse
from urllib.request import Request as UrlRequest, urlopen

from PIL import Image, ImageOps
from loguru import logger
from fastapi import Depends, Request, Response, APIRouter, WebSocket, HTTPException, WebSocketDisconnect
from fastapi.responses import FileResponse

from ..auth import sse_auth, bearer_auth, get_console_token
from ...core import Message, Capability, SessionTarget, MessageSegment
from ...core.media import (
    CACHE_LOCK,
    DOWNLOAD_LOCKS,
    touch,
    make_room,
    dimensions,
    save_bytes,
)
from ...core.types import UnsupportedCapability
from ...core.errors import BotOffline, ActionFailed
from ...utils.paths import cache_dir
from ..dependencies import runtime_for

router = APIRouter(prefix="/botops", tags=["fxbot-botops"], dependencies=[Depends(bearer_auth)])
# 图片由 img 标签直接加载，不能带 Authorization 头，单独用查询参数令牌鉴权。
media_router = APIRouter(prefix="/botops", tags=["fxbot-botops-media"], dependencies=[Depends(sse_auth)])
# WebSocket 在握手阶段用查询参数鉴权，不经过 HTTP Bearer 依赖。
ws_router = APIRouter(prefix="/botops", tags=["fxbot-botops-ws"])

MAX_IMAGES = 3
MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_PROXY_BYTES = 32 * 1024 * 1024
MAX_VIDEOS = 1
MAX_VIDEO_BYTES = 30 * 1024 * 1024
MAX_VOICES = 1
MAX_VOICE_BYTES = 10 * 1024 * 1024
MAX_MUTE_SECONDS = 30 * 24 * 3600
_media_slots = asyncio.Semaphore(4)
MEDIA_NAME = re.compile(
    r"^(?:[0-9a-f]{32}|[0-9a-f]{64})(?:-exif2)?\.(png|jpg|gif|webp|mp4|webm|ogg|mp3|wav|m4a|bin)$"
)


def _media_ext(data: bytes) -> str:
    if data.startswith(b"\x89PNG"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"GIF8"):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return ".wav"
    if data[4:8] == b"ftyp":
        return ".m4a" if data[8:12] in {b"M4A ", b"M4B ", b"M4P "} else ".mp4"
    if data[:4] == b"\x1aE\xdf\xa3":
        return ".webm"
    if data.startswith(b"OggS"):
        return ".ogg"
    if data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0):
        return ".mp3"
    return ".bin"


def _public_url(source: str) -> str:
    """只代理公网 HTTP(S) 图片，阻止内网地址和带凭证的 URL。"""
    parts = urlparse(source)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise HTTPException(status_code=400, detail="图片地址必须是 HTTP(S)")
    if parts.username or parts.password:
        raise HTTPException(status_code=400, detail="图片地址不能包含凭证")
    host = parts.hostname.lower()
    if host == "localhost" or host.endswith(".local"):
        raise HTTPException(status_code=400, detail="图片地址不允许内网主机")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except OSError:
        raise HTTPException(status_code=400, detail="图片地址无法解析") from None
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise HTTPException(status_code=400, detail="图片地址不允许内网地址")
    return source


def _cache_media(source: str) -> Path:
    """下载远端图片并缓存；返回缓存文件路径。"""
    digest = sha256(source.encode("utf-8")).hexdigest()
    with DOWNLOAD_LOCKS[int(digest[:2], 16) % len(DOWNLOAD_LOCKS)]:
        return _download_media(source, digest)


def _download_media(source: str, digest: str) -> Path:
    directory = cache_dir("botops")
    for cached in directory.glob(f"{digest}.*"):
        if cached.suffix != ".part":
            touch(cached)
            return cached
    _public_url(source)
    request = UrlRequest(source, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=15) as response:
        final = response.geturl()
        if final != source:
            _public_url(final)
        data = response.read(MAX_PROXY_BYTES + 1)
    if len(data) > MAX_PROXY_BYTES:
        raise HTTPException(status_code=400, detail="图片不能超过 32MB")
    if not data:
        raise HTTPException(status_code=400, detail="图片内容为空")
    path = save_bytes(data, _media_ext(data), f"{digest}{_media_ext(data)}")
    if path is None:
        raise HTTPException(status_code=507, detail="媒体缓存空间不足")
    return path


def _thumb_path(path: Path) -> Path:
    """生成 320px 缩略图；失败时回退原图。"""
    directory = cache_dir("botops") / "thumbs"
    # 版本化名称让旧的未旋转缩略图自然失效，由缓存维护淘汰。
    target = directory / f"{path.stem}-exif2.jpg"
    with CACHE_LOCK:
        if target.exists():
            touch(target)
            return target
        try:
            directory.mkdir(parents=True, exist_ok=True)
            with Image.open(path) as image:
                image = ImageOps.exif_transpose(image)
                image.thumbnail((320, 320))
                image = image.convert("RGB")
                buffer = BytesIO()
                image.save(buffer, "JPEG", quality=80)
                if not make_room(buffer.tell(), thumb=True):
                    return path
                target.write_bytes(buffer.getvalue())
        except (OSError, ValueError, Image.DecompressionBombError):
            return path
    return target


def _find_bot(request: Request, platform: str, bot_id: str):
    for bot in runtime_for(request).application.bots:
        if (bot.platform, bot.bot_id) == (platform, bot_id):
            return bot
    raise HTTPException(status_code=503, detail="Bot 不在线")


def _capabilities(bot: Any) -> dict[str, bool]:
    """按客户端实际提供的方法决定按钮是否可用。"""
    return {
        "send": callable(getattr(bot, "send", None)),
        "list_groups": callable(getattr(bot, "get_groups", None)),
        "leave": callable(getattr(bot, "leave_group", None)),
        "manage": callable(getattr(bot, "ban", None)) and callable(getattr(bot, "kick", None)),
        "whole_ban": callable(getattr(bot, "set_whole_ban", None)),
        # 撤回依赖客户端的发送缓存；QQ 官方只能撤回本连接刚发出的消息。
        "recall": callable(getattr(bot, "delete_message", None)),
    }


def _can_recall(bot: Any, item: dict[str, Any]) -> bool:
    """按客户端当前状态判断这条消息是否真的还能撤回。"""
    if item.get("recalled"):
        return False
    message_id = str(item.get("message_id") or "")
    if not message_id:
        return False
    checker = getattr(bot, "can_recall", None)
    if callable(checker):
        return bool(checker(message_id))
    return callable(getattr(bot, "delete_message", None))


def _translate(error: Exception, action: str) -> HTTPException:
    """把平台错误翻译成控制台可读的状态码，不泄露上游响应。"""
    if isinstance(error, BotOffline):
        return HTTPException(status_code=503, detail=f"Bot 不在线，无法{action}")
    if isinstance(error, UnsupportedCapability):
        return HTTPException(status_code=409, detail=f"当前 Bot 不支持{action}")
    if isinstance(error, (ActionFailed, ValueError)):
        logger.warning("[BotOps] {}失败: {}", action, error)
        detail = getattr(error, "user_message", "") or str(error) or f"{action}失败"
        return HTTPException(status_code=400, detail=detail)
    logger.opt(exception=error).error("[BotOps] {}失败", action)
    return HTTPException(status_code=502, detail=f"{action}失败，请稍后再试")


def _images(values: object) -> list[bytes]:
    """控制台上传 data URL；只接受严格 base64。"""
    items = values if isinstance(values, list) else []
    if len(items) > MAX_IMAGES:
        raise HTTPException(status_code=400, detail=f"最多发送 {MAX_IMAGES} 张图片")
    result: list[bytes] = []
    for item in items:
        raw = str(item or "").strip()
        if not raw:
            continue
        if raw.startswith("data:"):
            _, _, raw = raw.partition(",")
        try:
            data = base64.b64decode(raw, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(status_code=400, detail="图片不是有效的 base64") from None
        if not data:
            continue
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=400, detail="单张图片不能超过 32MB")
        result.append(data)
    return result


def _decode_files(
    values: object,
    limit: int,
    max_bytes: int,
    label: str,
    default_name: str,
) -> list[tuple[bytes, str]]:
    """控制台上传的视频/语音：接受 data URL 或 {data, name}。"""
    items = values if isinstance(values, list) else []
    if len(items) > limit:
        raise HTTPException(status_code=400, detail=f"最多发送 {limit} 个{label}")
    result: list[tuple[bytes, str]] = []
    for item in items:
        name = default_name
        raw: object = item
        if isinstance(item, dict):
            name = str(item.get("name") or default_name)
            raw = item.get("data") or item.get("file")
        text = str(raw or "").strip()
        if not text:
            continue
        if text.startswith("data:"):
            _, _, text = text.partition(",")
        try:
            data = base64.b64decode(text, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(status_code=400, detail=f"{label}不是有效的 base64") from None
        if not data:
            continue
        if len(data) > max_bytes:
            raise HTTPException(status_code=400, detail=f"单个{label}不能超过 {max_bytes // 1024 // 1024}MB")
        result.append((data, name))
    return result


def _media_entry(value: Any, token: str) -> dict[str, Any] | None:
    """统一成 {type, src}；兼容旧数据里的纯图片 URL。"""
    if isinstance(value, str):
        kind, src, data = "image", value, {}
    elif isinstance(value, dict):
        kind = str(value.get("type") or "image")
        src = str(value.get("src") or "")
        data = value
    else:
        return None
    if kind not in {"image", "video", "voice", "file"}:
        kind = "image"
    entry = {"type": kind, "src": ""}
    if kind == "file":
        name = str(data.get("name") or "")
        if name:
            entry["name"] = name
        size = data.get("size")
        if type(size) is int and 0 <= size:
            entry["size"] = size
    if not src:
        return entry
    if src.startswith("local:"):
        src = f"/fxbot/botops/media/{src[len('local:'):]}?token={token}"
    elif src.startswith(("http://", "https://")):
        src = f"/fxbot/botops/proxy?src={quote(src, safe='')}&token={token}"
    elif kind != "file":
        return None
    else:
        return entry
    entry["src"] = src
    if kind == "file":
        return entry
    entry.update(dimensions(data))
    if kind == "image":
        local_thumb = str(data.get("thumb") or "")
        thumb_name = local_thumb[len("local:"):] if local_thumb.startswith("local:") else ""
        if thumb_name and (cache_dir("botops") / "thumbs" / thumb_name).is_file():
            entry["thumb"] = f"/fxbot/botops/media/{thumb_name}?token={token}"
        else:
            # 预生成还没完成时回退到按需代理，避免前端把图片当成加载失败隐藏。
            entry["thumb"] = f"{src}&thumb=1"
    return entry


def _message_id(result: Any) -> str:
    if not isinstance(result, dict):
        return ""
    for key in ("message_id", "id"):
        if result.get(key) is not None:
            return str(result[key])
    data = result.get("data")
    if isinstance(data, dict):
        for key in ("message_id", "id"):
            if data.get(key) is not None:
                return str(data[key])
    return ""


_AVATAR_TTL = 3600.0
_AVATAR_CACHE: dict[tuple[str, str], tuple[float, str]] = {}


async def _bot_avatar(bot: Any, token: str, refresh: bool = False) -> str:
    """取 Bot 自己的头像；QQ 官方走 /users/@me，结果缓存一小时。"""
    key = (bot.platform, bot.bot_id)
    now = time.monotonic()
    cached = _AVATAR_CACHE.get(key)
    if cached is not None and now - cached[0] < _AVATAR_TTL:
        source = cached[1]
    else:
        source = ""
        if bot.platform.startswith("onebot"):
            source = f"https://q1.qlogo.cn/g?b=qq&nk={bot.bot_id}&s=640"
        elif bot.platform == "qq" and refresh:
            me = getattr(getattr(bot, "actions", None), "me", None)
            if callable(me):
                try:
                    data = await asyncio.wait_for(me(), timeout=5)
                except Exception:
                    data = None
                if isinstance(data, dict) and isinstance(data.get("avatar"), str):
                    source = data["avatar"]
        if source or refresh:
            _AVATAR_CACHE[key] = (now, source)
    if not source:
        return ""
    return f"/fxbot/botops/proxy?src={quote(source, safe='')}&token={token}"


async def _bot_name(bot: Any) -> str:
    """取 Bot 自己的昵称；优先使用连接时缓存的名称。"""
    name = str(getattr(bot, "bot_name", "") or "")
    if name:
        return name
    try:
        if bot.platform == "qq":
            me = getattr(getattr(bot, "actions", None), "me", None)
            data = await asyncio.wait_for(me(), timeout=5) if callable(me) else None
            name = str(data.get("username") or "") if isinstance(data, dict) else ""
        elif bot.platform.startswith("onebot11"):
            data = await asyncio.wait_for(bot.call("get_login_info"), timeout=5)
            name = str(data.get("nickname") or "") if isinstance(data, dict) else ""
        elif bot.platform.startswith("onebot12"):
            data = await asyncio.wait_for(bot.call("get_self_info"), timeout=5)
            name = str(data.get("user_name") or data.get("nickname") or "") if isinstance(data, dict) else ""
    except Exception:
        name = ""
    if name:
        bot.bot_name = name
    return name


@router.get("/bots")
async def list_bots(request: Request, refresh: bool = False) -> dict[str, list[dict[str, Any]]]:
    """列出在线 Bot、可用操作能力、昵称与 Bot 自己的头像。"""
    token = get_console_token()
    online = runtime_for(request).application.bots
    avatars = await asyncio.gather(*(_bot_avatar(bot, token, refresh) for bot in online))
    names = await asyncio.gather(*(_bot_name(bot) for bot in online))
    bots = [
        {
            "platform": bot.platform,
            "bot_id": bot.bot_id,
            "name": name,
            "avatar": avatar,
            "capabilities": _capabilities(bot),
        }
        for bot, avatar, name in zip(online, avatars, names, strict=True)
    ]
    return {"bots": bots}


@router.get("/groups")
async def list_groups(
    request: Request, platform: str, bot_id: str, refresh: bool = False,
) -> dict[str, list[dict[str, Any]]]:
    """合并记录过的群与平台实时群列表；QQ 官方以适配器群目录为准。"""
    bot = _find_bot(request, platform, bot_id)
    store = runtime_for(request).bot_ops
    recorded = await asyncio.to_thread(store.groups, platform, bot_id)
    if platform == "qq" and callable(getattr(bot, "get_groups", None)):
        # 群列表由 QQ 适配器维护；控制台只读，不向 bot_ops 增删或改名。
        try:
            live = await asyncio.wait_for(bot.get_groups(), timeout=5)
        except Exception:
            logger.opt(exception=True).warning("[BotOps] 读取 QQ 群目录失败: {}", bot_id)
            return {"groups": recorded}
        metadata = {item["group_id"]: item for item in recorded}
        groups = []
        for item in live:
            group_id = str(item.get("group_id") or "")
            if not group_id:
                continue
            meta = metadata.get(group_id, {})
            groups.append(
                {
                    "group_id": group_id,
                    "name": str(item.get("group_name") or meta.get("name") or ""),
                    "last_seen": int(meta.get("last_seen") or 0),
                    "pinned": bool(meta.get("pinned")),
                }
            )
        return {
            "groups": sorted(
                groups,
                key=lambda item: (item["pinned"], item["last_seen"], item["group_id"]),
                reverse=True,
            )
        }
    if not refresh:
        return {"groups": recorded}
    groups = {item["group_id"]: dict(item) for item in recorded}

    if callable(getattr(bot, "get_groups", None)):
        try:
            live = await asyncio.wait_for(bot.get_groups(), timeout=5)
        except Exception:
            logger.opt(exception=True).warning("[BotOps] 拉取群列表失败: {}/{}", platform, bot_id)
            live = []
        await asyncio.to_thread(store.update_groups, platform, bot_id, live)
        for item in live:
            if not isinstance(item, dict):
                continue
            group_id = str(item.get("group_id") or "").strip()
            if not group_id:
                continue
            name = str(item.get("group_name") or "")
            if group_id in groups:
                groups[group_id]["name"] = name or groups[group_id].get("name", "")
            else:
                groups[group_id] = {"group_id": group_id, "name": name, "last_seen": 0, "pinned": False}

    return {
        "groups": sorted(
            groups.values(),
            key=lambda item: (int(item.get("last_seen") or 0), item["group_id"]),
            reverse=True,
        )
    }


@router.get("/privates")
async def list_privates(request: Request, platform: str, bot_id: str) -> dict[str, list[dict[str, Any]]]:
    """返回收到过私聊消息的用户，QQ 官方的 user_id 就是 openid。"""
    store = runtime_for(request).bot_ops
    return {"privates": await asyncio.to_thread(store.privates, platform, bot_id)}


@router.get("/forward")
async def read_forward(request: Request, platform: str, bot_id: str, forward_id: str) -> dict[str, Any]:
    """按需展开 OneBot 合并转发；QQ 官方没有读取能力。"""
    bot = _find_bot(request, platform, bot_id)
    if Capability.FORWARD not in bot.capabilities or not forward_id.strip():
        raise HTTPException(status_code=409, detail="当前平台不支持展开合并转发")
    try:
        nodes = await asyncio.wait_for(
            bot.capabilities.require(Capability.FORWARD).get_forward_messages(forward_id.strip()),
            timeout=15,
        )
    except UnsupportedCapability:
        raise HTTPException(status_code=409, detail="当前平台不支持展开合并转发") from None
    except Exception as error:
        logger.opt(exception=error).warning("[BotOps] 读取合并转发失败: {}:{}", platform, forward_id)
        raise HTTPException(status_code=502, detail="读取合并转发失败") from error
    return {"nodes": nodes}


@router.post("/pin")
async def set_pinned(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    """置顶/取消置顶一个群或私聊，状态存 SQLite。"""
    platform = str(payload.get("platform") or "")
    bot_id = str(payload.get("bot_id") or "")
    target_type = str(payload.get("target_type") or "group")
    target_id = str(payload.get("target_id") or "").strip()
    pinned = bool(payload.get("pinned"))
    if target_type not in {"group", "private"}:
        raise HTTPException(status_code=400, detail="target_type 必须是 group 或 private")
    if not platform or not bot_id or not target_id:
        raise HTTPException(status_code=400, detail="缺少会话参数")
    store = runtime_for(request).bot_ops
    await asyncio.to_thread(store.set_pinned, platform, bot_id, target_type, target_id, pinned)
    return {"ok": True, "pinned": pinned}


@media_router.get("/proxy")
async def proxy_media(src: str, thumb: int = 0) -> FileResponse:
    """把 QQ 外链图片转成同源地址，绕开浏览器的 ORB/防盗链拦截。"""
    try:
        async with _media_slots:
            path = await asyncio.to_thread(_cache_media, src)
            if thumb:
                path = await asyncio.to_thread(_thumb_path, path)
    except HTTPException:
        raise
    except Exception as error:
        logger.opt(exception=error).warning("[BotOps] 图片代理失败")
        raise HTTPException(status_code=502, detail="图片加载失败") from error
    return FileResponse(path)


@media_router.get("/media/{name}")
async def get_media(name: str, thumb: int = 0) -> FileResponse:
    """控制台发出的图片；用查询参数令牌鉴权，方便 img 标签直接加载。"""
    if not MEDIA_NAME.match(name):
        raise HTTPException(status_code=404, detail="图片不存在")
    path = cache_dir("botops") / name
    if not path.is_file():
        path = cache_dir("botops") / "thumbs" / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="图片不存在")
    if thumb:
        async with _media_slots:
            path = await asyncio.to_thread(_thumb_path, path)
    await asyncio.to_thread(touch, path)
    return FileResponse(path)


def _client_message(item: dict[str, Any], bot: Any, token: str) -> dict[str, Any]:
    data = {key: value for key, value in item.items() if key != "media"}
    data["media"] = [
        entry for value in item.get("media", []) if (entry := _media_entry(value, token))
    ]
    data["can_recall"] = bool(bot is not None and _can_recall(bot, item))
    return data




@ws_router.websocket("/ws")
async def botops_ws(websocket: WebSocket, token: str = "") -> None:
    """页面级 WebSocket：一条连接上通过 subscribe 切换会话。"""
    expected = get_console_token()
    if not token or not secrets.compare_digest(token.encode(), expected.encode()):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    services = websocket.app.state.services
    store = services.history
    online = services.application.bots
    receive = asyncio.create_task(websocket.receive_json())
    queue_task: asyncio.Task | None = None
    queue: asyncio.Queue | None = None
    subscription: tuple[str, str, str, str] | None = None
    version = 0
    bot = None
    activity_queue = store.subscribe_activity()
    activity_task = asyncio.create_task(activity_queue.get())
    snapshot = asyncio.create_task(asyncio.to_thread(store.activities))
    pending_resync = False

    try:
        while True:
            tasks = {receive, activity_task}
            if snapshot is not None:
                tasks.add(snapshot)
            if queue_task is not None:
                tasks.add(queue_task)
            done, _ = await asyncio.wait(tasks, timeout=15, return_when=asyncio.FIRST_COMPLETED)
            if not done:
                await websocket.send_json({"type": "ping"})
                continue
            if receive in done:
                try:
                    payload = receive.result()
                except (WebSocketDisconnect, ValueError, RuntimeError):
                    break
                receive = asyncio.create_task(websocket.receive_json())
                action = str(payload.get("action") or "") if isinstance(payload, dict) else ""
                if action == "subscribe":
                    platform = str(payload.get("platform") or "")
                    bot_id = str(payload.get("bot_id") or "")
                    kind = str(payload.get("kind") or "group")
                    target_id = str(payload.get("target_id") or "")
                    try:
                        cursor = int(payload.get("cursor") or 0)
                        next_version = int(payload.get("version") or 0)
                    except (TypeError, ValueError):
                        await websocket.send_json({"type": "error", "detail": "同步游标无效"})
                        continue
                    if (kind not in {"group", "private"} or not platform or not bot_id or not target_id
                            or cursor < 0 or next_version < 0):
                        await websocket.send_json({"type": "error", "detail": "订阅参数无效"})
                        continue
                    if queue_task is not None:
                        queue_task.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await queue_task
                        queue_task = None
                    if queue is not None and subscription is not None:
                        store.unsubscribe(*subscription, queue)
                    queue = store.subscribe(platform, bot_id, kind, target_id)
                    subscription = (platform, bot_id, kind, target_id)
                    version = next_version
                    bot = next(
                        (item for item in online if (item.platform, item.bot_id) == (platform, bot_id)),
                        None,
                    )
                    # 先订阅再查询，查询期间产生的事件由队列补齐，客户端按 ID 去重。
                    recent = await asyncio.to_thread(store.changes, subscription, cursor, 101) if cursor else []
                    identity = {"platform": platform, "bot_id": bot_id, "kind": kind,
                                "target_id": target_id, "version": version}
                    await websocket.send_json({"type": "batch", **identity,
                                               "data": [_client_message(item, bot, token) for item in recent[:100]],
                                               "reset": len(recent) > 100})
                    await websocket.send_json({"type": "subscribed", **identity})
                    queue_task = asyncio.create_task(queue.get())
                elif action == "unsubscribe":
                    if queue_task is not None:
                        queue_task.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await queue_task
                        queue_task = None
                    if queue is not None and subscription is not None:
                        store.unsubscribe(*subscription, queue)
                    queue = None
                    subscription = None
                    bot = None
                    await websocket.send_json({"type": "unsubscribed"})
                elif action == "ping":
                    await websocket.send_json({"type": "pong"})
                continue
            if snapshot is not None and snapshot in done:
                await websocket.send_json({"type": "activity", "data": snapshot.result()})
                snapshot = None
                if pending_resync:
                    pending_resync = False
                    snapshot = asyncio.create_task(asyncio.to_thread(store.activities))
            if activity_task in done:
                activity = [activity_task.result()]
                while not activity_queue.empty() and len(activity) < 64:
                    activity.append(activity_queue.get_nowait())
                if any(item.get("resync") for item in activity):
                    if snapshot is None:
                        snapshot = asyncio.create_task(asyncio.to_thread(store.activities))
                    else:
                        pending_resync = True
                    activity = [item for item in activity if not item.get("resync")]
                if activity:
                    await websocket.send_json({"type": "activity", "data": activity})
                activity_task = asyncio.create_task(activity_queue.get())
            if queue_task is not None and queue_task in done:
                try:
                    item = queue_task.result()
                except (asyncio.CancelledError, WebSocketDisconnect):
                    queue_task = None
                    continue
                identity = {"platform": subscription[0], "bot_id": subscription[1],
                            "kind": subscription[2], "target_id": subscription[3], "version": version}
                batch = [item]
                while queue is not None and not queue.empty() and len(batch) < 64:
                    batch.append(queue.get_nowait())
                if any(value.get("resync") for value in batch):
                    await websocket.send_json({"type": "resync", **identity})
                else:
                    await websocket.send_json({"type": "batch", **identity,
                                               "data": [_client_message(value, bot, token) for value in batch]})
                queue_task = asyncio.create_task(queue.get()) if queue is not None else None
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        receive.cancel()
        activity_task.cancel()
        if snapshot is not None:
            snapshot.cancel()
        store.unsubscribe_activity(activity_queue)
        if queue_task is not None:
            queue_task.cancel()
        await asyncio.gather(
            receive, activity_task, *([queue_task] if queue_task is not None else []),
            *([snapshot] if snapshot is not None else []), return_exceptions=True,
        )
        if queue is not None and subscription is not None:
            store.unsubscribe(*subscription, queue)


@router.get("/members")
async def list_members(request: Request, platform: str, bot_id: str, group_id: str) -> dict[str, list[dict[str, str]]]:
    """拉取群成员；QQ 官方与 OneBot 都实现 get_members。"""
    bot = _find_bot(request, platform, bot_id)
    if not callable(getattr(bot, "get_members", None)):
        raise HTTPException(status_code=409, detail="当前 Bot 不支持查询群成员")
    try:
        members = await bot.get_members(group_id)
    except Exception as error:
        raise _translate(error, "查询群成员") from error
    result = [
        {
            "user_id": str(item.get("user_id") or ""),
            "nickname": str(item.get("nickname") or item.get("card") or ""),
            "card": str(item.get("card") or ""),
            "role": str(item.get("role") or ""),
        }
        for item in members
        if isinstance(item, dict)
    ]
    return {"members": result}


@router.get("/messages")
async def list_messages(
    request: Request,
    response: Response,
    platform: str,
    bot_id: str,
    group_id: str,
    kind: str = "group",
    limit: int = 50,
    before_id: int | None = None,
    after_id: int | None = None,
) -> dict[str, Any]:
    """读取记录到的最新消息，供控制台展示和撤回。"""
    if kind not in {"group", "private"}:
        raise HTTPException(status_code=400, detail="kind 必须是 group 或 private")
    history = runtime_for(request).history
    count = max(1, min(int(limit), 200))
    started = time.perf_counter()
    items, cursor, cached = await asyncio.to_thread(
        history.page, (platform, bot_id, kind, group_id), count + 1, before_id, after_id,
    )
    read_ms = (time.perf_counter() - started) * 1000
    has_more = len(items) > count
    items = items[:count]
    bot = next(
        (
            candidate
            for candidate in runtime_for(request).application.bots
            if (candidate.platform, candidate.bot_id) == (platform, bot_id)
        ),
        None,
    )
    token = get_console_token()
    for item in items:
        item["can_recall"] = bool(bot is not None and _can_recall(bot, item))
        raw = item.get("media") or "[]"
        try:
            media = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            media = []
        item["media"] = [entry for value in media if (entry := _media_entry(value, token))]
    next_before = items[-1]["id"] if items and has_more else None
    total_ms = (time.perf_counter() - started) * 1000
    source = "cache" if cached else "sqlite"
    response.headers["Server-Timing"] = f'history;dur={read_ms:.1f};desc="{source}", total;dur={total_ms:.1f}'
    if total_ms >= 250:
        logger.debug("[BotOps] 消息读取 {}:{} target={} cache={} read={:.1f}ms total={:.1f}ms",
                     platform, bot_id, group_id, cached, read_ms, total_ms)
    return {"items": items, "next_before": next_before, "has_more": has_more, "cursor": cursor}


@router.get("/changes")
async def message_changes(request: Request, platform: str, bot_id: str, target_id: str,
                          kind: str = "group", cursor: int = 0) -> dict[str, Any]:
    if kind not in {"group", "private"} or not target_id or cursor < 0:
        raise HTTPException(status_code=400, detail="同步参数无效")
    store = runtime_for(request).history
    items = await asyncio.to_thread(store.changes, (platform, bot_id, kind, target_id), cursor, 101)
    bot = next((bot for bot in runtime_for(request).application.bots
                if (bot.platform, bot.bot_id) == (platform, bot_id)), None)
    return {"items": [_client_message(item, bot, get_console_token()) for item in items[:100]],
            "cursor": items[min(len(items), 100) - 1]["revision"] if items else cursor,
            "has_more": len(items) > 100}


@router.post("/send")
async def send_message(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    """向群或私聊发送文本、图片、视频或语音。"""
    platform = str(payload.get("platform") or "")
    bot_id = str(payload.get("bot_id") or "")
    target_type = str(payload.get("target_type") or "group")
    target_id = str(payload.get("target_id") or "").strip()
    text = str(payload.get("text") or "").strip()
    reply_to = str(payload.get("reply_to") or "").strip()
    raw_mentions = payload.get("mentions") or []
    mentions: list[dict[str, str]] = []
    if isinstance(raw_mentions, list):
        for item in raw_mentions[:10]:
            if not isinstance(item, dict):
                continue
            user_id = str(item.get("user_id") or "").strip()
            if not user_id:
                continue
            mentions.append({"user_id": user_id, "name": str(item.get("name") or "")})
    images = _images(payload.get("images"))
    videos = _decode_files(payload.get("videos"), MAX_VIDEOS, MAX_VIDEO_BYTES, "视频", "video.mp4")
    voices = _decode_files(payload.get("voices"), MAX_VOICES, MAX_VOICE_BYTES, "语音", "voice.ogg")
    if target_type not in {"group", "private"}:
        raise HTTPException(status_code=400, detail="target_type 必须是 group 或 private")
    if not target_id:
        raise HTTPException(status_code=400, detail="缺少发送目标")
    if not text and not images and not videos and not voices and not mentions and not reply_to:
        raise HTTPException(status_code=400, detail="消息不能为空")
    bot = _find_bot(request, platform, bot_id)
    target = SessionTarget(platform, bot_id, target_type, target_id)
    segments: list[MessageSegment] = []
    if reply_to:
        segments.append(MessageSegment.reply(reply_to))
    segments.extend(MessageSegment.mention(item["user_id"], item["name"]) for item in mentions)
    if text:
        segments.append(MessageSegment.text(text))
    segments.extend(MessageSegment.image(data) for data in images)
    segments.extend(MessageSegment("video", {"file": data, "name": name}) for data, name in videos)
    segments.extend(MessageSegment("voice", {"file": data, "name": name}) for data, name in voices)
    try:
        result = await bot.send(target, Message(segments))
    except Exception as error:
        raise _translate(error, "发送消息") from error
    message_id = _message_id(result)
    logger.info("[BotOps] {}:{} 发送消息到 {}:{}", platform, bot_id, target_type, target_id)
    return {"ok": True, "message_id": message_id}


async def _recall(bot: Any, message_id: str) -> None:
    """撤回本连接发送的消息；QQ 官方没有发送缓存时走不了群消息接口。"""
    try:
        await bot.delete_message(message_id)
    except UnsupportedCapability:
        raise HTTPException(
            status_code=409,
            detail="QQ 官方只能撤回当前连接刚发送的消息；重启或超时后无法撤回",
        ) from None


@router.post("/action")
async def run_action(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    """执行群操作：退群、禁言、踢人、全员禁言、撤回。"""
    platform = str(payload.get("platform") or "")
    bot_id = str(payload.get("bot_id") or "")
    action = str(payload.get("action") or "")
    target_id = str(payload.get("target_id") or payload.get("group_id") or "").strip()
    kind = str(payload.get("target_type") or "group")
    user_id = str(payload.get("user_id") or "").strip()
    if kind not in {"group", "private"}:
        raise HTTPException(status_code=400, detail="target_type 必须是 group 或 private")
    bot = _find_bot(request, platform, bot_id)
    store = runtime_for(request).bot_ops
    history = runtime_for(request).history

    try:
        if action == "leave":
            if not callable(getattr(bot, "leave_group", None)):
                raise UnsupportedCapability("当前 Bot 不支持退群")
            if not target_id:
                raise HTTPException(status_code=400, detail="缺少群号")
            await bot.leave_group(target_id)
            await asyncio.to_thread(store.remove_group, platform, bot_id, target_id)
            await asyncio.to_thread(history.remove, (platform, bot_id, "group", target_id))
        elif action == "ban":
            if not callable(getattr(bot, "ban", None)):
                raise UnsupportedCapability("当前 Bot 不支持禁言")
            duration = int(payload.get("duration") or 0)
            if not 0 <= duration <= MAX_MUTE_SECONDS:
                raise HTTPException(status_code=400, detail="禁言时长必须在 0 到 30 天之间")
            if not target_id or not user_id:
                raise HTTPException(status_code=400, detail="缺少群号或用户 ID")
            await bot.ban(target_id, user_id, duration)
        elif action == "kick":
            if not callable(getattr(bot, "kick", None)):
                raise UnsupportedCapability("当前 Bot 不支持踢人")
            if not target_id or not user_id:
                raise HTTPException(status_code=400, detail="缺少群号或用户 ID")
            await bot.kick(target_id, user_id, reject_add_request=bool(payload.get("reject")))
        elif action == "whole_ban":
            if not callable(getattr(bot, "set_whole_ban", None)):
                raise UnsupportedCapability("当前 Bot 不支持全员禁言")
            if not target_id:
                raise HTTPException(status_code=400, detail="缺少群号")
            await bot.set_whole_ban(target_id, enabled=bool(payload.get("enabled")))
        elif action == "recall":
            message_id = str(payload.get("message_id") or "").strip()
            if not target_id or not message_id:
                raise HTTPException(status_code=400, detail="缺少会话 ID 或消息 ID")
            direction = await asyncio.to_thread(history.message_direction, platform, bot_id, message_id)
            if platform == "qq" and direction != "out":
                raise HTTPException(status_code=409, detail="QQ 官方 Bot 只能撤回自己发送的消息")
            await _recall(bot, message_id)
            await asyncio.to_thread(history.mark_recalled, platform, bot_id, message_id)
        else:
            raise HTTPException(status_code=400, detail=f"未知操作: {action}")
    except HTTPException:
        raise
    except Exception as error:
        raise _translate(error, action) from error

    logger.info(
        "[BotOps] {}:{} 执行 {} {}={} user={}",
        platform,
        bot_id,
        action,
        kind,
        target_id,
        user_id,
    )
    return {"ok": True}
