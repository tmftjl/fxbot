"""Bot 操作台会话、有限历史与最近消息媒体缓存。"""

from __future__ import annotations

import os
import time
import base64
import shutil
import asyncio
import threading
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
from ..db.resources import SQLiteDatabase
from .bot_ops_media import CACHE_LOCK, make_room, dimensions, save_bytes, image_dimensions
from .bot_ops_history import BotOpsHistory

DATABASE_NAME = "bot_ops.db"
"""群/私聊目标；消息另存有限容量的历史数据库。"""

MESSAGES_PER_TARGET = 100
"""每个会话只保留最近 N 条消息（进程内）。"""

MAX_CACHED_TARGETS = 128
"""内存仅保留活跃会话；其余会话从有限历史库读取。"""

TARGET_WRITE_INTERVAL = 60.0
"""同一目标最多每分钟写一次 SQLite，避免每条消息都落库。"""

CACHE_CLEAN_INTERVAL = 60
"""历史和媒体缓存维护间隔。"""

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
    media_dimensions: list[dict[str, int]] = field(default_factory=list)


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


def _save_media_bytes(data: bytes) -> str | None:
    path = save_bytes(data, _media_ext(data))
    return f"local:{path.name}" if path else None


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
        if suffix == ".jpeg":
            suffix = ".jpg"
        digest = sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        name = f"{digest.hexdigest()}{suffix or '.bin'}"
        target = cache_dir("botops") / name
        with CACHE_LOCK:
            if target.is_file():
                return f"local:{name}"
            if not make_room(path.stat().st_size):
                return None
            try:
                os.link(path, target)
            except OSError:
                shutil.copyfile(path, target)
        return f"local:{name}"
    except OSError:
        return None


def _media_value(source: Any, kind: str, size: dict[str, int] | None = None) -> Any:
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
    entry = {"type": kind, "src": value}
    if kind == "image":
        measured = size or {}
        if not measured and value.startswith("local:"):
            measured = image_dimensions(cache_dir("botops") / value.removeprefix("local:"))
        entry.update(measured)
    return entry


_FILE_EXTENSIONS = {
    "image": {".png", ".jpg", ".jpeg", ".gif", ".webp"},
    "video": {".mp4", ".webm", ".mov", ".mkv"},
    "voice": {".ogg", ".mp3", ".wav", ".m4a", ".amr", ".silk"},
}


def _file_name(data: dict[str, Any]) -> str:
    """取文件段的展示名；没有 name 时退回 file 字段的文件名部分。"""
    name = data.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    source = data.get("file")
    if isinstance(source, str) and source.strip():
        return source.strip().replace("\\", "/").rsplit("/", 1)[-1]
    return ""


def _file_kind(name: str) -> str:
    """按扩展名判定文件段应展示成图片、视频、语音还是文件卡片。"""
    suffix = Path(name).suffix.lower()
    for kind, extensions in _FILE_EXTENSIONS.items():
        if suffix in extensions:
            return kind
    return "file"


