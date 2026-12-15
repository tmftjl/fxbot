"""统计采集函数。

Coordinator 在 Router 入口/结果、发送记录器、群事件、WS 事件和模型调用处
调用这些函数。函数只生成稳定的 ``event_key`` 并写入统计服务的内存队列，
不执行 SQL，也不等待磁盘；业务链路不会因统计故障被阻断。
"""

from __future__ import annotations

import time
import hashlib
from typing import Any
from pathlib import Path

from ..core.types import Event, Message, BotClient, SessionTarget
from ..core.router import DispatchResult
from .stats_service import get_stats_service

_VOICE_SUFFIXES = {".ogg", ".mp3", ".wav", ".m4a", ".amr", ".silk", ".flac"}
_VIDEO_SUFFIXES = {".mp4", ".webm", ".mov", ".mkv", ".avi"}
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}


def make_event_key(*parts: Any) -> str:
    """由事件源字段生成稳定键；相同业务事件重放时得到同一个键。"""
    raw = "|".join(str(part) for part in parts if part is not None)
    if not raw:
        return ""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _result_id(result: Any) -> str:
    """从平台回执里提取消息 ID，不保存完整回执。"""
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


def _file_kind(name: str) -> str:
    suffix = Path(name).suffix.lower()
    if suffix in _IMAGE_SUFFIXES:
        return "image"
    if suffix in _VIDEO_SUFFIXES:
        return "video"
    if suffix in _VOICE_SUFFIXES:
        return "voice"
    return "file"


def media_type_of(message: Message) -> str:
    """把消息段压成统计用的媒体类型序列；一条消息可包含多个类型。"""
    tokens: list[str] = []
    for segment in message.segments:
        kind = segment.type.rsplit(":", 1)[-1]
        if kind == "image":
            tokens.append("image")
        elif kind == "video":
            tokens.append("video")
        elif kind in {"voice", "audio", "record"}:
            tokens.append("voice")
        elif kind in {"file", "onlinefile"}:
            name = str(segment.data.get("name") or segment.data.get("file") or "")
            tokens.append(_file_kind(name))
    return ",".join(tokens)


def text_len_of(message: Message) -> int:
    """只统计文本长度，不保存正文。"""
    return len(message.plain_text())


def _event_ts(event: Event) -> int:
    try:
        return int(event.occurred_at.timestamp())
    except (AttributeError, ValueError, OSError):
        return int(time.time())


def record_received(
    event: Event,
    *,
    event_key: str = "",
    correlation_id: str = "",
    route: str = "",
    plugin: str = "",
    command: str = "",
) -> bool:
    """记录 Router 入口收到的消息；同一事件重放由 event_key 去重。"""
    if not event.is_message:
        return False
    ts = _event_ts(event)
    direction = "out" if str(event.user_id) == str(event.bot_id) else "in"
    key = event_key or make_event_key(
        "received",
        event.platform,
        event.bot_id,
        event.event_type,
        event.event_id or "",
        event.message_id or "",
        ts,
        event.user_id,
    )
    return get_stats_service().record_event(
        event_key=key,
        event_type="message_received" if direction == "in" else "message_echo",
        ts=ts,
        platform=event.platform,
        bot_id=event.bot_id,
        kind=event.target.kind,
        target_id=event.target.target_id,
        direction=direction,
        route=route,
        plugin=plugin,
        command=command,
        user_id=event.user_id,
        message_id=event.message_id or "",
        media_type=media_type_of(event.message),
        text_len=text_len_of(event.message),
        success=True,
        correlation_id=correlation_id or event.event_id or event.message_id or "",
    )


def record_route_result(
    event: Event,
    result: DispatchResult,
    *,
    plugin: str = "",
    command: str = "",
    latency_ms: int | None = None,
    event_key_prefix: str = "",
    command_routes: frozenset[str] | None = None,
) -> int:
    """记录 Router 结果：handled/denied/failed 分别落一条路由事件。"""
    ts = _event_ts(event)
    correlation = event.event_id or event.message_id or ""
    # 同一路由既出现在 handled 又出现在 failed/denied 时，以失败结果为准，
    # 避免 Router 异常路径同时记一次成功和一次失败。
    merged: dict[str, tuple[bool, str]] = {name: (True, "") for name in result.handled}
    for name in result.denied:
        merged[name] = (False, "denied")
    for name in result.failed:
        merged[name] = (False, "failed")
    outcomes: list[tuple[str, bool, str]] = [(name, *value) for name, value in merged.items()]
    if not outcomes and result.rejected:
        outcomes.append(("", False, "denied"))
    recorded = 0
    service = get_stats_service()
    for route, success, error in outcomes:
        key = make_event_key(
            event_key_prefix or "route",
            event.platform,
            event.bot_id,
            event.target.kind,
            event.target.target_id,
            correlation,
            route,
            error or "handled",
        )
        recorded += int(
            service.record_event(
                event_key=key,
                event_type="route_result",
                ts=ts,
                platform=event.platform,
                bot_id=event.bot_id,
                kind=event.target.kind,
                target_id=event.target.target_id,
                route=route,
                plugin=plugin or route.partition(":")[0],
                command=(command or route) if (command_routes is None or route in command_routes) and route in result.handled else "",
                user_id=event.user_id,
                message_id=event.message_id or "",
                success=success,
                error=error,
                latency_ms=latency_ms,
                correlation_id=correlation,
            )
        )
    return recorded


