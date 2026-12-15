"""控制台配置接口的 Provider 密钥脱敏与保存还原。"""

from __future__ import annotations

import unittest
from copy import deepcopy

from fxbot.console.routes import config as config_route


class _FakeManager:
    """只实现配置路由需要的读取接口。"""

    def __init__(self) -> None:
        self.system = {
            "chat": {
                "providers": {
                    "main": {"type": "openai", "api_key": "real-provider-secret"},
                },
                "vendors": {
                    "DeepSeek": {"type": "openai", "base_url": "https://api.deepseek.com", "api_key": "real-vendor-secret"},
                },
                "web": {
                    "services": [
                        {"name": "search", "adapter": "tavily", "api_key": "real-web-secret"},
                    ]
                },
            }
        }

    def get_system(self) -> dict:
        return deepcopy(self.system)

    def get_console_configs(self) -> dict:
        return {"system": self.get_system(), "revisions": {}}


class ConfigSecretTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = _FakeManager()
        self.original = config_route.get_manager
        config_route.get_manager = lambda: self.fake  # type: ignore[assignment]
        self.addCleanup(setattr, config_route, "get_manager", self.original)

    def test_console_config_masks_provider_and_web_keys(self) -> None:
        masked = config_route._mask_chat_secrets(self.fake.get_console_configs())
        chat = masked["system"]["chat"]
        self.assertEqual(chat["providers"]["main"]["api_key"], config_route.MASKED_SECRET)
        self.assertEqual(chat["vendors"]["DeepSeek"]["api_key"], config_route.MASKED_SECRET)
        self.assertEqual(chat["web"]["services"][0]["api_key"], config_route.MASKED_SECRET)
        # 读取结果不影响真实配置对象。
        self.assertEqual(
            self.fake.system["chat"]["providers"]["main"]["api_key"], "real-provider-secret"
        )

    def test_save_restores_masked_and_empty_provider_keys(self) -> None:
        payload = {"system": deepcopy(self.fake.system)}
        chat = payload["system"]["chat"]
        chat["providers"]["main"]["api_key"] = config_route.MASKED_SECRET
        chat["vendors"]["DeepSeek"]["api_key"] = config_route.MASKED_SECRET
        chat["web"]["services"][0]["api_key"] = ""
        config_route._restore_chat_secrets(payload)
        self.assertEqual(chat["providers"]["main"]["api_key"], "real-provider-secret")
        self.assertEqual(chat["vendors"]["DeepSeek"]["api_key"], "real-vendor-secret")
        self.assertEqual(chat["web"]["services"][0]["api_key"], "real-web-secret")

    def test_save_keeps_new_provider_key(self) -> None:
        payload = {"system": deepcopy(self.fake.system)}
        chat = payload["system"]["chat"]
        chat["providers"]["main"]["api_key"] = "new-secret"
        chat["vendors"]["DeepSeek"]["api_key"] = "new-vendor-secret"
        config_route._restore_chat_secrets(payload)
        self.assertEqual(chat["providers"]["main"]["api_key"], "new-secret")
        self.assertEqual(chat["vendors"]["DeepSeek"]["api_key"], "new-vendor-secret")


if __name__ == "__main__":
    unittest.main()
