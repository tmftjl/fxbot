"""运行期图片资源及升级前本地缓存的维护契约。"""

from __future__ import annotations

import os
import time
import threading
import base64
from io import BytesIO
from hashlib import sha256
from collections import OrderedDict
from urllib.parse import urlparse
from urllib.request import url2pathname
from typing import Any
from pathlib import Path

CACHE_LOCK = threading.RLock()
MEDIA_BYTES = 300 * 1024 * 1024
THUMB_BYTES = 200 * 1024 * 1024
PREVIEW_BYTES = 256 * 1024 * 1024
MAX_PREVIEW_BYTES = 64 * 1024 * 1024
PREVIEW_TTL = 30 * 60
_previews: OrderedDict[str, tuple[bytes, str, float]] = OrderedDict()
_preview_size = 0


def cache_media_preview(source: Any) -> str:
    """为本机出站媒体保留运行期资源，不写媒体文件。"""
    global _preview_size
    if isinstance(source, (bytes, bytearray, memoryview)):
        data = bytes(source)
    elif isinstance(source, BytesIO):
        data = source.getvalue()
    elif isinstance(source, str) and source.startswith("base64://"):
        if len(source) > MAX_PREVIEW_BYTES * 4 // 3 + 16:
            return ""
        try:
            data = base64.b64decode(source.removeprefix("base64://"), validate=True)
        except ValueError:
            return ""
    elif isinstance(source, (str, Path)):
        path = Path(url2pathname(urlparse(source).path)) if str(source).startswith("file://") else Path(source)
        try:
            with path.open("rb") as stream:
                data = stream.read(MAX_PREVIEW_BYTES + 1)
        except OSError:
            return ""
    else:
        return ""
    if not data or len(data) > MAX_PREVIEW_BYTES:
        return ""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif data.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif data.startswith((b"GIF87a", b"GIF89a")):
        mime = "image/gif"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        mime = "image/webp"
    elif data[4:8] == b"ftyp":
        mime = "audio/mp4" if data[8:12] in {b"M4A ", b"M4B ", b"M4P "} else "video/mp4"
    elif data.startswith(b"\x1aE\xdf\xa3"):
        mime = "video/webm"
    elif data.startswith(b"OggS"):
        mime = "audio/ogg"
    elif data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        mime = "audio/wav"
    elif data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0):
        mime = "audio/mpeg"
    else:
        return ""
    identity = sha256(data).hexdigest()
    with CACHE_LOCK:
        now = time.time()
        for key, (content, _, expires) in list(_previews.items()):
            if expires <= now:
                _preview_size -= len(content)
                del _previews[key]
        previous = _previews.pop(identity, None)
        if previous is not None:
            _preview_size -= len(previous[0])
        while _previews and _preview_size + len(data) > PREVIEW_BYTES:
            _, (content, _, _) = _previews.popitem(last=False)
            _preview_size -= len(content)
        _previews[identity] = (data, mime, now + PREVIEW_TTL)
        _preview_size += len(data)
    return f"preview:{identity}"


def media_preview(identity: str) -> tuple[bytes, str] | None:
    global _preview_size
    with CACHE_LOCK:
        item = _previews.get(identity)
        if item is None:
            return None
        content, mime, expires = item
        if expires <= time.time():
            del _previews[identity]
            _preview_size -= len(content)
            return None
        _previews.move_to_end(identity)
        return content, mime


def prune_media_previews() -> None:
    """即使没有新图片写入，也定期释放到期资源。"""
    global _preview_size
    now = time.time()
    with CACHE_LOCK:
        for identity, (content, _, expires) in list(_previews.items()):
            if expires <= now:
                del _previews[identity]
                _preview_size -= len(content)


def dimensions(value: dict[str, Any]) -> dict[str, int]:
    width, height = value.get("width"), value.get("height")
    if type(width) is int and type(height) is int and 0 < width <= 100000 and 0 < height <= 100000:
        return {"width": width, "height": height}
    return {}


def touch(path: Path) -> None:
    try:
        now = time.time()
        if now - path.stat().st_mtime > 60:
            os.utime(path, (now, now))
    except FileNotFoundError:
        pass
