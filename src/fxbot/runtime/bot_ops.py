"""Bot 操作台的会话与消息记录：目标落库，消息只保留进程内最近记录。"""

from __future__ import annotations

import os
import time
import base64
import shutil
import asyncio
import sqlite3
import threading
from uuid import uuid4
from typing import Any
from hashlib import sha256
from pathlib import Path
from collections import deque
from dataclasses import field, dataclass
from urllib.parse import urlparse
from urllib.request import url2pathname

from loguru import logger

from ..core import Event
from ..utils.paths import data_dir, cache_dir

DATABASE_NAME = "bot_ops.db"
"""群/私聊目标独立存放；消息不落库。"""

MESSAGES_PER_TARGET = 100
"""每个会话只保留最近 N 条消息（进程内）。"""

TARGET_WRITE_INTERVAL = 60.0
"""同一目标最多每分钟写一次 SQLite，避免每条消息都落库。"""

CACHE_CLEAN_INTERVAL = 86400
"""BotOps 媒体缓存每天清理一次，只保留当前内存消息还引用的文件。"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS botops_targets (
    platform TEXT NOT NULL,
    bot_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    target_id TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    last_seen INTEGER NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (platform, bot_id, kind, target_id)
);
"""


@dataclass(slots=True)
class Outbound:
    """待写入的出站消息；媒体来源在写库线程里再落盘。"""

    platform: str
    bot_id: str
    kind: str
    target_id: str
    text: str
    message_id: str
    images: int
    sources: list[tuple[str, Any]]
    mentions: list[dict[str, str]] = field(default_factory=list)
    reply: dict[str, str] | None = None
    forward: bool = False


def _media_ext(data: bytes) -> str:
    if data.startswith(b"\x89PNG"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"GIF8"):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return ".wav"
    if data[4:8] == b"ftyp":
        return ".m4a" if data[8:12] in {b"M4A ", b"M4B ", b"M4P "} else ".mp4"
    if data[:4] == b"\x1aE\xdf\xa3":
        return ".webm"
    if data.startswith(b"OggS"):
        return ".ogg"
    if data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0):
        return ".mp3"
    return ".bin"


def _save_media_bytes(data: bytes) -> str:
    name = f"{uuid4().hex}{_media_ext(data)}"
    (cache_dir("botops") / name).write_bytes(data)
    return f"local:{name}"


def _link_media_file(path: Path) -> str | None:
    """把本地媒体文件硬链接/复制到 BotOps 缓存，供控制台播放。"""
    try:
        if not path.is_file():
            return None
        suffix = path.suffix.lower()
        if suffix not in {
            ".png",
            ".jpg",
            ".jpeg",
            ".gif",
            ".webp",
            ".mp4",
            ".webm",
            ".ogg",
            ".mp3",
            ".wav",
            ".m4a",
        }:
            with path.open("rb") as handle:
                suffix = _media_ext(handle.read(16))
        name = f"{uuid4().hex}{suffix or '.bin'}"
        target = cache_dir("botops") / name
        try:
            os.link(path, target)
        except OSError:
            shutil.copyfile(path, target)
        return f"local:{name}"
    except OSError:
        return None


def _media_value(source: Any, kind: str) -> Any:
    """把消息段来源转成媒体引用；无法展示时返回 None。"""
    value: str | None = None
    if isinstance(source, bytes):
        value = _save_media_bytes(source)
    elif isinstance(source, str):
        if source.startswith(("http://", "https://")):
            value = source
        elif source.startswith("file://"):
            value = _link_media_file(Path(url2pathname(urlparse(source).path)))
        elif source.startswith(("base64://", "data:")):
            raw = source.removeprefix("base64://")
            if source.startswith("data:"):
                raw = source.partition(",")[2]
            try:
                value = _save_media_bytes(base64.b64decode(raw, validate=True))
            except (ValueError, TypeError):
                value = None
        else:
            value = _link_media_file(Path(source))
    elif isinstance(source, Path):
        value = _link_media_file(source)
    if value is None:
        return None
    return value if kind == "image" else {"type": kind, "src": value}


