"""视频解析的群级开关。"""

from __future__ import annotations

import json

from ...core import SessionTarget
from ...utils.paths import data_dir
from ...utils.json_file import read_json, write_json

STATE_PATH = data_dir("video_parser") / "groups.json"

_DEFAULT = {"parse_enabled": True, "upload_enabled": True}


def _record(value: object) -> dict[str, bool] | None:
    """只接受完整的布尔记录，旧版 disabled_groups 不再识别。"""
    if not isinstance(value, dict):
        return None
    parse_enabled = value.get("parse_enabled")
    upload_enabled = value.get("upload_enabled")
    if type(parse_enabled) is not bool or type(upload_enabled) is not bool:
        return None
    return {"parse_enabled": parse_enabled, "upload_enabled": upload_enabled}


def load_state() -> dict[str, dict[str, bool]]:
    """读取按群记录的两项开关；结构不合法时视为空。"""
    try:
        data = read_json(STATE_PATH, lambda: {"groups": {}})
    except (OSError, UnicodeError, TypeError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict) or set(data) != {"groups"} or not isinstance(data["groups"], dict):
        return {}
    groups: dict[str, dict[str, bool]] = {}
    for group_id, value in data["groups"].items():
        record = _record(value)
        if isinstance(group_id, str) and group_id and record is not None:
            groups[group_id] = record
    return groups


def _group_record(target: SessionTarget) -> dict[str, bool]:
    if target.kind != "group" or not target.target_id:
        raise ValueError("视频解析开关只支持群聊")
    return dict(load_state().get(target.target_id, _DEFAULT))


def _set(target: SessionTarget, key: str, enabled: bool) -> None:
    if type(enabled) is not bool:
        raise ValueError("视频解析开关必须为布尔值")
    record = _group_record(target)
    record[key] = enabled
    groups = load_state()
    groups[target.target_id] = record
    write_json(STATE_PATH, {"groups": groups})


def is_group_enabled(target: SessionTarget) -> bool:
    return target.kind != "group" or _group_record(target)["parse_enabled"]


def set_group_enabled(target: SessionTarget, enabled: bool) -> None:
    _set(target, "parse_enabled", enabled)


def is_upload_enabled(target: SessionTarget) -> bool:
    return target.kind != "group" or _group_record(target)["upload_enabled"]


def set_upload_enabled(target: SessionTarget, enabled: bool) -> None:
    _set(target, "upload_enabled", enabled)
