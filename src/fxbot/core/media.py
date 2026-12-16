"""历史媒体尺寸及升级前本地缓存的维护契约。"""

from __future__ import annotations

import os
import time
import threading
from typing import Any
from pathlib import Path

CACHE_LOCK = threading.RLock()
MEDIA_BYTES = 300 * 1024 * 1024
THUMB_BYTES = 200 * 1024 * 1024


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
