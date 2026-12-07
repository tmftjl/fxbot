"""所有操作台媒体共用容量预算，缓存可随时淘汰。"""

from __future__ import annotations

import os
import time
import shutil
import threading
from typing import Any
from hashlib import sha256
from pathlib import Path

from PIL import Image

from ..utils.paths import cache_dir

MEDIA_BYTES = 500 * 1024 * 1024
DISK_RESERVE = 1024 * 1024 * 1024
CACHE_LOCK = threading.RLock()
DOWNLOAD_LOCKS = tuple(threading.Lock() for _ in range(32))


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


def make_room(size: int) -> bool:
    directory = cache_dir("botops")
    files = []
    for folder in (directory, directory / "thumbs"):
        if folder.is_dir():
            for path in folder.iterdir():
                if path.is_file():
                    try:
                        files.append((path, path.stat()))
                    except FileNotFoundError:
                        continue
    total = sum(stat.st_size for _, stat in files)
    free = shutil.disk_usage(directory).free
    for path, stat in sorted(files, key=lambda pair: pair[1].st_mtime):
        if total + size <= MEDIA_BYTES and free - size >= DISK_RESERVE:
            break
        try:
            path.unlink()
            total -= stat.st_size
            free = shutil.disk_usage(directory).free
        except FileNotFoundError:
            continue
    return total + size <= MEDIA_BYTES and free - size >= DISK_RESERVE


def save_bytes(data: bytes, suffix: str, name: str | None = None) -> Path | None:
    path = cache_dir("botops") / (name or f"{sha256(data).hexdigest()}{suffix}")
    with CACHE_LOCK:
        if path.is_file():
            touch(path)
            return path
        if not make_room(len(data)):
            return None
        temporary = path.with_suffix(path.suffix + ".part")
        try:
            temporary.write_bytes(data)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return path


def touch(path: Path) -> None:
    try:
        now = time.time()
        if now - path.stat().st_mtime > 60:
            os.utime(path, (now, now))
    except FileNotFoundError:
        pass
