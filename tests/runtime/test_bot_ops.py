"""核心历史与会话元数据：消息记录、引用、撤回、活动与目标排序。"""

from __future__ import annotations

import os
import json
import sqlite3
import asyncio
import tempfile
import unittest
from types import SimpleNamespace
from hashlib import sha256
from pathlib import Path
from datetime import datetime, timezone
from dataclasses import replace

from fxbot.core import Event, Message, ReplyTarget, SessionTarget, MessageSegment
from fxbot.core.history import Outbound, HistoryStore
from fxbot.runtime.bot_ops import BotOpsStore


def group_event(
    message_id: str | None = "m1",
    *,
    text: str = "wwmr",
    user_id: str = "3226795632",
    user_name: str = "友利奈绪",
    group_id: str = "300",
) -> Event:
    target = SessionTarget("onebot11", "100", "group", group_id)
    message = Message([MessageSegment.text(text)]) if text else Message()
    return Event(
        f"event-{message_id}",
        message_id,
        "message",
        "onebot11",
        "100",
        user_id,
        user_name,
        target,
        message,
        occurred_at=datetime.now(timezone.utc),
    )


class HistoryStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = HistoryStore(Path(directory.name) / "history.db")
        self.targets = BotOpsStore(Path(directory.name) / "bot_ops.db")

    def test_records_group_and_message(self) -> None:
        event = group_event()
        self.store._record(event)
        self.targets._observe(event)
        groups = self.targets.groups("onebot11", "100")
        self.assertEqual([item["group_id"] for item in groups], ["300"])
        messages = self.store.messages("onebot11", "100", "300")
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["text"], "wwmr")
        self.assertEqual(messages[0]["user_name"], "友利奈绪")
        self.assertEqual(messages[0]["recalled"], 0)

    def test_history_page_changes_and_activities(self) -> None:
        self.store._record(group_event("a1", text="第一条"))
        self.store._record(group_event("a2", text="第二条"))
        items, _, _ = self.store.page(("onebot11", "100", "group", "300"), 10)
        self.assertEqual([item["message_id"] for item in items], ["a2", "a1"])
        changes = self.store.changes(("onebot11", "100", "group", "300"), 0)
        self.assertEqual([item["message_id"] for item in changes], ["a1", "a2"])
        activities = self.store.activities()
        self.assertEqual(activities[0]["target_id"], "300")
        self.assertEqual(activities[0]["kind"], "group")

    def test_same_message_id_is_not_duplicated(self) -> None:
        self.store._record(group_event())
        self.store._record(group_event())
        self.assertEqual(len(self.store.messages("onebot11", "100", "300")), 1)

    def test_group_name_and_recall_marks(self) -> None:
        event = group_event()
        self.store._record(event)
        self.targets._observe(event)
        self.targets.set_group_name("onebot11", "100", "300", "测试群")
        self.assertEqual(self.targets.groups("onebot11", "100")[0]["name"], "测试群")
        self.store.mark_recalled("onebot11", "100", "m1")
        self.assertEqual(self.store.messages("onebot11", "100", "300")[0]["recalled"], 1)

    def test_outbound_message_and_group_cleanup(self) -> None:
        event = group_event()
        self.store._record(event)
        self.targets._observe(event)
        self.store.record_outbound("onebot11", "100", "300", message_id="out-1", text="控制台消息")
        messages = self.store.messages("onebot11", "100", "300")
        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[0]["user_name"], "控制台")
        self.targets.remove_group("onebot11", "100", "300")
        self.store.remove(("onebot11", "100", "group", "300"))
        self.assertEqual(self.targets.groups("onebot11", "100"), [])
        self.assertEqual(self.store.messages("onebot11", "100", "300"), [])

    def test_video_and_voice_are_recorded(self) -> None:
        event = group_event("m9", text="")
        event.message.segments = [
            MessageSegment("video", {"url": "https://example.com/v.mp4"}),
            MessageSegment("voice", {"url": "https://example.com/a.ogg"}),
        ]
        self.store._record(event)
        media = self.store.messages("onebot11", "100", "300")[0]["media"]
        self.assertEqual(
            media,
            [
                {"type": "video", "src": "https://example.com/v.mp4"},
                {"type": "voice", "src": "https://example.com/a.ogg"},
            ],
        )

    def test_file_segments_are_recorded(self) -> None:
        event = group_event("m9f", text="")
        event.message.segments = [
            MessageSegment(
                "onebot11:file",
                {
                    "file": "52284ac756e43b86bb904adab532e96c.jpg",
                    "file_size": "67655",
                    "url": "https://example.com/52284ac756e43b86bb904adab532e96c.jpg",
                },
            ),
            MessageSegment(
                "file",
                {
                    "file": "https://example.com/doc.zip",
                    "url": "https://example.com/doc.zip",
                    "name": "资料.zip",
                },
            ),
        ]
        self.store._record(event)
        item = self.store.messages("onebot11", "100", "300")[0]
        self.assertEqual(item["images"], 1)
        image, file = item["media"]
        self.assertEqual(image["type"], "image")
        self.assertEqual(image["src"], "https://example.com/52284ac756e43b86bb904adab532e96c.jpg")
        self.assertTrue(image["thumb"].startswith("local:"))
        self.assertEqual(file, {"type": "file", "src": "https://example.com/doc.zip", "name": "资料.zip"})

    def test_outbound_send_is_recorded(self) -> None:
        self.store._record_send_sync(
            Outbound(
                platform="qq",
                bot_id="102445077",
                kind="group",
                target_id="G",
                text="命令回复",
                message_id="out-9",
                images=0,
                sources=[],
            )
        )
        messages = self.store.messages("qq", "102445077", "G")
        self.assertEqual(messages[0]["text"], "命令回复")
        self.assertEqual(messages[0]["user_name"], "Bot")
        self.assertEqual(messages[0]["direction"], "out")

    def test_outbound_local_video_is_linked_for_playback(self) -> None:
        from unittest.mock import patch

        from fxbot.core import history as history_module

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mp4"
            source.write_bytes(b"\x00\x00\x00\x18ftypmp42")
            media_dir = root / "botops"
            media_dir.mkdir()
            with patch.object(history_module, "cache_dir", return_value=media_dir):
                self.store._record_send_sync(
                    Outbound(
                        platform="qq",
                        bot_id="102445077",
                        kind="group",
                        target_id="G",
                        text="",
                        message_id="out-video",
                        images=0,
                        sources=[("video", source)],
                    )
                )
            media = self.store.messages("qq", "102445077", "G")[0]["media"]
            self.assertEqual(media[0]["type"], "video")
            self.assertTrue(media[0]["src"].startswith("local:"))
            name = media[0]["src"].split(":", 1)[1]
            self.assertTrue((media_dir / name).is_file())

    def test_file_uri_media_is_linked_for_playback(self) -> None:
        from unittest.mock import patch

        from fxbot.core import history as history_module

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mp4"
            source.write_bytes(b"\x00\x00\x00\x18ftypmp42")
            media_dir = root / "botops"
            media_dir.mkdir()
            with patch.object(history_module, "cache_dir", return_value=media_dir):
                self.store._record_send_sync(
                    Outbound(
                        platform="onebot11",
                        bot_id="100",
                        kind="group",
                        target_id="300",
                        text="",
                        message_id="out-uri",
                        images=0,
                        sources=[("video", source.resolve().as_uri())],
                    )
                )
            media = self.store.messages("onebot11", "100", "300")[0]["media"]
            self.assertEqual(media[0]["type"], "video")
            self.assertTrue(media[0]["src"].startswith("local:"))

    def test_mentions_reply_and_forward_are_recorded(self) -> None:
        event = group_event("m10", text="")
        event.message.segments = [
            MessageSegment.reply("m1"),
            MessageSegment.mention("42", "小明"),
            MessageSegment.text("你好"),
            MessageSegment("forward", {"id": "fwd-1"}),
        ]
        self.store._record(event)
        item = self.store.messages("onebot11", "100", "300")[0]
        self.assertEqual(item["text"], "@小明 你好[转发]")
        self.assertEqual(item["mentions"], [{"user_id": "42", "name": "小明"}])
        self.assertEqual(item["reply"], {"message_id": "m1"})
        self.assertTrue(item["forward"])
        self.assertEqual(item["forward_id"], "fwd-1")

    def test_non_text_segments_are_rendered_as_placeholders(self) -> None:
        event = group_event("m11", text="")
        event.message.segments = [
            MessageSegment("reply", {"message_id": "m1"}),
            MessageSegment("mention_all"),
            MessageSegment.text("看图"),
            MessageSegment("image", {"url": "https://example.com/a.png"}),
            MessageSegment("onebot11:face", {"id": "14"}),
            MessageSegment("video", {"url": "https://example.com/v.mp4"}),
            MessageSegment("voice", {"url": "https://example.com/a.ogg"}),
            MessageSegment("file", {"file": "https://example.com/a.zip", "name": "资料.zip"}),
            MessageSegment("forward", {"id": "fwd-1"}),
            MessageSegment("onebot11:json", {"data": "{}"}),
        ]
        self.store._record(event)
        item = self.store.messages("onebot11", "100", "300")[0]
        self.assertEqual(
            item["text"],
            "@全体成员 看图[图片][表情][视频][语音][文件] 资料.zip[转发][卡片]",
        )
        self.assertEqual(item["images"], 1)
        self.assertEqual(item["mentions"], [{"user_id": "all", "name": "全体成员"}])

    def test_messages_between_returns_window_latest_limit_in_time_order(self) -> None:
        for index, timestamp in enumerate((100, 200, 300), start=1):
            event = replace(
                group_event(f"m{index}", text=f"第{index}条"),
                occurred_at=datetime.fromtimestamp(timestamp, timezone.utc),
            )
            self.store._record(event)
        items = self.store.messages_between("onebot11", "100", "300", start=150, end=301, limit=10)
        self.assertEqual([item["text"] for item in items], ["第2条", "第3条"])
        latest = self.store.messages_between("onebot11", "100", "300", start=150, end=301, limit=1)
        self.assertEqual([item["text"] for item in latest], ["第3条"])
        with self.assertRaises(ValueError):
            self.store.messages_between("onebot11", "100", "300", start=10, end=10, limit=1)

    def test_recent_messages_by_user_filters_user_and_recalled(self) -> None:
        for message_id, timestamp, user_id, text in (
            ("u1", 100, "200", "第一条"),
            ("u2", 200, "201", "别人"),
            ("u3", 300, "200", "第二条"),
            ("u4", 400, "200", "第三条"),
        ):
            event = replace(
                group_event(message_id, text=text, user_id=user_id),
                occurred_at=datetime.fromtimestamp(timestamp, timezone.utc),
            )
            self.store._record(event)
        self.store.mark_recalled("onebot11", "100", "u3")
        recent = self.store.recent_messages_by_user(
            "onebot11", "100", "300", user_id="200", before=401, limit=10
        )
        self.assertEqual([item["message_id"] for item in recent], ["u1", "u4"])
        limited = self.store.recent_messages_by_user(
            "onebot11", "100", "300", user_id="200", before=401, limit=1
        )
        self.assertEqual([item["message_id"] for item in limited], ["u4"])
        with self.assertRaises(ValueError):
            self.store.recent_messages_by_user("onebot11", "100", "300", user_id="", before=1, limit=1)
        with self.assertRaises(ValueError):
            self.store.recent_messages_by_user("onebot11", "100", "300", user_id="200", before=-1, limit=1)

    def test_legacy_records_get_text_placeholders_on_reopen(self) -> None:
        path = self.store.path
        self.store._db.close()
        legacy = {
            "id": 1797000000001,
            "revision": 1797000000001,
            "message_id": "legacy-1",
            "user_id": "200",
            "user_name": "成员",
            "sender": {"id": "200", "name": "成员"},
            "text": "",
            "images": 1,
            "recalled": 0,
            "created_at": 1797000000,
            "direction": "in",
            "media": [],
            "mentions": [],
            "reply": None,
            "forward": False,
            "forward_id": "",
            "chat_record": False,
            "msg_idx": "",
            "segments": [
                {"type": "image", "expired": True, "src": ""},
                {"type": "face", "text": "[表情:14]"},
            ],
        }
        with self.store._db.database.write() as connection:
            connection.execute(
                "INSERT INTO history VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    legacy["id"], "onebot11", "100", "group", "300", "legacy-1",
                    legacy["created_at"], json.dumps(legacy, ensure_ascii=False), legacy["revision"],
                ),
            )
            connection.execute("DELETE FROM history_state WHERE name='text_placeholders_v1'")
        reopened = HistoryStore(path)
        self.addCleanup(reopened._db.close)
        item = reopened.messages("onebot11", "100", "300")[0]
        self.assertEqual(item["text"], "[图片][表情]")

    def test_archived_image_keeps_original_link(self) -> None:
        event = group_event("img-link", text="")
        event.message.segments = [
            MessageSegment("image", {"url": "https://example.com/a.png", "width": 100, "height": 80})
        ]
        self.store._record(event)
        reopened = HistoryStore(self.store.path)
        self.addCleanup(reopened._db.close)
        item = reopened.messages("onebot11", "100", "300")[0]
        image = item["segments"][0]
        self.assertEqual(image["src"], "https://example.com/a.png")
        self.assertEqual((image["width"], image["height"]), (100, 80))
        self.assertFalse(image.get("expired"))
        self.assertEqual(item["media"][0]["src"], "https://example.com/a.png")

    def test_legacy_rich_cache_links_merge_into_archive_before_drop(self) -> None:
        path = self.store.path
        self.store._db.close()
        connection = sqlite3.connect(path)
        try:
            connection.execute(
                "CREATE TABLE history_rich (id INTEGER PRIMARY KEY, created_at INTEGER NOT NULL, "
                "expires_at INTEGER NOT NULL, payload TEXT NOT NULL)"
            )
            archived = {
                "id": 1797000000002,
                "revision": 1797000000002,
                "message_id": "legacy-rich",
                "user_id": "200",
                "user_name": "成员",
                "text": "[图片]",
                "images": 1,
                "recalled": 0,
                "created_at": 1797000000,
                "direction": "in",
                "media": [{"type": "image", "expired": True, "src": ""}],
                "segments": [{"type": "image", "expired": True, "src": ""}],
            }
            rich = {
                **archived,
                "media": [{"type": "image", "src": "https://example.com/old.png"}],
                "segments": [{"type": "image", "src": "https://example.com/old.png"}],
            }
            connection.execute(
                "INSERT INTO history VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    archived["id"], "onebot11", "100", "group", "300", "legacy-rich",
                    archived["created_at"], json.dumps(archived, ensure_ascii=False), archived["revision"],
                ),
            )
            connection.execute(
                "INSERT INTO history_rich VALUES (?,?,?,?)",
                (archived["id"], archived["created_at"], archived["created_at"] + 3600, json.dumps(rich)),
            )
            connection.execute("DELETE FROM history_state WHERE name='media_archive_v1'")
            connection.commit()
        finally:
            connection.close()
        reopened = HistoryStore(path)
        self.addCleanup(reopened._db.close)
        item = reopened.messages("onebot11", "100", "300")[0]
        self.assertEqual(item["segments"][0]["src"], "https://example.com/old.png")
        self.assertEqual(item["media"][0]["src"], "https://example.com/old.png")
        with reopened._db.database.read() as connection:
            table = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='history_rich'"
            ).fetchone()
        self.assertIsNone(table)

    def test_inbound_segments_keep_original_order_and_media(self) -> None:
        event = group_event("mseg", text="")
        event.message.segments = [
            MessageSegment.reply("m0"),
            MessageSegment.mention("42", "小明"),
            MessageSegment.text("看图"),
            MessageSegment("image", {"url": "https://example.com/a.png"}),
            MessageSegment("onebot11:face", {"id": "14"}),
            MessageSegment("forward", {"id": "fwd-9"}),
        ]
        self.store._record(event)
        item = self.store.messages("onebot11", "100", "300")[0]
        self.assertEqual(item["text"], "@小明 看图[图片][表情][转发]")
        self.assertEqual(
            [segment["type"] for segment in item["segments"]],
            ["reply", "mention", "text", "image", "face", "forward"],
        )
        self.assertEqual(item["segments"][0]["message_id"], "m0")
        self.assertEqual(item["segments"][1], {"type": "mention", "user_id": "42", "name": "小明"})
        self.assertEqual(item["segments"][2], {"type": "text", "text": "看图"})
        self.assertEqual(item["segments"][3]["src"], "https://example.com/a.png")
        self.assertTrue(item["segments"][3]["thumb"].startswith("local:"))
        self.assertEqual(item["segments"][4], {"type": "face", "text": "[表情:14]"})
        self.assertEqual(item["segments"][5], {"type": "forward", "id": "fwd-9"})
        self.assertEqual([entry["type"] for entry in item["media"]], ["image"])

    def test_outbound_segments_keep_original_order_after_media_resolution(self) -> None:
        bot = SimpleNamespace(platform="onebot11", bot_id="100")
        target = SessionTarget("onebot11", "100", "group", "300")
        message = Message(
            [
                MessageSegment.text("附件"),
                MessageSegment.image(b"\x89PNG\r\n"),
                MessageSegment("voice", {"file": b"OggS\x00\x02", "name": "a.ogg"}),
                MessageSegment("file", {"file": b"%PDF-1.7", "name": "a.pdf"}),
            ]
        )
        asyncio.run(self.store.record_send(bot, target, message, {"message_id": "out-seg"}))
        item = self.store.messages("onebot11", "100", "300")[0]
        self.assertEqual(
            [segment["type"] for segment in item["segments"]],
            ["text", "image", "voice", "file"],
        )
        self.assertTrue(item["segments"][1]["src"].startswith("local:"))
        self.assertEqual(item["segments"][2]["name"], "a.ogg")
        self.assertEqual(item["segments"][3]["name"], "a.pdf")
        self.assertEqual([entry["type"] for entry in item["media"]], ["image", "voice", "file"])

    def test_outbound_mention_and_reply_are_recorded(self) -> None:
        self.store._record_send_sync(
            Outbound(
                platform="qq",
                bot_id="102445077",
                kind="group",
                target_id="G",
                text="@小明 你好",
                message_id="out-mention",
                images=0,
                sources=[],
                mentions=[{"user_id": "42", "name": "小明"}],
                reply={"message_id": "m1"},
            )
        )
        item = self.store.messages("qq", "102445077", "G")[0]
        self.assertEqual(item["mentions"], [{"user_id": "42", "name": "小明"}])
        self.assertEqual(item["reply"], {"message_id": "m1"})

    def test_pinned_target_sorts_first_and_survives_reopen(self) -> None:
        self.targets.touch_group("onebot11", "100", "300")
        self.targets.touch_group("onebot11", "100", "400")
        self.targets.set_pinned("onebot11", "100", "group", "300", True)
        groups = self.targets.groups("onebot11", "100")
        self.assertEqual([item["group_id"] for item in groups], ["300", "400"])
        self.assertTrue(groups[0]["pinned"])
        reopened = BotOpsStore(self.targets.path)
        groups = reopened.groups("onebot11", "100")
        self.assertEqual([item["group_id"] for item in groups], ["300", "400"])
        self.assertTrue(groups[0]["pinned"])
        reopened.set_pinned("onebot11", "100", "group", "300", False)
        self.assertFalse(reopened.groups("onebot11", "100")[0]["pinned"])

    def test_notice_does_not_bump_target_order(self) -> None:
        self.targets._observe(group_event("m30", text="消息", group_id="300"))
        last_seen = self.targets.groups("onebot11", "100")[0]["last_seen"]
        notice = replace(group_event("m31", text="", group_id="300"), event_type="notice", message_id=None)
        self.targets._observe(notice)
        groups = self.targets.groups("onebot11", "100")
        self.assertEqual([item["group_id"] for item in groups], ["300"])
        self.assertEqual(groups[0]["last_seen"], last_seen)

    def test_notice_registers_target_after_message_targets(self) -> None:
        self.targets._observe(group_event("m32", text="消息", group_id="300"))
        notice = replace(group_event("m33", text="", group_id="400"), event_type="notice", message_id=None)
        self.targets._observe(notice)
        groups = self.targets.groups("onebot11", "100")
        self.assertEqual([item["group_id"] for item in groups], ["300", "400"])
        self.assertEqual(groups[1]["last_seen"], 0)

    def test_qq_reply_index_and_message_index_are_recorded(self) -> None:
        event = replace(
            group_event("m12", text="回复"),
            reply=ReplyTarget("REFIDX_QUOTED", "1", "作者"),
            metadata={
                "qq_data": {
                    "message_scene": {"ext": ["msg_idx=MSG_SELF"]},
                    "msg_idx": "MSG_SELF",
                },
                "qq_reply": {"msg_idx": "MSG_QUOTED", "content": "被引用原文", "author": {"username": "作者"}},
            },
        )
        self.store._record(event)
        item = self.store.messages("onebot11", "100", "300")[0]
        self.assertEqual(item["msg_idx"], "MSG_SELF")
        self.assertEqual(item["reply"]["index"], "MSG_QUOTED")
        self.assertEqual(item["reply"]["message_id"], "REFIDX_QUOTED")
        self.assertEqual(item["reply"]["text"], "被引用原文")
        self.assertEqual(item["reply"]["user_name"], "作者")

    def test_reply_index_without_inline_element_uses_history(self) -> None:
        self.store._record(
            replace(
                group_event("m24", text="被引用的原文", user_name="甲"),
                metadata={"qq_data": {"message_scene": {"ext": ["msg_idx=IDX_A"]}}},
            )
        )
        self.store._record(
            replace(
                group_event("m25", text="回复"),
                reply=ReplyTarget("IDX_A"),
                metadata={"qq_reply_index": "IDX_A"},
            )
        )
        reply = self.store.messages("onebot11", "100", "300")[0]["reply"]
        self.assertEqual(reply["index"], "IDX_A")
        self.assertEqual(reply["text"], "被引用的原文")
        self.assertEqual(reply["user_name"], "甲")

    def test_group_to_me_keeps_bot_mention_in_history(self) -> None:
        event = replace(
            group_event("m60", text="你好"),
            to_me=True,
            original_message=Message([MessageSegment.mention("100", "机器人"), MessageSegment.text(" 你好")]),
        )
        self.store._record(event)
        item = self.store.messages("onebot11", "100", "300")[0]
        self.assertIn("@机器人", item["text"])
        self.assertEqual(item["mentions"][0], {"user_id": "100", "name": "机器人"})

    def test_quote_preview_does_not_replace_message_text(self) -> None:
        event = replace(
            group_event("m30", text="这么好玩吗"),
            reply=ReplyTarget("REFIDX_IMG", "1", "神上园凛"),
            metadata={
                "qq_reply": {
                    "content": "",
                    "attachments": [{"content_type": "image/jpeg", "url": "https://x/y"}],
                },
                "qq_reply_index": "REFIDX_IMG",
            },
        )
        self.store._record(event)
        item = self.store.messages("onebot11", "100", "300")[0]
        self.assertEqual(item["text"], "这么好玩吗")
        self.assertEqual(item["reply"]["text"], "[图片]")

    def test_chat_record_quote_is_labeled(self) -> None:
        content = (
            "=== 消息 1 ===\n[消息内容] [群聊的聊天记录]\n[消息类型] 引用消息\n[关联消息]\n"
            "--- 第1条 ---\n    [消息内容] 本人吗\n    [发送者] 某人"
        )
        event = replace(
            group_event("m30", text="回复"),
            reply=ReplyTarget("TMP_1"),
            metadata={"qq_reply": {"content": content}, "qq_reply_index": "TMP_1"},
        )
        self.store._record(event)
        reply = self.store.messages("onebot11", "100", "300")[0]["reply"]
        self.assertEqual(reply["text"], "[群聊的聊天记录]")

    def test_nested_quote_uses_outer_text(self) -> None:
        content = (
            "=== 消息 1 ===\n[消息内容] 桂霞\n[消息类型] 引用消息\n[关联消息]\n"
            "--- 第1条 ---\n    [消息内容] 本人吗"
        )
        event = replace(
            group_event("m31", text="回复"),
            reply=ReplyTarget("TMP_1N"),
            metadata={"qq_reply": {"content": content}, "qq_reply_index": "TMP_1N"},
        )
        self.store._record(event)
        reply = self.store.messages("onebot11", "100", "300")[0]["reply"]
        self.assertEqual(reply["text"], "桂霞")

    def test_quote_media_attachments_use_type_labels(self) -> None:
        cases = (
            ("image/png", "[图片]"),
            ("video/mp4", "[视频]"),
            ("audio/mpeg", "[语音]"),
            ("application/octet-stream", "[文件] a.bin"),
        )
        for index, (content_type, label) in enumerate(cases):
            event = replace(
                group_event(f"m4{index}", text="回复"),
                reply=ReplyTarget(f"TMP_4{index}"),
                metadata={
                    "qq_reply": {
                        "content": "",
                        "attachments": [{"content_type": content_type, "url": "https://x/y", "filename": "a.bin"}],
                    },
                    "qq_reply_index": f"TMP_4{index}",
                },
            )
            self.store._record(event)
            reply = self.store.messages("onebot11", "100", "300")[0]["reply"]
            self.assertEqual(reply["text"], label)

    def test_old_serialized_quotes_are_classified(self) -> None:
        chat_record = "=== 消息 1 ===\n[消息内容] [群聊的聊天记录]\n[消息类型] 引用消息"
        nested = "=== 消息 1 ===\n[消息内容] 桂霞\n[消息类型] 引用消息"
        items = [{"reply": {"text": chat_record}}, {"reply": {"text": nested}}]
        self.store._enrich_replies(("onebot11", "100", "group", "300"), items)
        self.assertEqual(items[0]["reply"]["text"], "[群聊的聊天记录]")
        self.assertEqual(items[1]["reply"]["text"], "桂霞")

    def test_old_quote_attachment_markup_is_labeled(self) -> None:
        items = [
            {"reply": {"text": '<attachmentType="image/jpeg",attachmentIndex=0,description="x">'}},
            {"reply": {"text": '<faceType=6,faceId="0",ext="x">'}},
        ]
        self.store._enrich_replies(("onebot11", "100", "group", "300"), items)
        self.assertEqual(items[0]["reply"]["text"], "[图片]")
        self.assertEqual(items[1]["reply"]["text"], "[表情]")

    def test_duplicate_quote_text_is_not_bound(self) -> None:
        for index, message_id in enumerate(("d1", "d2")):
            self.store._record(
                replace(
                    group_event(message_id, text="重复文本", user_name="甲"),
                    metadata={"qq_data": {"message_scene": {"ext": [f"msg_idx=IDX_D{index}"]}}},
                )
            )
        self.store._record(
            replace(
                group_event("d3", text="回复"),
                reply=ReplyTarget("TMP_D"),
                metadata={"qq_reply": {"content": "重复文本"}, "qq_reply_index": "TMP_D"},
            )
        )
        reply = self.store.messages("onebot11", "100", "300")[0]["reply"]
        self.assertEqual(reply["text"], "重复文本")
        self.assertEqual(reply["index"], "TMP_D")

    def test_unique_quote_text_is_bound_to_original(self) -> None:
        self.store._record(
            replace(
                group_event("u1", text="唯一文本", user_name="甲"),
                metadata={"qq_data": {"message_scene": {"ext": ["msg_idx=IDX_U1"]}}},
            )
        )
        self.store._record(
            replace(
                group_event("u2", text="回复"),
                reply=ReplyTarget("TMP_U"),
                metadata={"qq_reply": {"content": "唯一文本"}, "qq_reply_index": "TMP_U"},
            )
        )
        reply = self.store.messages("onebot11", "100", "300")[0]["reply"]
        self.assertEqual(reply["text"], "唯一文本")
        self.assertEqual(reply["index"], "IDX_U1")
        self.assertEqual(reply["message_id"], "u1")
        self.assertEqual(reply["user_name"], "甲")

    def test_prune_media_cache_keeps_only_referenced_files(self) -> None:
        from unittest.mock import patch

        from fxbot.core import history as history_module

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "botops"
            (cache / "thumbs").mkdir(parents=True)
            referenced = cache / "ref.jpg"
            orphan = cache / "orphan.jpg"
            url = "https://example.com/a.png"
            digest = sha256(url.encode("utf-8")).hexdigest()
            proxied = cache / f"{digest}.png"
            thumb = cache / "thumbs" / f"{digest}.jpg"
            orphan_thumb = cache / "thumbs" / "old.jpg"
            for path in (referenced, orphan, proxied, thumb, orphan_thumb):
                path.write_bytes(b"x")
            for path in (orphan, orphan_thumb):
                os.utime(path, (0, 0))
            with patch.object(history_module, "cache_dir", return_value=cache):
                self.store.record_outbound(
                    "qq", "1", "G", message_id="m", media=["local:ref.jpg", url]
                )
                removed = self.store.prune_media_cache()
            self.assertFalse(orphan.exists())
            self.assertFalse(orphan_thumb.exists())
            self.assertTrue(referenced.exists())
            self.assertTrue(proxied.exists())
            self.assertTrue(thumb.exists())
            self.assertGreaterEqual(removed, 2)

    def test_reply_preview_uses_botops_message_id_cache(self) -> None:
        self.store._record(group_event("m20", text="被引用的原文", user_name="甲"))
        self.store._record(replace(group_event("m21", text="回复"), reply=ReplyTarget("m20")))
        reply = self.store.messages("onebot11", "100", "300")[0]["reply"]
        self.assertEqual(reply["text"], "被引用的原文")
        self.assertEqual(reply["user_name"], "甲")

    def test_reply_preview_uses_botops_msg_idx_cache(self) -> None:
        first = replace(
            group_event("m22", text="被引用的原文", user_name="甲"),
            metadata={"qq_data": {"message_scene": {"ext": ["msg_idx=IDX_A"]}}},
        )
        self.store._record(first)
        second = replace(
            group_event("m23", text="回复"),
            reply=ReplyTarget("REF_FAKE"),
            metadata={"qq_reply": {"msg_idx": "IDX_A"}},
        )
        self.store._record(second)
        reply = self.store.messages("onebot11", "100", "300")[0]["reply"]
        self.assertEqual(reply["text"], "被引用的原文")
        self.assertEqual(reply["user_name"], "甲")

    def test_chat_record_flag_comes_from_qq_message_type(self) -> None:
        event = replace(
            group_event("m40", text="[群聊的聊天记录]\n=== 消息 1 ===\n[发送者] 甲"),
            metadata={"qq_message_type": 102},
        )
        self.store._record(event)
        self.store._record(group_event("m41", text="[群聊的聊天记录] 假消息"))
        messages = self.store.messages("onebot11", "100", "300")
        self.assertTrue(messages[1]["chat_record"])
        self.assertFalse(messages[0]["chat_record"])

    def test_private_message_is_recorded_separately(self) -> None:
        private = Event(
            None,
            "m2",
            "message",
            "onebot11",
            "100",
            "1",
            "用户",
            SessionTarget("onebot11", "100", "private", "1"),
            Message.text("hi"),
            occurred_at=datetime.now(timezone.utc),
        )
        self.store._record(private)
        self.targets._observe(private)
        self.assertEqual(self.targets.groups("onebot11", "100"), [])
        self.assertEqual(self.targets.privates("onebot11", "100")[0]["user_id"], "1")
        self.assertEqual(self.targets.privates("onebot11", "100")[0]["name"], "用户")
        self.assertEqual(len(self.store.messages("onebot11", "100", "1", kind="private")), 1)
        self.assertEqual(self.store.messages("onebot11", "100", "1"), [])
