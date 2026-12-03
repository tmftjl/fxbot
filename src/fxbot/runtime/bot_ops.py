"""Bot 操作台的会话与消息记录：目标落库，消息只保留进程内最近记录。"""

from __future__ import annotations

import time
import asyncio
import sqlite3
import threading
from uuid import uuid4
from typing import Any
from pathlib import Path
from collections import deque
from dataclasses import dataclass

from loguru import logger

from ..core import Event
from ..utils.paths import data_dir, cache_dir

DATABASE_NAME = "bot_ops.db"
"""群/私聊目标独立存放；消息不落库。"""

MESSAGES_PER_TARGET = 100
"""每个会话只保留最近 N 条消息（进程内）。"""

TARGET_WRITE_INTERVAL = 60.0
"""同一目标最多每分钟写一次 SQLite，避免每条消息都落库。"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS botops_targets (
    platform TEXT NOT NULL,
    bot_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    target_id TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    last_seen INTEGER NOT NULL,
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

    async def stop(self) -> None:
        task, self._writer = self._writer, None
        self._queue = None
        if task is not None and not task.done():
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
        sources: list[tuple[str, Any]] = []
        images = 0
        for segment in message.segments:
            if segment.type == "image":
                images += 1
            if segment.type not in {"image", "video", "voice", "audio", "record"}:
                continue
            source = segment.data.get("file") or segment.data.get("url")
            if not (isinstance(source, (bytes, str)) and source):
                continue
            kind = "video" if segment.type == "video" else "voice" if segment.type != "image" else "image"
            sources.append((kind, source))
        item = Outbound(
            platform=bot.platform,
            bot_id=bot.bot_id,
            kind=target.kind,
            target_id=target.target_id,
            text=message.plain_text(),
            message_id=_result_message_id(result),
            images=images,
            sources=sources,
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
            if isinstance(source, bytes):
                value: str | None = _save_media_bytes(source)
            elif source.startswith(("http://", "https://")):
                value = source
            else:
                value = None
            if value is None:
                continue
            if kind == "image":
                media.append(value)
            else:
                media.append({"type": kind, "src": value})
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
        )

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
        text = event.message.plain_text() if event.is_message else ""
        images = 0
        media: list[Any] = []
        for segment in event.message.segments:
            if segment.type == "image":
                images += 1
                source = segment.data.get("url") or segment.data.get("file")
                if isinstance(source, str) and source.startswith(("http://", "https://")):
                    media.append(source)
                continue
            if segment.type in {"video", "voice", "audio", "record"}:
                media_kind = "video" if segment.type == "video" else "voice"
                source = segment.data.get("url") or segment.data.get("file")
                src = (
                    source
                    if isinstance(source, str) and source.startswith(("http://", "https://"))
                    else ""
                )
                media.append({"type": media_kind, "src": src})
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

    # ---------- 目标持久化 ----------

    def targets(self, platform: str, bot_id: str, kind: str) -> list[dict[str, Any]]:
        connection = self._connect()
        try:
            rows = connection.execute(
                """
                SELECT target_id, name, last_seen
                FROM botops_targets
                WHERE platform = ? AND bot_id = ? AND kind = ?
                ORDER BY last_seen DESC
                """,
                (platform, bot_id, kind),
            ).fetchall()
        finally:
            connection.close()
        return [dict(row) for row in rows]

    def groups(self, platform: str, bot_id: str) -> list[dict[str, Any]]:
        return [
            {"group_id": row["target_id"], "name": row["name"], "last_seen": row["last_seen"]}
            for row in self.targets(platform, bot_id, "group")
        ]

    def privates(self, platform: str, bot_id: str) -> list[dict[str, Any]]:
        return [
            {"user_id": row["target_id"], "name": row["name"], "last_seen": row["last_seen"]}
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
        )
