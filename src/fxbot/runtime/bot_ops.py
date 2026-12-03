"""Bot 操作台的会话与消息记录：记录群聊/私聊，供控制台选择目标和撤回。"""

from __future__ import annotations

import json
import time
import asyncio
import sqlite3
from typing import Any
from pathlib import Path

from loguru import logger

from ..core import Event
from ..utils.paths import data_dir

DATABASE_NAME = "bot_ops.db"
"""会话与消息记录独立存放，避免和业务数据库互相影响。"""

MESSAGE_TTL_SECONDS = 7 * 24 * 3600
"""消息只保留最近 7 天，够控制台撤回和查看。"""

MAX_MESSAGES = 5000
"""总消息上限，超出后按时间从旧到新清理。"""

PRUNE_EVERY = 100
"""每记录这么多条消息清理一次。"""

KINDS = ("group", "private")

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
CREATE TABLE IF NOT EXISTS botops_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,
    bot_id TEXT NOT NULL,
    group_id TEXT NOT NULL,
    message_id TEXT,
    user_id TEXT NOT NULL DEFAULT '',
    user_name TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    images INTEGER NOT NULL DEFAULT 0,
    recalled INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    kind TEXT NOT NULL DEFAULT 'group',
    direction TEXT NOT NULL DEFAULT 'in',
    media TEXT NOT NULL DEFAULT '[]'
);
CREATE UNIQUE INDEX IF NOT EXISTS botops_message_unique
    ON botops_messages(platform, bot_id, message_id)
    WHERE message_id IS NOT NULL AND message_id != '';
"""

MESSAGE_TARGET_INDEX = """
CREATE INDEX IF NOT EXISTS botops_message_target
    ON botops_messages(platform, bot_id, kind, group_id, id DESC)
