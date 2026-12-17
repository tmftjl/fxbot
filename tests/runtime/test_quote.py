"""所有引用入口共用的身份、缓存、历史和转发行为。"""

from __future__ import annotations

import gc
import asyncio
import weakref
import tempfile
import unittest
import threading
from types import SimpleNamespace
from pathlib import Path
from dataclasses import replace
from unittest.mock import Mock, AsyncMock, patch

from fxbot.core import Event, Message, ReplyTarget, QuotedMessage, SessionTarget, MessageSegment
from fxbot.core.quote import (
    quote_text,
    forward_nodes,
    quoted_images,
    resolve_quote,
    reply_message_id,
    mark_quote_failed,
)
from fxbot.core.errors import ActionFailed
from fxbot.utils.cache import cache
from fxbot.core.capabilities import Capability, Capabilities


class QuoteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.bot = SimpleNamespace(platform="onebot11", bot_id="quote-test", capabilities=Capabilities())
        self.event = Event(
            None,
            "current",
            "message",
            "onebot11",
            "quote-test",
            "user",
            "用户",
            SessionTarget("onebot11", "quote-test", "group", "group"),
            reply=ReplyTarget("original"),
        )
        self.quote = QuotedMessage("original", "author", "作者", Message.text("引用原文"))
        self.bot.get_reply = AsyncMock(return_value=self.quote)
        self.bot.resolve_media = AsyncMock(side_effect=lambda part: part.data["file"])
        self.bot.capabilities = self.bot.capabilities.provide(Capability.REPLY, self.bot).provide(
            Capability.MEDIA, self.bot
        )
        self.addCleanup(cache.clear_prefix, ("quote_reply",))
        self.addCleanup(cache.clear_prefix, ("quote_forward",))

    def local(self, item):
        history = SimpleNamespace(find_reply=Mock(return_value=item))
        self.bot.capabilities = self.bot.capabilities.provide(Capability.LOCAL_QUOTES, history)
        return history

    async def test_success_cached_for_sixty_seconds_and_copies_are_independent(self):
        with patch("fxbot.utils.cache.time.monotonic", return_value=10):
            first = await resolve_quote(self.bot, self.event)
            first.message.segments.clear()
        with patch("fxbot.utils.cache.time.monotonic", return_value=69):
            second = await resolve_quote(self.bot, self.event)
            self.assertEqual(quote_text(second), "引用原文")
            self.bot.get_reply.assert_awaited_once()
        with patch("fxbot.utils.cache.time.monotonic", return_value=70):
            await resolve_quote(self.bot, self.event)
            self.assertEqual(self.bot.get_reply.await_count, 2)

    async def test_resource_failure_and_absent_result_are_not_cached(self):
        self.bot.get_reply.side_effect = [ActionFailed("不可读取"), None, self.quote]
        self.assertIsNone(await resolve_quote(self.bot, self.event))
        self.assertIsNone(await resolve_quote(self.bot, replace(self.event, metadata={})))
        self.assertEqual(await resolve_quote(self.bot, replace(self.event, metadata={})), self.quote)
        self.assertEqual(self.bot.get_reply.await_count, 3)

    async def test_same_event_does_not_retry_failed_lookup(self):
        self.bot.get_reply.side_effect = ActionFailed("不可读取")
        self.assertIsNone(await resolve_quote(self.bot, self.event))
        self.assertIsNone(await resolve_quote(self.bot, self.event))
        self.bot.get_reply.assert_awaited_once()

    async def test_no_reply_capability_returns_none(self):
        self.bot.capabilities = Capabilities()
        self.assertIsNone(await resolve_quote(self.bot, self.event))

    async def test_protocol_errors_stop_lookup_and_internal_errors_propagate(self):
        self.bot.get_reply.side_effect = ValueError("会话不匹配")
        self.assertIsNone(await resolve_quote(self.bot, self.event))
        self.bot.get_reply.side_effect = RuntimeError("内部错误")
        with self.assertRaisesRegex(RuntimeError, "内部错误"):
            await resolve_quote(self.bot, replace(self.event, metadata={}))

    async def test_local_history_is_shared_and_scoped_without_platform_query(self):
        history = self.local(
            {
                "message_id": "original",
                "user_id": "author",
                "user_name": "作者",
                "segments": [{"type": "text", "text": "本地原文"}],
            }
        )
        self.bot.capabilities = Capabilities().provide(Capability.LOCAL_QUOTES, history)
        quote = await resolve_quote(self.bot, self.event)
        self.assertEqual(quote_text(quote), "本地原文")
        history.find_reply.assert_called_once_with(("onebot11", "quote-test", "group", "group"), "original", "")
        self.bot.get_reply.assert_not_awaited()

    async def test_new_local_record_takes_precedence_over_platform_cache(self):
        await resolve_quote(self.bot, self.event)
        self.local({"message_id": "original", "text": "刚写入的记录"})
        self.assertEqual(quote_text(await resolve_quote(self.bot, self.event)), "刚写入的记录")
        self.bot.get_reply.assert_awaited_once()

    async def test_reply_segment_and_original_message_are_supported(self):
        event = replace(self.event, reply=None, original_message=Message([MessageSegment.reply("segment-id")]))
        self.assertEqual(reply_message_id(event), "segment-id")
        await resolve_quote(self.bot, event)
        self.assertEqual(self.bot.get_reply.await_args.args[0].reply.message_id, "segment-id")
        self.assertEqual(reply_message_id(self.event), "original")

    async def test_connection_and_conversation_caches_are_isolated(self):
        await resolve_quote(self.bot, self.event)
        other = replace(self.event, target=SessionTarget("onebot11", "quote-test", "group", "other"))
        await resolve_quote(self.bot, other)
        self.assertEqual(self.bot.get_reply.await_count, 2)
        bot = SimpleNamespace(
            platform=self.bot.platform, bot_id=self.bot.bot_id, get_reply=AsyncMock(return_value=self.quote)
        )
        bot.capabilities = Capabilities().provide(Capability.REPLY, bot)
        await resolve_quote(bot, self.event)
        bot.get_reply.assert_awaited_once()
        with self.assertRaises(ValueError):
            await resolve_quote(SimpleNamespace(platform="qq", bot_id="other"), self.event)

    async def test_qq_index_is_resolved_to_real_id_or_left_unusable_for_actions(self):
        self.bot.platform = "qq"
        event = replace(
            self.event,
            platform="qq",
            target=SessionTarget("qq", "quote-test", "group", "group"),
            reply=ReplyTarget("IDX"),
            metadata={"qq_reply_index": "IDX"},
        )
        self.bot.get_reply.return_value = replace(self.quote, message_id="IDX")
        self.assertEqual((await resolve_quote(self.bot, event)).message_id, "")
        history = self.local({"message_id": "real-id", "text": "本地消息"})
        self.assertEqual((await resolve_quote(self.bot, event)).message_id, "real-id")
        self.assertEqual(history.find_reply.call_args.args[-1], "IDX")

    async def test_local_forward_text_and_images_work_without_forward_capability(self):
        self.local(
            {
                "message_id": "original",
                "segments": [
                    {
                        "type": "forward",
                        "authors": ["甲"],
                        "user_ids": ["a"],
                        "items": [
                            [
                                {"type": "text", "text": "转发正文"},
                                {"type": "image", "src": "https://image.example/a.jpg"},
                                {
                                    "type": "forward",
                                    "authors": ["乙"],
                                    "items": [[{"type": "text", "text": "内层正文"}]],
                                },
                            ]
                        ],
                    }
                ],
            }
        )
        quote = await resolve_quote(self.bot, self.event)
        self.assertIn("甲：转发正文", quote_text(quote))
        self.assertIn("乙：内层正文", quote_text(quote))
        self.assertEqual(await quoted_images(self.bot, quote), ["https://image.example/a.jpg"])
        self.assertEqual(quote.message_id, "original")
        self.bot.get_reply.assert_not_awaited()

    async def test_platform_forward_is_cached_and_cycles_are_bounded(self):
        self.bot.capabilities = self.bot.capabilities.provide(Capability.FORWARD, self.bot)
        self.bot.get_forward_messages = AsyncMock(
            return_value=[
                {
                    "name": "甲",
                    "user_id": "a",
                    "segments": [
                        {"type": "text", "data": {"text": "平台转发正文"}},
                        {"type": "forward", "data": {"id": "cycle"}},
                    ],
                }
            ]
        )
        self.bot.get_reply.return_value = replace(
            self.quote, message=Message([MessageSegment("forward", {"id": "cycle"})])
        )
        quote = await resolve_quote(self.bot, self.event)
        self.assertIn("平台转发正文", quote_text(quote))
        self.assertIn("展开限制", quote_text(quote))
        await resolve_quote(self.bot, self.event)
        self.bot.get_reply.assert_awaited_once()
        self.bot.get_forward_messages.assert_awaited_once()

    async def test_forward_tool_reads_local_quoted_nodes_without_platform_support(self):
        from fxbot.chat.tools import ToolContext, ToolRuntime
        from fxbot.chat.tools.forward import view_forward_message_tool

        self.local(
            {
                "message_id": "original",
                "segments": [
                    {
                        "type": "forward",
                        "authors": ["甲"],
                        "items": [
                            [
                                {"type": "text", "text": "第一层"},
                                {"type": "forward", "authors": ["乙"], "items": [[{"type": "text", "text": "第二层"}]]},
                            ]
                        ],
                    }
                ],
            }
        )
        runtime = ToolRuntime(bot=self.bot, event=self.event)
        text = await view_forward_message_tool(ToolContext(), runtime, msg_id="original")
        self.assertIn("第一层", text)
        nested = await view_forward_message_tool(ToolContext(), runtime, msg_id="original", path=[0])
        self.assertIn("乙", nested)
        self.assertIn("第二层", nested)
        self.bot.get_reply.assert_not_awaited()

    async def test_cc_control_command_does_not_read_quote(self):
        from fxbot.plugins import server_admin

        context = SimpleNamespace(
            bot=self.bot, event=self.event, match=SimpleNamespace(groups=("status",)), send=AsyncMock()
        )
        with patch.object(server_admin.cc_manager, "status", return_value="状态"):
            await server_admin._handle_cc(context)
        self.bot.get_reply.assert_not_awaited()
        context.send.assert_awaited_once_with("状态")

    async def test_cc_receives_quote_text_and_quote_images(self):
        from fxbot.plugins import server_admin

        self.bot.get_reply.return_value = replace(
            self.quote,
            message=Message(
                [
                    MessageSegment.text("引用任务材料"),
                    MessageSegment.image(b"quoted-image"),
                ]
            ),
        )
        context = SimpleNamespace(
            bot=self.bot, event=self.event, match=SimpleNamespace(groups=("分析一下",)), send=AsyncMock()
        )
        with (
            patch.object(server_admin.cc_manager, "start", AsyncMock(return_value=(False, ""))) as start,
            patch.object(server_admin, "load_images", AsyncMock(return_value=["encoded"])) as images,
            patch("fxbot.chat.message_adapter.max_image_count", return_value=4),
        ):
            await server_admin._handle_cc(context)
        images.assert_awaited_once_with([b"quoted-image"])
        self.assertIn("引用任务材料", start.await_args.args[1])
        self.assertIn("分析一下", start.await_args.args[1])
        self.assertEqual(start.await_args.kwargs["images"], ["encoded"])

    async def test_history_console_and_business_share_forward_record_after_restart(self):
        from fxbot.core.history import HistoryStore
        from fxbot.console.routes import botops
        from fxbot.core.application import Application

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.db"
            history = HistoryStore(path)
            original = replace(
                self.event,
                message_id="original",
                reply=None,
                message=Message(
                    [
                        MessageSegment(
                            "forward",
                            {
                                "messages": [
                                    {
                                        "name": "甲",
                                        "user_id": "a",
                                        "content": Message.text("保存的转发原文"),
                                    }
                                ]
                            },
                        ),
                    ]
                ),
            )
            history._record(original)
            history._record(self.event)
            history = HistoryStore(path)
            app = Application(history=history)
            await app.start()
            try:
                self.bot.send = AsyncMock()
                app.register(self.bot, close=AsyncMock())
                quote = await resolve_quote(self.bot, self.event)
                self.assertIn("保存的转发原文", quote_text(quote))
                items, _, _ = history.page(("onebot11", "quote-test", "group", "group"), 10)
                reply = next(item for item in items if item["message_id"] == "current")
                display = botops._client_message(reply, self.bot, "token")
                self.assertIn("保存的转发原文", str(display["reply"]["segments"]))
                located = history.locate(("onebot11", "quote-test", "group", "group"), "original")
                self.assertIsNotNone(located)
                self.bot.get_reply.assert_not_awaited()
            finally:
                await app.stop()

    async def test_console_forward_route_uses_shared_reader(self):
        from fxbot.console.routes import botops

        self.bot.capabilities = self.bot.capabilities.provide(Capability.FORWARD, self.bot)
        self.bot.get_forward_messages = AsyncMock(
            return_value=[
                {
                    "name": "甲",
                    "segments": [{"type": "text", "data": {"text": "平台转发原文"}}],
                }
            ]
        )
        with patch.object(botops, "_find_bot", return_value=self.bot):
            first = await botops.read_forward(SimpleNamespace(), "onebot11", "quote-test", "forward-id")
            second = await botops.read_forward(SimpleNamespace(), "onebot11", "quote-test", "forward-id")
        self.assertEqual(first, second)
        self.assertIn("平台转发原文", str(first))
        self.bot.get_forward_messages.assert_awaited_once()

    async def test_forward_lookup_uses_capability_only_when_quote_did_not_fail(self):
        from fxbot.chat.tools import ToolError, ToolContext, ToolRuntime
        from fxbot.chat.tools.forward import view_forward_message_tool

        self.bot.get_forward_ids = AsyncMock(return_value=["forward-id"])
        self.bot.get_forward_messages = AsyncMock(return_value=[{"text": "转发正文"}])
        self.bot.capabilities = Capabilities().provide(Capability.FORWARD, self.bot)
        runtime = ToolRuntime(bot=self.bot, event=self.event)
        self.assertIn("转发正文", await view_forward_message_tool(ToolContext(), runtime, msg_id="original"))
        self.bot.get_reply.assert_not_awaited()
        self.bot.get_forward_ids.reset_mock()
        self.bot.capabilities = self.bot.capabilities.provide(Capability.REPLY, self.bot)
        self.bot.get_reply.side_effect = ValueError("引用会话校验失败")
        with self.assertRaisesRegex(ToolError, "引用消息正文不可用"):
            await view_forward_message_tool(ToolContext(), runtime, msg_id="original")
        self.bot.get_forward_ids.assert_not_awaited()

    async def test_malformed_forward_response_keeps_outer_quote(self):
        self.bot.capabilities = self.bot.capabilities.provide(Capability.FORWARD, self.bot)
        self.bot.get_forward_messages = AsyncMock(side_effect=ValueError("转发响应格式无效"))
        self.bot.get_reply.return_value = replace(
            self.quote, message=Message([MessageSegment("forward", {"id": "bad"})])
        )
        quote = await resolve_quote(self.bot, self.event)
        self.assertEqual(quote.message_id, "original")
        self.assertIn("合并转发正文不可用", quote_text(quote))

    async def test_cache_and_failure_marker_do_not_keep_bot_alive(self):
        class Bot:
            platform = "onebot11"
            bot_id = "quote-test"

        bot = Bot()
        bot.get_reply = AsyncMock(return_value=self.quote)
        bot.get_forward_messages = AsyncMock(return_value=[{"text": "正文"}])
        bot.capabilities = Capabilities().provide(Capability.REPLY, bot).provide(Capability.FORWARD, bot)
        reference = weakref.ref(bot)
        await resolve_quote(bot, self.event)
        await forward_nodes(bot, MessageSegment("forward", {"id": "gc-test"}))
        mark_quote_failed(bot, self.event)
        del bot
        gc.collect()
        self.assertIsNone(reference())

    async def test_cc_image_only_quote_keeps_author_without_missing_text_warning(self):
        from fxbot.plugins import server_admin

        self.bot.get_reply.return_value = replace(self.quote, message=Message([MessageSegment.image(b"image")]))
        context = SimpleNamespace(
            bot=self.bot, event=self.event, match=SimpleNamespace(groups=("分析图片",)), send=AsyncMock()
        )
        with (
            patch.object(server_admin.cc_manager, "start", AsyncMock(return_value=(False, ""))) as start,
            patch.object(server_admin, "load_images", AsyncMock(return_value=["encoded"])),
            patch("fxbot.chat.message_adapter.max_image_count", return_value=4),
        ):
            await server_admin._handle_cc(context)
        prompt = start.await_args.args[1]
        self.assertIn("[引用 作者(author)]", prompt)
        self.assertNotIn("正文不可用", prompt)
        self.assertEqual(start.await_args.kwargs["images"], ["encoded"])

    async def test_pending_batch_is_visible_across_threads_and_cleaned_after_write(self):
        from fxbot.core.history import HistoryStore

        with tempfile.TemporaryDirectory() as directory:
            store = HistoryStore(Path(directory) / "history.db")
            self.addCleanup(store._db.close)
            key = ("onebot11", "quote-test", "group", "group")
            original = replace(self.event, message_id="original", reply=None, message=Message.text("待写正文"))
            ready, release = threading.Event(), threading.Event()
            append = store._db.append_many

            def blocked_append(records):
                ready.set()
                if not release.wait(5):
                    raise TimeoutError("等待测试释放写入")
                return append(records)

            with patch.object(store._db, "append_many", side_effect=blocked_append):
                task = asyncio.create_task(asyncio.to_thread(store._record_batch, [original]))
                try:
                    self.assertTrue(await asyncio.to_thread(ready.wait, 5))
                    found = await asyncio.to_thread(store.find_reply, key, "original")
                    self.assertEqual(found["text"], "待写正文")
                finally:
                    release.set()
                    await task
            self.assertFalse(store._pending_records)
            with patch.object(store._db, "append_many", side_effect=OSError("写入失败")):
                with self.assertRaises(OSError):
                    await asyncio.to_thread(store._record_batch, [replace(original, message_id="failed")])
            self.assertFalse(store._pending_records)
            self.assertIsNone(store.find_reply(key, "failed"))

    async def test_locate_does_not_reuse_index_after_resolving_real_id(self):
        from fxbot.core.history import HistoryStore

        with tempfile.TemporaryDirectory() as directory:
            store = HistoryStore(Path(directory) / "history.db")
            self.addCleanup(store._db.close)
            key = ("onebot11", "quote-test", "group", "group")
            with (
                patch.object(store, "find_reply", return_value={"message_id": "not-committed"}),
                patch.object(store._db, "locate", return_value=None) as locate,
            ):
                self.assertIsNone(store.locate(key, "index-value", "index-value"))
            self.assertEqual(locate.call_args.kwargs["message_id"], "not-committed")
            self.assertEqual(locate.call_args.kwargs["index"], "")
