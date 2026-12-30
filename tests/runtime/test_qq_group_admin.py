"""QQ 官方群管：操作者角色取事件字段，目标角色交给平台判定。"""

from __future__ import annotations

import json
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import Mock, AsyncMock

from fxbot.core import Event, Capability, Capabilities, SessionTarget, HandlerContext
from fxbot.core.matching import MatchResult
from tests.runtime.test_qq import APP_ID, payload
from fxbot.core.application import Application
from fxbot.platforms.qq.codec import parse_event
from fxbot.platforms.qq.client import QQClient
from fxbot.permission.authorization import Authorizer
from fxbot.plugins.group_admin.service import GroupAdminService
from fxbot.plugins.group_admin.join_verify import JoinVerification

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
                member_openid = path.rsplit("/", 1)[-1]
                return {"member_openid": member_openid, "username": "成员", "member_role": "member"}
            return {}

        self.bot = QQClient(APP_ID, SimpleNamespace(request=request))
        self.app.register(self.bot, close=AsyncMock())
        configuration, storage = Mock(), Mock()
        storage.load.return_value = {}
        self.authorizer = Authorizer(configuration, storage)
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

    async def test_kick_uses_event_author_role_without_target_lookup(self) -> None:
        result = await self.service.execute(self.bot, self.event, "kick_member", user_id=TARGET)
        self.assertTrue(result.success)
        self.assertEqual(self.member_lookups(), [])
        paths = [path for _, path in self.calls]
        self.assertTrue(any(path.endswith("/bot_state") for path in paths))
        self.assertTrue(any(path.endswith("/batch_remove_members") for path in paths))

    async def test_mute_uses_event_author_role_without_target_lookup(self) -> None:
        result = await self.service.execute(self.bot, self.event, "mute_member", user_id=TARGET, duration=60)
        self.assertTrue(result.success)
        self.assertEqual(self.member_lookups(), [])
        paths = [path for _, path in self.calls]
        self.assertTrue(any(path.endswith("/restrict_chat_setting") for path in paths))

    async def test_automatic_mute_skips_target_lookup(self) -> None:
        result = await self.service.automatic(self.bot, self.event.target, TARGET, "mute", duration=60)
        self.assertTrue(result)
        self.assertEqual(self.member_lookups(), [])
        paths = [path for _, path in self.calls]
        self.assertTrue(any(path.endswith("/bot_state") for path in paths))
        self.assertTrue(any(path.endswith("/restrict_chat_setting") for path in paths))

    async def test_automatic_uses_provided_role_without_lookup(self) -> None:
        result = await self.service.automatic(
            self.bot, self.event.target, TARGET, "mute", duration=60, role="member"
        )
        self.assertTrue(result)
        self.assertEqual(self.member_lookups(), [])
        self.calls.clear()
        rejected = await self.service.automatic(
            self.bot, self.event.target, TARGET, "mute", duration=60, role="admin"
        )
        self.assertFalse(rejected)
        self.assertEqual(self.member_lookups(), [])
        self.assertFalse(any(path.endswith("/restrict_chat_setting") for _, path in self.calls))

    async def test_join_verification_skips_qq_member_lookup(self) -> None:
        bot_id = "JOIN_APPID"
        verifier = JoinVerification(self.service)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        verifier.path = Path(directory.name) / "verify.json"
        verifier.path.write_text(json.dumps({"GROUP": {"enabled": True}}), encoding="utf-8")

        calls: list[str] = []

        class RoleProvider:
            async def member_role(self, group_id: str, user_id: str) -> str:
                calls.append(user_id)
                if user_id == bot_id:
                    return "admin"
                raise AssertionError("QQ 入群验证不应查询新成员角色")

        class FakeBot:
            platform = "qq"
            capabilities = (
                Capabilities()
                .provide(Capability.GROUP_ROLE, RoleProvider())
                .provide(Capability.MEMBER_MODERATION, SimpleNamespace())
            )

            def __init__(self) -> None:
                self.bot_id = bot_id
                self.send = AsyncMock(return_value={"message_id": "challenge"})

        bot = FakeBot()
        self.app.register(bot, close=AsyncMock())
        event = Event(
            None,
            None,
            "member_joined",
            "qq",
            bot_id,
            TARGET,
            "",
            SessionTarget("qq", bot_id, "group", "GROUP"),
        )
        context = HandlerContext(bot, event, MatchResult(""))
        await verifier.joined(context)
        self.assertEqual(calls, [bot_id])
        self.assertEqual(bot.send.await_count, 1)
        sent = bot.send.await_args.args[1]
        self.assertTrue(any(segment.type == "image" for segment in sent.segments))

    async def test_protected_target_is_rejected_without_member_lookup(self) -> None:
        self.authorizer.configuration.get_system.return_value = {
            "system": {"superusers": [f"qq:{APP_ID}:private:{TARGET}"], "bot_admins": []}
        }
        result = await self.service.execute(self.bot, self.event, "kick_member", user_id=TARGET)
        self.assertFalse(result.success)
        self.assertEqual(result.message, "你权限太低了，杂口杂口~~")
        self.assertEqual(self.member_lookups(), [])
