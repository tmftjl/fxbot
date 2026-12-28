"""Bot 操作台路由：发送、退群、群管理、撤回与 QQ 官方兜底。"""

from __future__ import annotations

import base64
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path

from fxbot.core import Capability, Capabilities, SessionTarget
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

    async def delete_message(self, message_id, target=None):
        self.calls.append(("recall", message_id, target))


class FakeQQBot(FakeBot):
    platform = "qq"
    bot_id = "102445077"

    def __init__(self) -> None:
        super().__init__()
        self.sent: set[str] = set()

    def can_recall(self, message_id):
        return bool(message_id)

    async def delete_message(self, message_id, target=None):
        self.calls.append(("recall", message_id, target))

    async def get_groups(self):
        raise AssertionError("QQ 官方没有群列表接口")


class FakeQQGroupsBot(FakeQQBot):
    async def get_groups(self):
        return [{"group_id": "G1", "group_name": "适配器群名"}]


class FakeFileBot(FakeBot):
    def __init__(self) -> None:
        super().__init__()
        self.capabilities = Capabilities().provide(Capability.FILE, self)
        self.file_calls: list[tuple] = []

    async def send_file(self, target, path, name):
        self.file_calls.append((target, path.read_bytes(), name, path))
        return {"message_id": "file-1"}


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
        groups = await botops.list_groups(
            request_for(bot, self.store, self.history), "onebot11", "100", refresh=True
        )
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

    async def test_qq_recall_without_client_cache_uses_explicit_target(self) -> None:
        bot = FakeQQBot()
        self.history.record_outbound("qq", "102445077", "OPENID", message_id="m1", text="测试")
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
        target = SessionTarget("qq", "102445077", "group", "OPENID")
        self.assertIn(("recall", "m1", target), bot.calls)
        self.assertEqual(self.history.messages("qq", "102445077", "OPENID")[0]["recalled"], 1)

    async def test_qq_incoming_message_can_be_recalled_with_explicit_target(self) -> None:
        from datetime import datetime, timezone

        from fxbot.core import Event, Message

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
        target = SessionTarget("qq", "102445077", "group", "OPENID")
        self.assertIn(("recall", "in-1", target), bot.calls)
        self.assertEqual(self.history.messages("qq", "102445077", "OPENID")[0]["recalled"], 1)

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
        self.assertIn(
            ("recall", result["message_id"], SessionTarget("qq", "102445077", "private", "OPENID-1")), bot.calls
        )
        self.assertEqual(messages[0]["recalled"], 0)
        self.assertEqual(self.history.messages("qq", "102445077", "OPENID-1", kind="private")[0]["recalled"], 1)

    def test_recall_capability_uses_delete_message(self) -> None:
        self.assertTrue(botops._capabilities(FakeBot())["recall"])
        self.assertTrue(botops._capabilities(FakeQQBot())["recall"])

    def test_can_recall_uses_client_capability(self) -> None:
        qq = FakeQQBot()
        self.assertTrue(botops._can_recall(qq, {"message_id": "m1", "recalled": 0}))
        self.assertFalse(botops._can_recall(qq, {"message_id": "", "recalled": 0}))
        self.assertFalse(botops._can_recall(qq, {"message_id": "m1", "recalled": 1}))
        self.assertTrue(botops._can_recall(FakeBot(), {"message_id": "m9", "recalled": 0}))

    async def test_media_proxy_rejects_private_and_invalid_urls(self) -> None:
        from fastapi import HTTPException

        for source in ("http://127.0.0.1/a.png", "http://localhost/a.png", "ftp://example.com/a.png", "file:///etc/passwd"):
            with self.subTest(source=source), self.assertRaises(HTTPException) as raised:
                await botops.proxy_remote_image(url=source)
            self.assertEqual(raised.exception.status_code, 400)

    async def test_unknown_action_is_rejected(self) -> None:
        from fastapi import HTTPException

        with self.assertRaises(HTTPException) as raised:
            await botops.run_action(
                request_for(FakeBot(), self.store, self.history),
                {"platform": "onebot11", "bot_id": "100", "action": "nope", "group_id": "300"},
            )
        self.assertEqual(raised.exception.status_code, 400)

    def test_bot_file_capability_comes_from_platform_capability(self) -> None:
        self.assertFalse(botops._capabilities(FakeBot())["file"])
        self.assertTrue(botops._capabilities(FakeFileBot())["file"])

    async def test_send_file_uses_capability_and_cleans_temp_file(self) -> None:
        bot = FakeFileBot()
        result = await botops.send_message(
            request_for(bot, self.store, self.history),
            {
                "platform": "onebot11",
                "bot_id": "100",
                "target_type": "group",
                "target_id": "300",
                "files": [{"data": base64.b64encode(b"hello").decode(), "name": "a.txt"}],
            },
        )
        self.assertEqual(result, {"ok": True, "message_id": "file-1"})
        target, content, name, path = bot.file_calls[0]
        self.assertEqual(target, SessionTarget("onebot11", "100", "group", "300"))
        self.assertEqual(content, b"hello")
        self.assertEqual(name, "a.txt")
        self.assertFalse(path.exists())

    async def test_send_file_requires_capability(self) -> None:
        from fastapi import HTTPException

        with self.assertRaises(HTTPException) as raised:
            await botops.send_message(
                request_for(FakeBot(), self.store, self.history),
                {
                    "platform": "onebot11",
                    "bot_id": "100",
                    "target_type": "group",
                    "target_id": "300",
                    "files": [{"data": base64.b64encode(b"x").decode(), "name": "a.txt"}],
                },
            )
        self.assertEqual(raised.exception.status_code, 409)

    async def test_send_file_validates_names_count_and_base64(self) -> None:
        from fastapi import HTTPException

        request = request_for(FakeFileBot(), self.store, self.history)
        base = {"platform": "onebot11", "bot_id": "100", "target_type": "group", "target_id": "300"}
        cases = (
            {"files": [{"data": base64.b64encode(b"x").decode(), "name": "../a.txt"}]},
            {"files": [{"data": base64.b64encode(b"x").decode(), "name": "a/b.txt"}]},
            {"files": [{"data": base64.b64encode(b"x").decode(), "name": ""}]},
            {"files": [{"data": "not base64!?", "name": "a.txt"}]},
            {"files": [
                {"data": base64.b64encode(b"a").decode(), "name": "a.txt"},
                {"data": base64.b64encode(b"b").decode(), "name": "b.txt"},
            ]},
            {"files": [{"data": base64.b64encode(b"x").decode(), "name": "a.txt"}], "text": "混发"},
        )
        for payload in cases:
            with self.subTest(payload=payload), self.assertRaises(HTTPException) as raised:
                await botops.send_message(request, {**base, **payload})
            self.assertEqual(raised.exception.status_code, 400)

    def test_send_file_size_limit_is_enforced_by_decoder(self) -> None:
        from fastapi import HTTPException

        data = base64.b64encode(b"12345").decode()
        with self.assertRaises(HTTPException) as raised:
            botops._decode_upload_files([{"data": data, "name": "a.bin"}], 1, 4, "文件")
        self.assertEqual(raised.exception.status_code, 400)

    async def test_list_messages_paging_semantics_and_segments(self) -> None:
        from fastapi import HTTPException

        bot = FakeQQBot()
        request = request_for(bot, self.store, self.history)
        for index in range(3):
            self.history.record_outbound(
                "qq", "102445077", "G", message_id=f"m{index}", text=f"第{index}条"
            )
        response = SimpleNamespace(headers={})
        latest = await botops.list_messages(
            request, response, "qq", "102445077", "G", kind="group", limit=2
        )
        self.assertEqual([item["message_id"] for item in latest["items"]], ["m2", "m1"])
        self.assertTrue(latest["has_more"])
        self.assertEqual(latest["next_before"], latest["items"][-1]["id"])
        self.assertEqual(
            [segment["type"] for segment in latest["items"][0]["segments"]], ["text"]
        )
        self.assertTrue(latest["items"][0]["can_recall"])
        self.assertEqual(latest["items"][0]["timestamp"], latest["items"][0]["created_at"])

        older = await botops.list_messages(
            request, response, "qq", "102445077", "G",
            kind="group", limit=2, before_id=latest["next_before"],
        )
        self.assertEqual([item["message_id"] for item in older["items"]], ["m0"])
        self.assertFalse(older["has_more"])
        self.assertIsNone(older["next_before"])

        after = await botops.list_messages(
            request, response, "qq", "102445077", "G", kind="group", limit=1, after_id=older["items"][0]["id"],
        )
        self.assertEqual([item["message_id"] for item in after["items"]], ["m1"])
        self.assertTrue(after["has_more"])
        self.assertIsNone(after["next_before"])

        with self.assertRaises(HTTPException) as raised:
            await botops.list_messages(
                request, response, "qq", "102445077", "G",
                kind="group", limit=1, before_id=1, after_id=2,
            )
        self.assertEqual(raised.exception.status_code, 400)

    def test_legacy_history_is_converted_at_response_boundary(self) -> None:
        item = {
            "id": 7,
            "revision": 7,
            "message_id": "",
            "created_at": 123,
            "direction": "in",
            "text": "旧消息",
            "images": 1,
            "media": [{"type": "image", "src": "local:a.png"}],
            "mentions": [{"user_id": "1", "name": "甲"}],
            "reply": {"message_id": "m0", "text": "被引用"},
            "forward": True,
            "forward_id": "f1",
            "recalled": 0,
        }
        data = botops._client_message(item, None, "tok")
        self.assertEqual(
            [segment["type"] for segment in data["segments"]],
            ["reply", "mention", "text", "image", "forward"],
        )
        self.assertEqual(data["segments"][0]["text"], "被引用")
        self.assertEqual(data["segments"][1], {"type": "mention", "user_id": "1", "name": "甲"})
        self.assertTrue(data["segments"][3]["src"].startswith("/fxbot/botops/media/a.png?token=tok"))
        self.assertEqual(data["segments"][4], {"type": "forward", "id": "f1"})
        self.assertIsNone(data["message_id"])
        self.assertEqual(data["timestamp"], 123)

    def test_new_segments_use_protected_media_urls(self) -> None:
        item = {
            "id": 8,
            "revision": 8,
            "message_id": "m8",
            "created_at": 456,
            "direction": "out",
            "text": "",
            "media": [{"type": "image", "src": "local:a.png"}],
            "segments": [
                {"type": "text", "text": "看图"},
                {"type": "image", "src": "local:a.png"},
            ],
            "recalled": 0,
        }
        data = botops._client_message(item, None, "tok")
        self.assertEqual([segment["type"] for segment in data["segments"]], ["text", "image"])
        self.assertTrue(data["segments"][1]["src"].startswith("/fxbot/botops/media/a.png?token=tok"))
        self.assertEqual(len(data["media"]), 1)

    async def test_sessions_paginate_filter_and_bind_cursor(self) -> None:
        from fastapi import HTTPException

        bot = FakeBot()
        request = request_for(bot, self.store, self.history)
        self.store.touch_group("onebot11", "100", "300")
        self.store.touch_group("onebot11", "100", "400")
        self.store.touch_target("onebot11", "100", "private", "1", name="小明")
        self.store.set_group_name("onebot11", "100", "300", "测试群")
        self.store.set_pinned("onebot11", "100", "group", "400", True)
        self.history.record_outbound("onebot11", "100", "300", message_id="s1", text="最新消息")

        first = await botops.list_sessions(
            request, "onebot11", "100", kind="all", q="", limit=2, cursor=""
        )
        self.assertEqual(first["total"], 3)
        self.assertEqual(len(first["items"]), 2)
        self.assertTrue(first["has_more"])
        self.assertEqual(first["items"][0]["target_id"], "400")
        self.assertTrue(first["items"][0]["pinned"])
        self.assertIsInstance(first["next_cursor"], str)
        self.assertEqual(first["items"][0]["key"].split(":")[0], "onebot11")

        second = await botops.list_sessions(
            request, "onebot11", "100", kind="all", q="", limit=2, cursor=first["next_cursor"]
        )
        self.assertFalse(second["has_more"])
        self.assertIsNone(second["next_cursor"])
        self.assertEqual(
            {item["target_id"] for item in first["items"] + second["items"]}, {"300", "400", "1"}
        )
        group = next(item for item in first["items"] + second["items"] if item["target_id"] == "300")
        self.assertEqual(group["name"], "测试群")
        self.assertEqual(group["last_preview"], "最新消息")
        self.assertEqual(group["message_count"], 1)

        filtered = await botops.list_sessions(
            request, "onebot11", "100", kind="all", q="测试", limit=30, cursor=""
        )
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["items"][0]["target_id"], "300")

        with self.assertRaises(HTTPException) as raised:
            await botops.list_sessions(
                request, "onebot11", "100", kind="all", q="", limit=2, cursor="broken"
            )
        self.assertEqual(raised.exception.status_code, 409)
        with self.assertRaises(HTTPException) as mismatch:
            await botops.list_sessions(
                request, "onebot11", "100", kind="all", q="测试", limit=2, cursor=first["next_cursor"]
            )
        self.assertEqual(mismatch.exception.status_code, 409)

    async def test_sessions_include_qq_directory_without_activity(self) -> None:
        bot = FakeQQGroupsBot()
        data = await botops.list_sessions(
            request_for(bot, self.store, self.history), "qq", "102445077",
            kind="group", q="", limit=30, cursor="",
        )
        self.assertEqual(data["total"], 1)
        item = data["items"][0]
        self.assertEqual(item["target_id"], "G1")
        self.assertEqual(item["name"], "适配器群名")
        self.assertEqual(item["last_time"], 0)
        self.assertEqual(item["message_count"], 0)
        self.assertEqual(item["avatar"], "")
