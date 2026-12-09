"""QQ 官方群管：操作者角色取事件字段，目标角色交给平台判定。"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock

from tests.runtime.test_qq import APP_ID, payload
from fxbot.core.application import Application
from fxbot.platforms.qq.codec import parse_event
from fxbot.platforms.qq.client import QQClient
from fxbot.plugins.group_admin.service import GroupAdminService

TARGET = "TARGET_OPENID"


class QQGroupAdminRoleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.app = Application()
        await self.app.start()
        self.addAsyncCleanup(self.app.stop)
        self.calls: list[tuple[str, str]] = []

        async def request(method, path, **kwargs):
            self.calls.append((method, path))
            if path.endswith("/bot_state"):
                return {"member_role": "admin"}
            if path.endswith("/restrict_chat_setting"):
                return {"members": []} if method == "GET" else {}
            if path.endswith("/batch_remove_members"):
                return {"remove_members_result": "success"}
            if "/members/" in path:
                raise AssertionError("不应查询成员信息接口")
            return {}

        self.bot = QQClient(APP_ID, SimpleNamespace(request=request))
        self.app.register(self.bot, close=AsyncMock())
        self.authorizer = Mock()
        self.authorizer.check = AsyncMock(return_value=True)
        self.authorizer.check_target = AsyncMock(return_value=True)
        self.authorizer.configuration.get_system.return_value = {"system": {"superusers": [], "bot_admins": []}}
        self.service = GroupAdminService(self.app, self.authorizer)
        self.event = self.qq_event("#踢", "admin")

    @staticmethod
    def qq_event(text: str, role: str):
        source = payload("GROUP_MESSAGE_CREATE", content=text)
        source["d"]["author"]["member_role"] = role
        return parse_event(source, bot_id=APP_ID)

    def member_lookups(self) -> list[str]:
        return [path for _, path in self.calls if "/members/" in path]

    async def test_kick_uses_event_author_role_and_skips_member_lookup(self) -> None:
        result = await self.service.execute(self.bot, self.event, "kick_member", user_id=TARGET)
        self.assertTrue(result.success)
        self.assertEqual(self.member_lookups(), [])
        paths = [path for _, path in self.calls]
        self.assertTrue(any(path.endswith("/bot_state") for path in paths))
        self.assertTrue(any(path.endswith("/batch_remove_members") for path in paths))

    async def test_mute_uses_event_author_role_and_skips_member_lookup(self) -> None:
        result = await self.service.execute(self.bot, self.event, "mute_member", user_id=TARGET, duration=60)
        self.assertTrue(result.success)
        self.assertEqual(self.member_lookups(), [])

    async def test_member_author_is_rejected_without_member_lookup(self) -> None:
        event = self.qq_event("#踢", "member")
        result = await self.service.execute(self.bot, event, "kick_member", user_id=TARGET)
        self.assertFalse(result.success)
        self.assertEqual(result.message, "操作者没有群管理权限")
        self.assertEqual(self.member_lookups(), [])

    async def test_protected_target_is_rejected_without_member_lookup(self) -> None:
        self.authorizer.configuration.get_system.return_value = {
            "system": {"superusers": [f"qq:{APP_ID}:private:{TARGET}"], "bot_admins": []}
        }
        result = await self.service.execute(self.bot, self.event, "kick_member", user_id=TARGET)
        self.assertFalse(result.success)
        self.assertEqual(result.message, "该用户受保护，不能执行该操作")
        self.assertEqual(self.member_lookups(), [])