def _format_segments(segments: list[Any]) -> tuple[str, list[dict[str, str]], dict[str, str] | None, bool]:
    """把消息段格式化成可显示文本，并提取提及、引用和合并转发标记。"""
    parts: list[str] = []
    mentions: list[dict[str, str]] = []
    reply: dict[str, str] | None = None
    forward = False
    for segment in segments:
        if segment.type == "text":
            parts.append(segment.text_value())
        elif segment.type == "mention":
            user_id = str(segment.data.get("user_id") or "")
            if not user_id:
                continue
            name = str(segment.data.get("name") or user_id)
            mentions.append({"user_id": user_id, "name": name})
            parts.append(f"@{name} ")
        elif segment.type == "reply":
            message_id = segment.data.get("message_id")
            if message_id:
                reply = {"message_id": str(message_id)}
        elif segment.type in {"forward", "node"} or segment.type.endswith(":forward"):
            forward = True
    return "".join(parts).strip(), mentions, reply, forward


def _message_index(event: Event) -> str:
    """取 QQ 官方消息自身的 msg_idx，用来匹配引用索引。"""
    data = event.metadata.get("qq_data")
    if not isinstance(data, dict):
        return ""
    scene = data.get("message_scene")
    if isinstance(scene, dict):
        for value in scene.get("ext") or []:
            if isinstance(value, str) and value.startswith("msg_idx="):
                return value.removeprefix("msg_idx=")
    if data.get("msg_idx") is not None:
        return str(data["msg_idx"])
    return ""


def _result_message_id(result: Any) -> str:
    if not isinstance(result, dict):
        return ""
    for key in ("message_id", "id"):
        if result.get(key) is not None:
            return str(result[key])
    data = result.get("data")
    if isinstance(data, dict):
        for key in ("message_id", "id"):
            if data.get(key) is not None:
                return str(data[key])
    return ""