def _file_media(segment: Any) -> tuple[str, dict[str, Any]]:
    """把 file/onlinefile 消息段转成媒体引用；图片类同时可显示缩略图。"""
    name = _file_name(segment.data)
    kind = _file_kind(name)
    source = segment.data.get("url") or segment.data.get("file")
    value = _media_value(source, kind)
    entry = value if value is not None else {"type": "file", "src": ""}
    if entry["type"] == "file":
        entry["name"] = name
        size = segment.data.get("file_size")
        if isinstance(size, str) and size.isdecimal():
            size = int(size)
        if type(size) is int and size >= 0:
            entry["size"] = size
    return kind, entry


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
    """历史可靠落盘后推送；内存只缓存近期消息。"""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (data_dir("db") / DATABASE_NAME)
        self.database = SQLiteDatabase(self.path)
        self._queue: asyncio.Queue[Any] | None = None
        self._writer: asyncio.Task | None = None
        self._cleanup: asyncio.Task | None = None
        self._last_history_maintenance = 0.0
        self._lock = threading.Lock()
        self._write_lock = threading.RLock()
        self._closed = False
        self._storage_lock = threading.RLock()
        self._history: BotOpsHistory | None = None
        self._messages: dict[tuple[str, str, str, str], deque[dict[str, Any]]] = {}
        self._subscribers: dict[tuple[str, str, str, str], set[asyncio.Queue]] = {}
        self._activity_subscribers: set[asyncio.Queue] = set()
        self._target_writes: dict[tuple[str, str, str, str], float] = {}
        self._target_ensures: dict[tuple[str, str, str, str], float] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        # 用时间戳做起点，进程重启后新消息 ID 仍大于旧 ID。
        self._sequence = int(time.time() * 1000)
        self._batch = threading.local()

    @property
    def history(self) -> BotOpsHistory:
        self._initialize_storage()
        assert self._history is not None
        return self._history

    def _initialize_storage(self) -> None:
        with self._storage_lock:
            if self._history is not None and not self._closed:
                return
            self._init()
            history = BotOpsHistory(self.path.with_name(f"{self.path.stem}_history.db"))
            self._sequence = max(self._sequence, history.max_id())
            self._history = history
            self._closed = False

    def _init(self) -> None:
        self.database.initialize(SCHEMA)
        with self.database.write() as connection:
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

    # ---------- 后台写入 ----------

    async def start(self, application: Any) -> None:
        """启动后台写入任务，事件分发只入队，不等待 SQLite。"""
        if self._writer is not None and not self._writer.done():
            return
        # 初始化迁移需要完成后才接收消息，但不能同步阻塞事件循环。
        await asyncio.to_thread(self._initialize_storage)
        self._loop = asyncio.get_running_loop()
        self._queue = asyncio.Queue(maxsize=2000)
        self._writer = application.spawn(self._run(), name="bot-ops-writer")
        self._cleanup = application.spawn(self._cleanup_loop(), name="bot-ops-cleanup")

    async def stop(self) -> None:
        writer, self._writer = self._writer, None
        cleanup, self._cleanup = self._cleanup, None
        queue = self._queue
        if queue is not None and writer is not None and not writer.done():
            await queue.join()
        self._queue = None
        for task in (writer, cleanup):
            if task is None or task.done():
                continue
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        if queue is not None:
            pending = []
            while not queue.empty():
                pending.append(queue.get_nowait())
            if pending:
                await asyncio.to_thread(self._record_batch, pending)
                for _ in pending:
                    queue.task_done()

        if self._history is not None and not self._closed:
            await asyncio.to_thread(self._history.close)
            self._closed = True

    async def _run(self) -> None:
        queue = self._queue
        if queue is None:
            return
        while True:
            item = await queue.get()
            batch = [item]
            while len(batch) < 64 and not queue.empty():
                batch.append(queue.get_nowait())
            try:
                work = asyncio.create_task(asyncio.to_thread(self._record_batch, batch))
                try:
                    await asyncio.shield(work)
                except asyncio.CancelledError:
                    await work
                    raise
            except Exception:
                logger.opt(exception=True).warning("[BotOps] 记录会话消息失败")
            finally:
                for _ in batch:
                    queue.task_done()

    def _record_batch(self, batch: list[Any]) -> None:
        with self._write_lock:
            self._batch.records = []
            try:
                for item in batch:
                    if isinstance(item, Event):
                        self._record(item)
                    elif isinstance(item, Outbound):
                        self._record_send_sync(item)
                self._flush_batch()
            finally:
                del self._batch.records

    def _flush_batch(self) -> None:
        records = self._batch.records
        inserted = {item["id"] for item in self.history.append_many(records)}
        for key, item in records:
            if item["id"] in inserted:
                self._publish(key, item)
        records.clear()

    async def _cleanup_loop(self) -> None:
        """定期维护七天历史和每个会话最近 100 条消息的媒体。"""
        while True:
            try:
                await asyncio.to_thread(self.history.prune)
                if time.monotonic() - self._last_history_maintenance >= 3600:
                    await asyncio.to_thread(self.history.maintain)
                    self._last_history_maintenance = time.monotonic()
                removed = await asyncio.to_thread(self._prune_media_locked)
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
        await queue.put(event)
        return True

    async def record_send(self, bot: Any, target: Any, message: Any, result: Any) -> None:
        """发送记录器：命令回复等所有出站消息也进入 BotOps 会话。"""
        if target.kind not in {"group", "private"}:
            return
        text, mentions, reply, forward = _format_segments(message.segments)
        sources: list[tuple[str, Any]] = []
        sizes: list[dict[str, int]] = []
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
            sizes.append(dimensions(segment.data))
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
            media_dimensions=sizes,
        )
        queue = self._queue
        if queue is None:
            await asyncio.to_thread(self._record_send_sync, item)
            return
        await queue.put(item)

    def subscribe(self, platform: str, bot_id: str, kind: str, target_id: str) -> asyncio.Queue:
        """订阅某个会话的新消息。"""
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        key = (platform, bot_id, kind, target_id)
        with self._lock:
            self._subscribers.setdefault(key, set()).add(queue)
        return queue

    def subscribe_activity(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        with self._lock:
            self._activity_subscribers.add(queue)
        return queue

    def unsubscribe_activity(self, queue: asyncio.Queue) -> None:
        with self._lock:
            self._activity_subscribers.discard(queue)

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
            # 丢弃过期积压，明确要求客户端重同步，禁止静默漏消息。
            while not queue.empty():
                queue.get_nowait()
            queue.put_nowait({"resync": True})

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

    def _ensure_if_due(
        self,
        platform: str,
        bot_id: str,
        kind: str,
        target_id: str,
        name: str = "",
    ) -> None:
        """非消息事件只登记目标，不刷新排序时间；同样按分钟节流。"""
        key = (platform, bot_id, kind, target_id)
        now = time.monotonic()
        with self._lock:
            last = self._target_ensures.get(key)
            if last is not None and now - last < TARGET_WRITE_INTERVAL:
                return
            self._target_ensures[key] = now
        self.ensure_target(platform, bot_id, kind, target_id, name=name)

    def _record_send_sync(self, item: Outbound) -> None:
        media: list[Any] = []
        for index, (kind, source) in enumerate(item.sources):
            size = item.media_dimensions[index] if index < len(item.media_dimensions) else None
            value = _media_value(source, kind, size)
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
            if kind == "file":
                name = str(value.get("name") or "") if isinstance(value, dict) else ""
                return f"[文件] {name}".strip()
            if kind == "video":
                return "[视频]"
            if kind == "voice":
                return "[语音]"
            return "[图片]"
        if item.get("images"):
            return "[图片]"
        return ""

    def _reply_from_cache(self, key: tuple[str, str, str, str], reply: Any) -> Any:
        """从同会话的近期缓存或持久历史补全引用摘要。"""
        if not isinstance(reply, dict):
            return reply
        index = str(reply.get("index") or "")
        message_id = str(reply.get("message_id") or "")
        if not index and not message_id:
            return reply
        with self._lock:
            pending = [item for item_key, item in getattr(self._batch, "records", []) if item_key == key]
            buckets = [pending, self._messages.get(key)]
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
        item = self.history.find_reply(key, message_id)
        if item is not None:
            return {**reply, "text": self._message_preview(item),
                    "user_name": reply.get("user_name") or item.get("user_name", "")}
        return reply

    def _record(self, event: Event) -> None:
        if event.event_type == "message_deleted" and event.message_id:
            if getattr(self._batch, "records", None):
                self._flush_batch()
            self.mark_recalled(event.platform, event.bot_id, event.message_id)
            return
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
        if not target_id:
            return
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
                value = _media_value(source, "image", dimensions(segment.data))
                if value is not None:
                    media.append(value)
                continue
            if segment.type in {"video", "voice", "audio", "record"}:
                media_kind = "video" if segment.type == "video" else "voice"
                source = segment.data.get("url") or segment.data.get("file")
                value = _media_value(source, media_kind)
                media.append(value if value is not None else {"type": media_kind, "src": ""})
                continue
            # 群文件/文件消息：QQ 官方是 file，OneBot 是 onebot11:file 或 onlinefile。
            if segment.type == "file" or segment.type.rsplit(":", 1)[-1] in {"file", "onlinefile"}:
                media_kind, entry = _file_media(segment)
                if media_kind == "image":
                    images += 1
                media.append(entry)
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
        # 只有消息能改变会话排序；按钮点击、审核、群通知只登记目标。
        if event.is_message:
            self._touch_if_due(event.platform, event.bot_id, kind, target_id, name=name)
        else:
            self._ensure_if_due(event.platform, event.bot_id, kind, target_id, name=name)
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
        with self._write_lock:
            key = (platform, bot_id, kind, target_id)
            reply = self._reply_from_cache(key, reply)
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
                    "revision": self._sequence,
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
            records = getattr(self._batch, "records", None)
            if records is not None:
                records.append((key, item))
            elif self.history.append(key, item):
                self._publish(key, item)

    def _publish(self, key: tuple[str, str, str, str], item: dict[str, Any]) -> None:
        with self._lock:
            bucket = self._messages.pop(key, None)
            if bucket is None:
                bucket = deque(maxlen=MESSAGES_PER_TARGET)
            self._messages[key] = bucket
            while len(self._messages) > MAX_CACHED_TARGETS:
                self._messages.pop(next(iter(self._messages)))
            if item["recalled"]:
                for previous in bucket:
                    if previous["id"] == item["id"]:
                        previous["recalled"] = 1
            else:
                bucket.append(item)
            subscribers = tuple(self._subscribers.get(key, ()))
            loop = self._loop
            if loop is not None:
                if not item["recalled"]:
                    activity = {"platform": key[0], "bot_id": key[1], "kind": key[2],
                                "target_id": key[3], "activity_id": item["id"],
                                "last_seen": item["created_at"],
                                "name": item["user_name"] if key[2] == "private" and item["direction"] == "in" else ""}
                    for queue in tuple(self._activity_subscribers):
                        try:
                            loop.call_soon_threadsafe(self._offer, queue, activity)
                        except RuntimeError:
                            pass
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
        after_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """按 ID 倒序读取有限历史，支持前后游标。"""
        return self.history.messages((platform, bot_id, kind, target_id), limit, before_id, after_id)

    def message_direction(self, platform: str, bot_id: str, message_id: str) -> str:
        """返回消息方向；未知消息返回空串。"""
        return self.history.direction(platform, bot_id, message_id)

    def mark_recalled(self, platform: str, bot_id: str, message_id: str) -> None:
        with self._write_lock:
            with self._lock:
                self._sequence += 1
                revision = self._sequence
            for key, item in self.history.recall(platform, bot_id, message_id, revision):
                self._publish(key, item)

    def prune_media_cache(self) -> int:
        """保留各会话最近 100 条媒体引用，清理孤立文件并执行全局容量预算。"""
        directory = cache_dir("botops")
        keep: set[str] = set()
        for source in self.history.media_sources():
            if source.startswith("local:"):
                keep.add(Path(source.removeprefix("local:")).stem)
            elif source.startswith(("http://", "https://")):
                keep.add(sha256(source.encode("utf-8")).hexdigest())
        removed = 0
        now = time.time()
        files: list[tuple[Path, Any]] = []
        for folder in (directory, directory / "thumbs"):
            if not folder.is_dir():
                continue
            for path in folder.iterdir():
                if not path.is_file():
                    continue
                try:
                    stat = path.stat()
                    old_thumb = folder.name == "thumbs" and not path.name.endswith("-exif2.jpg")
                    if old_thumb or (path.stem.removesuffix("-exif2") not in keep and now - stat.st_mtime >= 600):
                        path.unlink()
                        removed += 1
                    else:
                        files.append((path, stat))
                except OSError:
                    continue
        total = sum(stat.st_size for _, stat in files)
        for path, stat in sorted(files, key=lambda pair: pair[1].st_mtime):
            if total <= 500 * 1024 * 1024:
                break
            try:
                path.unlink()
                total -= stat.st_size
                removed += 1
            except OSError:
                continue
        return removed

    def _prune_media_locked(self) -> int:
        with CACHE_LOCK:
            return self.prune_media_cache()

    def update_groups(self, platform: str, bot_id: str, groups: list[dict[str, Any]]) -> None:
        self._initialize_storage()
        with self.database.write() as connection:
            connection.executemany(
                "INSERT INTO botops_targets(platform,bot_id,kind,target_id,name,last_seen) "
                "VALUES (?,?,'group',?,?,0) ON CONFLICT(platform,bot_id,kind,target_id) "
                "DO UPDATE SET name=CASE WHEN excluded.name!='' THEN excluded.name ELSE botops_targets.name END",
                [(platform, bot_id, str(item["group_id"]), str(item.get("group_name") or ""))
                 for item in groups if isinstance(item, dict) and item.get("group_id")],
            )

    # ---------- 目标持久化 ----------

    def targets(self, platform: str, bot_id: str, kind: str) -> list[dict[str, Any]]:
        self._initialize_storage()
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT target_id, name, last_seen, pinned
                FROM botops_targets
                WHERE platform = ? AND bot_id = ? AND kind = ?
                ORDER BY pinned DESC, last_seen DESC
                """,
                (platform, bot_id, kind),
            ).fetchall()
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
        self._initialize_storage()
        with self.database.write() as connection:
            connection.execute(
                """
                INSERT INTO botops_targets (platform, bot_id, kind, target_id, name, last_seen)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(platform, bot_id, kind, target_id)
                DO UPDATE SET name = excluded.name
                """,
                (platform, bot_id, kind, target_id, name, int(time.time())),
            )

    def set_group_name(self, platform: str, bot_id: str, group_id: str, name: str) -> None:
        self.set_target_name(platform, bot_id, "group", group_id, name)

    def set_pinned(self, platform: str, bot_id: str, kind: str, target_id: str, pinned: bool) -> None:
        """置顶状态立即落库，按会话独立保存。"""
        self._initialize_storage()
        with self.database.write() as connection:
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

    def touch_target(self, platform: str, bot_id: str, kind: str, target_id: str, name: str = "") -> None:
        self._initialize_storage()
        with self.database.write() as connection:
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

    def touch_group(self, platform: str, bot_id: str, group_id: str) -> None:
        self.touch_target(platform, bot_id, "group", group_id)

    def ensure_target(self, platform: str, bot_id: str, kind: str, target_id: str, name: str = "") -> None:
        """登记非消息事件涉及的目标；已存在时只补名字，不改 last_seen。"""
        self._initialize_storage()
        with self.database.write() as connection:
            connection.execute(
                """
                INSERT INTO botops_targets(platform,bot_id,kind,target_id,name,last_seen)
                VALUES (?,?,?,?,?,0)
                ON CONFLICT(platform,bot_id,kind,target_id)
                DO UPDATE SET name = CASE
                    WHEN excluded.name != '' THEN excluded.name
                    ELSE botops_targets.name
                END
                """,
                (platform, bot_id, kind, target_id, name),
            )

    def remove_target(self, platform: str, bot_id: str, kind: str, target_id: str) -> None:
        self._initialize_storage()
        with self.database.write() as connection:
            connection.execute(
                "DELETE FROM botops_targets WHERE platform = ? AND bot_id = ? AND kind = ? AND target_id = ?",
                (platform, bot_id, kind, target_id),
            )
        key = (platform, bot_id, kind, target_id)
        with self._lock:
            self._messages.pop(key, None)
            self._target_writes.pop(key, None)
            self._target_ensures.pop(key, None)
        self.history.remove(key)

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
        """保存控制台出站消息，提交后推送订阅者。"""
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
