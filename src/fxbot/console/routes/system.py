"""系统运行状态路由。"""

from __future__ import annotations

import time
import platform
from typing import Any
from collections import deque

from fastapi import Depends, APIRouter

from ..auth import bearer_auth

try:
    import psutil
except ImportError:  # pragma: no cover - 依赖缺失时前端显示不可用
    psutil = None

router = APIRouter(prefix="/system", tags=["fxbot-system"], dependencies=[Depends(bearer_auth)])

_HISTORY_SIZE = 40
_cpu_history: deque[float] = deque(maxlen=_HISTORY_SIZE)
_memory_history: deque[float] = deque(maxlen=_HISTORY_SIZE)
_last_network: tuple[float, int, int] | None = None


def _percent(value: float | None) -> float | None:
    return round(float(value), 1) if value is not None else None


@router.get("/status")
async def get_system_status() -> dict[str, Any]:
    """返回本机 CPU、内存、磁盘、网络和当前进程状态。"""
    global _last_network
    if psutil is None:
        return {"available": False}

    cpu_percent = psutil.cpu_percent(interval=None)
    memory = psutil.virtual_memory()
    swap = psutil.swap_memory()
    _cpu_history.append(round(float(cpu_percent), 1))
    _memory_history.append(round(float(memory.percent), 1))

    now = time.monotonic()
    upload = download = 0.0
    try:
        net_io = psutil.net_io_counters()
    except Exception:
        net_io = None
    if net_io is not None:
        if _last_network is not None and now > _last_network[0]:
            elapsed = now - _last_network[0]
            upload = max(net_io.bytes_sent - _last_network[1], 0) / elapsed
            download = max(net_io.bytes_recv - _last_network[2], 0) / elapsed
        _last_network = (now, net_io.bytes_sent, net_io.bytes_recv)

    disks: list[dict[str, Any]] = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:
            # Windows 上光驱、未挂载盘符会拒绝访问，跳过即可。
            continue
        if not usage.total:
            continue
        disks.append(
            {
                "mount": part.mountpoint,
                "percent": _percent(usage.percent),
                "used": int(usage.used),
                "total": int(usage.total),
            }
        )
    disks.sort(key=lambda item: item["total"], reverse=True)

    try:
        process = psutil.Process()
        process_info = {
            "rss": int(process.memory_info().rss),
            "threads": int(process.num_threads()),
            "uptime": round(time.time() - process.create_time(), 1),
        }
    except (psutil.Error, OSError):
        process_info = {"rss": 0, "threads": 0, "uptime": 0}

    try:
        freq = psutil.cpu_freq()
    except Exception:
        freq = None
    total_upload = int(net_io.bytes_sent) if net_io is not None else 0
    total_download = int(net_io.bytes_recv) if net_io is not None else 0

    return {
        "available": True,
        "cpu": {
            "percent": _percent(cpu_percent),
            "count": psutil.cpu_count(logical=True) or 0,
            "physical": psutil.cpu_count(logical=False) or 0,
            "freq_mhz": round(freq.max or freq.current, 0) if freq else None,
            "history": list(_cpu_history),
        },
        "memory": {
            "percent": _percent(memory.percent),
            "used": int(memory.used),
            "total": int(memory.total),
            "history": list(_memory_history),
        },
        "swap": {
            "percent": _percent(swap.percent),
            "used": int(swap.used),
            "total": int(swap.total),
        },
        "disks": disks,
        "network": {
            "upload": round(upload, 1),
            "download": round(download, 1),
            "total_upload": total_upload,
            "total_download": total_download,
        },
        "process": process_info,
        "system": {
            "platform": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "uptime": round(time.time() - psutil.boot_time(), 1),
        },
    }
