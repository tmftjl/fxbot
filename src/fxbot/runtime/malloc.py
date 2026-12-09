"""Linux/glibc 进程级 malloc 调参和空闲页归还。"""

from __future__ import annotations

import os
import sys
import ctypes
import asyncio

from loguru import logger

_M_TRIM_THRESHOLD = -1
_M_ARENA_MAX = -8
_ARENA_MAX = 2
_TRIM_THRESHOLD_BYTES = 131072
_ENV = "FXBOT_MALLOC_TUNING"


def _load_libc():
    """只接受 Linux/glibc，并且允许用环境变量显式关闭。"""
    if sys.platform != "linux" or os.environ.get(_ENV, "1") == "0":
        return None
    for name in (None, "libc.so.6"):
        try:
            libc = ctypes.CDLL(name, use_errno=True)
            if hasattr(libc, "mallopt") and hasattr(libc, "malloc_trim"):
                libc.mallopt.argtypes = [ctypes.c_int, ctypes.c_int]
                libc.mallopt.restype = ctypes.c_int
                libc.malloc_trim.argtypes = [ctypes.c_size_t]
                libc.malloc_trim.restype = ctypes.c_int
                return libc
        except OSError:
            continue
    return None


_LIBC = _load_libc()


def enabled() -> bool:
    return _LIBC is not None


def configure() -> None:
    """进程启动时调用一次：限制 arena 数量并降低 trim 阈值。"""
    if _LIBC is None:
        return
    try:
        _LIBC.mallopt(_M_ARENA_MAX, _ARENA_MAX)
        _LIBC.mallopt(_M_TRIM_THRESHOLD, _TRIM_THRESHOLD_BYTES)
    except Exception:
        logger.opt(exception=True).debug("[Memory] glibc malloc 调参失败，已跳过")
        return
    logger.info("[Memory] glibc malloc 已调参 (arena_max=2, trim=128K)")


def trim() -> int:
    """把各 arena 的空闲页归还系统；不可用时返回 0。"""
    if _LIBC is None:
        return 0
    try:
        return int(_LIBC.malloc_trim(0))
    except Exception:
        return 0


async def trim_async() -> None:
    """避免 malloc_trim 阻塞事件循环。"""
    await asyncio.to_thread(trim)
