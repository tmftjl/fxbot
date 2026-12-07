"""容量受限的操作台消息历史；媒体内容始终留在文件缓存。"""

from __future__ import annotations

import json
import time
import sqlite3
import threading
from typing import Any
from pathlib import Path

HISTORY_BYTES = 300 * 1024 * 1024
HISTORY_DAYS = 7


class BotOpsHistory:
    def __init__(self, path: Path) -> None:
        self._lock = threading.RLock()
        self.connection = sqlite3.connect(path, check_same_thread=False, timeout=5)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA auto_vacuum=INCREMENTAL")
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA journal_size_limit=8388608")
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY,
                platform TEXT NOT NULL, bot_id TEXT NOT NULL,
                kind TEXT NOT NULL, target_id TEXT NOT NULL,
                message_id TEXT NOT NULL, created_at INTEGER NOT NULL,
                payload TEXT NOT NULL, revision INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS history_conversation
                ON history(platform, bot_id, kind, target_id, id);
            CREATE UNIQUE INDEX IF NOT EXISTS history_identity
                ON history(platform, bot_id, kind, target_id, message_id)
                WHERE message_id != '';
            CREATE INDEX IF NOT EXISTS history_age ON history(created_at);
            CREATE INDEX IF NOT EXISTS history_changes ON history(platform, bot_id, kind, target_id, revision);
        """)
        self.connection.commit()
        self.prune()

    def max_id(self) -> int:
        with self._lock:
            return int(self.connection.execute("SELECT COALESCE(MAX(revision), 0) FROM history").fetchone()[0])

    def activities(self) -> list[dict[str, Any]]:
        """每个会话只发送最新消息摘要，不把其他会话正文推给页面。"""
        with self._lock:
            rows = self.connection.execute(
                "SELECT h.platform,h.bot_id,h.kind,h.target_id,h.id,h.created_at,h.payload "
                "FROM history h JOIN (SELECT MAX(id) AS id FROM history WHERE created_at>=? "
                "GROUP BY platform,bot_id,kind,target_id) latest ON latest.id=h.id",
                (int(time.time()) - HISTORY_DAYS * 86400,),
            ).fetchall()
        result = []
        for row in rows:
            item = json.loads(row["payload"])
            result.append({
                "platform": row["platform"], "bot_id": row["bot_id"], "kind": row["kind"],
                "target_id": row["target_id"], "activity_id": row["id"], "last_seen": row["created_at"],
                "name": item["user_name"] if row["kind"] == "private" and item["direction"] == "in" else "",
            })
        return result

    def append(self, key: tuple[str, str, str, str], item: dict[str, Any]) -> bool:
        return bool(self.append_many([(key, item)]))

    def append_many(self, records: list[tuple[tuple[str, str, str, str], dict[str, Any]]]) -> list[dict[str, Any]]:
        inserted = []
        with self._lock, self.connection:
            for key, item in records:
                cursor = self.connection.execute(
                    "INSERT OR IGNORE INTO history VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        item["id"],
                        *key,
                        item["message_id"],
                        item["created_at"],
                        json.dumps(item, ensure_ascii=False, separators=(",", ":")),
                        item["revision"],
                    ),
                )
                if cursor.rowcount:
                    inserted.append(item)
        with self._lock:
            over_budget = self._used_bytes() > HISTORY_BYTES - 16 * 1024 * 1024
        if over_budget:
            self.prune()
        return inserted

    def close(self) -> None:
        with self._lock:
            self.connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.connection.close()

    def remove(self, key: tuple[str, str, str, str]) -> None:
        with self._lock, self.connection:
            self.connection.execute("DELETE FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=?", key)

    def messages(
        self, key: tuple[str, str, str, str], limit: int, before: int | None = None, after: int | None = None
    ) -> list[dict[str, Any]]:
        where = "platform=? AND bot_id=? AND kind=? AND target_id=? AND created_at>=?"
        params: list[Any] = [*key, int(time.time()) - HISTORY_DAYS * 86400]
        if before is not None:
            where += " AND id<?"
            params.append(before)
        if after is not None:
            where += " AND id>?"
            params.append(after)
        with self._lock:
            rows = self.connection.execute(
                f"SELECT payload FROM history WHERE {where} ORDER BY id DESC LIMIT ?",
                (*params, limit),
            ).fetchall()
            cutoff = self.connection.execute(
                "SELECT id FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=? "
                "ORDER BY id DESC LIMIT 1 OFFSET 99",
                key,
            ).fetchone()
        items = [json.loads(row[0]) for row in rows]
        for item in items:
            if cutoff is not None and item["id"] < cutoff[0]:
                item["media_expired"] = bool(
                    item.get("media") or item.get("images") or item.get("chat_record") or item.get("forward")
                )
                item["media"] = []
        return items

    def direction(self, platform: str, bot_id: str, message_id: str) -> str:
        with self._lock:
            row = self.connection.execute(
                "SELECT payload FROM history WHERE platform=? AND bot_id=? AND message_id=? ORDER BY id DESC LIMIT 1",
                (platform, bot_id, message_id),
            ).fetchone()
        return str(json.loads(row[0])["direction"]) if row else ""

    def find_reply(self, key: tuple[str, str, str, str], message_id: str) -> dict[str, Any] | None:
        if not message_id:
            return None
        with self._lock:
            row = self.connection.execute(
                "SELECT payload FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=? "
                "AND message_id!='' AND message_id=? AND created_at>=?",
                (*key, message_id, int(time.time()) - HISTORY_DAYS * 86400),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def recall(
        self,
        platform: str,
        bot_id: str,
        message_id: str,
        revision: int,
    ) -> list[tuple[tuple[str, str, str, str], dict[str, Any]]]:
        changed = []
        with self._lock, self.connection:
            rows = self.connection.execute(
                "SELECT * FROM history WHERE platform=? AND bot_id=? AND message_id=?",
                (platform, bot_id, message_id),
            ).fetchall()
            for row in rows:
                item = json.loads(row["payload"])
                item["recalled"] = 1
                item["revision"] = revision
                self.connection.execute(
                    "UPDATE history SET payload=?,revision=? WHERE id=?",
                    (json.dumps(item, ensure_ascii=False), revision, item["id"]),
                )
                changed.append(((row["platform"], row["bot_id"], row["kind"], row["target_id"]), item))
        return changed

    def cursor(self, key: tuple[str, str, str, str]) -> int:
        with self._lock:
            return int(
                self.connection.execute(
                    "SELECT COALESCE(MAX(revision),0) FROM history "
                    "WHERE platform=? AND bot_id=? AND kind=? AND target_id=?",
                    key,
                ).fetchone()[0]
            )

    def changes(self, key: tuple[str, str, str, str], cursor: int, limit: int = 101) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.connection.execute(
                "SELECT payload FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=? "
                "AND revision>? AND created_at>=? ORDER BY revision LIMIT ?",
                (*key, cursor, int(time.time()) - HISTORY_DAYS * 86400, limit),
            ).fetchall()
        items = [json.loads(row[0]) for row in rows]
        # 同步事件不恢复超过 100 条窗口的媒体。
        with self._lock:
            cutoff = self.connection.execute(
                "SELECT id FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=? "
                "ORDER BY id DESC LIMIT 1 OFFSET 99",
                key,
            ).fetchone()
        for item in items:
            if cutoff and item["id"] < cutoff[0]:
                item["media_expired"] = bool(
                    item.get("media") or item.get("images") or item.get("chat_record") or item.get("forward")
                )
                item["media"] = []
        return items

    def media_sources(self) -> set[str]:
        with self._lock:
            rows = self.connection.execute(
                """
                SELECT payload FROM (
                    SELECT payload, ROW_NUMBER() OVER (
                        PARTITION BY platform, bot_id, kind, target_id ORDER BY id DESC
                    ) AS position FROM history WHERE created_at>=?
                ) WHERE position<=100
            """,
                (int(time.time()) - HISTORY_DAYS * 86400,),
            ).fetchall()
        return {
            value if isinstance(value, str) else str(value.get("src") or "")
            for row in rows
            for value in json.loads(row[0]).get("media", [])
        }

    def prune(self) -> None:
        with self._lock:
            db = self.connection
            with db:
                db.execute("DELETE FROM history WHERE created_at<?", (int(time.time()) - HISTORY_DAYS * 86400,))
                # 控制实际使用的页数，同时给索引、WAL 和下一批写入预留空间。
                while self._used_bytes() > HISTORY_BYTES - 16 * 1024 * 1024:
                    db.execute("DELETE FROM history WHERE id IN (SELECT id FROM history ORDER BY id LIMIT 1000)")
            db.execute("PRAGMA wal_checkpoint(PASSIVE)")
            db.execute("PRAGMA incremental_vacuum(4096)")

    def _used_bytes(self) -> int:
        db = self.connection
        return (
            db.execute("PRAGMA page_count").fetchone()[0] - db.execute("PRAGMA freelist_count").fetchone()[0]
        ) * db.execute("PRAGMA page_size").fetchone()[0]
