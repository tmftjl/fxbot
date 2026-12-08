"""Bot 操作台的会话元数据：目标、置顶与最近活跃时间；消息历史在核心。"""

from __future__ import annotations

import time
import asyncio
import threading
from typing import Any
from pathlib import Path

from loguru import logger

from ..core import Event
from ..utils.paths import data_dir
from ..db.resources import SQLiteDatabase

DATABASE_NAME = "bot_ops.db"
"""会话目标与置顶；消息正文不在这个库。"""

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
    pinned INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (platform, bot_id, kind, target_id)
);
"""


class BotOpsStore:
    """只维护会话元数据；消息的写入、读取和清理都由核心历史服务负责。"""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (data_dir("db") / DATABASE_NAME)
        self.database = SQLiteDatabase(self.path)
        self._queue: asyncio.Queue[Event] | None = None
        self._writer: asyncio.Task | None = None
        self._lock = threading.Lock()
        self._target_writes: dict[tuple[str, str, str, str], float] = {}
        self._target_ensures: dict[tuple[str, str, str, str], float] = {}
        self._init()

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

    # ---------- 元数据观察 ----------

    async def start(self, application: Any) -> None:
        if self._writer is not None and not self._writer.done():
            return
        self._queue = asyncio.Queue(maxsize=2000)
        self._writer = application.spawn(self._run(), name="bot-ops-targets")

    async def stop(self) -> None:
        writer, self._writer = self._writer, None
        queue, self._queue = self._queue, None
        if queue is not None:
            while not queue.empty():
                event = queue.get_nowait()
                try:
                    await asyncio.to_thread(self._observe, event)
                except Exception:
                    logger.opt(exception=True).warning("[BotOps] 记录会话目标失败")
                finally:
                    queue.task_done()
        if writer is not None and not writer.done():
            writer.cancel()
            try:
                await writer
            except asyncio.CancelledError:
                pass

    async def _run(self) -> None:
        queue = self._queue
        if queue is None:
            return
        while True:
            event = await queue.get()
            try:
                await asyncio.to_thread(self._observe, event)
            except Exception:
                logger.opt(exception=True).warning("[BotOps] 记录会话目标失败")
            finally:
                queue.task_done()

    async def observe(self, event: Event) -> bool:
        """路由前置钩子：只更新目标元数据，不碰消息历史。"""
        queue = self._queue
        if queue is None:
            try:
                await asyncio.to_thread(self._observe, event)
            except Exception:
                logger.opt(exception=True).warning("[BotOps] 记录会话目标失败")
            return True
        await queue.put(event)
        return True

    def _observe(self, event: Event) -> None:
        kind = (
            "group"
            if event.target.kind == "group"
            else "private"
            if event.target.kind == "private"
            else ""
        )
        target_id = event.target.target_id
        if not kind or not target_id:
            return
        name = event.user_name if kind == "private" else ""
        if event.is_message:
            self._touch_if_due(event.platform, event.bot_id, kind, target_id, name=name)
        else:
            self._ensure_if_due(event.platform, event.bot_id, kind, target_id, name=name)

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

    # ---------- 目标持久化 ----------

    def update_groups(self, platform: str, bot_id: str, groups: list[dict[str, Any]]) -> None:
        with self.database.write() as connection:
            connection.executemany(
                "INSERT INTO botops_targets(platform,bot_id,kind,target_id,name,last_seen) "
                "VALUES (?,?,'group',?,?,0) ON CONFLICT(platform,bot_id,kind,target_id) "
                "DO UPDATE SET name=CASE WHEN excluded.name!='' THEN excluded.name ELSE botops_targets.name END",
                [(platform, bot_id, str(item["group_id"]), str(item.get("group_name") or ""))
                 for item in groups if isinstance(item, dict) and item.get("group_id")],
            )

    def targets(self, platform: str, bot_id: str, kind: str) -> list[dict[str, Any]]:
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
        with self.database.write() as connection:
            connection.execute(
                "DELETE FROM botops_targets WHERE platform = ? AND bot_id = ? AND kind = ? AND target_id = ?",
                (platform, bot_id, kind, target_id),
            )
        key = (platform, bot_id, kind, target_id)
        with self._lock:
            self._target_writes.pop(key, None)
            self._target_ensures.pop(key, None)

    def remove_group(self, platform: str, bot_id: str, group_id: str) -> None:
        self.remove_target(platform, bot_id, "group", group_id)
