"""解析群管命令中的时长参数，例如 30s、10m、2h、1d。"""

from __future__ import annotations

import re

_UNITS = {
    "s": 1,
    "秒": 1,
    "秒钟": 1,
    "m": 60,
    "分": 60,
    "分钟": 60,
    "h": 3600,
    "时": 3600,
    "小时": 3600,
    "d": 86400,
    "天": 86400,
}
_TOKEN = re.compile(r"(\d+)\s*(分钟|小时|秒钟?|分|秒|时|天|[smhdSMHD])", re.I)


def parse_duration(
    text: str,
    default: int = 600,
    *,
    minimum: int = 1,
    maximum: int = 2592000,
) -> int:
    """把时长文本转换为秒；支持 d/h/m/s、中英文单位以及组合写法。"""
    value = str(text).strip()
    if not value:
        return default
    if re.fullmatch(r"\d+", value):
        total = int(value)
    else:
        total = 0
        position = 0
        matched = False
        while position < len(value):
            while position < len(value) and value[position].isspace():
                position += 1
            if position >= len(value):
                break
            match = _TOKEN.match(value, position)
            if match is None:
                raise ValueError("请填写明确的时长，例如 60s、10m、2h、1d")
            total += int(match.group(1)) * _UNITS[match.group(2).lower()]
            position = match.end()
            matched = True
        if not matched:
            raise ValueError("请填写明确的时长，例如 60s、10m、2h、1d")
    return max(minimum, min(maximum, total))
