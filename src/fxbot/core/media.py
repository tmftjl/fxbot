"""核心媒体缓存：出站原图/视频/语音与入站缩略图分开预算。"""

from __future__ import annotations

import io
import os
import time
import queue
import shutil
import socket
import ipaddress
import threading
import urllib.request
from typing import Any
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image, ImageOps

from ..utils.paths import cache_dir

MEDIA_BYTES = 300 * 1024 * 1024
"""出站原图、视频、语音和按需代理文件的总预算。"""

THUMB_BYTES = 200 * 1024 * 1024
"""入站缩略图预算。"""

DISK_RESERVE = 1024 * 1024 * 1024
MAX_DOWNLOAD = 32 * 1024 * 1024
THUMB_SIZE = 320
CACHE_LOCK = threading.RLock()
DOWNLOAD_LOCKS = tuple(threading.Lock() for _ in range(32))
_thumb_queue: queue.Queue[str] = queue.Queue(maxsize=2000)
_thumb_worker: threading.Thread | None = None
_thumb_lock = threading.Lock()


def dimensions(value: dict[str, Any]) -> dict[str, int]:
    width, height = value.get("width"), value.get("height")
    if type(width) is int and type(height) is int and 0 < width <= 100000 and 0 < height <= 100000:
        return {"width": width, "height": height}
    return {}


def image_dimensions(path: Path) -> dict[str, int]:
    """只读本地图片头，不为布局下载远程图片。"""
    try:
        with Image.open(path) as image:
            width, height = image.size
            if image.getexif().get(274) in {5, 6, 7, 8}:
                width, height = height, width
            return dimensions({"width": width, "height": height})
    except (OSError, ValueError, Image.DecompressionBombError):
        return {}


def _files(folder: Path) -> list[tuple[Path, Any]]:
    result = []
    if folder.is_dir():
        for path in folder.iterdir():
            if path.is_file():
                try:
                    result.append((path, path.stat()))
                except FileNotFoundError:
                    continue
    return result


def make_room(size: int, *, thumb: bool = False) -> bool:
    """按缩略图 / 原媒体两个独立预算淘汰最久未访问的文件。"""
    directory = cache_dir("botops")
    folder = directory / "thumbs" if thumb else directory
    files = _files(folder)
    limit = THUMB_BYTES if thumb else MEDIA_BYTES
    total = sum(stat.st_size for _, stat in files)
    free = shutil.disk_usage(directory).free
    for path, stat in sorted(files, key=lambda pair: pair[1].st_mtime):
        if path.parent == directory / "thumbs" and not thumb:
            continue
        if total + size <= limit and free - size >= DISK_RESERVE:
            break
        try:
            path.unlink()
            total -= stat.st_size
            free = shutil.disk_usage(directory).free
        except FileNotFoundError:
            continue
    return total + size <= limit and free - size >= DISK_RESERVE


def _write(path: Path, data: bytes, *, thumb: bool) -> Path | None:
    with CACHE_LOCK:
        if path.is_file():
            touch(path)
            return path
        if not make_room(len(data), thumb=thumb):
            return None
        temporary = path.with_suffix(path.suffix + ".part")
        try:
            temporary.write_bytes(data)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return path


def save_bytes(data: bytes, suffix: str, name: str | None = None) -> Path | None:
    path = cache_dir("botops") / (name or f"{sha256(data).hexdigest()}{suffix}")
    return _write(path, data, thumb=False)


def save_thumb(data: bytes, name: str) -> Path | None:
    path = cache_dir("botops") / "thumbs" / name
    return _write(path, data, thumb=True)


def thumb_name(source: str) -> str:
    """缩略图按源地址摘要命名；消息里只保存这个名字。"""
    return f"{sha256(source.encode('utf-8')).hexdigest()}-exif2.jpg"


def thumb_path(source: str) -> Path:
    return cache_dir("botops") / "thumbs" / thumb_name(source)


def _public_http(source: str) -> bool:
    parts = urlparse(source)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return False
    if parts.username or parts.password:
        return False
    host = parts.hostname.lower()
    if host == "localhost" or host.endswith(".local"):
        return False
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    return all(ipaddress.ip_address(info[4][0]).is_global for info in infos)


def _download(source: str) -> bytes | None:
    if not _public_http(source):
        return None
    request = urllib.request.Request(source, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=15) as response:
        if not _public_http(response.geturl()):
            return None
        data = response.read(MAX_DOWNLOAD + 1)
    return data if data and len(data) <= MAX_DOWNLOAD else None


def _build_thumb(source: str) -> None:
    data = _download(source)
    if data is None:
        return
    with Image.open(io.BytesIO(data)) as image:
        image = ImageOps.exif_transpose(image)
        image.thumbnail((THUMB_SIZE, THUMB_SIZE))
        image = image.convert("RGB")
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=80)
    save_thumb(buffer.getvalue(), thumb_name(source))


def _thumb_loop() -> None:
    while True:
        source = _thumb_queue.get()
        try:
            _build_thumb(source)
        except Exception:
            pass
        finally:
            _thumb_queue.task_done()


def queue_thumbnail(source: str) -> None:
    """入站图片收到时立即排队生成缩略图，失败时控制台再按需回退。"""
    global _thumb_worker
    if not isinstance(source, str) or not source.startswith(("http://", "https://")):
        return
    with _thumb_lock:
        if _thumb_worker is None or not _thumb_worker.is_alive():
            _thumb_worker = threading.Thread(target=_thumb_loop, name="history-thumbs", daemon=True)
            _thumb_worker.start()
    try:
        _thumb_queue.put_nowait(source)
    except queue.Full:
        pass


def touch(path: Path) -> None:
    try:
        now = time.time()
        if now - path.stat().st_mtime > 60:
            os.utime(path, (now, now))
    except FileNotFoundError:
        pass