class BotOpsStore:
    """目标写 SQLite；消息写在内存环形缓冲，进程退出即丢弃。"""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (data_dir("db") / DATABASE_NAME)
        self._queue: asyncio.Queue[Any] | None = None
        self._writer: asyncio.Task | None = None
        self._cleanup: asyncio.Task | None = None
        self._dropped = 0
        self._lock = threading.Lock()
        self._messages: dict[tuple[str, str, str, str], deque[dict[str, Any]]] = {}
        self._subscribers: dict[tuple[str, str, str, str], set[asyncio.Queue]] = {}
        self._target_writes: dict[tuple[str, str, str, str], float] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        # 用时间戳做起点，进程重启后新消息 ID 仍大于旧 ID。
        self._sequence = int(time.time() * 1000)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=5000")
        return connection

    def _init(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(SCHEMA)
            columns = {row[1] for row in connection.execute("PRAGMA table_info(botops_targets)")}
            if "pinned" not in columns:
                connection.execute(
                    "ALTER TABLE botops_targets ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0"
                )
            tables = {row[0] for row in connection.execute("select name from sqlite_master where type='table'")}
            if "botops_groups" in tables:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO botops_targets
                        (platform, bot_id, kind, target_id, name, last_seen)
                    SELECT platform, bot_id, 'group', group_id, name, last_seen
                    FROM botops_groups
                    """
                )
                connection.execute("DROP TABLE botops_groups")
            # 消息不再落库：清掉旧表。
            connection.execute("DROP TABLE IF EXISTS botops_messages")
            connection.commit()
        finally:
            connection.close()

    # ---------- 后台写入 ----------

    async def start(self, application: Any) -> None:
        """启动后台写入任务，事件分发只入队，不等待 SQLite。"""
        if self._writer is not None and not self._writer.done():
            return
        self._loop = asyncio.get_running_loop()
        self._queue = asyncio.Queue(maxsize=2000)
        self._writer = application.spawn(self._run(), name="bot-ops-writer")
        self._cleanup = application.spawn(self._cleanup_loop(), name="bot-ops-cleanup")

    async def stop(self) -> None:
        writer, self._writer = self._writer, None
        cleanup, self._cleanup = self._cleanup, None
        self._queue = None
        for task in (writer, cleanup):
            if task is None or task.done():
                continue
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def _run(self) -> None:
        queue = self._queue
        if queue is None:
            return
        while True:
            item = await queue.get()
            try:
                if isinstance(item, Event):
                    await asyncio.to_thread(self._record, item)
                elif isinstance(item, Outbound):
                    await asyncio.to_thread(self._record_send_sync, item)
            except Exception:
                logger.opt(exception=True).warning("[BotOps] 记录会话消息失败")
            finally:
                queue.task_done()

    async def _cleanup_loop(self) -> None:
        """每天清理一次媒体缓存；消息只留 100 条，没人引用的文件没有价值。"""
        while True:
            try:
                removed = await asyncio.to_thread(self.prune_media_cache)
                if removed:
                    logger.info("[BotOps] 清理媒体缓存 {} 个", removed)
            except Exception:
                logger.opt(exception=True).warning("[BotOps] 清理媒体缓存失败")
            await asyncio.sleep(CACHE_CLEAN_INTERVAL)

    async def capture(self, event: Event) -> bool:
        """路由前置钩子：只入队，写库慢时不阻塞消息分发。"""
        queue = self._queue
        if queue is None:
            try:
                await asyncio.to_thread(self._record, event)
            except Exception:
                logger.opt(exception=True).warning("[BotOps] 记录会话消息失败")
            return True
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            self._dropped += 1
            if self._dropped % 100 == 1:
                logger.warning("[BotOps] 记录队列已满，累计丢弃 {} 条事件", self._dropped)
        return True

    async def record_send(self, bot: Any, target: Any, message: Any, result: Any) -> None:
        """发送记录器：命令回复等所有出站消息也进入 BotOps 会话。"""
        if target.kind not in {"group", "private"}:
            return
        text, mentions, reply, forward = _format_segments(message.segments)
        sources: list[tuple[str, Any]] = []
        images = 0
        for segment in message.segments:
            if segment.type == "image":
                images += 1
            if segment.type not in {"image", "video", "voice", "audio", "record"}:
                continue
            source = segment.data.get("file") or segment.data.get("url")
            if not (isinstance(source, (bytes, str, Path)) and source):
                continue
            kind = "video" if segment.type == "video" else "voice" if segment.type != "image" else "image"
            sources.append((kind, source))
        item = Outbound(
            platform=bot.platform,
            bot_id=bot.bot_id,
            kind=target.kind,
            target_id=target.target_id,
            text=text,
            message_id=_result_message_id(result),
            images=images,
            sources=sources,
            mentions=mentions,
            reply=reply,
            forward=forward,
        )
        queue = self._queue
        if queue is None:
            asyncio.create_task(asyncio.to_thread(self._record_send_sync, item))
            return
        try:
            queue.put_nowait(item)
        except asyncio.QueueFull:
            self._dropped += 1
            if self._dropped % 100 == 1:
                logger.warning("[BotOps] 记录队列已满，累计丢弃 {} 条事件", self._dropped)

    def subscribe(self, platform: str, bot_id: str, kind: str, target_id: str) -> asyncio.Queue:
        """订阅某个会话的新消息，供控制台 SSE 实时推送。"""
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        key = (platform, bot_id, kind, target_id)
        with self._lock:
            self._subscribers.setdefault(key, set()).add(queue)
        return queue

    def unsubscribe(self, platform: str, bot_id: str, kind: str, target_id: str, queue: asyncio.Queue) -> None:
        key = (platform, bot_id, kind, target_id)
        with self._lock:
            subscribers = self._subscribers.get(key)
            if subscribers is None:
                return
            subscribers.discard(queue)
            if not subscribers:
                self._subscribers.pop(key, None)

    @staticmethod
    def _offer(queue: asyncio.Queue, item: dict[str, Any]) -> None:
        try:
            queue.put_nowait(item)
        except asyncio.QueueFull:
            pass

    def _touch_if_due(
        self,
        platform: str,
        bot_id: str,
        kind: str,
        target_id: str,
        name: str = "",
    ) -> None:
        """目标落库节流：同一目标每分钟最多写一次。"""
        key = (platform, bot_id, kind, target_id)
        now = time.monotonic()
        with self._lock:
            last = self._target_writes.get(key)
            if last is not None and now - last < TARGET_WRITE_INTERVAL:
                return
            self._target_writes[key] = now
        self.touch_target(platform, bot_id, kind, target_id, name=name)

    def _record_send_sync(self, item: Outbound) -> None:
        media: list[Any] = []
        for kind, source in item.sources:
            value = _media_value(source, kind)
            if value is not None:
                media.append(value)
            elif kind != "image":
                media.append({"type": kind, "src": ""})
        self._touch_if_due(item.platform, item.bot_id, item.kind, item.target_id)
        self._append(
            item.platform,
            item.bot_id,
            item.kind,
            item.target_id,
            message_id=item.message_id,
            user_id=item.bot_id,
            user_name="Bot",
            text=item.text,
            images=item.images,
            direction="out",
            media=media,
            mentions=item.mentions,
            reply=item.reply,
            forward=item.forward,
        )

    @staticmethod
    def _message_preview(item: dict[str, Any]) -> str:
        """把缓存消息压成引用块的一行预览。"""
        text = str(item.get("text") or "").strip()
        if text.startswith("[群聊的聊天记录]"):
            return "[群聊的聊天记录]"
        if text:
            return text[:200]
        if item.get("forward"):
            return "[合并转发]"
        for value in item.get("media") or ():
            kind = str(value.get("type") or "image") if isinstance(value, dict) else "image"
            if kind == "video":
                return "[视频]"
            if kind == "voice":
                return "[语音]"
            return "[图片]"
        if item.get("images"):
            return "[图片]"
        return ""

    def _reply_from_cache(self, key: tuple[str, str, str, str], reply: Any) -> Any:
        """像 get_reply 一样，从 BotOps 自己的 100 条缓存里补引用原文。"""
        if not isinstance(reply, dict):
            return reply
        index = str(reply.get("index") or "")
        message_id = str(reply.get("message_id") or "")
        if not index and not message_id:
            return reply
        with self._lock:
            buckets = [self._messages.get(key)]
            buckets.extend(
                bucket
                for bucket_key, bucket in self._messages.items()
                if bucket_key[:2] == key[:2] and bucket_key != key
            )
            for bucket in buckets:
                if bucket is None:
                    continue
                for item in reversed(bucket):
                    matched = (index and item.get("msg_idx") == index) or (
                        message_id and item.get("message_id") == message_id
                    )
                    if not matched:
                        continue
                    updated = dict(reply)
                    preview = self._message_preview(item)
                    if preview:
                        updated["text"] = preview
                    if item.get("user_name") and not updated.get("user_name"):
                        updated["user_name"] = item["user_name"]
                    return updated
        return reply

    def _record(self, event: Event) -> None:
        kind = (
            "group"
            if event.target.kind == "group"
            else "private"
            if event.target.kind == "private"
            else ""
        )
        if not kind:
            return
        target_id = event.target.target_id
        name = event.user_name if kind == "private" else ""
        created = int(event.occurred_at.timestamp())
        if event.is_message:
            text, mentions, reply, forward = _format_segments(event.message.segments)
        else:
            text, mentions, reply, forward = "", [], None, False
        if reply is None and event.reply is not None:
            reply = {"message_id": event.reply.message_id, "user_name": event.reply.user_name}
        quoted = event.metadata.get("qq_reply")
        if isinstance(quoted, dict):
            reply = dict(reply or {})
            reply.setdefault("message_id", event.reply.message_id if event.reply is not None else "")
            if quoted.get("msg_idx") is not None:
                reply["index"] = str(quoted["msg_idx"])
        reply = self._reply_from_cache(
            (event.platform, event.bot_id, kind, target_id), reply
        )
        images = 0
        media: list[Any] = []
        for segment in event.message.segments:
            if segment.type == "image":
                images += 1
                source = segment.data.get("url") or segment.data.get("file")
                value = _media_value(source, "image")
                if value is not None:
                    media.append(value)
                continue
            if segment.type in {"video", "voice", "audio", "record"}:
                media_kind = "video" if segment.type == "video" else "voice"
                source = segment.data.get("url") or segment.data.get("file")
                value = _media_value(source, media_kind)
                media.append(value if value is not None else {"type": media_kind, "src": ""})
        chat_record = str(event.metadata.get("qq_message_type") or "") == "102"
        forward_id = next(
            (
                str(segment.data["id"])
                for segment in event.message.segments
                if segment.type == "forward" and segment.data.get("id")
            ),
            "",
        )
        direction = "out" if str(event.user_id) == str(event.bot_id) else "in"
        self._touch_if_due(event.platform, event.bot_id, kind, target_id, name=name)
        if event.is_message and event.message_id:
            self._append(
                event.platform,
                event.bot_id,
                kind,
                target_id,
                message_id=event.message_id,
                user_id=event.user_id,
                user_name=event.user_name,
                text=text,
                images=images,
                direction=direction,
                media=media,
                created_at=created,
                mentions=mentions,
                reply=reply,
                forward=forward,
                forward_id=forward_id,
                chat_record=chat_record,
                msg_idx=_message_index(event),
            )

    def _append(
        self,
        platform: str,
        bot_id: str,
        kind: str,
        target_id: str,
        *,
        message_id: str,
        user_id: str,
        user_name: str,
        text: str,
        images: int,
        direction: str,
        media: list[Any],
        created_at: int | None = None,
        mentions: list[dict[str, str]] | None = None,
        reply: dict[str, str] | None = None,
        forward: bool = False,
        forward_id: str = "",
        chat_record: bool = False,
        msg_idx: str = "",
    ) -> None:
        key = (platform, bot_id, kind, target_id)
        with self._lock:
            bucket = self._messages.get(key)
            if bucket is None:
                bucket = deque(maxlen=MESSAGES_PER_TARGET)
                self._messages[key] = bucket
            if message_id and any(item["message_id"] == message_id for item in bucket):
                return
            self._sequence += 1
            item = {
                "id": self._sequence,
                "message_id": message_id,
                "user_id": user_id,
                "user_name": user_name,
                "text": text,
                "images": images,
                "recalled": 0,
                "created_at": int(time.time()) if created_at is None else created_at,
                "direction": direction,
                "media": media,
                "mentions": mentions or [],
                "reply": reply,
                "forward": forward,
                "forward_id": forward_id,
                "chat_record": chat_record,
                "msg_idx": msg_idx,
            }
            bucket.append(item)
            subscribers = tuple(self._subscribers.get(key, ()))
            loop = self._loop
            if loop is not None:
                for queue in subscribers:
                    try:
                        loop.call_soon_threadsafe(self._offer, queue, dict(item))
                    except RuntimeError:
                        pass

    # ---------- 查询 ----------

    def messages(
        self,
        platform: str,
        bot_id: str,
        target_id: str,
        *,
        kind: str = "group",
        limit: int = 50,
        before_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """按时间倒序返回进程内消息，before_id 用于翻页。"""
        key = (platform, bot_id, kind, target_id)
        with self._lock:
            items = list(self._messages.get(key, ()))
        if before_id is not None:
            items = [item for item in items if item["id"] < before_id]
        items.reverse()
        return [dict(item) for item in items[:limit]]

    def message_direction(self, platform: str, bot_id: str, message_id: str) -> str:
        """返回消息方向；未知消息返回空串。"""
        with self._lock:
            for (item_platform, item_bot, _, _), bucket in self._messages.items():
                if item_platform != platform or item_bot != bot_id:
                    continue
                for item in bucket:
                    if item["message_id"] == message_id:
                        return str(item["direction"])
        return ""

    def mark_recalled(self, platform: str, bot_id: str, message_id: str) -> None:
        with self._lock:
            for (item_platform, item_bot, _, _), bucket in self._messages.items():
                if item_platform != platform or item_bot != bot_id:
                    continue
                for item in bucket:
                    if item["message_id"] == message_id:
                        item["recalled"] = 1

    def prune_media_cache(self) -> int:
        """删除没有被当前内存消息引用的媒体文件；刚写入的文件留 10 分钟宽限。"""
        directory = cache_dir("botops")
        keep: set[str] = set()
        with self._lock:
            for bucket in self._messages.values():
                for item in bucket:
                    for value in item.get("media", ()):
                        source = value if isinstance(value, str) else str(value.get("src") or "")
                        if source.startswith("local:"):
                            keep.add(Path(source.removeprefix("local:")).stem)
                        elif source.startswith(("http://", "https://")):
                            keep.add(sha256(source.encode("utf-8")).hexdigest())
        removed = 0
        now = time.time()
        for folder in (directory, directory / "thumbs"):
            if not folder.is_dir():
                continue
            for path in folder.iterdir():
                if not path.is_file() or path.stem in keep:
                    continue
                try:
                    if now - path.stat().st_mtime < 600:
                        continue
                    path.unlink()
                    removed += 1
                except OSError:
                    continue
        return removed

    # ---------- 目标持久化 ----------

    def targets(self, platform: str, bot_id: str, kind: str) -> list[dict[str, Any]]:
        connection = self._connect()
        try:
            rows = connection.execute(
                """
                SELECT target_id, name, last_seen, pinned
                FROM botops_targets
                WHERE platform = ? AND bot_id = ? AND kind = ?
                ORDER BY pinned DESC, last_seen DESC
                """,
                (platform, bot_id, kind),
            ).fetchall()
        finally:
            connection.close()
        return [dict(row) for row in rows]

    def groups(self, platform: str, bot_id: str) -> list[dict[str, Any]]:
        return [
            {
                "group_id": row["target_id"],
                "name": row["name"],
                "last_seen": row["last_seen"],
                "pinned": bool(row["pinned"]),
            }
            for row in self.targets(platform, bot_id, "group")
        ]

    def privates(self, platform: str, bot_id: str) -> list[dict[str, Any]]:
        return [
            {
                "user_id": row["target_id"],
                "name": row["name"],
                "last_seen": row["last_seen"],
                "pinned": bool(row["pinned"]),
            }
            for row in self.targets(platform, bot_id, "private")
        ]

    def set_target_name(self, platform: str, bot_id: str, kind: str, target_id: str, name: str) -> None:
        if not name:
            return
        connection = self._connect()
        try:
            connection.execute(
                """
                INSERT INTO botops_targets (platform, bot_id, kind, target_id, name, last_seen)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(platform, bot_id, kind, target_id)
                DO UPDATE SET name = excluded.name
                """,
                (platform, bot_id, kind, target_id, name, int(time.time())),
            )
            connection.commit()
        finally:
            connection.close()

    def set_group_name(self, platform: str, bot_id: str, group_id: str, name: str) -> None:
        self.set_target_name(platform, bot_id, "group", group_id, name)

    def set_pinned(self, platform: str, bot_id: str, kind: str, target_id: str, pinned: bool) -> None:
        """置顶状态立即落库，按会话独立保存。"""
        connection = self._connect()
        try:
            connection.execute(
                """
                INSERT INTO botops_targets
                    (platform, bot_id, kind, target_id, name, last_seen, pinned)
                VALUES (?, ?, ?, ?, '', ?, ?)
                ON CONFLICT(platform, bot_id, kind, target_id)
                DO UPDATE SET pinned = excluded.pinned
                """,
                (platform, bot_id, kind, target_id, int(time.time()), 1 if pinned else 0),
            )
            connection.commit()
        finally:
            connection.close()

    def touch_target(self, platform: str, bot_id: str, kind: str, target_id: str, name: str = "") -> None:
        connection = self._connect()
        try:
            connection.execute(
                """
                INSERT INTO botops_targets (platform, bot_id, kind, target_id, name, last_seen)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(platform, bot_id, kind, target_id)
                DO UPDATE SET
                    last_seen = excluded.last_seen,
                    name = CASE
                        WHEN excluded.name != '' THEN excluded.name
                        ELSE botops_targets.name
                    END
                """,
                (platform, bot_id, kind, target_id, name, int(time.time())),
            )
            connection.commit()
        finally:
            connection.close()

    def touch_group(self, platform: str, bot_id: str, group_id: str) -> None:
        self.touch_target(platform, bot_id, "group", group_id)

    def remove_target(self, platform: str, bot_id: str, kind: str, target_id: str) -> None:
        connection = self._connect()
        try:
            connection.execute(
                "DELETE FROM botops_targets WHERE platform = ? AND bot_id = ? AND kind = ? AND target_id = ?",
                (platform, bot_id, kind, target_id),
            )
            connection.commit()
        finally:
            connection.close()
        key = (platform, bot_id, kind, target_id)
        with self._lock:
            self._messages.pop(key, None)
            self._target_writes.pop(key, None)

    def remove_group(self, platform: str, bot_id: str, group_id: str) -> None:
        self.remove_target(platform, bot_id, "group", group_id)

    def record_outbound(
        self,
        platform: str,
        bot_id: str,
        target_id: str,
        *,
        kind: str = "group",
        message_id: str = "",
        text: str = "",
        images: int = 0,
        media: list[Any] | None = None,
        user_name: str = "控制台",
        mentions: list[dict[str, str]] | None = None,
        reply: dict[str, str] | None = None,
        forward: bool = False,
    ) -> None:
        """记录控制台发出的消息；只进内存，不写消息表。"""
        self._touch_if_due(platform, bot_id, kind, target_id)
        self._append(
            platform,
            bot_id,
            kind,
            target_id,
            message_id=message_id,
            user_id=bot_id,
            user_name=user_name,
            text=text,
            images=images,
            direction="out",
            media=list(media or []),
            mentions=mentions,
            reply=reply,
            forward=forward,
        )
