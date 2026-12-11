"""复读插件配置。"""

from __future__ import annotations

from typing import Any

from ...config import get_manager
from .defaults import DEFAULTS


def validate_config(data: dict[str, Any]) -> None:
    """复读配置只有布尔开关，不做字符串到布尔的隐式转换。"""
    if not isinstance(data, dict):
        raise ValueError("复读配置必须是对象")
    for key, value in data.items():
        if key not in DEFAULTS:
            raise ValueError(f"复读配置存在未知设置: {key}")
        if not isinstance(value, bool):
            raise ValueError(f"复读配置必须是布尔值: {key}")


REG = get_manager().register("repeat", DEFAULTS, clean_extra=True, validator=validate_config)


def is_enabled() -> bool:
    """返回复读总开关。"""
    return bool(REG.load().get("enabled", False))
