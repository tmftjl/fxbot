"""核心消息历史：接收事件与出站消息，持久化并对外提供只读查询。"""

from __future__ import annotations

import json
import time
import asyncio
import threading
from io import BytesIO
from copy import deepcopy
from typing import Any
from hashlib import sha256
from pathlib import Path
from collections import deque
from dataclasses import field, replace, dataclass
from urllib.parse import parse_qs, urlparse

from loguru import logger

from .media import (
    CACHE_LOCK,
    MEDIA_BYTES,
    THUMB_BYTES,
    dimensions,
    cache_media_preview,
    prune_media_previews,
)
from .quote import forward_nodes, find_local_quote, reply_message_id, forward_node_message
from .types import Event, Message, MessageSegment
from .history_db import HistoryDatabase
from ..utils.paths import data_dir, cache_dir
from .capabilities import Capability

HISTORY_NAME = "history.db"
MESSAGES_PER_TARGET = 100
MAX_CACHED_TARGETS = 128
CACHE_CLEAN_INTERVAL = 60
MEMORY_SECONDS = 12 * 3600



@dataclass(slots=True)
class Outbound:
    """待写入的出站消息；媒体来源在写库线程里再落盘。"""

    platform: str
    bot_id: str
    kind: str
    target_id: str
    text: str
    message_id: str
    images: int
    sources: list[tuple[str, Any]]
    mentions: list[dict[str, str]] = field(default_factory=list)
    reply: dict[str, Any] | None = None
    forward: bool = False
    user_name: str = "Bot"
    msg_idx: str = ""
    media_dimensions: list[dict[str, int]] = field(default_factory=list)
    segment_specs: list[dict[str, Any]] = field(default_factory=list)
    """按原消息顺序保存的段模板；媒体段用 _source_index 指向落盘后的媒体引用。"""


def _media_value(source: Any, kind: str, size: dict[str, int] | None = None) -> Any:
    """把消息段来源转成媒体引用；无法展示时返回 None。"""
    if isinstance(source, str) and source.startswith("link://"):
        source = source.removeprefix("link://")
    if isinstance(source, str) and source.startswith(("http://", "https://", "data:image/", "preview:")):
        entry = {"type": kind, "src": source}
        if kind == "image":
            entry.update(size or {})
        return entry
    # 历史不复制本地文件或持久化裸 base64。
    return None


_FILE_EXTENSIONS = {
    "image": {".png", ".jpg", ".jpeg", ".gif", ".webp"},
    "video": {".mp4", ".webm", ".mov", ".mkv"},
    "voice": {".ogg", ".mp3", ".wav", ".m4a", ".amr", ".silk"},
}


def _file_name(data: dict[str, Any]) -> str:
    """取文件段的展示名；没有 name 时退回 file 字段的文件名部分。"""
    name = data.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    source = data.get("file")
    if isinstance(source, str) and source.strip():
        return source.strip().replace("\\", "/").rsplit("/", 1)[-1]
    return ""


def _file_kind(name: str) -> str:
    """按扩展名判定文件段应展示成图片、视频、语音还是文件卡片。"""
    suffix = Path(name).suffix.lower()
    for kind, extensions in _FILE_EXTENSIONS.items():
        if suffix in extensions:
            return kind
    return "file"


def _file_media(segment: Any) -> tuple[str, dict[str, Any]]:
    """把 file/onlinefile 消息段转成媒体引用；图片类同时可显示缩略图。"""
    name = _file_name(segment.data)
    kind = _file_kind(name)
    source = segment.data.get("url") or segment.data.get("file")
    value = _media_value(source, kind)
    entry = value if value is not None else {"type": "file", "src": ""}
    if entry["type"] == "file":
        entry["name"] = name
        size = segment.data.get("file_size")
        if isinstance(size, str) and size.isdecimal():
            size = int(size)
        if type(size) is int and size >= 0:
            entry["size"] = size
    return kind, entry


def _segment_placeholder(segment: Any) -> str:
    """为历史文本生成与 NapCat 一致的非文本类型占位。"""
    kind = segment.type
    suffix = kind.rsplit(":", 1)[-1]
    if kind == "image":
        return "[图片]"
    if kind == "qq:emoji" or suffix in {"face", "mface"}:
        return "[表情]"
    if kind == "video":
        return "[视频]"
    if kind in {"voice", "audio", "record"}:
        return "[语音]"
    if kind == "file" or suffix in {"file", "onlinefile"}:
        name = _file_name(segment.data)
        media_kind = _file_kind(name)
        if media_kind == "image":
            return "[图片]"
        if media_kind == "video":
            return "[视频]"
        if media_kind == "voice":
            return "[语音]"
        return f"[文件] {name}" if name else "[文件]"
    if kind in {"onebot11:json", "onebot11:xml", "qq:ark", "qq:embed", "ark"} or suffix in {"json", "xml"}:
        return "[卡片]"
    return ""


def _format_segments(segments: list[Any]) -> tuple[str, list[dict[str, str]], dict[str, str] | None, bool]:
    """把消息段格式化成可显示文本，并提取提及、引用和合并转发标记。"""
    parts: list[str] = []
    mentions: list[dict[str, str]] = []
    reply: dict[str, Any] | None = None
    forward = False
    for segment in segments:
        if segment.type == "text":
            parts.append(segment.text_value())
        elif segment.type in {"markdown", "qq:markdown"}:
            parts.append(str(segment.data.get("content") or ""))
        elif segment.type == "card":
            card = segment.data.get("content") or {}
            parts.append(str(card.get("title") or card.get("description") or "[图文卡片]"))
        elif segment.type == "mention":
            user_id = str(segment.data.get("user_id") or "")
            if not user_id:
                continue
            name = str(segment.data.get("name") or user_id)
            mentions.append({"user_id": user_id, "name": name})
            parts.append(f"@{name} ")
        elif segment.type == "mention_all":
            mentions.append({"user_id": "all", "name": "全体成员"})
            parts.append("@全体成员 ")
        elif segment.type == "reply":
            message_id = segment.data.get("message_id")
            if message_id:
                reply = {"message_id": str(message_id)}
        elif segment.type in {"forward", "node"} or segment.type.endswith(":forward"):
            forward = True
            parts.append("[转发]")
        else:
            placeholder = _segment_placeholder(segment)
            if placeholder:
                parts.append(placeholder)
    return "".join(parts).strip(), mentions, reply, forward


MEDIA_SEGMENT_TYPES = frozenset({"image", "video", "voice", "file"})


def _segment_from_media(entry: dict[str, Any]) -> dict[str, Any]:
    """把媒体引用转成统一 MsgSeg；图片带缩略图和尺寸，其余带文件名/大小。"""
    kind = str(entry.get("type") or "image")
    segment: dict[str, Any] = {"type": kind, "src": str(entry.get("src") or "")}
    if kind == "image":
        for key in ("thumb", "width", "height"):
            if entry.get(key) is not None:
                segment[key] = entry[key]
    else:
        for key in ("name", "size"):
            if entry.get(key) is not None:
                segment[key] = entry[key]
    return segment


