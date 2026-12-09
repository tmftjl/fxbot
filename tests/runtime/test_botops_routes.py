"""Bot 操作台路由：发送、退群、群管理、撤回与 QQ 官方兜底。"""

from __future__ import annotations

import base64
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path

from fxbot.core.types import UnsupportedCapability
from fxbot.core.history import HistoryStore
from fxbot.console.routes import botops
from fxbot.runtime.bot_ops import BotOpsStore


class FakeBot:
    platform = "onebot11"
    bot_id = "100"

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    async def send(self, target, message):
        self.calls.append(("send", target, message))
        return {"message_id": "out-1"}

    async def get_groups(self):
        return [{"group_id": 300, "group_name": "测试群"}]

    async def get_members(self, group_id):
        return [{"user_id": "1", "nickname": "甲", "role": "member"}]

    async def leave_group(self, group_id):
        self.calls.append(("leave", group_id))

    async def ban(self, group_id, user_id, duration):
        self.calls.append(("ban", group_id, user_id, duration))

    async def kick(self, group_id, user_id, *, reject_add_request=False):
        self.calls.append(("kick", group_id, user_id, reject_add_request))

    async def set_whole_ban(self, group_id, *, enabled):
        self.calls.append(("whole_ban", group_id, enabled))

    async def delete_message(self, message_id):
        self.calls.append(("recall", message_id))


class FakeQQBot(FakeBot):
    platform = "qq"
    bot_id = "102445077"

    def __init__(self) -> None:
        super().__init__()
        self.sent: set[str] = set()

    def can_recall(self, message_id):
        return message_id in self.sent

    async def delete_message(self, message_id):
        if message_id not in self.sent:
            raise UnsupportedCapability("只有本客户端发送的消息")
        self.calls.append(("recall", message_id))

    async def get_groups(self):
        raise AssertionError("QQ 官方没有群列表接口")


class FakeQQGroupsBot(FakeQQBot):
    async def get_groups(self):
        return [{"group_id": "G1", "group_name": "适配器群名"}]


class FakeNamedBot(FakeBot):
    async def call(self, action, **params):
        if action == "get_login_info":
            return {"user_id": "100", "nickname": "测试机器人"}
        raise AssertionError(action)


def request_for(bot: FakeBot, store: BotOpsStore, history: HistoryStore) -> SimpleNamespace:
    services = SimpleNamespace(
        application=SimpleNamespace(bots=(bot,)),
        bot_ops=store,
        history=history,
    )
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(services=services)))


class BotOpsRouteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = BotOpsStore(Path(directory.name) / "bot_ops.db")
        self.history = HistoryStore(Path(directory.name) / "history.db")

    async def _record_sent(self, bot: FakeBot) -> None:
        call = next(item for item in reversed(bot.calls) if item[0] == "send")
        await self.history.record_send(bot, call[1], call[2], {"message_id": "out-1"})

    async def test_bot_list_includes_own_nickname(self) -> None:
        request = request_for(FakeNamedBot(), self.store, self.history)
        data = await botops.list_bots(request)
        self.assertEqual(data["bots"][0]["name"], "测试机器人")

    async def test_send_records_outbound_message(self) -> None:
        bot = FakeBot()
        request = request_for(bot, self.store, self.history)
        result = await botops.send_message(
            request,
            {
                "platform": "onebot11",
                "bot_id": "100",
                "target_type": "group",
                "target_id": "300",
                "text": "hello",
            },
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["message_id"], "out-1")
        self.assertEqual(bot.calls[0][0], "send")
        await self._record_sent(bot)
        messages = self.history.messages("onebot11", "100", "300")
        self.assertEqual(messages[0]["text"], "hello")
        self.assertEqual(messages[0]["user_name"], "控制台")

    async def test_send_supports_video_and_voice(self) -> None:
        bot = FakeBot()
        video = base64.b64encode(b"\x00\x00\x00\x18ftypmp42").decode()
        voice = base64.b64encode(b"OggS\x00\x02").decode()
        result = await botops.send_message(
            request_for(bot, self.store, self.history),
            {
                "platform": "onebot11",
                "bot_id": "100",
                "target_type": "group",
                "target_id": "300",
                "videos": [{"data": video, "name": "a.mp4"}],
                "voices": [{"data": voice, "name": "a.ogg"}],
            },
        )
        self.assertTrue(result["ok"])
        segments = bot.calls[0][2].segments
        self.assertEqual([segment.type for segment in segments], ["video", "voice"])
        await self._record_sent(bot)
        media = self.history.messages("onebot11", "100", "300")[0]["media"]
        self.assertEqual([item["type"] for item in media], ["video", "voice"])

    async def test_send_supports_mentions_and_reply(self) -> None:
        bot = FakeBot()
        result = await botops.send_message(
            request_for(bot, self.store, self.history),
            {
                "platform": "onebot11",
                "bot_id": "100",
                "target_type": "group",
                "target_id": "300",
                "text": "看这个",
                "mentions": [{"user_id": "42", "name": "小明"}],
                "reply_to": "m0",
            },
        )
        self.assertTrue(result["ok"])
        segments = bot.calls[0][2].segments
        self.assertEqual([segment.type for segment in segments], ["reply", "mention", "text"])
        self.assertEqual(segments[0].data["message_id"], "m0")
        self.assertEqual(segments[1].data["user_id"], "42")
        await self._record_sent(bot)
        item = self.history.messages("onebot11", "100", "300")[0]
        self.assertEqual(item["text"], "@小明 看这个")
        self.assertEqual(item["mentions"], [{"user_id": "42", "name": "小明"}])
        self.assertEqual(item["reply"], {"message_id": "m0"})

    async def test_changes_reads_core_history(self) -> None:
        bot = FakeBot()
        self.history.record_outbound("onebot11", "100", "300", message_id="c1", text="hi")
        data = await botops.message_changes(
            request_for(bot, self.store, self.history), "onebot11", "100", "300", cursor=0,
        )
        self.assertEqual([item["message_id"] for item in data["items"]], ["c1"])
        self.assertEqual(data["cursor"], data["items"][0]["revision"])

    async def test_pin_route_persists_and_returns_state(self) -> None:
        bot = FakeBot()
        result = await botops.set_pinned(
            request_for(bot, self.store, self.history),
            {
                "platform": "onebot11",
                "bot_id": "100",
                "target_type": "group",
                "target_id": "300",
                "pinned": True,
            },
        )
        self.assertEqual(result, {"ok": True, "pinned": True})
        groups = self.store.groups("onebot11", "100")
        self.assertEqual(groups[0]["group_id"], "300")
        self.assertTrue(groups[0]["pinned"])

    async def test_qq_group_list_reads_adapter_without_writing(self) -> None:
        bot = FakeQQGroupsBot()
        self.store.touch_group("qq", "102445077", "G1")
        self.store.set_pinned("qq", "102445077", "group", "G1", True)
        self.store.touch_group("qq", "102445077", "G2")
        result = await botops.list_groups(request_for(bot, self.store, self.history), "qq", "102445077")
        self.assertEqual([item["group_id"] for item in result["groups"]], ["G1"])
        self.assertEqual(result["groups"][0]["name"], "适配器群名")
        self.assertTrue(result["groups"][0]["pinned"])
        recorded = {item["group_id"]: item for item in self.store.groups("qq", "102445077")}
        self.assertEqual(set(recorded), {"G1", "G2"})
        self.assertEqual(recorded["G1"]["name"], "")

    async def test_group_list_merges_live_list(self) -> None:
        bot = FakeBot()
        groups = await botops.list_groups(request_for(bot, self.store, self.history), "onebot11", "100")
        self.assertEqual(groups["groups"][0]["group_id"], "300")
        self.assertEqual(groups["groups"][0]["name"], "测试群")
        self.assertEqual(self.store.groups("onebot11", "100")[0]["name"], "测试群")

    async def test_leave_removes_group_record(self) -> None:
        bot = FakeBot()
        self.store.touch_group("onebot11", "100", "300")
        await botops.run_action(
            request_for(bot, self.store, self.history),
            {"platform": "onebot11", "bot_id": "100", "action": "leave", "group_id": "300"},
        )
        self.assertIn(("leave", "300"), bot.calls)
        self.assertEqual(self.store.groups("onebot11", "100"), [])

    async def test_group_actions_are_forwarded(self) -> None:
        bot = FakeBot()
        request = request_for(bot, self.store, self.history)
        base = {"platform": "onebot11", "bot_id": "100", "group_id": "300"}
        await botops.run_action(request, {**base, "action": "ban", "user_id": "1", "duration": 600})
        await botops.run_action(request, {**base, "action": "kick", "user_id": "1", "reject": True})
        await botops.run_action(request, {**base, "action": "whole_ban", "enabled": True})
        self.assertIn(("ban", "300", "1", 600), bot.calls)
        self.assertIn(("kick", "300", "1", True), bot.calls)
        self.assertIn(("whole_ban", "300", True), bot.calls)

    async def test_qq_recall_without_client_cache_is_rejected(self) -> None:
        from fastapi import HTTPException

        bot = FakeQQBot()
        self.history.record_outbound("qq", "102445077", "OPENID", message_id="m1", text="测试")
        with self.assertRaises(HTTPException) as raised:
            await botops.run_action(
                request_for(bot, self.store, self.history),
                {
                    "platform": "qq",
                    "bot_id": "102445077",
                    "action": "recall",
                    "group_id": "OPENID",
                    "message_id": "m1",
                },
            )
        self.assertEqual(raised.exception.status_code, 409)
        self.assertEqual(self.history.messages("qq", "102445077", "OPENID")[0]["recalled"], 0)

    async def test_qq_incoming_message_cannot_be_recalled(self) -> None:
        from datetime import datetime, timezone

        from fastapi import HTTPException

        from fxbot.core import Event, Message, SessionTarget

        bot = FakeQQBot()
        self.history._record(
            Event(
                None,
                "in-1",
                "message",
                "qq",
                "102445077",
                "USER",
                "别人",
                SessionTarget("qq", "102445077", "group", "OPENID"),
                Message.text("hi"),
                occurred_at=datetime.now(timezone.utc),
            )
        )
        with self.assertRaises(HTTPException) as raised:
            await botops.run_action(
                request_for(bot, self.store, self.history),
                {
                    "platform": "qq",
                    "bot_id": "102445077",
                    "action": "recall",
                    "group_id": "OPENID",
                    "message_id": "in-1",
                },
            )
        self.assertEqual(raised.exception.status_code, 409)
        self.assertNotIn(("recall", "in-1"), bot.calls)
        self.assertEqual(self.history.messages("qq", "102445077", "OPENID")[0]["recalled"], 0)

    async def test_private_send_and_recall_use_private_route(self) -> None:
        bot = FakeQQBot()
        request = request_for(bot, self.store, self.history)
        result = await botops.send_message(
            request,
            {
                "platform": "qq",
                "bot_id": "102445077",
                "target_type": "private",
                "target_id": "OPENID-1",
                "text": "hello",
            },
        )
        self.assertTrue(result["ok"])
        await self._record_sent(bot)
        messages = self.history.messages("qq", "102445077", "OPENID-1", kind="private")
        self.assertEqual(messages[0]["text"], "hello")
        bot.sent.add(result["message_id"])
        await botops.run_action(
            request,
            {
                "platform": "qq",
                "bot_id": "102445077",
                "action": "recall",
                "target_type": "private",
                "target_id": "OPENID-1",
                "message_id": result["message_id"],
            },
        )
        self.assertIn(("recall", result["message_id"]), bot.calls)
        self.assertEqual(messages[0]["recalled"], 0)
        self.assertEqual(self.history.messages("qq", "102445077", "OPENID-1", kind="private")[0]["recalled"], 1)

    def test_recall_capability_uses_delete_message(self) -> None:
        self.assertTrue(botops._capabilities(FakeBot())["recall"])
        self.assertTrue(botops._capabilities(FakeQQBot())["recall"])

    def test_can_recall_uses_client_cache(self) -> None:
        qq = FakeQQBot()
        qq.sent.add("m1")
        self.assertTrue(botops._can_recall(qq, {"message_id": "m1", "recalled": 0}))
        self.assertFalse(botops._can_recall(qq, {"message_id": "m2", "recalled": 0}))
        self.assertFalse(botops._can_recall(qq, {"message_id": "m1", "recalled": 1}))
        self.assertTrue(botops._can_recall(FakeBot(), {"message_id": "m9", "recalled": 0}))

    def test_media_proxy_rejects_private_and_invalid_urls(self) -> None:
        from fastapi import HTTPException

        for source in ("http://127.0.0.1/a.png", "http://localhost/a.png", "ftp://example.com/a.png", "file:///etc/passwd"):
            with self.subTest(source=source), self.assertRaises(HTTPException) as raised:
                botops._public_url(source)
            self.assertEqual(raised.exception.status_code, 400)

    async def test_unknown_action_is_rejected(self) -> None:
        from fastapi import HTTPException

        with self.assertRaises(HTTPException) as raised:
            await botops.run_action(
                request_for(FakeBot(), self.store, self.history),
                {"platform": "onebot11", "bot_id": "100", "action": "nope", "group_id": "300"},
            )
        self.assertEqual(raised.exception.status_code, 400)
