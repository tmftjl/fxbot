"""复读插件的消息裁剪、开关和配置校验回归。"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from fxbot.core import Message, SessionTarget, HandlerContext, MessageSegment
from fxbot.core.types import Event, ReplyTarget
from fxbot.core.matching import MatchResult
from fxbot.plugins.repeat import echo_of, handle_repeat
from fxbot.plugins.repeat.config import validate_config


def make_event(message: Message, reply: ReplyTarget | None = None) -> Event:
    """构造一条群聊超管消息；权限判定不参与本测试。"""
    return Event(
        event_id=None,
        message_id="1",
        event_type="message",
        platform="onebot11",
        bot_id="100",
        user_id="114514",
        user_name="超管",
        target=SessionTarget("onebot11", "100", "group", "200"),
        message=message,
        reply=reply,
        occurred_at=datetime.now(timezone.utc),
    )


class RepeatTests(unittest.IsolatedAsyncioTestCase):
    def test_echo_keeps_text_image_mention_and_reply(self) -> None:
        message = Message(
            [
                MessageSegment.text("测试一下"),
                MessageSegment.mention("100", "小鱼"),
                MessageSegment("reply", {"message_id": "9"}),
                MessageSegment("image", {"url": "https://img.test/a.png", "file": "a.png"}),
                MessageSegment("mention_all"),
                MessageSegment("onebot11:face", {"id": "1"}),
            ]
        )
        echoed = echo_of(make_event(message))
        self.assertIsNotNone(echoed)
        self.assertEqual([segment.type for segment in echoed.segments], ["reply", "text", "mention", "image"])
        self.assertEqual(echoed.segments[0].data["message_id"], "9")
        self.assertEqual(echoed.segments[1].text_value(), "测试一下")
        self.assertEqual(echoed.segments[2].data["user_id"], "100")
        self.assertEqual(echoed.segments[2].data["name"], "小鱼")
        self.assertEqual(echoed.segments[3].data["file"], "https://img.test/a.png")

    def test_echo_falls_back_to_event_reply_for_qq(self) -> None:
        event = make_event(Message.text("收到"), reply=ReplyTarget("77", "114514", "某人"))
        echoed = echo_of(event)
        self.assertIsNotNone(echoed)
        self.assertEqual([segment.type for segment in echoed.segments], ["reply", "text"])
        self.assertEqual(echoed.segments[0].data["message_id"], "77")

    def test_echo_returns_none_without_repeatable_content(self) -> None:
        self.assertIsNone(echo_of(make_event(Message([]))))
        self.assertIsNone(echo_of(make_event(Message([MessageSegment("reply", {"message_id": "9"})]))))

    def test_echo_keeps_mention_only_message(self) -> None:
        echoed = echo_of(make_event(Message([MessageSegment.mention("100")])))
        self.assertIsNotNone(echoed)
        self.assertEqual([segment.type for segment in echoed.segments], ["mention"])

    async def test_handler_sends_when_enabled(self) -> None:
        bot = SimpleNamespace(platform="onebot11", bot_id="100", send=AsyncMock())
        context = HandlerContext(bot, make_event(Message.text("早上好")), MatchResult())
        with patch("fxbot.plugins.repeat.is_enabled", return_value=True):
            await handle_repeat(context)
        bot.send.assert_awaited_once()
        sent = bot.send.await_args.args[1]
        self.assertEqual(sent.plain_text(), "早上好")

    async def test_handler_silent_when_disabled(self) -> None:
        bot = SimpleNamespace(platform="onebot11", bot_id="100", send=AsyncMock())
        context = HandlerContext(bot, make_event(Message.text("早上好")), MatchResult())
        with patch("fxbot.plugins.repeat.is_enabled", return_value=False):
            await handle_repeat(context)
        bot.send.assert_not_awaited()

    def test_config_validation(self) -> None:
        validate_config({"enabled": True})
        validate_config({})
        with self.assertRaises(ValueError):
            validate_config({"enabled": "true"})
        with self.assertRaises(ValueError):
            validate_config({"unknown": True})


if __name__ == "__main__":
    unittest.main()
