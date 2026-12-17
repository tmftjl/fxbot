"""Bot 操作台：发消息、群管理、成员与撤回。"""

from __future__ import annotations

import os
import re
import json
import time
import base64
import asyncio
import secrets
import binascii
import tempfile
import threading
import contextlib
from typing import Any
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlparse

from loguru import logger
from fastapi import Depends, Request, Response, APIRouter, WebSocket, HTTPException, WebSocketDisconnect
from fastapi.responses import FileResponse

from ..auth import sse_auth, bearer_auth, get_console_token
from ...core import Message, Capability, SessionTarget, MessageSegment
from ...core.media import touch, dimensions, media_preview
from ...core.quote import MAX_FORWARD_NODES, forward_nodes, forward_node_message
from ...core.types import UnsupportedCapability
from ...utils.http import ResponseTooLargeError, ensure_public_http_url, get_bytes_with_browser_fallback
from ...core.errors import BotOffline, ActionFailed
from ...utils.paths import cache_dir
from ..dependencies import runtime_for
from ...core.history import serialize_segments

router = APIRouter(prefix="/botops", tags=["fxbot-botops"], dependencies=[Depends(bearer_auth)])
# 图片由 img 标签直接加载，不能带 Authorization 头，单独用查询参数令牌鉴权。
media_router = APIRouter(prefix="/botops", tags=["fxbot-botops-media"], dependencies=[Depends(sse_auth)])
# WebSocket 在握手阶段用查询参数鉴权，不经过 HTTP Bearer 依赖。
ws_router = APIRouter(prefix="/botops", tags=["fxbot-botops-ws"])

MAX_IMAGES = 9
MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_VIDEOS = 1
MAX_VIDEO_BYTES = 30 * 1024 * 1024
MAX_VOICES = 1
MAX_VOICE_BYTES = 10 * 1024 * 1024
MAX_FILES = 1
MAX_FILE_BYTES = 30 * 1024 * 1024
MAX_MUTE_SECONDS = 30 * 24 * 3600
MEDIA_NAME = re.compile(
    r"^(?:[0-9a-f]{32}|[0-9a-f]{64})(?:-exif2|-anim3)?\.(png|jpg|gif|webp|mp4|webm|ogg|mp3|wav|m4a|bin)$"
)


def _find_bot(request: Request, platform: str, bot_id: str):
    for bot in runtime_for(request).application.bots:
        if (bot.platform, bot.bot_id) == (platform, bot_id):
            return bot
    raise HTTPException(status_code=503, detail="Bot 不在线")


