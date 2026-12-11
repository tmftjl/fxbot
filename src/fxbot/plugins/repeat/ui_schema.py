"""复读插件控制台配置。"""

from __future__ import annotations

from typing import Any

from .defaults import DEFAULTS


def get_ui_schema() -> dict[str, Any]:
    """返回复读开关配置界面。"""
    return {
        "key": "repeat",
        "title": "复读",
        "cards": [
            {
                "key": "repeat",
                "title": "复读设置",
                "schemas": [
                    {
                        "field": "enabled",
                        "label": "启用复读",
                        "component": "Switch",
                        "default": DEFAULTS["enabled"],
                        "helpMessage": (
                            "开启后，超级管理员在群内发送的消息会被 Bot 原样复读；"
                            "保留文字、图片、@ 和引用回复，其他消息段（含 @全体）会被忽略。"
                        ),
                    },
                ],
            },
        ],
    }