"""


class BotOpsStore:
    """SQLite 记录：目标（群/私聊）与最近消息，不保存完整消息段。"""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (data_dir("db") / DATABASE_NAME)
        self._writes = 0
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
            columns = {row[1] for row in connection.execute("pragma table_info(botops_messages)")}
            migrations = {
                "kind": "ALTER TABLE botops_messages ADD COLUMN kind TEXT NOT NULL DEFAULT 'group'",
                "direction": "ALTER TABLE botops_messages ADD COLUMN direction TEXT NOT NULL DEFAULT 'in'",
                "media": "ALTER TABLE botops_messages ADD COLUMN media TEXT NOT NULL DEFAULT '[]'",
            }
            for column, statement in migrations.items():
                if column not in columns:
                    connection.execute(statement)
            connection.execute(MESSAGE_TARGET_INDEX)
            # 旧数据没有方向列：控制台发出的和 Bot 自己发出的都算右侧。
            connection.execute(
                "UPDATE botops_messages SET direction = 'out' "
                "WHERE user_name = '控制台' OR user_id = bot_id"
            )
            tables = {row[0] for row in connection.execute("select name from sqlite_master where type='table'")}
            if "botops_groups" in tables:
                # 旧版只记录群：把已有群迁移到统一的目标表。
                connection.execute(
                    """
                    INSERT OR IGNORE INTO botops_targets
                        (platform, bot_id, kind, target_id, name, last_seen)
                    SELECT platform, bot_id, 'group', group_id, name, last_seen
                    FROM botops_groups
                    """
                )
            connection.commit()
        finally:
            connection.close()

    async def capture(self, event: Event) -> bool:
        """路由前置钩子：记录会话和消息，失败只告警，不阻断事件。"""
        try:
            await asyncio.to_thread(self._record, event)
        except Exception:
            logger.opt(exception=True).warning("[BotOps] 记录会话消息失败")
        return True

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
                (event.platform, event.bot_id, kind, target_id, name, created),
            )
            if event.is_message and event.message_id:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO botops_messages
                        (platform, bot_id, group_id, message_id, user_id, user_name, text, images,
                         created_at, kind, direction, media)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event.platform,
                        event.bot_id,
                        target_id,
                        event.message_id,
                        event.user_id,
                        event.user_name,
                        text,
                        images,
                        created,
                        kind,
                        direction,
                        json.dumps(media, ensure_ascii=False),
                    ),
                )
                self._writes += 1
            connection.commit()
        finally:
            connection.close()
        if self._writes and self._writes % PRUNE_EVERY == 0:
            self.prune()

    def prune(self) -> None:
        """清理过期消息，并保留最近 MAX_MESSAGES 条。"""
        cutoff = int(time.time()) - MESSAGE_TTL_SECONDS
        connection = self._connect()
        try:
            connection.execute("DELETE FROM botops_messages WHERE created_at < ?", (cutoff,))
            connection.execute(
                """
                DELETE FROM botops_messages
                WHERE id NOT IN (SELECT id FROM botops_messages ORDER BY id DESC LIMIT ?)
                """,
                (MAX_MESSAGES,),
            )
            connection.commit()
        finally:
            connection.close()

    def targets(self, platform: str, bot_id: str, kind: str) -> list[dict[str, Any]]:
        """返回指定类型的会话，最近活跃的在前。"""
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
        """补写会话名称；空名不覆盖已有值。"""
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

    def touch_target(self, platform: str, bot_id: str, kind: str, target_id: str) -> None:
        """记录一个还没有消息的会话（例如平台群列表里的群）。"""
        connection = self._connect()
        try:
            connection.execute(
                """
                INSERT INTO botops_targets (platform, bot_id, kind, target_id, name, last_seen)
                VALUES (?, ?, ?, ?, '', ?)
                ON CONFLICT(platform, bot_id, kind, target_id) DO NOTHING
                """,
                (platform, bot_id, kind, target_id, int(time.time())),
            )
            connection.commit()
        finally:
            connection.close()

    def touch_group(self, platform: str, bot_id: str, group_id: str) -> None:
        self.touch_target(platform, bot_id, "group", group_id)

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
        """按时间倒序返回消息，before_id 用于翻页。"""
        values: list[Any] = [platform, bot_id, target_id, kind]
        clause = ""
        if before_id is not None:
            clause = " AND id < ?"
            values.append(before_id)
        values.append(limit)
        connection = self._connect()
        try:
            rows = connection.execute(
                f"""
                SELECT id, message_id, user_id, user_name, text, images, recalled, created_at,
                       direction, media
                FROM botops_messages
                WHERE platform = ? AND bot_id = ? AND group_id = ? AND kind = ?{clause}
                ORDER BY id DESC
                LIMIT ?
                """,
                values,
            ).fetchall()
        finally:
            connection.close()
        return [dict(row) for row in rows]

    def remove_target(self, platform: str, bot_id: str, kind: str, target_id: str) -> None:
        """退群后清理该会话的记录，避免列表里残留。"""
        connection = self._connect()
        try:
            connection.execute(
                "DELETE FROM botops_messages WHERE platform = ? AND bot_id = ? AND kind = ? AND group_id = ?",
                (platform, bot_id, kind, target_id),
            )
            connection.execute(
                "DELETE FROM botops_targets WHERE platform = ? AND bot_id = ? AND kind = ? AND target_id = ?",
                (platform, bot_id, kind, target_id),
            )
            connection.commit()
        finally:
            connection.close()

    def remove_group(self, platform: str, bot_id: str, group_id: str) -> None:
        self.remove_target(platform, bot_id, "group", group_id)

    def message_direction(self, platform: str, bot_id: str, message_id: str) -> str:
        """返回消息方向；未知消息返回空串。"""
        connection = self._connect()
        try:
            row = connection.execute(
                """
                SELECT direction FROM botops_messages
                WHERE platform = ? AND bot_id = ? AND message_id = ?
                LIMIT 1
                """,
                (platform, bot_id, message_id),
            ).fetchone()
        finally:
            connection.close()
        return str(row["direction"]) if row is not None else ""

    def mark_recalled(self, platform: str, bot_id: str, message_id: str) -> None:
        connection = self._connect()
        try:
            connection.execute(
                """
                UPDATE botops_messages SET recalled = 1
                WHERE platform = ? AND bot_id = ? AND message_id = ?
                """,
                (platform, bot_id, message_id),
            )
            connection.commit()
        finally:
            connection.close()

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
        media: list[str] | None = None,
    ) -> None:
        """记录控制台自己发出的消息，方便之后撤回。"""
        connection = self._connect()
        try:
            connection.execute(
                """
                INSERT INTO botops_messages
                    (platform, bot_id, group_id, message_id, user_id, user_name, text, images,
                     created_at, kind, direction, media)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'out', ?)
                """,
                (
                    platform,
                    bot_id,
                    target_id,
                    message_id or None,
                    bot_id,
                    "控制台",
                    text,
                    images,
                    int(time.time()),
                    kind,
                    json.dumps(media or [], ensure_ascii=False),
                ),
            )
            connection.commit()
        finally:
            connection.close()
