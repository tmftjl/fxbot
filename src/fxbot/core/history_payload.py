"""消息文本归档与富媒体引用边界。"""

from __future__ import annotations

from copy import deepcopy
import re
from typing import Any

RICH_TYPES = frozenset({"image", "video", "voice", "file", "forward", "card", "button", "ark"})
ARCHIVED_SOURCE_PREFIXES = ("http://", "https://", "data:image/", "preview:", "local:")
MEDIA_TYPES = frozenset({"image", "video", "voice", "file"})


def _archived_source(value: Any) -> str:
    """只归档可直接引用或仍可预览的来源，不保存本地路径和裸 base64。"""
    if isinstance(value, str) and value.startswith(ARCHIVED_SOURCE_PREFIXES):
        return value
    return ""


def _archived_media(segment: dict[str, Any]) -> dict[str, Any]:
    """保留原始链接和尺寸；没有可用来源时退回归档占位。"""
    kind = str(segment.get("type") or "image")
    src = _archived_source(segment.get("src"))
    entry: dict[str, Any] = {"type": kind}
    if src:
        entry["src"] = src
        for key in ("width", "height", "name", "size"):
            if segment.get(key) is not None:
                entry[key] = segment[key]
        return entry
    entry["expired"] = True
    entry["src"] = ""
    if segment.get("name"):
        entry["name"] = segment["name"]
    return entry


def segments_text(segments: Any) -> str:
    """从归档消息段重建带类型占位的纯文本。"""
    if not isinstance(segments, list):
        return ""
    parts: list[str] = []
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        kind = str(segment.get("type") or "")
        if kind == "text":
            parts.append(str(segment.get("text") or ""))
        elif kind == "mention":
            name = str(segment.get("name") or segment.get("user_id") or "").strip()
            if name:
                parts.append(f"@{name} ")
        elif kind == "markdown":
            content = segment.get("content")
            if isinstance(content, str):
                parts.append(content)
        elif kind == "card":
            content = segment.get("content") if isinstance(segment.get("content"), dict) else {}
            title = content.get("title") or content.get("description")
            parts.append(str(title) if title else "[图文卡片]")
        elif kind == "image":
            parts.append("[图片]")
        elif kind == "face":
            parts.append("[表情]")
        elif kind == "video":
            parts.append("[视频]")
        elif kind in {"voice", "audio", "record"}:
            parts.append("[语音]")
        elif kind == "file":
            name = str(segment.get("name") or "").strip()
            parts.append(f"[文件] {name}" if name else "[文件]")
        elif kind == "forward":
            parts.append("[转发]")
        elif kind == "ark":
            parts.append("[卡片]")
        elif kind == "unknown":
            sub = str(segment.get("kind") or "").lower()
            if sub == "emoji":
                parts.append("[表情]")
            elif sub in {"json", "xml", "embed", "ark"} or sub.endswith(("json", "xml")):
                parts.append("[卡片]")
            else:
                text = segment.get("text")
                if isinstance(text, str) and text:
                    parts.append(text)
        elif kind in {"onebot11:json", "onebot11:xml", "qq:ark", "qq:embed"}:
            parts.append("[卡片]")
    return "".join(parts).strip()


def text_archive(item: dict[str, Any]) -> dict[str, Any]:
    """文本、身份和引用关系永久保存；媒体保留原始链接，失效后由客户端按占位展示。"""
    archived = deepcopy(item)
    segments = []
    media: list[dict[str, Any]] = []
    expired = False
    original_segments = item.get("segments") or []
    if not original_segments:
        original_segments = [{"type": "text", "text": item["text"]}] if item.get("text") else []
        for entry in item.get("media", []):
            original_segments.append(entry if isinstance(entry, dict) else {"type": "image"})
        if item.get("images") and not item.get("media"):
            original_segments.append({"type": "image"})
        if item.get("forward"):
            original_segments.append({"type": "forward"})
    for segment in original_segments:
        kind = segment.get("type")
        if kind == "forward":
            # 转发是包含正文的消息集合；文本和原始远程媒体引用随归档保存。
            segments.append(deepcopy(segment))
        elif kind in MEDIA_TYPES:
            entry = _archived_media(segment)
            if not entry.get("src"):
                expired = True
            media.append(dict(entry))
            segments.append(entry)
        elif kind in RICH_TYPES:
            expired = True
            placeholder: dict[str, Any] = {"type": kind, "expired": True}
            if kind == "card":
                placeholder["content"] = {
                    key: value for key, value in segment.get("content", {}).items()
                    if key in {"title", "description"}
                }
            segments.append(placeholder)
        elif kind == "markdown":
            source = segment.get("content", "")
            plain = re.sub(r"!\[[^\]]*\]\([^)]*\)", "[图片]", source)
            plain = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", plain)
            segments.append({"type": "text", "text": plain})
            if source:
                archived["text"] = str(archived.get("text") or "").replace(source, plain)
            expired = True
        elif kind == "reply":
            segments.append({key: value for key, value in segment.items() if key != "segments"})
        elif kind == "unknown":
            segments.append({key: value for key, value in segment.items() if key != "raw"})
        else:
            segments.append(deepcopy(segment))
    reply = archived.get("reply")
    if isinstance(reply, dict):
        reply.pop("segments", None)
    archived.update(segments=segments, media=media, media_expired=expired)
    return archived
