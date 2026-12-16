"""服务器运维控制台配置。"""

from __future__ import annotations

from typing import Any

DEFAULTS: dict[str, Any] = {
    "confirmed_commands": [],
    "cc_api_base_url": "https://api.openai.com/v1",
    "cc_api_key": "",
    "cc_api_model": "",
}


def get_ui_schema() -> dict[str, Any]:
    """返回服务器运维配置界面 schema。"""
    return {
        "key": "server_admin",
        "title": "服务器运维",
        "cards": [
            {
                "key": "server_admin",
                "title": "服务器运维",
                "schemas": [
                    {
                        "field": "cc_api_base_url",
                        "label": "API 引擎接口地址",
                        "component": "Input",
                        "default": DEFAULTS["cc_api_base_url"],
                        "helpMessage": "OpenAI 兼容接口地址（如 https://api.deepseek.com/v1），供 cc api 引擎使用。",
                    },
                    {
                        "field": "cc_api_key",
                        "label": "API 引擎密钥",
                        "component": "InputPassword",
                        "default": DEFAULTS["cc_api_key"],
                        "helpMessage": "直连 API 的密钥；本地无需鉴权的服务可留空。",
                    },
                    {
                        "field": "cc_api_model",
                        "label": "API 引擎模型",
                        "component": "Input",
                        "default": DEFAULTS["cc_api_model"],
                        "helpMessage": "cc api 引擎使用的模型名，留空时该引擎不可用。",
                    },
                ],
            }
        ],
    }