def record_send(
    bot: BotClient,
    target: SessionTarget,
    message: Message,
    *,
    result: Any = None,
    success: bool = True,
    error: str = "",
    latency_ms: int | None = None,
    event_key: str = "",
    correlation_id: str = "",
    route: str = "",
    plugin: str = "",
    command: str = "",
) -> bool:
    """记录一次逻辑发送；多附件仍是一条事件，失败尝试只进 failed。"""
    if target.kind not in {"group", "private"}:
        return False
    message_id = _result_id(result)
    identifier = message_id or correlation_id
    key = event_key or make_event_key(
        "send",
        bot.platform,
        bot.bot_id,
        target.kind,
        target.target_id,
        identifier or time.time_ns(),
    )
    return get_stats_service().record_event(
        event_key=key,
        event_type="send",
        platform=bot.platform,
        bot_id=bot.bot_id,
        kind=target.kind,
        target_id=target.target_id,
        direction="out",
        route=route,
        plugin=plugin,
        command=command,
        message_id=message_id,
        media_type=media_type_of(message),
        text_len=text_len_of(message),
        success=success,
        error=error,
        latency_ms=latency_ms,
        correlation_id=correlation_id or message_id,
    )


def record_group_event(event: Event, *, event_key: str = "") -> bool:
    """记录入群/退群/撤回/禁言等群事件，只作为原始明细保留。"""
    if event.is_message:
        return False
    ts = _event_ts(event)
    name = event.event_type if event.event_type.startswith("group") else f"group_{event.event_type}"
    key = event_key or make_event_key(
        "group",
        event.platform,
        event.bot_id,
        event.target.kind,
        event.target.target_id,
        event.event_id or "",
        event.message_id or "",
        event.event_type,
        ts,
        event.user_id,
    )
    return get_stats_service().record_event(
        event_key=key,
        event_type=name,
        ts=ts,
        platform=event.platform,
        bot_id=event.bot_id,
        kind=event.target.kind,
        target_id=event.target.target_id,
        user_id=event.user_id,
        message_id=event.message_id or "",
        success=True,
        correlation_id=event.event_id or event.message_id or "",
    )


def record_ws_event(
    platform: str,
    bot_id: str,
    event_type: str,
    *,
    success: bool = True,
    error: str = "",
    kind: str = "",
    target_id: str = "",
    correlation_id: str = "",
    event_key: str = "",
) -> bool:
    """记录控制台 WS 连接/重连/错误；不进入消息量口径。"""
    name = event_type if event_type.startswith("ws_") else f"ws_{event_type}"
    key = event_key or make_event_key(
        "ws",
        platform,
        bot_id,
        name,
        correlation_id or time.time_ns(),
    )
    return get_stats_service().record_event(
        event_key=key,
        event_type=name,
        platform=platform,
        bot_id=bot_id,
        kind=kind,
        target_id=target_id,
        success=success,
        error=error,
        correlation_id=correlation_id,
    )


def _cache_tokens(response: Any) -> tuple[int | None, int | None]:
    """从 Provider 原始用量里读取缓存 token；没有明确字段时保持未知。"""
    provider_data = getattr(response, "provider_data", None) or {}
    usage = provider_data.get("usage") if isinstance(provider_data, dict) else None
    sources = [provider_data, usage]
    read = write = None
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in ("cache_read_tokens", "cache_read_input_tokens", "cache_read"):
            if read is None and isinstance(source.get(key), int) and source[key] >= 0:
                read = source[key]
        for key in ("cache_write_tokens", "cache_creation_input_tokens", "cache_creation"):
            if write is None and isinstance(source.get(key), int) and source[key] >= 0:
                write = source[key]
    return read, write


def record_model_usage(
    *,
    call_id: str,
    task_name: str,
    provider: str,
    model: str,
    response: Any = None,
    tenant: str = "",
    latency_ms: int | None = None,
    success: bool = True,
    error: str = "",
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    cache_read_tokens: int | None = None,
    cache_write_tokens: int | None = None,
) -> bool:
    """记录一次模型上游尝试；token 缺失保持 NULL，不按文本估算。"""
    if response is not None:
        usage = getattr(response, "usage", None)
        values = usage.to_dict() if usage is not None and hasattr(usage, "to_dict") else {}
        if input_tokens is None:
            input_tokens = values.get("prompt_tokens")
        if output_tokens is None:
            output_tokens = values.get("completion_tokens")
        if cache_read_tokens is None or cache_write_tokens is None:
            read, write = _cache_tokens(response)
            cache_read_tokens = cache_read_tokens if cache_read_tokens is not None else read
            cache_write_tokens = cache_write_tokens if cache_write_tokens is not None else write
    return get_stats_service().record_model_call(
        call_id=call_id,
        task_name=task_name,
        tenant=tenant,
        provider=provider,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_read_tokens=cache_read_tokens,
        cache_write_tokens=cache_write_tokens,
        latency_ms=latency_ms,
        success=success,
        error=error,
    )


__all__ = [
    "make_event_key",
    "media_type_of",
    "record_group_event",
    "record_model_usage",
    "record_received",
    "record_route_result",
    "record_send",
    "record_ws_event",
    "text_len_of",
]