def _face_text(data: dict[str, Any]) -> str:
    """表情段只保留平台给定的展示文本；缺失时退回表情 ID。"""
    text = data.get("text") or data.get("face_text")
    if isinstance(text, str) and text.strip():
        return text.strip()
    face_id = data.get("id")
    return f"[表情:{face_id}]" if face_id not in (None, "") else "[表情]"


def serialize_segments(segments: list[MessageSegment]) -> list[dict[str, Any]]:
    """将已有的消息段转换成历史展示结构，不发起网络请求。"""
    return _inbound_segments(segments)[0]


def _rich_segment(kind: str, data: dict[str, Any]) -> dict[str, Any]:
    """保留协议结构；未知段也留占位，不静默丢失。"""
    kind = kind.rsplit(":", 1)[-1]
    if kind in {"button", "buttons", "keyboard", "template_buttons", "prompt_keyboard", "action_button"}:
        content = _json_data(data.get("content", data))
        return {"type": "button", "content": content, "raw": _json_data(data)}
    if kind in {"ark", "qq:ark"}:
        return {"type": "ark", "content": _json_data(data)}
    if kind in {"template_markdown", "qq:template_markdown"}:
        return {"type": "markdown", "content": str(data.get("content") or ""), "template": _json_data(data)}
    return {"type": "unknown", "kind": kind, "text": f"[{kind}]", "raw": _json_data(data)}


def _markdown_segment(data: dict[str, Any]) -> dict[str, Any]:
    content = data.get("content")
    return {"type": "markdown", "content": content if isinstance(content, str) else "",
            "template": _json_data(data) if not isinstance(content, str) else None}


def _json_data(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_data(child) for key, child in value.items() if not isinstance(child, bytes)}
    if isinstance(value, (list, tuple)):
        return [_json_data(child) for child in value if not isinstance(child, bytes)]
    if isinstance(value, (str, int, float, bool)) or value is None:
        if isinstance(value, str) and value.startswith(("base64://", "data:")):
            return "[媒体内容]"
        return value
    return str(value)


def _forward_content(data: dict[str, Any], depth: int, *, outbound: bool = False) -> dict[str, Any]:
    nodes = data.get("messages", data.get("nodes"))
    if nodes is None:
        content = data.get("content")
        if not content:
            return {}
        nodes = [{"content": content}]
    if not isinstance(nodes, list):
        return {}
    result: dict[str, Any] = {"count": len(nodes), "items": [], "authors": [], "user_ids": [], "avatars": []}
    if depth >= 3:
        return result
    for node in nodes[:100]:
        content = node.get("data", node) if isinstance(node, dict) else node
        if isinstance(content, dict):
            content = content.get("message") or content.get("content") or []
        if hasattr(content, "segments"):
            parts = content.segments
        elif isinstance(content, list):
            parts = []
            for part in content:
                if isinstance(part, MessageSegment):
                    parts.append(part)
                elif isinstance(part, dict):
                    kind = str(part.get("type") or "unknown")
                    data = dict(part.get("data") or {})
                    if kind == "at":
                        kind = "mention_all" if str(data.get("qq")) == "all" else "mention"
                        data["user_id"] = str(data.get("qq") or "")
                    elif kind == "reply":
                        data["message_id"] = str(data.get("id") or "")
                    parts.append(MessageSegment(kind, data))
                elif isinstance(part, str):
                    parts.append(MessageSegment.text(part))
        elif isinstance(content, str):
            parts = [MessageSegment.text(content)]
        else:
            continue
        if outbound:
            sources: list[tuple[str, Any]] = []
            sizes: list[dict[str, int]] = []
            specs, _ = _outbound_segment_specs(parts, sources, sizes, depth=depth + 1)
            resolved = {}
            for index, (kind, source) in enumerate(sources):
                value = _media_value(source, kind, sizes[index])
                if value is None and kind in {"image", "video", "voice"}:
                    preview = cache_media_preview(source)
                    if preview:
                        value = {"type": kind, "src": preview, **sizes[index]}
                if value is not None:
                    resolved[index] = value
            parsed = _compose_outbound_segments(specs, resolved)
        else:
            parsed = _inbound_segments(parts, depth=depth + 1)[0]
        if parsed:
            result["items"].append(parsed)
            node_data = node.get("data", node) if isinstance(node, dict) else {}
            sender = node_data.get("sender") if isinstance(node_data.get("sender"), dict) else {}
            user_id = node_data.get("user_id") or sender.get("user_id") or node_data.get("uin") or ""
            name = (
                node_data.get("name")
                or node_data.get("nickname")
                or sender.get("card")
                or sender.get("nickname")
                or node_data.get("card")
                or ""
            )
            avatar = sender.get("avatar") or node_data.get("avatar") or ""
            result["authors"].append(str(name))
            result["user_ids"].append(str(user_id))
            result["avatars"].append(str(avatar))
    return result


def _inbound_segments(segments: list[Any], *, depth: int = 0) -> tuple[list[dict[str, Any]], list[Any], int]:
    """按原顺序保留展示段和远程媒体引用，不下载媒体。"""
    result: list[dict[str, Any]] = []
    media: list[Any] = []
    images = 0
    for segment in segments:
        kind = segment.type
        if kind == "text":
            result.append({"type": "text", "text": segment.text_value()})
        elif kind in {"markdown", "qq:markdown"}:
            result.append(_markdown_segment(segment.data))
        elif kind == "card":
            result.append({"type": "card", "content": dict(segment.data["content"])})
        elif kind == "mention":
            user_id = str(segment.data.get("user_id") or "")
            if user_id:
                result.append(
                    {"type": "mention", "user_id": user_id,
                     "name": str(segment.data.get("name") or user_id)}
                )
        elif kind == "mention_all":
            result.append(
                {"type": "mention", "user_id": "all",
                 "name": str(segment.data.get("name") or "全体成员")}
            )
        elif kind == "reply":
            message_id = segment.data.get("message_id")
            if message_id:
                result.append({"type": "reply", "message_id": str(message_id)})
        elif kind.rsplit(":", 1)[-1] in {"forward", "node"}:
            item: dict[str, Any] = {"type": "forward"}
            forward_id = segment.data.get("id")
            if isinstance(forward_id, str) and forward_id:
                item["id"] = forward_id
            count = segment.data.get("count")
            if type(count) is int and count > 0:
                item["count"] = count
            item.update(_forward_content(segment.data, depth))
            result.append(item)
        elif kind == "image":
            images += 1
            entry = _media_value(
                segment.data.get("url") or segment.data.get("file"), "image", dimensions(segment.data)
            )
            if entry is not None:
                media.append(entry)
                result.append(_segment_from_media(entry))
            else:
                result.append({"type": "image", "src": ""})
        elif kind in {"video", "voice", "audio", "record"}:
            media_kind = "video" if kind == "video" else "voice"
            source = segment.data.get("url") or segment.data.get("file")
            entry = _media_value(source, media_kind) or {"type": media_kind, "src": ""}
            media.append(entry)
            result.append(_segment_from_media(entry))
        elif kind == "file" or kind.rsplit(":", 1)[-1] in {"file", "onlinefile"}:
            media_kind, entry = _file_media(segment)
            if media_kind == "image":
                images += 1
            media.append(entry)
            result.append(_segment_from_media(entry))
        elif kind.rsplit(":", 1)[-1] == "face":
            result.append({"type": "face", "text": _face_text(segment.data)})
        else:
            result.append(_rich_segment(kind, segment.data))
    return result, media, images