def _capabilities(bot: Any) -> dict[str, bool]:
    """按客户端实际提供的方法决定按钮是否可用。"""
    capabilities = getattr(bot, "capabilities", None)
    return {
        "send": callable(getattr(bot, "send", None)),
        # 只有平台显式注册 FileSender 时才开放普通文件发送。
        "file": capabilities is not None and Capability.FILE in capabilities,
        "list_groups": callable(getattr(bot, "get_groups", None)),
        "leave": callable(getattr(bot, "leave_group", None)),
        "manage": callable(getattr(bot, "ban", None)) and callable(getattr(bot, "kick", None)),
        "whole_ban": callable(getattr(bot, "set_whole_ban", None)),
        # 撤回能力由平台接口和当前身份判定，控制台只负责带上会话目标。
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


def _record_botops_send(
    bot: Any,
    target: SessionTarget,
    message: Message,
    *,
    result: Any = None,
    success: bool = True,
    error: str = "",
) -> None:
    """控制台发送的统计补充；成功发送由 Application 记录器统一记录。"""
    try:
        from ...runtime.stats_collect import record_send

        record_send(bot, target, message, result=result, success=success, error=error)
    except Exception:
        logger.opt(exception=True).debug("[BotOps] 记录发送统计失败，已忽略")


def _record_botops_ws(event_type: str, platform: str = "", bot_id: str = "", error: str = "") -> None:
    """记录控制台 WebSocket 生命周期；统计故障不影响连接。"""
    try:
        from ...runtime.stats_collect import record_ws_event

        record_ws_event(platform, bot_id, event_type, success=not error, error=error)
    except Exception:
        logger.opt(exception=True).debug("[BotOps] 记录 WS 统计失败，已忽略")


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


def _safe_file_name(value: object) -> str:
    """普通文件名必须是单段、无控制字符且可展示；不接受路径。"""
    name = value.strip() if isinstance(value, str) else ""
    if not name:
        raise HTTPException(status_code=400, detail="文件缺少文件名")
    if len(name) > 128:
        raise HTTPException(status_code=400, detail="文件名不能超过 128 个字符")
    if name in {".", ".."} or any(char in name for char in ("/", "\\", "\x00")):
        raise HTTPException(status_code=400, detail="文件名不能包含路径")
    if any(ord(char) < 32 for char in name):
        raise HTTPException(status_code=400, detail="文件名包含控制字符")
    return name


def _decode_upload_files(
    values: object, limit: int, max_bytes: int, label: str,
) -> list[tuple[bytes, str]]:
    """普通文件上传：严格 base64、非空文件名与内容，每条独立校验。"""
    if values is None:
        return []
    if not isinstance(values, list):
        raise HTTPException(status_code=400, detail=f"{label}必须是数组")
    if len(values) > limit:
        raise HTTPException(status_code=400, detail=f"最多发送 {limit} 个{label}")
    result: list[tuple[bytes, str]] = []
    for item in values:
        if not isinstance(item, dict):
            raise HTTPException(status_code=400, detail=f"{label}必须是 {{data,name}}")
        name = _safe_file_name(item.get("name"))
        raw = item.get("data")
        text = raw.strip() if isinstance(raw, str) else ""
        if not text:
            raise HTTPException(status_code=400, detail=f"{label}内容为空")
        if text.startswith("data:"):
            header, separator, payload = text.partition(",")
            if not separator or "base64" not in header.lower():
                raise HTTPException(status_code=400, detail=f"{label}不是有效的 data URL")
            text = payload
        try:
            data = base64.b64decode(text, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(status_code=400, detail=f"{label}不是有效的 base64") from None
        if not data:
            raise HTTPException(status_code=400, detail=f"{label}内容为空")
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
    if data.get("expired"):
        entry["expired"] = True
    if kind in {"file", "video", "voice", "image"}:
        name = str(data.get("name") or "")
        if name:
            entry["name"] = name
        size = data.get("size")
        if type(size) is int and 0 <= size:
            entry["size"] = size
    if not src:
        return entry
    original = src
    if src.startswith("preview:"):
        if media_preview(src.removeprefix("preview:")) is None:
            entry["expired"] = True
            return entry
        src = f"/fxbot/botops/preview/{src.removeprefix('preview:')}?token={token}"
    elif src.startswith("local:"):
        src = f"/fxbot/botops/media/{src[len('local:'):]}?token={token}"
    elif not src.startswith(("http://", "https://", "data:image/")):
        return entry
    entry["src"] = src
    if not original.startswith("preview:"):
        entry["url"] = original
    entry.update(dimensions(data))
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
            source = f"https://q1.qlogo.cn/g?b=qq&nk={bot.bot_id}&s=100"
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
    return source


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


_SESSION_SNAPSHOTS: dict[str, dict[str, Any]] = {}
_SESSION_LOCK = threading.Lock()
_SESSION_SNAPSHOT_TTL = 600.0
_SESSION_SNAPSHOT_LIMIT = 64


def _session_fingerprint(platform: str, bot_id: str, kind: str, query_text: str) -> str:
    """cursor 绑定完整筛选条件；任一条件变化都必须重新从第一页加载。"""
    raw = json.dumps([platform, bot_id, kind, query_text], ensure_ascii=False, separators=(",", ":"))
    return sha256(raw.encode("utf-8")).hexdigest()


def _encode_session_cursor(snapshot_id: str, offset: int) -> str:
    raw = json.dumps({"v": 1, "s": snapshot_id, "o": offset}, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_session_cursor(cursor: str) -> tuple[str, int]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        payload = json.loads(raw)
    except (ValueError, TypeError, binascii.Error):
        raise HTTPException(status_code=409, detail="会话列表游标已失效，请从第一页重新加载") from None
    if not isinstance(payload, dict) or payload.get("v") != 1:
        raise HTTPException(status_code=409, detail="会话列表游标已失效，请从第一页重新加载")
    snapshot_id, offset = payload.get("s"), payload.get("o")
    if not isinstance(snapshot_id, str) or not snapshot_id or type(offset) is not int or offset < 0:
        raise HTTPException(status_code=409, detail="会话列表游标已失效，请从第一页重新加载")
    return snapshot_id, offset


def _store_session_snapshot(items: list[dict[str, Any]], fingerprint: str) -> str:
    snapshot_id = secrets.token_urlsafe(18)
    now = time.monotonic()
    with _SESSION_LOCK:
        for key, value in list(_SESSION_SNAPSHOTS.items()):
            if now - value["created"] > _SESSION_SNAPSHOT_TTL:
                _SESSION_SNAPSHOTS.pop(key, None)
        while len(_SESSION_SNAPSHOTS) >= _SESSION_SNAPSHOT_LIMIT:
            _SESSION_SNAPSHOTS.pop(next(iter(_SESSION_SNAPSHOTS)))
        _SESSION_SNAPSHOTS[snapshot_id] = {
            "items": items,
            "fingerprint": fingerprint,
            "created": now,
        }
    return snapshot_id


def _load_session_snapshot(snapshot_id: str) -> dict[str, Any]:
    now = time.monotonic()
    with _SESSION_LOCK:
        snapshot = _SESSION_SNAPSHOTS.get(snapshot_id)
        if snapshot is not None and now - snapshot["created"] > _SESSION_SNAPSHOT_TTL:
            _SESSION_SNAPSHOTS.pop(snapshot_id, None)
            snapshot = None
        return snapshot


def _session_avatar(platform: str, kind: str, target_id: str, token: str) -> str:
    """OneBot 的数字目标可以复用 QQ 头像；QQ 官方 openid 不拼第三方地址。"""
    if not token or not target_id.isdigit() or not platform.startswith("onebot"):
        return ""
    source = (
        f"https://p.qlogo.cn/gh/{target_id}/{target_id}/100/"
        if kind == "group"
        else f"https://q1.qlogo.cn/g?b=qq&nk={target_id}&s=100"
    )
    return source


def _session_item(
    platform: str,
    bot_id: str,
    kind: str,
    target_id: str,
    meta: dict[str, Any],
    summary: dict[str, Any],
    token: str,
) -> dict[str, Any]:
    name = str(meta.get("name") or summary.get("name") or target_id)
    last_time = max(int(meta.get("last_seen") or 0), int(summary.get("last_time") or 0))
    return {
        "key": SessionTarget(platform, bot_id, kind, target_id).key(),
        "platform": platform,
        "bot_id": bot_id,
        "kind": kind,
        "target_id": target_id,
        "name": name,
        "avatar": _session_avatar(platform, kind, target_id, token),
        "pinned": bool(meta.get("pinned")),
        "last_time": last_time,
        "last_preview": str(summary.get("last_preview") or ""),
        "message_count": int(summary.get("message_count") or 0),
    }


async def _session_items(
    request: Request, platform: str, bot_id: str, kind: str, query_text: str,
) -> list[dict[str, Any]]:
    """合并落库目标、历史摘要、QQ 群目录与私聊目标，再服务端搜索排序。"""
    kinds = ["group", "private"] if kind == "all" else [kind]
    runtime = runtime_for(request)
    store = runtime.bot_ops
    token = get_console_token()
    targets: dict[tuple[str, str], dict[str, Any]] = {}
    for current in kinds:
        for row in await asyncio.to_thread(store.targets, platform, bot_id, current):
            targets[(current, str(row["target_id"]))] = {
                "name": str(row.get("name") or ""),
                "last_seen": int(row.get("last_seen") or 0),
                "pinned": bool(row.get("pinned")),
            }
    summaries = await asyncio.to_thread(runtime.history.summaries, platform, bot_id)
    for (summary_kind, target_id), _summary in summaries.items():
        if summary_kind in kinds:
            targets.setdefault(
                (summary_kind, target_id),
                {"name": "", "last_seen": 0, "pinned": False},
            )
    if "group" in kinds and platform == "qq":
        bot = next(
            (
                candidate for candidate in runtime.application.bots
                if (candidate.platform, candidate.bot_id) == (platform, bot_id)
            ),
            None,
        )
        if bot is not None and callable(getattr(bot, "get_groups", None)):
            try:
                live = await asyncio.wait_for(bot.get_groups(), timeout=5)
            except Exception:
                logger.opt(exception=True).warning("[BotOps] 读取 QQ 群目录失败: {}", bot_id)
                live = []
            for item in live:
                if not isinstance(item, dict):
                    continue
                target_id = str(item.get("group_id") or "")
                if not target_id:
                    continue
                meta = targets.setdefault(
                    ("group", target_id), {"name": "", "last_seen": 0, "pinned": False}
                )
                name = str(item.get("group_name") or "")
                if name:
                    meta["name"] = name
    search = query_text.strip().casefold()
    items: list[dict[str, Any]] = []
    for (current_kind, target_id), meta in targets.items():
        summary = summaries.get((current_kind, target_id), {})
        name = str(meta.get("name") or summary.get("name") or target_id)
        if search and search not in name.casefold() and search not in target_id.casefold():
            continue
        items.append(_session_item(platform, bot_id, current_kind, target_id, meta, summary, token))
    items.sort(key=lambda item: (0 if item["pinned"] else 1, -item["last_time"], item["key"]))
    return items


@router.get("/sessions")
async def list_sessions(
    request: Request,
    platform: str,
    bot_id: str,
    kind: str = "all",
    q: str = "",
    limit: int = 30,
    cursor: str = "",
) -> dict[str, Any]:
    """会话分页：先筛选排序再分页，cursor 绑定筛选快照。

    排序固定为 pinned DESC、last_time DESC、key ASC。快照只影响翻页顺序；
    实时活动仍通过 WS activity/batch 更新已加载项，用户刷新后重新排序。
    """
    if not platform or not bot_id:
        raise HTTPException(status_code=400, detail="缺少平台或 Bot")
    if kind not in {"group", "private", "all"}:
        raise HTTPException(status_code=400, detail="kind 必须是 group、private 或 all")
    limit = max(1, min(int(limit), 100))
    query_text = q.strip()
    fingerprint = _session_fingerprint(platform, bot_id, kind, query_text)
    if cursor:
        snapshot_id, offset = _decode_session_cursor(cursor)
        snapshot = _load_session_snapshot(snapshot_id)
        if snapshot is None or snapshot["fingerprint"] != fingerprint:
            raise HTTPException(status_code=409, detail="会话列表游标已失效，请从第一页重新加载")
        items = snapshot["items"]
        total = len(items)
        if offset > total:
            raise HTTPException(status_code=409, detail="会话列表游标已失效，请从第一页重新加载")
    else:
        items = await _session_items(request, platform, bot_id, kind, query_text)
        total = len(items)
        offset = 0
        snapshot_id = _store_session_snapshot(items, fingerprint)
    page = items[offset:offset + limit]
    has_more = offset + len(page) < total
    return {
        "items": page,
        "total": total,
        "has_more": has_more,
        "next_cursor": _encode_session_cursor(snapshot_id, offset + len(page)) if has_more else None,
    }


@router.get("/forward")
async def read_forward(request: Request, platform: str, bot_id: str, forward_id: str) -> dict[str, Any]:
    """按需展开 OneBot 合并转发；QQ 官方没有读取能力。"""
    bot = _find_bot(request, platform, bot_id)
    if Capability.FORWARD not in bot.capabilities or not forward_id.strip():
        raise HTTPException(status_code=409, detail="当前平台不支持展开合并转发")
    try:
        nodes = await asyncio.wait_for(
            forward_nodes(bot, MessageSegment("forward", {"id": forward_id.strip()})),
            timeout=15,
        )
    except UnsupportedCapability:
        raise HTTPException(status_code=409, detail="当前平台不支持展开合并转发") from None
    except Exception as error:
        logger.opt(exception=error).warning("[BotOps] 读取合并转发失败: {}:{}", platform, forward_id)
        raise HTTPException(status_code=502, detail="读取合并转发失败") from error
    token = get_console_token()
    result = []
    for node in nodes[:MAX_FORWARD_NODES]:
        parts = forward_node_message(node).segments
        result.append({**node, "segments": [_client_segment(part, token) for part in serialize_segments(parts)]})
    return {"nodes": result}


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


@media_router.get("/preview/{identity}")
async def get_preview(identity: str, request: Request) -> Response:
    if not re.fullmatch(r"[0-9a-f]{64}", identity):
        raise HTTPException(404, "预览不存在")
    preview = media_preview(identity)
    if preview is None:
        raise HTTPException(404, "运行期预览已释放")
    content, mime = preview
    headers = {"Cache-Control": "private, no-store", "Accept-Ranges": "bytes"}
    byte_range = request.headers.get("range")
    if byte_range:
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", byte_range)
        size = len(content)
        if match is None or not any(match.groups()):
            return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{size}"})
        first, last = match.groups()
        if first:
            start = int(first)
            end = min(int(last), size - 1) if last else size - 1
        else:
            start, end = max(0, size - int(last)), size - 1
        if start >= size or start > end:
            return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{size}"})
        return Response(content[start:end + 1], status_code=206, media_type=mime,
                        headers={**headers, "Content-Range": f"bytes {start}-{end}/{size}"})
    return Response(content, media_type=mime, headers=headers)


@media_router.get("/media/{name}")
async def get_media(name: str) -> FileResponse:
    """控制台发出的图片；用查询参数令牌鉴权，方便 img 标签直接加载。"""
    if not MEDIA_NAME.match(name):
        raise HTTPException(status_code=404, detail="图片不存在")
    path = cache_dir("botops") / name
    if not path.is_file():
        path = cache_dir("botops") / "thumbs" / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="图片不存在")
    await asyncio.to_thread(touch, path)
    return FileResponse(path)


MAX_PROXY_IMAGE_BYTES = 32 * 1024 * 1024


def _image_mime(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"BM"):
        return "image/bmp"
    return ""


@media_router.get("/remote-image")
async def proxy_remote_image(url: str = "") -> Response:
    """同源代理外链图片，供控制台复制图片时绕过跨域限制。"""
    target = url.strip()
    if not target:
        raise HTTPException(status_code=400, detail="缺少图片地址")
    try:
        await ensure_public_http_url(target)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    try:
        content = await get_bytes_with_browser_fallback(
            target,
            timeout=10.0,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            max_bytes=MAX_PROXY_IMAGE_BYTES,
        )
    except ResponseTooLargeError as error:
        raise HTTPException(status_code=413, detail="图片过大") from error
    except Exception as error:
        logger.opt(exception=error).debug("[BotOps] 代理外链图片失败: {}", target[:200])
        raise HTTPException(status_code=502, detail="图片下载失败") from error
    mime = _image_mime(content)
    if not mime:
        raise HTTPException(status_code=415, detail="不支持的外链图片格式")
    return Response(
        content=content,
        media_type=mime,
        headers={"Cache-Control": "private, max-age=600"},
    )


SEGMENT_MEDIA_TYPES = frozenset({"image", "video", "voice", "file"})


def _legacy_segments(item: dict[str, Any], media: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """旧历史没有有序段；按引用、提及、文本、媒体、转发摘要展示。"""
    result: list[dict[str, Any]] = []
    reply = item.get("reply")
    if isinstance(reply, dict):
        segment: dict[str, Any] = {"type": "reply"}
        for key in ("message_id", "text", "user_name"):
            if reply.get(key) not in (None, ""):
                segment[key] = str(reply[key])
        if len(segment) > 1:
            result.append(segment)
    for mention in item.get("mentions") or ():
        if not isinstance(mention, dict):
            continue
        user_id = str(mention.get("user_id") or "")
        if user_id:
            result.append(
                {"type": "mention", "user_id": user_id,
                 "name": str(mention.get("name") or user_id)}
            )
    text = str(item.get("text") or "")
    if text:
        result.append({"type": "text", "text": text})
    result.extend(media)
    if item.get("forward"):
        segment = {"type": "forward"}
        forward_id = item.get("forward_id")
        if isinstance(forward_id, str) and forward_id:
            segment["id"] = forward_id
        result.append(segment)
    return result


_MEMBER_NAMES: dict[tuple[str, str, str], tuple[float, dict[str, str]]] = {}
_MEMBER_NAME_TTL = 300.0
_MEMBER_NAME_RETRY = 60.0
_MEMBER_NAME_TIMEOUT = 5.0


def _collect_missing_mention_ids(value: Any, names: dict[str, str], out: set[str]) -> None:
    if isinstance(value, list):
        for item in value:
            _collect_missing_mention_ids(item, names, out)
        return
    if not isinstance(value, dict):
        return
    if value.get("type") == "mention":
        user_id = str(value.get("user_id") or "")
        name = str(value.get("name") or "")
        if user_id and user_id != "all" and (not name or name == user_id) and user_id not in names:
            out.add(user_id)
    for field in ("segments", "items", "reply"):
        nested = value.get(field)
        if nested is not None:
            _collect_missing_mention_ids(nested, names, out)


async def _resolve_mention_names(
    bot: Any, kind: str, target_id: str, items: list[Any]
) -> dict[str, str]:
    """按群缓存成员昵称，补齐消息里只有 QQ 号的 @ 段。"""
    if bot is None or kind != "group" or not target_id:
        return {}
    key = (str(getattr(bot, "platform", "")), str(getattr(bot, "bot_id", "")), target_id)
    now = time.monotonic()
    cached = _MEMBER_NAMES.get(key)
    names = cached[1] if cached else {}
    missing: set[str] = set()
    _collect_missing_mention_ids(items, names, missing)
    if not missing:
        return names
    if cached is not None:
        age = now - cached[0]
        if age < _MEMBER_NAME_TTL and all(user_id in names for user_id in missing):
            return names
        if age < _MEMBER_NAME_RETRY:
            return names
    fetched: dict[str, str] = {}
    if callable(getattr(bot, "get_members", None)):
        try:
            members = await asyncio.wait_for(bot.get_members(target_id), timeout=_MEMBER_NAME_TIMEOUT)
            for member in members or ():
                if not isinstance(member, dict):
                    continue
                user_id = str(member.get("user_id") or "")
                name = str(member.get("card") or member.get("nickname") or "").strip()
                if user_id and name:
                    fetched[user_id] = name
        except Exception:
            logger.opt(exception=True).debug("[BotOps] 查询群成员昵称失败: {}:{}", key[1], target_id)
    if fetched:
        names = {**names, **fetched}
    if len(_MEMBER_NAMES) >= 512 and key not in _MEMBER_NAMES:
        _MEMBER_NAMES.pop(next(iter(_MEMBER_NAMES)))
    _MEMBER_NAMES[key] = (now, names)
    return names


def _client_segment(
    segment: dict[str, Any], token: str, mention_names: dict[str, str] | None = None
) -> dict[str, Any]:
    kind = str(segment.get("type") or "unknown")
    if kind in SEGMENT_MEDIA_TYPES:
        return _media_entry(segment, token) or {"type": kind, "src": ""}
    result = dict(segment)
    if kind == "mention":
        user_id = str(result.get("user_id") or "")
        name = str(result.get("name") or "")
        resolved = mention_names.get(user_id) if mention_names else ""
        if resolved and (not name or name == user_id):
            result["name"] = resolved
    elif kind == "reply":
        result["segments"] = [
            _client_segment(part, token, mention_names) for part in segment.get("segments", [])
        ]
    elif kind == "forward":
        result["items"] = [[_client_segment(part, token, mention_names) for part in row]
                           for row in segment.get("items", [])]
    return result


def _client_segments(
    item: dict[str, Any],
    media: list[dict[str, Any]],
    token: str,
    mention_names: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """在响应边界把新 segments 或旧字段统一成最终 MsgSeg 列表。"""
    raw = item.get("segments")
    if not isinstance(raw, list) or not raw:
        return _legacy_segments(item, media)
    media_by_kind: dict[str, list[dict[str, Any]]] = {}
    for entry in media:
        media_by_kind.setdefault(entry["type"], []).append(entry)
    positions: dict[str, int] = {}
    result = []
    for segment in raw:
        if not isinstance(segment, dict):
            continue
        rendered = _client_segment(segment, token, mention_names)
        kind = str(segment.get("type") or "")
        if kind in SEGMENT_MEDIA_TYPES:
            index = positions.get(kind, 0)
            positions[kind] = index + 1
            candidates = media_by_kind.get(kind, [])
            if not rendered.get("src") and index < len(candidates):
                rendered = {**rendered, **candidates[index]}
        result.append(rendered)
    return result


def _client_message(
    item: dict[str, Any], bot: Any, token: str, mention_names: dict[str, str] | None = None
) -> dict[str, Any]:
    """HTTP 与 WS 共用的消息序列化：保留旧字段，新增 segments/can_recall。"""
    data = {key: value for key, value in item.items() if key not in {"media", "segments"}}
    media = [
        entry for value in item.get("media", []) if (entry := _media_entry(value, token))
    ]
    data["media"] = media
    data["segments"] = _client_segments(item, media, token, mention_names)
    reply = data.get("reply")
    if isinstance(reply, dict):
        for part in data["segments"]:
            if part.get("type") == "reply":
                for field in ("timestamp", "user_name", "text"):
                    if not part.get(field) and reply.get(field):
                        part[field] = reply[field]
    if isinstance(reply, dict) and reply.get("index"):
        data["reply"] = reply = {**reply, "msg_idx": str(reply["index"])}
    if isinstance(reply, dict) and reply.get("segments"):
        data["reply"] = {
            **reply,
            "segments": [
                _client_segment(part, token, mention_names) for part in reply["segments"]
            ],
        }
        for part in data["segments"]:
            if part.get("type") == "reply":
                part["segments"] = data["reply"]["segments"]
    data["can_recall"] = bool(bot is not None and _can_recall(bot, item))
    if data.get("message_id") == "":
        data["message_id"] = None
    data["timestamp"] = int(item.get("created_at") or 0)
    return data




@ws_router.websocket("/ws")
async def botops_ws(websocket: WebSocket, token: str = "") -> None:
    """页面级 WebSocket：一条连接上通过 subscribe 切换会话。"""
    expected = get_console_token()
    if not token or not secrets.compare_digest(token.encode(), expected.encode()):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    _record_botops_ws("connected")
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
    ws_error = ""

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
                    # 游标为 0 也要补查，覆盖空会话历史加载完成到订阅建立之间的消息。
                    recent = await asyncio.to_thread(store.changes, subscription, cursor, 101)
                    recent_items = recent[:100]
                    mention_names = await _resolve_mention_names(bot, kind, target_id, recent_items)
                    identity = {"platform": platform, "bot_id": bot_id, "kind": kind,
                                "target_id": target_id, "version": version}
                    await websocket.send_json({"type": "batch", **identity,
                                               "data": [_client_message(item, bot, token, mention_names)
                                                        for item in recent_items],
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
                    mention_names = await _resolve_mention_names(
                        bot, subscription[2], subscription[3], batch
                    )
                    await websocket.send_json({"type": "batch", **identity,
                                               "data": [_client_message(value, bot, token, mention_names)
                                                        for value in batch]})
                queue_task = asyncio.create_task(queue.get()) if queue is not None else None
    except RuntimeError as error:
        ws_error = str(error) or "WebSocket 连接异常"
    except WebSocketDisconnect:
        pass
    finally:
        platform, bot_id = (
            (subscription[0], subscription[1]) if subscription is not None else ("", "")
        )
        _record_botops_ws("error" if ws_error else "disconnected", platform, bot_id, ws_error)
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
    """读取记录到的最新消息，供控制台展示和撤回。

    - 默认/`before_id`：按 id 倒序返回，`has_more` 表示还有更早消息，
      `next_before` 是继续向上翻的游标（无更早消息时为 null）。
    - `after_id`：从游标之后按 id 正序取最早的一页，再倒序返回；`has_more`
      表示还有更新的消息，继续用本页最大 id 作为 `after_id`；`next_before` 为 null。
    - `before_id` 与 `after_id` 不能同时使用；`cursor` 始终是会话同步 revision。
    """
    if kind not in {"group", "private"}:
        raise HTTPException(status_code=400, detail="kind 必须是 group 或 private")
    if before_id is not None and after_id is not None:
        raise HTTPException(status_code=400, detail="before_id 和 after_id 不能同时使用")
    history = runtime_for(request).history
    count = max(1, min(int(limit), 200))
    ascending = after_id is not None
    started = time.perf_counter()
    items, cursor, cached = await asyncio.to_thread(
        history.page,
        (platform, bot_id, kind, group_id),
        count + 1,
        before_id,
        after_id,
        ascending=ascending,
    )
    read_ms = (time.perf_counter() - started) * 1000
    has_more = len(items) > count
    items = items[:count]
    if ascending:
        items.reverse()
    next_before = items[-1]["id"] if items and has_more and not ascending else None
    bot = next(
        (
            candidate
            for candidate in runtime_for(request).application.bots
            if (candidate.platform, candidate.bot_id) == (platform, bot_id)
        ),
        None,
    )
    mention_names = await _resolve_mention_names(bot, kind, group_id, items)
    serialized = [_client_message(item, bot, get_console_token(), mention_names) for item in items]
    total_ms = (time.perf_counter() - started) * 1000
    source = "cache" if cached else "sqlite"
    response.headers["Server-Timing"] = f'history;dur={read_ms:.1f};desc="{source}", total;dur={total_ms:.1f}'
    if total_ms >= 250:
        logger.debug("[BotOps] 消息读取 {}:{} target={} cache={} read={:.1f}ms total={:.1f}ms",
                     platform, bot_id, group_id, cached, read_ms, total_ms)
    return {"items": serialized, "next_before": next_before, "has_more": has_more, "cursor": cursor}


@router.get("/messages/locate")
async def locate_message(
    request: Request,
    platform: str,
    bot_id: str,
    group_id: str,
    kind: str = "group",
    message_id: str = "",
    msg_idx: str = "",
    before: int = 20,
    after: int = 20,
) -> dict[str, Any]:
    """按被引用消息的 message_id / msg_idx 定位，返回附近上下文。"""
    if kind not in {"group", "private"}:
        raise HTTPException(status_code=400, detail="kind 必须是 group 或 private")
    if not message_id.strip() and not msg_idx.strip():
        raise HTTPException(status_code=400, detail="缺少原消息标识")
    history = runtime_for(request).history
    result = await asyncio.to_thread(
        history.locate,
        (platform, bot_id, kind, group_id),
        message_id=message_id.strip(),
        index=msg_idx.strip(),
        before=before,
        after=after,
    )
    if result is None:
        return {"found": False, "items": [], "target_id": None, "next_before": None, "has_more": False, "cursor": 0}
    bot = next(
        (
            candidate
            for candidate in runtime_for(request).application.bots
            if (candidate.platform, candidate.bot_id) == (platform, bot_id)
        ),
        None,
    )
    token = get_console_token()
    mention_names = await _resolve_mention_names(bot, kind, group_id, result["items"])
    return {
        "found": True,
        "items": [_client_message(item, bot, token, mention_names) for item in result["items"]],
        "target_id": result["target_id"],
        "next_before": result["next_before"],
        "has_more": result["has_more"],
        "cursor": result["cursor"],
    }


@router.get("/changes")
async def message_changes(request: Request, platform: str, bot_id: str, target_id: str,
                          kind: str = "group", cursor: int = 0) -> dict[str, Any]:
    if kind not in {"group", "private"} or not target_id or cursor < 0:
        raise HTTPException(status_code=400, detail="同步参数无效")
    store = runtime_for(request).history
    items = await asyncio.to_thread(store.changes, (platform, bot_id, kind, target_id), cursor, 101)
    bot = next((bot for bot in runtime_for(request).application.bots
                if (bot.platform, bot.bot_id) == (platform, bot_id)), None)
    mention_names = await _resolve_mention_names(bot, kind, target_id, items[:100])
    return {"items": [_client_message(item, bot, get_console_token(), mention_names) for item in items[:100]],
            "cursor": items[min(len(items), 100) - 1]["revision"] if items else cursor,
            "has_more": len(items) > 100}


@router.post("/send")
async def send_message(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    """向群或私聊发送文本、图片、视频、语音或单个普通文件。"""
    platform = str(payload.get("platform") or "")
    bot_id = str(payload.get("bot_id") or "")
    target_type = str(payload.get("target_type") or "group")
    target_id = str(payload.get("target_id") or "").strip()
    text = str(payload.get("text") or "").strip()
    mode = payload.get("mode", "plain")
    if not isinstance(mode, str) or mode not in {"plain", "markdown", "card", "rich"}:
        raise HTTPException(400, "未知消息模式")
    markdown = payload.get("markdown", "")
    if not isinstance(markdown, str):
        raise HTTPException(400, "Markdown 正文必须是字符串")
    card: dict[str, str] = {}
    if mode == "card":
        raw_card = payload.get("card")
        if not isinstance(raw_card, dict) or raw_card.get("type") != "tuwen" or not isinstance(raw_card.get("content"), dict):
            raise HTTPException(400, "Card 必须是 tuwen 图文卡片")
        for key, value in raw_card["content"].items():
            if key not in {"title", "description", "pic_url", "url"} or not isinstance(value, str):
                raise HTTPException(400, "图文卡片字段无效")
            if len(value) > 8000:
                raise HTTPException(400, "卡片单个字段不能超过 8000 字符")
            if value.strip():
                card[key] = value.strip()
        if not card:
            raise HTTPException(400, "Card 至少填写一个字段")
        for key in ("pic_url", "url"):
            if card.get(key):
                parsed = urlparse(card[key])
                if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
                    raise HTTPException(400, "卡片图片和跳转链接必须是无凭证的 HTTP(S) 地址")
    if len(markdown) > 32000:
        raise HTTPException(400, "Markdown 正文不能超过 32000 字符")
    if markdown and mode != "markdown":
        raise HTTPException(400, "Markdown 正文只能用于 MD消息模式")
    if payload.get("card") is not None and mode != "card":
        raise HTTPException(400, "卡片只能用于 Card 模式")
    if mode == "markdown" and text:
        raise HTTPException(400, "MD消息模式请使用 markdown 字段")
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
    files = _decode_upload_files(payload.get("files"), MAX_FILES, MAX_FILE_BYTES, "文件")
    if target_type not in {"group", "private"}:
        raise HTTPException(status_code=400, detail="target_type 必须是 group 或 private")
    if not target_id:
        raise HTTPException(status_code=400, detail="缺少发送目标")
    if mode == "card" and (text or markdown or images or videos or voices or files):
        raise HTTPException(400, "Card 模式不能混发正文或附件")
    if mode == "rich" and not (images or videos or voices or files):
        raise HTTPException(400, "富媒体模式请选择文件")
    if files and (text or markdown or card or images or videos or voices or mentions or reply_to):
        raise HTTPException(status_code=400, detail="第一版普通文件不能与其他内容同时发送")
    if not text and not markdown.strip() and not card and not images and not videos and not voices and not mentions and not reply_to and not files:
        raise HTTPException(status_code=400, detail="消息不能为空")
    bot = _find_bot(request, platform, bot_id)
    target = SessionTarget(platform, bot_id, target_type, target_id)
    if files:
        capabilities = getattr(bot, "capabilities", None)
        if capabilities is None or Capability.FILE not in capabilities:
            raise HTTPException(status_code=409, detail="当前 Bot 不支持发送普通文件")
        data, name = files[0]
        suffix = Path(name).suffix[:16]
        handle, temp_name = tempfile.mkstemp(prefix="fxbot-botops-", suffix=suffix)
        stats_message = Message([MessageSegment("file", {"name": name})])
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
            result = await capabilities.require(Capability.FILE).send_file(
                target, Path(temp_name), name
            )
        except Exception as error:
            _record_botops_send(bot, target, stats_message, success=False, error=str(error))
            raise _translate(error, "发送文件") from error
        finally:
            with contextlib.suppress(OSError):
                os.unlink(temp_name)
        _record_botops_send(bot, target, stats_message, result=result)
        history = runtime_for(request).history
        try:
            await history.record_outbound(
                platform,
                bot_id,
                target_id,
                kind=target_type,
                message_id=_message_id(result),
                text=f"[文件] {name}",
                media=[{"type": "file", "src": "", "name": name}],
                segments=[{"type": "file", "src": "", "name": name}],
            )
        except Exception:
            logger.opt(exception=True).warning("[BotOps] 记录文件发送历史失败")
        logger.info("[BotOps] {}:{} 发送文件到 {}:{}", platform, bot_id, target_type, target_id)
        return {"ok": True, "message_id": _message_id(result)}
    segments: list[MessageSegment] = []
    if reply_to:
        segments.append(MessageSegment.reply(reply_to))
    segments.extend(MessageSegment.mention(item["user_id"], item["name"]) for item in mentions)
    if mode == "card":
        segments.append(MessageSegment("card", {"type": "tuwen", "content": card}))
    elif mode == "markdown" and markdown.strip():
        segments.append(MessageSegment("markdown", {"content": markdown}))
    elif text:
        segments.append(MessageSegment.text(text))
    segments.extend(MessageSegment.image(data) for data in images)
    segments.extend(MessageSegment("video", {"file": data, "name": name}) for data, name in videos)
    segments.extend(MessageSegment("voice", {"file": data, "name": name}) for data, name in voices)
    message = Message(segments)
    try:
        result = await bot.send(target, message)
    except Exception as error:
        _record_botops_send(bot, target, message, success=False, error=str(error))
        raise _translate(error, "发送消息") from error
    message_id = _message_id(result)
    logger.info("[BotOps] {}:{} 发送消息到 {}:{}", platform, bot_id, target_type, target_id)
    return {"ok": True, "message_id": message_id}


async def _recall(bot: Any, message_id: str, target: SessionTarget) -> None:
    """把消息所在会话显式交给平台客户端；能否撤回由平台判定。"""
    try:
        await bot.delete_message(message_id, target=target)
    except UnsupportedCapability:
        raise HTTPException(status_code=409, detail="当前 Bot 不支持撤回该消息") from None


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
            target = SessionTarget(platform, bot_id, kind, target_id)
            await _recall(bot, message_id, target)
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
