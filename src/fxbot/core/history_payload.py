"""消息文本归档与富媒体缓存的边界。"""

from __future__ import annotations

from copy import deepcopy
import re
from typing import Any

from ..config import get_manager

MEMORY_SECONDS = 12 * 3600
RICH_TYPES = frozenset({"image", "video", "voice", "file", "forward", "card", "button", "ark"})


def media_cache_hours() -> int:
    return get_manager().get_system()["history"]["media_cache_hours"]


def text_archive(item: dict[str, Any]) -> dict[str, Any]:
    """文本、身份和引用关系永久保存；媒体内容只留类型占位。"""
    archived = deepcopy(item)
    segments = []
    expired = False
    original_segments = item.get("segments") or []
    if not original_segments:
        original_segments = [{"type": "text", "text": item["text"]}] if item.get("text") else []
        for media in item.get("media", []):
            original_segments.append(media if isinstance(media, dict) else {"type": "image"})
        if item.get("images") and not item.get("media"):
            original_segments.append({"type": "image"})
        if item.get("forward"):
            original_segments.append({"type": "forward"})
    for segment in original_segments:
        kind = segment.get("type")
        if kind == "forward":
            # 转发是包含正文的消息集合；文本和原始远程媒体引用随归档保存。
            segments.append(deepcopy(segment))
        elif kind in RICH_TYPES:
            expired = True
            placeholder: dict[str, Any] = {"type": kind, "expired": True}
            if kind in {"image", "video", "voice", "file"}:
                placeholder["src"] = ""
            if segment.get("name"):
                placeholder["name"] = segment["name"]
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
    archived.update(segments=segments, media=[], media_expired=expired or bool(item.get("media")))
    return archived