def _apply_reply_segment(segments: list[dict[str, Any]], reply: dict[str, Any] | None) -> None:
    """把补全后的引用摘要写入首个 reply 段；没有引用段时补在最前。"""
    if not isinstance(reply, dict):
        return
    values: dict[str, Any] = {
        key: str(reply[key])
        for key in ("message_id", "text", "user_name")
        if reply.get(key) not in (None, "")
    }
    if reply.get("segments"):
        values["segments"] = reply["segments"]
    if reply.get("timestamp"):
        values["timestamp"] = reply["timestamp"]
    if not values:
        return
    for segment in segments:
        if segment.get("type") == "reply":
            segment.update(values)
            return
    segments.insert(0, {"type": "reply", **values})


def _outbound_segment_specs(
    segments: list[Any],
    sources: list[tuple[str, Any]],
    sizes: list[dict[str, int]],
    *, depth: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """把出站消息段转成模板；媒体段记录来源索引。"""
    specs: list[dict[str, Any]] = []
    images = 0
    for segment in segments:
        kind = segment.type
        if kind == "text":
            specs.append({"type": "text", "text": segment.text_value()})
        elif kind in {"markdown", "qq:markdown"}:
            specs.append(_markdown_segment(segment.data))
        elif kind == "card":
            specs.append({"type": "card", "content": dict(segment.data["content"])})
        elif kind == "mention":
            user_id = str(segment.data.get("user_id") or "")
            if user_id:
                specs.append(
                    {"type": "mention", "user_id": user_id,
                     "name": str(segment.data.get("name") or user_id)}
                )
        elif kind == "mention_all":
            specs.append({"type": "mention", "user_id": "all", "name": "全体成员"})
        elif kind == "reply":
            message_id = segment.data.get("message_id")
            if message_id:
                specs.append({"type": "reply", "message_id": str(message_id)})
        elif kind.rsplit(":", 1)[-1] in {"forward", "node"}:
            item: dict[str, Any] = {"type": "forward"}
            forward_id = segment.data.get("id")
            if isinstance(forward_id, str) and forward_id:
                item["id"] = forward_id
            item.update(_forward_content(segment.data, depth, outbound=True))
            specs.append(item)
        elif kind in {"image", "video", "voice", "audio", "record", "file"}:
            if kind == "image":
                images += 1
            media_kind = (
                "video" if kind == "video"
                else "voice" if kind in {"voice", "audio", "record"}
                else "file" if kind == "file"
                else "image"
            )
            data = segment.data
            spec: dict[str, Any] = {"type": media_kind}
            if media_kind != "image":
                name = data.get("name")
                if isinstance(name, str) and name.strip():
                    spec["name"] = name.strip()
                size = data.get("size", data.get("file_size"))
                if isinstance(size, str) and size.isdecimal():
                    size = int(size)
                if type(size) is int and size >= 0:
                    spec["size"] = size
            source = data.get("url") or data.get("file")
            if isinstance(source, (bytes, bytearray, memoryview, BytesIO, str, Path)) and source:
                spec["_source_index"] = len(sources)
                sources.append((media_kind, source))
                sizes.append(dimensions(data))
            else:
                spec["src"] = ""
            specs.append(spec)
        elif kind.rsplit(":", 1)[-1] == "face":
            specs.append({"type": "face", "text": _face_text(segment.data)})
        else:
            specs.append(_rich_segment(kind, segment.data))
    return specs, images


def _compose_outbound_segments(
    specs: list[dict[str, Any]], resolved: dict[int, dict[str, Any]]
) -> list[dict[str, Any]]:
    """用有效媒体引用替换模板占位，得到最终有序 segments。"""
    result: list[dict[str, Any]] = []
    for spec in specs:
        index = spec.get("_source_index")
        if type(index) is not int:
            result.append(dict(spec))
            continue
        entry = resolved.get(index)
        segment = _segment_from_media(entry) if entry is not None else {
            "type": str(spec.get("type") or "image"), "src": ""
        }
        for key in ("name", "size"):
            if key in spec and key not in segment:
                segment[key] = spec[key]
        result.append(segment)
    return result


def _linear_segments(
    text: str,
    mentions: list[dict[str, str]] | None,
    reply: dict[str, Any] | None,
    media: list[Any] | None,
    forward: bool,
    forward_id: str = "",
) -> list[dict[str, Any]]:
    """旧式单层出站写入没有原始顺序时，按引用/提及/文本/媒体/转发排列。"""
    result: list[dict[str, Any]] = []
    if isinstance(reply, dict):
        values = {
            key: str(reply[key])
            for key in ("message_id", "text", "user_name")
            if reply.get(key) not in (None, "")
        }
        if values:
            result.append({"type": "reply", **values})
    for mention in mentions or ():
        user_id = str(mention.get("user_id") or "")
        if user_id:
            result.append(
                {"type": "mention", "user_id": user_id,
                 "name": str(mention.get("name") or user_id)}
            )
    if text:
        result.append({"type": "text", "text": text})
    for value in media or ():
        entry = value if isinstance(value, dict) else {"type": "image", "src": str(value)}
        result.append(_segment_from_media(entry))
    if forward:
        item: dict[str, Any] = {"type": "forward"}
        if forward_id:
            item["id"] = forward_id
        result.append(item)
    return result


_CHAT_RECORD_MARKERS = ("[群聊的聊天记录]", "[QQ用户的聊天记录]")


def _record_first_value(text: str) -> str:
    """取序列化消息里第一个 [消息内容] 的原值。"""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("[消息内容]"):
            return line[len("[消息内容]"):].strip()
        if line.startswith(("[消息类型]", "[关联消息]", "[发送者]", "[附件", "===", "---")):
            continue
    return ""


def _chat_record_marker(value: str) -> bool:
    return value.strip() in _CHAT_RECORD_MARKERS


def _chat_record_dump(text: str) -> bool:
    """真正的聊天记录/合并转发：第一个 [消息内容] 是聊天记录标记。"""
    if not text.strip().startswith("=== 消息"):
        return False
    return _chat_record_marker(_record_first_value(text))


def _record_first_text(text: str) -> str:
    """从序列化引用里取第一条真实正文；聊天记录跳过标记取第一条内文。"""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("[消息内容]"):
            value = line[len("[消息内容]"):].strip()
        elif line.startswith(("[消息类型]", "[关联消息]", "[发送者]", "[附件", "===", "---")):
            continue
        else:
            value = line
        if value and not _chat_record_marker(value) and not value.startswith(
            ("[群聊的聊天记录]", "[QQ用户的聊天记录]")
        ):
            return value[:200]
    return ""


def _quote_needle(text: str) -> str:
    """从引用内容里取一段可用于反查原文的文本。"""
    text = text.strip()
    if not text:
        return ""
    if text.startswith("=== 消息"):
        text = _record_first_text(text)
    return text[:200] if len(text) >= 4 else ""


def _attachment_label(text: str) -> str:
    """从旧引用里的 <attachmentType="image/..."> 标记取媒体类型。"""
    if not text.startswith('<attachmentType="'):
        return ""
    parts = text.split('"', 2)
    kind = parts[1] if len(parts) >= 2 else ""
    if kind.startswith("image/"):
        return "[图片]"
    if kind.startswith("video/"):
        return "[视频]"
    if kind.startswith(("audio/", "voice/")):
        return "[语音]"
    return "[文件]"


def _quote_text(quoted: dict[str, Any]) -> str:
    """引用块的一行展示文本；聊天记录取第一条正文，媒体取类型标签。"""
    content = str(quoted.get("content") or "").strip()
    if _chat_record_dump(content):
        return "[群聊的聊天记录]"
    if content.startswith("=== 消息"):
        return _record_first_value(content)[:200] or "[聊天记录]"
    if content:
        if content.startswith("<faceType="):
            return "[表情]"
        if content.startswith("<attachmentType="):
            return _attachment_label(content) or _quoted_label(quoted) or "[附件]"
        return content[:200]
    return _quoted_label(quoted)


def _media_key(url: str) -> str:
    """取 QQ 媒体 URL 里稳定的 fileid；rkey 会过期，不能用来匹配。"""
    try:
        query = parse_qs(urlparse(url).query)
    except ValueError:
        return ""
    values = query.get("fileid") or ()
    return values[0] if values else ""


def _quoted_label(quoted: dict[str, Any]) -> str:
    """引用没有可展示文本时，用附件类型生成兜底文案。"""
    content = str(quoted.get("content") or "").strip()
    if _chat_record_dump(content):
        return "[群聊的聊天记录]"
    if content.startswith("=== 消息"):
        return _record_first_value(content)[:200] or "[聊天记录]"
    for attachment in quoted.get("attachments") or ():
        if not isinstance(attachment, dict):
            continue
        kind = str(attachment.get("content_type") or "")
        if kind.startswith("image/"):
            return "[图片]"
        if kind.startswith("video/"):
            return "[视频]"
        if kind.startswith(("audio/", "voice/")):
            return "[语音]"
        name = str(attachment.get("filename") or "").strip()
        return f"[文件] {name}" if name else "[文件]"
    return ""


def _message_index(event: Event) -> str:
    """取 QQ 官方消息自身的 msg_idx，用来匹配引用索引。"""
    data = event.metadata.get("qq_data")
    if not isinstance(data, dict):
        return ""
    scene = data.get("message_scene")
    if isinstance(scene, dict):
        for value in scene.get("ext") or []:
            if isinstance(value, str) and value.startswith("msg_idx="):
                return value.removeprefix("msg_idx=")
    if data.get("msg_idx") is not None:
        return str(data["msg_idx"])
    return ""


def _result_message_id(result: Any) -> str:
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


def _result_reply_index(result: Any) -> str:
    """QQ 群发送响应里的 ref_idx，用来按引用索引找回 Bot 自己的消息。"""
    ext = result.get("ext_info") if isinstance(result, dict) else None
    if not isinstance(ext, dict) or ext.get("ref_idx") is None:
        return ""
    return str(ext["ref_idx"])


class HistoryStore:
    """核心消息历史服务：自己接收事件和出站消息，对外只提供读取。"""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (data_dir("db") / HISTORY_NAME)
        self._db = HistoryDatabase(self.path)
        self._queue: asyncio.Queue[Any] | None = None
        self._writer: asyncio.Task | None = None
        self._cleanup: asyncio.Task | None = None
        self._last_history_maintenance = 0.0
        self._lock = threading.Lock()
        self._write_lock = threading.RLock()
        self._messages: dict[tuple[str, str, str, str], deque[dict[str, Any]]] = {}
        self._subscribers: dict[tuple[str, str, str, str], set[asyncio.Queue]] = {}
        self._activity_subscribers: set[asyncio.Queue] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        # 用时间戳做起点，进程重启后新消息 ID 仍大于旧 ID。
        self._sequence = max(int(time.time() * 1000), self._db.max_id())
        self._batch = threading.local()
        self._pending_records: dict[int, tuple[tuple[str, str, str, str], dict[str, Any]]] = {}

    def _enrich_replies(self, key: tuple[str, str, str, str], items: list[dict[str, Any]]) -> None:
        """读取历史时补全引用原文，旧引用即使不在当前页也能显示文本。"""
        for item in items:
            reply = item.get("reply")
            if not isinstance(reply, dict):
                continue
            text = str(reply.get("text") or "")
            if text.startswith("=== 消息"):
                # 旧记录里存的是序列化引用；聊天记录显示标签，嵌套引用显示外层正文。
                reply["text"] = (
                    "[群聊的聊天记录]" if _chat_record_dump(text)
                    else (_record_first_value(text)[:200] or "[聊天记录]")
                )
            elif text.startswith("<attachmentType="):
                reply["text"] = _attachment_label(text) or "[附件]"
            elif text.startswith("<faceType="):
                reply["text"] = "[表情]"
            index = str(reply.get("index") or "")
            message_id = str(reply.get("message_id") or "")
            if not index and not message_id:
                continue
            quoted = find_local_quote(self, key, message_id, index)
            if quoted is None:
                continue
            reply["segments"] = [part for part in quoted.get("segments", []) if part.get("type") != "reply"]
            reply["timestamp"] = quoted.get("created_at", 0)
            preview = self._message_preview(quoted)
            if preview and not reply.get("text"):
                reply["text"] = preview
            if quoted.get("user_name") and not reply.get("user_name"):
                reply["user_name"] = quoted["user_name"]

    def page(
        self,
        key: tuple[str, str, str, str],
        limit: int,
        before: int | None = None,
        after: int | None = None,
        *,
        ascending: bool = False,
    ) -> tuple[list[dict[str, Any]], int, bool]:
        items, cursor, cached = self._db.page(key, limit, before, after, ascending=ascending)
        self._enrich_replies(key, items)
        return items, cursor, cached

    def summaries(self, platform: str, bot_id: str) -> dict[tuple[str, str], dict[str, Any]]:
        """按会话汇总保留期内的消息数、最近时间和最后一条预览。"""
        result: dict[tuple[str, str], dict[str, Any]] = {}
        for row in self._db.summaries(platform, bot_id):
            payload = row.get("payload")
            try:
                item = json.loads(payload) if isinstance(payload, str) and payload else {}
            except ValueError:
                item = {}
            result[(str(row["kind"]), str(row["target_id"]))] = {
                "last_time": int(row.get("last_seen") or 0),
                "last_preview": self._message_preview(item) if isinstance(item, dict) else "",
                "message_count": int(row.get("message_count") or 0),
                "name": str(row.get("activity_name") or ""),
            }
        return result

    def changes(self, key: tuple[str, str, str, str], cursor: int, limit: int = 101) -> list[dict[str, Any]]:
        items = self._db.changes(key, cursor, limit)
        self._enrich_replies(key, items)
        return items

    def activities(self) -> list[dict[str, Any]]:
        """返回所有平台的会话活动摘要。"""
        return self._db.activities()

    def locate(
        self,
        key: tuple[str, str, str, str],
        message_id: str = "",
        index: str = "",
        before: int = 20,
        after: int = 20,
    ) -> dict[str, Any] | None:
        """按消息 ID / 引用索引定位消息及上下文，供控制台引用跳转。"""
        quoted = find_local_quote(self, key, message_id, index)
        if quoted is None:
            return None
        result = self._db.locate(
            key, message_id=str(quoted.get("message_id") or ""),
            index="" if quoted.get("message_id") else str(quoted.get("msg_idx") or ""),
            before=before, after=after
        )
        if result is not None:
            self._enrich_replies(key, result["items"])
        return result

    def find_reply(
        self,
        key: tuple[str, str, str, str],
        message_id: str = "",
        index: str = "",
    ) -> dict[str, Any] | None:
        """按消息 ID 或引用索引查找被引用消息，供插件补全引用文本。"""
        if not message_id and not index:
            return None
        with self._lock:
            pending = [item for item_key, item in self._pending_records.values() if item_key == key]
            recent = [item for item in reversed(self._messages.get(key, ()))
                      if item["created_at"] >= time.time() - MEMORY_SECONDS]
            items = [*reversed(pending), *recent]
            for field, value in (("message_id", message_id), ("msg_idx", index)):
                if value:
                    for item in items:
                        if item.get(field) == value:
                            return deepcopy(item)
        return self._db.find_reply(key, message_id, index)

    def remove(self, key: tuple[str, str, str, str]) -> None:
        """删除一个会话的全部历史；退群等场景由调用方显式触发。"""
        self._db.remove(key)

    # ---------- 后台写入 ----------

    async def start(self, application: Any) -> None:
        """启动后台写入任务，事件分发只入队，不等待 SQLite。"""
        if self._writer is not None and not self._writer.done():
            return
        self._loop = asyncio.get_running_loop()
        self._application = application
        self._forward_slots = asyncio.Semaphore(4)
        self._queue = asyncio.Queue(maxsize=2000)
        self._writer = application.spawn(self._run(), name="history-writer")
        self._cleanup = application.spawn(self._cleanup_loop(), name="history-cleanup")

    async def stop(self) -> None:
        writer, self._writer = self._writer, None
        cleanup, self._cleanup = self._cleanup, None
        queue = self._queue
        if queue is not None and writer is not None and not writer.done():
            await queue.join()
        self._queue = None
        for task in (writer, cleanup):
            if task is None or task.done():
                continue
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        if queue is not None:
            pending = []
            while not queue.empty():
                pending.append(queue.get_nowait())
            if pending:
                await asyncio.to_thread(self._record_batch, pending)
                for _ in pending:
                    queue.task_done()

        await asyncio.to_thread(self._db.close)

    async def _run(self) -> None:
        queue = self._queue
        if queue is None:
            return
        while True:
            item = await queue.get()
            batch = [item]
            while len(batch) < 64 and not queue.empty():
                batch.append(queue.get_nowait())
            immediate = []
            for value in batch:
                source = (value.original_message or value.message) if isinstance(value, Event) else None
                if source is not None and any(part.type == "forward" and part.data.get("id")
                                              for part in source.segments):
                    self._application.spawn(self._record_forward_event(value, queue), name="history-forward")
                else:
                    immediate.append(value)
            batch = immediate
            try:
                if not batch:
                    continue
                work = asyncio.create_task(asyncio.to_thread(self._record_batch, batch))
                try:
                    await asyncio.shield(work)
                except asyncio.CancelledError:
                    await work
                    raise
            except Exception:
                logger.opt(exception=True).warning("[History] 记录会话消息失败")
            finally:
                for _ in batch:
                    queue.task_done()

    async def _record_forward_event(self, event: Event, queue: asyncio.Queue) -> None:
        """转发查询独立于普通写入，慢协议请求不会拖住所有会话历史。"""
        try:
            async with self._forward_slots:
                resolved = await self._resolve_forward_event(event)
                work = asyncio.create_task(asyncio.to_thread(self._record_batch, [resolved]))
                try:
                    await asyncio.shield(work)
                except asyncio.CancelledError:
                    await work
                    raise
        except Exception:
            logger.opt(exception=True).warning("[History] 保存转发正文失败")
        finally:
            queue.task_done()

    async def _resolve_forward_event(self, value: Any) -> Any:
        """后台获取入站转发正文；不在事件处理链路等待网络。"""
        if not isinstance(value, Event):
            return value
        bot = next((bot for bot in self._application.bots
                    if (bot.platform, bot.bot_id) == (value.platform, value.bot_id)), None)
        if bot is None or Capability.FORWARD not in bot.capabilities:
            return value
        source = value.original_message or value.message
        parts = []
        for part in source.segments:
            if part.type == "forward" and part.data.get("id") and not any(
                part.data.get(key) for key in ("messages", "nodes", "content")
            ):
                try:
                    nodes = await asyncio.wait_for(
                        forward_nodes(bot, part), 10,
                    )
                except Exception:
                    logger.opt(exception=True).warning("[History] 读取转发正文失败，保留转发 ID")
                else:
                    content = [{"content": forward_node_message(node),
                                "name": node.get("name") or node.get("user_id"), "user_id": node.get("user_id")}
                               for node in nodes]
                    part = MessageSegment("forward", {**part.data, "messages": content})
            parts.append(part)
        message = Message(parts)
        return replace(value, original_message=message, message=message)

    def _record_batch(self, batch: list[Any]) -> None:
        with self._write_lock:
            self._batch.records = []
            try:
                for item in batch:
                    if isinstance(item, Event):
                        self._record(item)
                    elif isinstance(item, Outbound):
                        self._record_send_sync(item)
                self._flush_batch()
            finally:
                with self._lock:
                    for _, item in self._batch.records:
                        self._pending_records.pop(item["id"], None)
                del self._batch.records

    def _flush_batch(self) -> None:
        records = self._batch.records
        try:
            inserted = {item["id"] for item in self._db.append_many(records)}
            for key, item in records:
                if item["id"] in inserted:
                    self._publish(key, item)
        finally:
            with self._lock:
                for _, item in records:
                    self._pending_records.pop(item["id"], None)
            records.clear()

    async def _cleanup_loop(self) -> None:
        """定期维护数据库并清理旧的运行期媒体预览。"""
        while True:
            try:
                prune_media_previews()
                if time.monotonic() - self._last_history_maintenance >= 3600:
                    await asyncio.to_thread(self._db.maintain)
                    self._last_history_maintenance = time.monotonic()
                removed = await asyncio.to_thread(self._prune_media_locked)
                if removed:
                    logger.info("[History] 清理旧媒体缓存 {} 个", removed)
            except Exception:
                logger.opt(exception=True).warning("[History] 清理媒体缓存失败")
            await asyncio.sleep(CACHE_CLEAN_INTERVAL)

    async def capture(self, event: Event) -> bool:
        """路由前置钩子：只入队，写库慢时不阻塞消息分发。"""
        queue = self._queue
        if queue is None:
            try:
                await asyncio.to_thread(self._record, event)
            except Exception:
                logger.opt(exception=True).warning("[History] 记录会话消息失败")
            return True
        await queue.put(event)
        return True

    async def record_send(self, bot: Any, target: Any, message: Any, result: Any) -> None:
        """发送记录器：命令回复等所有出站消息都写入核心历史。"""
        if target.kind not in {"group", "private"}:
            return
        # 没有事件上下文时是控制台主动发送；插件回复则沿用事件链路。
        try:
            from .context import current_event_context

            current_event_context()
            user_name = "Bot"
        except RuntimeError:
            user_name = "控制台"
        text, mentions, reply, forward = _format_segments(message.segments)
        sources: list[tuple[str, Any]] = []
        sizes: list[dict[str, int]] = []
        specs, images = await asyncio.to_thread(_outbound_segment_specs, message.segments, sources, sizes)
        # 返回发送调用方前取走临时文件内容，防止调用方清理文件后历史队列读不到。
        for index, (kind, source) in enumerate(sources):
            if kind in {"image", "video", "voice"} and _media_value(source, kind) is None:
                preview = await asyncio.to_thread(cache_media_preview, source)
                sources[index] = (kind, preview)
        item = Outbound(
            platform=bot.platform,
            bot_id=bot.bot_id,
            kind=target.kind,
            target_id=target.target_id,
            text=text,
            message_id=_result_message_id(result),
            images=images,
            sources=sources,
            mentions=mentions,
            reply=reply,
            forward=forward,
            user_name=user_name,
            msg_idx=_result_reply_index(result),
            media_dimensions=sizes,
            segment_specs=specs,
        )
        queue = self._queue
        if queue is None:
            await asyncio.to_thread(self._record_send_sync, item)
            return
        await queue.put(item)

    def subscribe(self, platform: str, bot_id: str, kind: str, target_id: str) -> asyncio.Queue:
        """订阅某个会话的新消息。"""
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        key = (platform, bot_id, kind, target_id)
        with self._lock:
            self._subscribers.setdefault(key, set()).add(queue)
        return queue

    def subscribe_activity(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        with self._lock:
            self._activity_subscribers.add(queue)
        return queue

    def unsubscribe_activity(self, queue: asyncio.Queue) -> None:
        with self._lock:
            self._activity_subscribers.discard(queue)

    def unsubscribe(self, platform: str, bot_id: str, kind: str, target_id: str, queue: asyncio.Queue) -> None:
        key = (platform, bot_id, kind, target_id)
        with self._lock:
            subscribers = self._subscribers.get(key)
            if subscribers is None:
                return
            subscribers.discard(queue)
            if not subscribers:
                self._subscribers.pop(key, None)

    @staticmethod
    def _offer(queue: asyncio.Queue, item: dict[str, Any]) -> None:
        try:
            queue.put_nowait(item)
        except asyncio.QueueFull:
            # 丢弃过期积压，明确要求客户端重同步，禁止静默漏消息。
            while not queue.empty():
                queue.get_nowait()
            queue.put_nowait({"resync": True})

    def _record_send_sync(self, item: Outbound) -> None:
        media: list[Any] = []
        resolved: dict[int, dict[str, Any]] = {}
        for index, (kind, source) in enumerate(item.sources):
            size = item.media_dimensions[index] if index < len(item.media_dimensions) else None
            value = _media_value(source, kind, size)
            if value is not None:
                resolved[index] = value
                media.append(value)
            elif kind != "image":
                fallback = {"type": kind, "src": ""}
                resolved[index] = fallback
                media.append(fallback)
        segments = _compose_outbound_segments(item.segment_specs, resolved)
        if not segments and (item.text or media or item.forward):
            segments = _linear_segments(
                item.text, item.mentions, item.reply, media, item.forward
            )
        self._append(
            item.platform,
            item.bot_id,
            item.kind,
            item.target_id,
            message_id=item.message_id,
            user_id=item.bot_id,
            user_name=item.user_name,
            text=item.text,
            images=item.images,
            direction="out",
            media=media,
            mentions=item.mentions,
            reply=item.reply,
            forward=item.forward,
            msg_idx=item.msg_idx,
            segments=segments,
        )

    @staticmethod
    def _message_preview(item: dict[str, Any]) -> str:
        """把缓存消息压成引用块的一行预览。"""
        text = str(item.get("text") or "").strip()
        if text.startswith("[群聊的聊天记录]"):
            return "[群聊的聊天记录]"
        if text:
            return text[:200]
        if item.get("forward"):
            return "[合并转发]"
        for value in item.get("media") or ():
            kind = str(value.get("type") or "image") if isinstance(value, dict) else "image"
            if kind == "file":
                name = str(value.get("name") or "") if isinstance(value, dict) else ""
                return f"[文件] {name}".strip()
            if kind == "video":
                return "[视频]"
            if kind == "voice":
                return "[语音]"
            return "[图片]"
        if item.get("images"):
            return "[图片]"
        return ""

    def _recent_items(self, key: tuple[str, str, str, str]) -> list[dict[str, Any]]:
        """按新到旧返回当前会话最近写入的内存消息快照。"""
        with self._lock:
            pending = [item for item_key, item in self._pending_records.values() if item_key == key]
            buckets = [pending, self._messages.get(key)]
            return [item for bucket in buckets if bucket for item in reversed(bucket)]

    def _resolve_quoted(
        self, key: tuple[str, str, str, str], quoted: dict[str, Any], before: int
    ) -> dict[str, Any] | None:
        """索引对不上时，用引用附件的 fileid 或引用正文反查原消息；只接受唯一命中。"""
        matches: dict[tuple[str, str, int], dict[str, Any]] = {}

        def remember(item: dict[str, Any]) -> None:
            matches[(str(item.get("message_id") or ""), str(item.get("msg_idx") or ""),
                     int(item.get("created_at") or 0))] = item

        attachments = quoted.get("attachments")
        for attachment in attachments if isinstance(attachments, list) else ():
            if not isinstance(attachment, dict):
                continue
            fileid = _media_key(str(attachment.get("url") or ""))
            if not fileid:
                continue
            for item in self._recent_items(key):
                if int(item.get("created_at") or 0) > before:
                    continue
                media = item.get("media") or ()
                if any(
                    isinstance(value, dict) and _media_key(str(value.get("src") or "")) == fileid
                    for value in media
                ):
                    remember(item)
            for item in self._db.find_by_media(key, fileid, before):
                remember(item)
        if len(matches) == 1:
            return next(iter(matches.values()))
        if matches:
            return None

        needle = _quote_needle(str(quoted.get("content") or ""))
        if needle:
            for item in self._recent_items(key):
                if int(item.get("created_at") or 0) > before:
                    continue
                if needle in str(item.get("text") or ""):
                    remember(item)
            for item in self._db.find_by_text(key, needle, before):
                remember(item)
        return next(iter(matches.values())) if len(matches) == 1 else None

    def _match_reply(self, key: tuple[str, str, str, str], reply: Any) -> dict[str, Any] | None:
        """按消息 ID 或引用索引精确匹配原消息。"""
        if not isinstance(reply, dict):
            return None
        index = str(reply.get("index") or "")
        message_id = str(reply.get("message_id") or "")
        if not index and not message_id:
            return None
        return find_local_quote(self, key, message_id, index)

    def _reply_from_cache(self, key: tuple[str, str, str, str], reply: Any) -> Any:
        """从同会话的近期缓存或持久历史补全引用摘要。"""
        if not isinstance(reply, dict):
            return reply
        item = self._match_reply(key, reply)
        if item is None:
            return reply
        updated = dict(reply)
        updated["segments"] = [part for part in item.get("segments", []) if part.get("type") != "reply"]
        updated["timestamp"] = item.get("created_at", 0)
        preview = self._message_preview(item)
        if preview and not updated.get("text"):
            updated["text"] = preview
        if item.get("user_name") and not updated.get("user_name"):
            updated["user_name"] = item["user_name"]
        return updated

    def _record(self, event: Event) -> None:
        if event.event_type == "message_deleted" and event.message_id:
            if getattr(self._batch, "records", None):
                self._flush_batch()
            self.mark_recalled(event.platform, event.bot_id, event.message_id)
            return
        kind = (
            "group"
            if event.target.kind == "group"
            else "private"
            if event.target.kind == "private"
            else ""
        )
        if not kind:
            return
        target_id = event.target.target_id
        if not target_id:
            return
        created = int(event.occurred_at.timestamp())
        if event.is_message:
            # 群消息 @ 机器人时，路由会从 message 里去掉自身提及；历史保留原文以便控制台看见 @。
            segments = event.message.segments
            if event.target.kind == "group" and event.to_me and event.original_message is not None:
                segments = event.original_message.segments
            text, mentions, reply, forward = _format_segments(segments)
            ordered, media, images = _inbound_segments(segments)
        else:
            text, mentions, reply, forward = "", [], None, False
            ordered, media, images = [], [], 0
        reference_id = reply_message_id(event)
        if reference_id is not None:
            reply = {**(reply or {}), "message_id": reference_id}
            if event.reply is not None and event.reply.user_name:
                reply["user_name"] = event.reply.user_name
        quoted = event.metadata.get("qq_reply")
        if isinstance(quoted, dict):
            reply = dict(reply or {})
            reply.setdefault("message_id", reference_id or "")
            if quoted.get("msg_idx") is not None:
                reply["index"] = str(quoted["msg_idx"])
            quote_text = _quote_text(quoted)
            if quote_text:
                reply["text"] = quote_text
            if not reply.get("user_name"):
                author = quoted.get("author")
                if isinstance(author, dict):
                    name = author.get("username")
                    if isinstance(name, str) and name:
                        reply["user_name"] = name
        reply_index = event.metadata.get("qq_reply_index")
        if isinstance(reply_index, str) and reply_index and isinstance(reply, dict):
            # 非 103 的 QQ 引用只有索引，没有内联原文；读取时按 msg_idx 查历史。
            reply.setdefault("index", reply_index)
        key = (event.platform, event.bot_id, kind, target_id)
        exact = self._match_reply(key, reply)
        reply = self._reply_from_cache(key, reply)
        if isinstance(quoted, dict) and isinstance(reply, dict) and exact is None:
            # QQ 的引用索引可能和原消息 msg_idx 不一致；按附件 fileid 或原文兜底。
            resolved = self._resolve_quoted(key, quoted, created)
            if resolved is not None:
                reply["index"] = str(resolved.get("msg_idx") or reply.get("index") or "")
                reply["message_id"] = str(resolved.get("message_id") or reply.get("message_id") or "")
                if not reply.get("user_name"):
                    reply["user_name"] = str(resolved.get("user_name") or "")
                if not reply.get("text"):
                    preview = self._message_preview(resolved)
                    if preview:
                        reply["text"] = preview
        _apply_reply_segment(ordered, reply)
        chat_record = str(event.metadata.get("qq_message_type") or "") == "102"
        forward_id = next(
            (
                str(segment.data["id"])
                for segment in segments
                if segment.type == "forward" and segment.data.get("id")
            ),
            "",
        )
        direction = "out" if str(event.user_id) == str(event.bot_id) else "in"
        if event.is_message and event.message_id:
            self._append(
                event.platform,
                event.bot_id,
                kind,
                target_id,
                message_id=event.message_id,
                user_id=event.user_id,
                user_name=event.user_name,
                text=text,
                images=images,
                direction=direction,
                media=media,
                created_at=created,
                mentions=mentions,
                reply=reply,
                forward=forward,
                forward_id=forward_id,
                chat_record=chat_record,
                msg_idx=_message_index(event),
                segments=ordered,
                sender={
                    "id": event.user_id, "name": event.user_name,
                    "nickname": event.metadata.get("sender_nickname") or event.user_name,
                    "card": event.metadata.get("sender_card") or "",
                    "role": event.metadata.get("sender_role") or "",
                    "avatar": str((event.metadata.get("qq_data") or {}).get("author", {}).get("avatar") or ""),
                },
            )

    def _append(
        self,
        platform: str,
        bot_id: str,
        kind: str,
        target_id: str,
        *,
        message_id: str,
        user_id: str,
        user_name: str,
        text: str,
        images: int,
        direction: str,
        media: list[Any],
        created_at: int | None = None,
        mentions: list[dict[str, str]] | None = None,
        reply: dict[str, Any] | None = None,
        forward: bool = False,
        forward_id: str = "",
        chat_record: bool = False,
        msg_idx: str = "",
        segments: list[dict[str, Any]] | None = None,
        sender: dict[str, Any] | None = None,
    ) -> None:
        with self._write_lock:
            key = (platform, bot_id, kind, target_id)
            reply = self._reply_from_cache(key, reply)
            if segments is not None:
                _apply_reply_segment(segments, reply)
            with self._lock:
                bucket = self._messages.get(key)
                if bucket is None:
                    bucket = deque(maxlen=MESSAGES_PER_TARGET)
                    self._messages[key] = bucket
                if message_id and any(item["message_id"] == message_id for item in bucket):
                    return
                self._sequence += 1
                item = {
                    "id": self._sequence,
                    "revision": self._sequence,
                    "message_id": message_id,
                    "user_id": user_id,
                    "user_name": user_name,
                    "sender": sender or {"id": user_id, "name": user_name},
                    "text": text,
                    "images": images,
                    "recalled": 0,
                    "created_at": int(time.time()) if created_at is None else created_at,
                    "direction": direction,
                    "media": media,
                    "mentions": mentions or [],
                    "reply": reply,
                    "forward": forward,
                    "forward_id": forward_id,
                    "chat_record": chat_record,
                    "msg_idx": msg_idx,
                    "segments": list(segments or []),
                }
            records = getattr(self._batch, "records", None)
            with self._lock:
                self._pending_records[item["id"]] = (key, item)
            if records is not None:
                records.append((key, item))
            else:
                try:
                    if self._db.append(key, item):
                        self._publish(key, item)
                finally:
                    with self._lock:
                        self._pending_records.pop(item["id"], None)

    def _publish(self, key: tuple[str, str, str, str], item: dict[str, Any]) -> None:
        with self._lock:
            bucket = self._messages.pop(key, None)
            if bucket is None:
                bucket = deque(maxlen=MESSAGES_PER_TARGET)
            self._messages[key] = bucket
            while len(self._messages) > MAX_CACHED_TARGETS:
                self._messages.pop(next(iter(self._messages)))
            if item["recalled"]:
                for previous in bucket:
                    if previous["id"] == item["id"]:
                        previous["recalled"] = 1
            else:
                bucket.append(item)
            subscribers = tuple(self._subscribers.get(key, ()))
            loop = self._loop
            if loop is not None:
                if not item["recalled"]:
                    activity = {"platform": key[0], "bot_id": key[1], "kind": key[2],
                                "target_id": key[3], "activity_id": item["id"],
                                "last_seen": item["created_at"],
                                "last_preview": self._message_preview(item),
                                "name": item["user_name"] if key[2] == "private" and item["direction"] == "in" else ""}
                    for queue in tuple(self._activity_subscribers):
                        try:
                            loop.call_soon_threadsafe(self._offer, queue, activity)
                        except RuntimeError:
                            pass
                for queue in subscribers:
                    try:
                        loop.call_soon_threadsafe(self._offer, queue, dict(item))
                    except RuntimeError:
                        pass

    # ---------- 查询 ----------

    def messages(
        self,
        platform: str,
        bot_id: str,
        target_id: str,
        *,
        kind: str = "group",
        limit: int = 50,
        before_id: int | None = None,
        after_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """按 ID 倒序读取有限历史，支持前后游标。"""
        history = self._db
        return history.messages((platform, bot_id, kind, target_id), limit, before_id, after_id)

    def message_direction(self, platform: str, bot_id: str, message_id: str) -> str:
        """返回消息方向；未知消息返回空串。"""
        return self._db.direction(platform, bot_id, message_id)

    def messages_between(
        self,
        platform: str,
        bot_id: str,
        target_id: str,
        *,
        kind: str = "group",
        start: int,
        end: int,
        limit: int,
    ) -> list[dict[str, Any]]:
        """按时间窗口读取有限历史，返回按时间升序的消息。"""
        if (
            type(start) is not int
            or type(end) is not int
            or not 0 <= start < end
            or type(limit) is not int
            or limit < 1
        ):
            raise ValueError("历史时间窗口或条数上限无效")
        return self._db.range_messages((platform, bot_id, kind, target_id), start, end, limit)

    def recent_messages_by_user(
        self,
        platform: str,
        bot_id: str,
        target_id: str,
        *,
        kind: str = "group",
        user_id: str,
        before: int,
        limit: int,
    ) -> list[dict[str, Any]]:
        """读取指定成员在 before 之前最近的未撤回消息，按时间升序返回。"""
        if not isinstance(user_id, str) or not user_id:
            raise ValueError("历史查询必须提供有效成员 ID")
        if type(before) is not int or before < 0 or type(limit) is not int or limit < 1:
            raise ValueError("历史游标或条数上限无效")
        return self._db.recent_user_messages((platform, bot_id, kind, target_id), user_id, before, limit)

    def mark_recalled(self, platform: str, bot_id: str, message_id: str) -> None:
        with self._write_lock:
            with self._lock:
                self._sequence += 1
                revision = self._sequence
            for key, item in self._db.recall(platform, bot_id, message_id, revision):
                self._publish(key, item)

    def prune_media_cache(self) -> int:
        """按引用清理媒体；缩略图和原媒体分别执行 200MB / 300MB 预算。"""
        directory = cache_dir("botops")
        keep: set[str] = set()
        for source in self._db.media_sources():
            if source.startswith("local:"):
                keep.add(Path(source.removeprefix("local:")).name)
            elif source.startswith(("http://", "https://")):
                keep.add(sha256(source.encode("utf-8")).hexdigest())
        removed = 0
        now = time.time()
        for folder, limit, is_thumb in (
            (directory, MEDIA_BYTES, False),
            (directory / "thumbs", THUMB_BYTES, True),
        ):
            if not folder.is_dir():
                continue
            files: list[tuple[Path, Any]] = []
            for path in folder.iterdir():
                if not path.is_file():
                    continue
                try:
                    stat = path.stat()
                except OSError:
                    continue
                referenced = path.name in keep or path.stem.removesuffix("-anim3") in keep
                old_thumb = is_thumb and not (
                    path.stem.endswith("-anim3") and path.suffix in {".jpg", ".gif", ".webp", ".png"}
                )
                if old_thumb or (not referenced and now - stat.st_mtime >= 600):
                    try:
                        path.unlink()
                        removed += 1
                    except OSError:
                        pass
                    continue
                files.append((path, stat))
            total = sum(stat.st_size for _, stat in files)
            for path, stat in sorted(files, key=lambda pair: pair[1].st_mtime):
                if total <= limit:
                    break
                try:
                    path.unlink()
                    total -= stat.st_size
                    removed += 1
                except OSError:
                    continue
        return removed

    def _prune_media_locked(self) -> int:
        with CACHE_LOCK:
            return self.prune_media_cache()

    def record_outbound(
        self,
        platform: str,
        bot_id: str,
        target_id: str,
        *,
        kind: str = "group",
        message_id: str = "",
        text: str = "",
        images: int = 0,
        media: list[Any] | None = None,
        user_name: str = "控制台",
        mentions: list[dict[str, str]] | None = None,
        reply: dict[str, Any] | None = None,
        forward: bool = False,
        forward_id: str = "",
        msg_idx: str = "",
        segments: list[dict[str, Any]] | None = None,
        sender: dict[str, Any] | None = None,
    ) -> None:
        """保存控制台出站消息，提交后推送订阅者。"""
        stored_media = list(media or [])
        if segments is None:
            segments = _linear_segments(text, mentions, reply, stored_media, forward, forward_id)
        self._append(
            platform,
            bot_id,
            kind,
            target_id,
            message_id=message_id,
            user_id=bot_id,
            user_name=user_name,
            text=text,
            images=images,
            direction="out",
            media=stored_media,
            mentions=mentions,
            reply=reply,
            forward=forward,
            forward_id=forward_id,
            msg_idx=msg_idx,
            segments=segments,
            sender=sender,
        )
