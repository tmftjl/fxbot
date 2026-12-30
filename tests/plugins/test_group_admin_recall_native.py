"""群管批量撤回：按成员撤回最近消息或开启定时自动撤回。"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from fxbot.core import (
    Event,
    Message,
    Capability,
    ReplyTarget,
    Capabilities,
    SessionTarget,
    HandlerContext,
    MessageSegment,
)
from fxbot.permission import PermLevel
from fxbot.core.errors import ActionFailed
from fxbot.core.router import _Finished
from fxbot.core.matching import MatchResult
from fxbot.plugins.group_admin import recall


class FakeRecallBot:
    platform = "onebot11"
    bot_id = "100"

    def __init__(self, fail: set[str] | None = None) -> None:
        self.deleted: list[str] = []
        self.sent: list[Message] = []
        self.fail = fail or set()
        self.capabilities = Capabilities().provide(Capability.RECALL, self)

    async def delete_message(self, message_id: str, target: SessionTarget | None = None) -> None:
        if message_id in self.fail:
            raise ActionFailed("消息已过期")
        self.deleted.append(message_id)

    async def send(self, target: SessionTarget, message: Message) -> None:
        self.sent.append(message)


class FakeHistory:
    def __init__(self, items: list[dict]) -> None:
        self.items = items
        self.calls: list[tuple] = []
        self.recalled: list[str] = []

    def recent_messages_by_user(self, *args, **kwargs):
        self.calls.append(("recent", args, kwargs))
        return self.items

    def find_reply(self, *args, **kwargs):
        return None

    def mark_recalled(self, platform: str, bot_id: str, message_id: str) -> None:
        self.recalled.append(message_id)


class FakeAuthorizer:
    def level(self, event: Event) -> PermLevel:
        return PermLevel.ADMIN

    def member_level(self, target: SessionTarget, user_id: str, *, role: str | None = None) -> PermLevel:
        return PermLevel.MEMBER


def make_event(
    text: str,
    *,
    mentions: list[str] | None = None,
    reply: object | None = None,
    timestamp: int = 10_000,
    user_id: str = "300",
    message_id: str = "cmd-1",
) -> Event:
    segments = [MessageSegment.text(text)]
    segments.extend(MessageSegment.mention(user_id) for user_id in mentions or [])
    return Event(
        None,
        message_id,
        "message",
        "onebot11",
        "100",
        user_id,
        "管理员",
        SessionTarget("onebot11", "100", "group", "300"),
        Message(segments),
        reply=reply,
        occurred_at=datetime.fromtimestamp(timestamp, timezone.utc),
    )


def make_context(
    bot: FakeRecallBot,
    event: Event,
    history: FakeHistory,
) -> HandlerContext:
    return HandlerContext(
        bot,
        event,
        MatchResult(event.message.plain_text().strip()),
        app_services=SimpleNamespace(history=history, authorizer=FakeAuthorizer()),
    )


class RecallCommandTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        recall._WATCHES.clear()

    async def run_recall(self, context: HandlerContext) -> None:
        with self.assertRaises(_Finished):
            await recall.handle_bulk_recall(context)

    async def test_time_command_registers_watch_for_future_messages_only(self) -> None:
        bot = FakeRecallBot()
        history = FakeHistory([{"message_id": "m1", "user_id": "42"}])
        event = make_event("#撤回10m", mentions=["42"])
        context = make_context(bot, event, history)
        await self.run_recall(context)
        self.assertEqual(bot.deleted, [])
        self.assertEqual(history.calls, [])
        self.assertEqual(
            recall._WATCHES[("onebot11", "100", "300", "42")],
            (10_000, 10_600),
        )
        self.assertEqual(bot.sent, [])

    async def test_close_watch_for_target_and_whole_group(self) -> None:
        bot = FakeRecallBot()
        history = FakeHistory([])
        recall._WATCHES[("onebot11", "100", "300", "42")] = (10_000, 10_600)
        recall._WATCHES[("onebot11", "100", "300", "43")] = (10_000, 10_600)
        recall._WATCHES[("onebot11", "100", "301", "42")] = (10_000, 10_600)

        context = make_context(bot, make_event("#关闭撤回", mentions=["42"]), history)
        await self.run_recall(context)
        self.assertNotIn(("onebot11", "100", "300", "42"), recall._WATCHES)
        self.assertIn(("onebot11", "100", "300", "43"), recall._WATCHES)
        self.assertIn(("onebot11", "100", "301", "42"), recall._WATCHES)
        self.assertEqual(bot.sent[-1].plain_text(), "已关闭该成员的自动撤回")

        context = make_context(bot, make_event("#关闭撤回"), history)
        await self.run_recall(context)
        self.assertNotIn(("onebot11", "100", "300", "43"), recall._WATCHES)
        self.assertIn(("onebot11", "100", "301", "42"), recall._WATCHES)
        self.assertEqual(bot.sent[-1].plain_text(), "已关闭本群 1 个成员的自动撤回")

        context = make_context(bot, make_event("#关闭撤回"), history)
        await self.run_recall(context)
        self.assertEqual(bot.sent[-1].plain_text(), "当前没有开启自动撤回")

    async def test_watch_recalls_new_messages_until_expiry(self) -> None:
        bot = FakeRecallBot()
        history = FakeHistory([])
        command_event = make_event("#撤回10s", mentions=["42"])
        context = make_context(bot, command_event, history)
        await self.run_recall(context)

        spam = make_event("刷屏", timestamp=10_005, user_id="42", message_id="spam-1")
        spam_context = HandlerContext(
            bot,
            spam,
            MatchResult(""),
            app_services=SimpleNamespace(history=history, authorizer=FakeAuthorizer()),
        )
        self.assertTrue(await recall.matches_watch(spam_context))
        with self.assertRaises(_Finished):
            await recall.handle_watch(spam_context)
        self.assertEqual(bot.deleted, ["spam-1"])
        self.assertEqual(history.recalled, ["spam-1"])

        late = make_event("刷屏", timestamp=10_011, user_id="42", message_id="spam-2")
        self.assertFalse(await recall.matches_watch(HandlerContext(bot, late, MatchResult(""))))
        old = make_event("刷屏", timestamp=9_999, user_id="42", message_id="old")
        self.assertFalse(await recall.matches_watch(HandlerContext(bot, old, MatchResult(""))))
        self.assertEqual(bot.deleted, ["spam-1"])

    async def test_count_command_recalls_latest_messages_excluding_command(self) -> None:
        bot = FakeRecallBot()
        history = FakeHistory(
            [
                {"message_id": "m1", "user_id": "42"},
                {"message_id": "m2", "user_id": "42"},
                {"message_id": "cmd-1", "user_id": "42"},
            ]
        )
        event = make_event("#撤回2", mentions=["42"])
        context = make_context(bot, event, history)
        await self.run_recall(context)
        self.assertEqual(bot.deleted, ["m2", "m1"])
        self.assertEqual(history.calls[0][0], "recent")
        self.assertEqual(history.calls[0][2]["limit"], 3)
        self.assertEqual(bot.sent, [])

    async def test_reply_target_uses_history_author_and_protected_target_rejected(self) -> None:
        bot = FakeRecallBot()
        history = FakeHistory([{"message_id": "m1", "user_id": "42"}])
        event = make_event("#撤回10", reply=ReplyTarget("q1"))
        history.find_reply = Mock(return_value={"user_id": "42", "message_id": "q1"})
        context = make_context(bot, event, history)
        with patch.object(
            context.app_services.authorizer,
            "member_level",
            return_value=PermLevel.ADMIN,
        ):
            await self.run_recall(context)
        self.assertEqual(bot.sent[-1].plain_text(), "你权限太低了，杂口杂口~~")
        bot.deleted.clear()

        event = make_event("#撤回10", mentions=["42"])
        context = make_context(bot, event, history)
        await self.run_recall(context)
        self.assertEqual(bot.deleted, ["m1"])

    async def test_failed_recalls_are_reported(self) -> None:
        bot = FakeRecallBot(fail={"m1"})
        history = FakeHistory([{"message_id": "m1", "user_id": "42"}, {"message_id": "m2", "user_id": "42"}])
        event = make_event("#撤回10", mentions=["42"])
        context = make_context(bot, event, history)
        await self.run_recall(context)
        self.assertEqual(bot.deleted, ["m2"])
        self.assertEqual(bot.sent[-1].plain_text(), "撤回失败 1 条：消息已过期")

    async def test_bot_self_mention_is_not_recall_target(self) -> None:
        bot = FakeRecallBot()
        history = FakeHistory([{"message_id": "m1", "user_id": "100"}])
        event = make_event("#撤回2", mentions=["100"])
        await self.run_recall(make_context(bot, event, history))
        self.assertEqual(history.calls, [])
        self.assertEqual(bot.deleted, [])
        self.assertEqual(bot.sent[-1].plain_text(), "请 @ 目标成员、引用对方的消息，或提供用户 ID")

        qq_bot = FakeRecallBot()
        qq_bot.platform = "qq"
        qq_bot.bot_id = "102445077"
        bot_mention = MessageSegment.mention("BOT_OPENID")
        bot_mention.data["is_bot"] = True
        qq_event = Event(
            None,
            "cmd-1",
            "message",
            "qq",
            "102445077",
            "300",
            "群主",
            SessionTarget("qq", "102445077", "group", "GROUP"),
            Message([MessageSegment.text("#撤回2"), bot_mention]),
            metadata={"qq_data": {"mentions": [{"id": "BOT_OPENID", "is_you": True, "scope": "single"}]}},
        )
        qq_history = FakeHistory([])
        await self.run_recall(make_context(qq_bot, qq_event, qq_history))
        self.assertEqual(qq_history.calls, [])
        self.assertEqual(qq_bot.sent[-1].plain_text(), "请 @ 目标成员、引用对方的消息，或提供用户 ID")

    async def test_already_recalled_qq_message_is_not_failure(self) -> None:
        class AlreadyRecalled(ActionFailed):
            code = 40064010

        bot = FakeRecallBot(fail={"m1"})
        original_delete = bot.delete_message

        async def delete_message(message_id: str, target: SessionTarget | None = None) -> None:
            if message_id == "m1":
                raise AlreadyRecalled("操作失败，消息已被本机器人撤回")
            await original_delete(message_id, target)

        bot.delete_message = delete_message
        history = FakeHistory([{"message_id": "m1", "user_id": "42"}, {"message_id": "m2", "user_id": "42"}])
        event = make_event("#撤回10", mentions=["42"])
        await self.run_recall(make_context(bot, event, history))
        self.assertEqual(bot.deleted, ["m2"])
        self.assertEqual(bot.sent, [])
        self.assertEqual(history.recalled, ["m2", "m1"])

    async def test_missing_target_is_reported(self) -> None:
        bot = FakeRecallBot()
        history = FakeHistory([])
        event = make_event("#撤回10m")
        context = make_context(bot, event, history)
        await self.run_recall(context)
        self.assertEqual(bot.sent[-1].plain_text(), "请 @ 目标成员、引用对方的消息，或提供用户 ID")

    async def test_numeric_target_is_supported(self) -> None:
        bot = FakeRecallBot()
        history = FakeHistory([{"message_id": "m1", "user_id": "123456789"}])
        event = make_event("#撤回2 123456789")
        context = make_context(bot, event, history)
        await self.run_recall(context)
        self.assertEqual(history.calls[0][2]["user_id"], "123456789")
        self.assertEqual(bot.deleted, ["m1"])

    async def test_missing_recall_capability_is_reported(self) -> None:
        bot = FakeRecallBot()
        bot.capabilities = Capabilities()
        history = FakeHistory([{"message_id": "m1", "user_id": "42"}])
        event = make_event("#撤回10", mentions=["42"])
        context = make_context(bot, event, history)
        await self.run_recall(context)
        self.assertEqual(bot.sent[-1].plain_text(), "当前平台不支持撤回消息")
