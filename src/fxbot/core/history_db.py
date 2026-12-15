"""有限历史：独立读连接、串行短写事务与近期页缓存。"""

from __future__ import annotations

import json
import time
import sqlite3
import threading
from copy import deepcopy
from typing import Any
from pathlib import Path
from collections import OrderedDict
from dataclasses import dataclass

from ..db.resources import SQLiteDatabase

HISTORY_BYTES = 300 * 1024 * 1024
HISTORY_DAYS = 7
Key = tuple[str, str, str, str]

SCHEMA = """
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY, platform TEXT NOT NULL, bot_id TEXT NOT NULL,
    kind TEXT NOT NULL, target_id TEXT NOT NULL, message_id TEXT NOT NULL,
    created_at INTEGER NOT NULL, payload TEXT NOT NULL, revision INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS history_conversation ON history(platform,bot_id,kind,target_id,id);
CREATE UNIQUE INDEX IF NOT EXISTS history_identity
    ON history(platform,bot_id,kind,target_id,message_id) WHERE message_id!='';
CREATE INDEX IF NOT EXISTS history_age ON history(created_at);
CREATE INDEX IF NOT EXISTS history_changes ON history(platform,bot_id,kind,target_id,revision);
CREATE INDEX IF NOT EXISTS history_msg_idx
    ON history(platform,bot_id,kind,target_id, json_extract(payload,'$.msg_idx'));
CREATE TABLE IF NOT EXISTS history_activity (
    platform TEXT NOT NULL, bot_id TEXT NOT NULL, kind TEXT NOT NULL, target_id TEXT NOT NULL,
    activity_id INTEGER NOT NULL, last_seen INTEGER NOT NULL, name TEXT NOT NULL,
    revision INTEGER NOT NULL, PRIMARY KEY(platform,bot_id,kind,target_id)
);
CREATE TABLE IF NOT EXISTS history_state (name TEXT PRIMARY KEY, value INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS history_activity_age ON history_activity(last_seen);
CREATE INDEX IF NOT EXISTS history_conversation_age ON history(platform,bot_id,kind,target_id,created_at);
"""

ACTIVITY_UPSERT = """
INSERT INTO history_activity VALUES (?,?,?,?,?,?,?,?)
ON CONFLICT(platform,bot_id,kind,target_id) DO UPDATE SET
    activity_id=excluded.activity_id, last_seen=MAX(history_activity.last_seen,excluded.last_seen), name=excluded.name,
    revision=MAX(history_activity.revision,excluded.revision)
WHERE excluded.activity_id>=history_activity.activity_id
"""


@dataclass(eq=False, slots=True)
class _PendingPage:
    valid: bool = True


class HistoryDatabase:
    def __init__(self, path: Path) -> None:
        self.database = SQLiteDatabase(path)
        self.database.initialize(SCHEMA, incremental_vacuum=True)
        self._cache_lock = threading.Lock()
        self._loading: dict[Key, set[_PendingPage]] = {}
        self._recent: OrderedDict[Key, tuple[list[dict[str, Any]], int, bool]] = OrderedDict()
        with self.database.write() as connection:
            if connection.execute("SELECT 1 FROM history_state WHERE name='activity_v1'").fetchone() is None:
                rows = connection.execute(
                    "SELECT h.* FROM history h JOIN (SELECT MAX(id) AS id FROM history "
                    "GROUP BY platform,bot_id,kind,target_id) latest ON latest.id=h.id"
                ).fetchall()
                for row in rows:
                    item = json.loads(row["payload"])
                    key = (row["platform"], row["bot_id"], row["kind"], row["target_id"])
                    connection.execute(
                        ACTIVITY_UPSERT, (*key, item["id"], item["created_at"], self._name(key, item), item["revision"])
                    )
                connection.execute(
                    "UPDATE history_activity SET revision=(SELECT MAX(h.revision) FROM history h "
                    "WHERE h.platform=history_activity.platform AND h.bot_id=history_activity.bot_id "
                    "AND h.kind=history_activity.kind AND h.target_id=history_activity.target_id)"
                )
                connection.execute("INSERT INTO history_state VALUES ('activity_v1',1)")
            if connection.execute("SELECT 1 FROM history_state WHERE name='high_water'").fetchone() is None:
                connection.execute(
                    "INSERT INTO history_state SELECT 'high_water',COALESCE(MAX(revision),0) FROM history"
                )
            if connection.execute("SELECT 1 FROM history_state WHERE name='activity_time_v2'").fetchone() is None:
                connection.execute(
                    "UPDATE history_activity SET last_seen=(SELECT MAX(h.created_at) FROM history h "
                    "WHERE h.platform=history_activity.platform AND h.bot_id=history_activity.bot_id "
                    "AND h.kind=history_activity.kind AND h.target_id=history_activity.target_id)"
                )
                connection.execute("INSERT INTO history_state VALUES ('activity_time_v2',1)")

    @staticmethod
    def _name(key: Key, item: dict[str, Any]) -> str:
        return item["user_name"] if key[2] == "private" and item["direction"] == "in" else ""

    def _invalidate(self, keys: set[Key] | None = None) -> None:
        with self._cache_lock:
            self._cancel_pending(keys)
            if keys is None:
                self._recent.clear()
            else:
                for key in keys:
                    self._recent.pop(key, None)

    def _cancel_pending(self, keys: set[Key] | None) -> None:
        for key in self._loading if keys is None else keys:
            for pending in self._loading.get(key, ()):
                pending.valid = False

    def max_id(self) -> int:
        with self.database.read() as connection:
            return int(connection.execute("SELECT value FROM history_state WHERE name='high_water'").fetchone()[0])

    def activities(self) -> list[dict[str, Any]]:
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT platform,bot_id,kind,target_id,activity_id,last_seen,name "
                "FROM history_activity WHERE last_seen>=?",
                (int(time.time()) - HISTORY_DAYS * 86400,),
            ).fetchall()
        return [dict(row) for row in rows]

    def summaries(self, platform: str, bot_id: str) -> list[dict[str, Any]]:
        """按会话汇总当前 Bot 的保留期消息数和最后一条消息负载。"""
        cutoff = int(time.time()) - HISTORY_DAYS * 86400
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT a.kind AS kind, a.target_id AS target_id, a.last_seen AS last_seen,
                       a.name AS activity_name, h.payload AS payload,
                       (SELECT COUNT(*) FROM history c
                        WHERE c.platform=a.platform AND c.bot_id=a.bot_id AND c.kind=a.kind
                          AND c.target_id=a.target_id AND c.created_at>=?) AS message_count
                FROM history_activity a
                LEFT JOIN history h ON h.id=a.activity_id
                WHERE a.platform=? AND a.bot_id=? AND a.last_seen>=?
                """,
                (cutoff, platform, bot_id, cutoff),
            ).fetchall()
        return [dict(row) for row in rows]

    def append(self, key: Key, item: dict[str, Any]) -> bool:
        return bool(self.append_many([(key, item)]))

    def append_many(self, records: list[tuple[Key, dict[str, Any]]]) -> list[dict[str, Any]]:
        inserted = []
        committed = []
        with self.database.write() as connection:
            for key, item in records:
                cursor = connection.execute(
                    "INSERT OR IGNORE INTO history VALUES (?,?,?,?,?,?,?,?,?)",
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
                    committed.append((key, item))
                    connection.execute(
                        ACTIVITY_UPSERT, (*key, item["id"], item["created_at"], self._name(key, item), item["revision"])
                    )
            over_budget = self._used_bytes(connection) > HISTORY_BYTES - 16 * 1024 * 1024
            if inserted:
                connection.execute(
                    "UPDATE history_state SET value=MAX(value,?) WHERE name='high_water'",
                    (max(item["revision"] for item in inserted),),
                )
        self._update_cache(committed)
        if over_budget:
            self.prune()
        return inserted

    def _update_cache(self, records: list[tuple[Key, dict[str, Any]]]) -> None:
        cutoff_time = int(time.time()) - HISTORY_DAYS * 86400
        with self._cache_lock:
            self._cancel_pending({key for key, _ in records})
            for key, item in records:
                cached = self._recent.get(key)
                if cached is None:
                    continue
                items, cursor, complete = cached
                by_id = {row["id"]: row for row in items if row["created_at"] >= cutoff_time}
                old = by_id.get(item["id"])
                if old is not None and old["revision"] > item["revision"]:
                    continue
                if item["created_at"] < cutoff_time:
                    by_id.pop(item["id"], None)
                elif not item["recalled"] or item["id"] in by_id:
                    by_id[item["id"]] = deepcopy(item)
                ordered = sorted(by_id.values(), key=lambda row: row["id"], reverse=True)
                cutoff = ordered[99]["id"] if len(ordered) >= 100 else None
                self._recent[key] = (
                    self._expire_media(ordered[:101], cutoff),
                    max(cursor, item["revision"]),
                    complete and len(ordered) <= 101,
                )

    def close(self) -> None:
        self._invalidate()

    def drop_platform(self, platform: str) -> None:
        """丢弃某个平台的旧历史，供适配器接管时清理默认库。"""
        with self.database.write() as connection:
            connection.execute("DELETE FROM history WHERE platform=?", (platform,))
            connection.execute("DELETE FROM history_activity WHERE platform=?", (platform,))
        self._invalidate()

    def remove(self, key: Key) -> None:
        with self.database.write() as connection:
            connection.execute("DELETE FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=?", key)
            connection.execute(
                "DELETE FROM history_activity WHERE platform=? AND bot_id=? AND kind=? AND target_id=?", key
            )
        self._invalidate({key})

    @staticmethod
    def _expire_media(items: list[dict[str, Any]], cutoff: int | None) -> list[dict[str, Any]]:
        for item in items:
            if cutoff is None or item["id"] >= cutoff:
                continue
            segments = item.get("segments")
            has_segment_media = isinstance(segments, list) and any(
                isinstance(segment, dict) and segment.get("type") in {"image", "video", "voice", "file"}
                for segment in segments
            )
            item["media_expired"] = bool(
                item.get("media") or item.get("images") or item.get("chat_record")
                or item.get("forward") or has_segment_media
            )
            item["media"] = []
            if isinstance(segments, list):
                # 过期媒体保留段位置但清空来源，前端显示失效占位。
                item["segments"] = [
                    ({key: value for key, value in segment.items() if key not in {"src", "thumb"}} | {"src": ""}
                     if isinstance(segment, dict)
                     and segment.get("type") in {"image", "video", "voice", "file"}
                     else segment)
                    for segment in segments
                ]
        return items

    def page(
        self,
        key: Key,
        limit: int,
        before: int | None = None,
        after: int | None = None,
        *,
        ascending: bool = False,
    ) -> tuple[list[dict[str, Any]], int, bool]:
        cutoff_time = int(time.time()) - HISTORY_DAYS * 86400
        latest = before is None and after is None and not ascending
        pending = _PendingPage()
        with self._cache_lock:
            cached = self._recent.get(key) if latest else None
            if cached:
                items, cursor, complete = cached
                fresh = [item for item in items if item["created_at"] >= cutoff_time]
                if len(fresh) >= limit or complete:
                    self._recent.move_to_end(key)
                    return deepcopy(fresh[:limit]), cursor, True
            if latest:
                self._loading.setdefault(key, set()).add(pending)
        try:
            count = max(101, limit) if latest else limit
            items, cursor = self._read_page(key, count, before, after, cutoff_time, ascending=ascending)
            if latest:
                with self._cache_lock:
                    if pending.valid:
                        self._recent[key] = (deepcopy(items[:101]), cursor, len(items) < count and len(items) <= 101)
                        self._recent.move_to_end(key)
                        while len(self._recent) > 128:
                            self._recent.popitem(last=False)
            return items[:limit], cursor, False
        finally:
            if latest:
                with self._cache_lock:
                    waiting = self._loading[key]
                    waiting.discard(pending)
                    if not waiting:
                        del self._loading[key]

    def _read_page(
        self,
        key: Key,
        count: int,
        before: int | None,
        after: int | None,
        cutoff_time: int,
        *,
        ascending: bool = False,
    ) -> tuple[list[dict[str, Any]], int]:
        where = "platform=? AND bot_id=? AND kind=? AND target_id=? AND created_at>=?"
        params: list[Any] = [*key, cutoff_time]
        if before is not None:
            where += " AND id<?"
            params.append(before)
        if after is not None:
            where += " AND id>?"
            params.append(after)
        order = "ASC" if ascending else "DESC"
        with self.database.read() as connection:
            cursor_row = connection.execute(
                "SELECT revision FROM history_activity WHERE platform=? AND bot_id=? AND kind=? AND target_id=?",
                key,
            ).fetchone()
            cursor = int(cursor_row[0]) if cursor_row else 0
            rows = connection.execute(
                f"SELECT payload FROM history WHERE {where} ORDER BY id {order} LIMIT ?",
                (*params, count),
            ).fetchall()
            cutoff = connection.execute(
                "SELECT id FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=? "
                "AND created_at>=? ORDER BY id DESC LIMIT 1 OFFSET 99",
                (*key, cutoff_time),
            ).fetchone()
        return self._expire_media([json.loads(row[0]) for row in rows], cutoff[0] if cutoff else None), cursor

    def messages(
        self, key: Key, limit: int, before: int | None = None, after: int | None = None
    ) -> list[dict[str, Any]]:
        return self.page(key, limit, before, after)[0]

    def direction(self, platform: str, bot_id: str, message_id: str) -> str:
        with self.database.read() as connection:
            row = connection.execute(
                "SELECT payload FROM history WHERE platform=? AND bot_id=? AND message_id=? ORDER BY id DESC LIMIT 1",
                (platform, bot_id, message_id),
            ).fetchone()
        return str(json.loads(row[0])["direction"]) if row else ""

    def find_by_media(self, key: Key, fileid: str, before: int, limit: int = 2) -> list[dict[str, Any]]:
        """按图片 fileid 找引用原文；QQ 的 ref_msg_idx 可能和原消息 msg_idx 不一致。"""
        cutoff = before - 86400
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT payload FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=? "
                "AND created_at BETWEEN ? AND ? AND EXISTS ("
                "SELECT 1 FROM json_each(json_extract(payload,'$.media')) "
                "WHERE instr(json_extract(value,'$.src'), ?) > 0) "
                "ORDER BY created_at DESC, id DESC LIMIT ?",
                (*key, cutoff, before, fileid, limit),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def find_by_text(self, key: Key, text: str, before: int, limit: int = 2) -> list[dict[str, Any]]:
        """按引用里的一段原文找历史消息，作为索引不一致时的兜底。"""
        cutoff = before - 86400
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT payload FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=? "
                "AND created_at BETWEEN ? AND ? AND instr(json_extract(payload,'$.text'), ?) > 0 "
                "ORDER BY created_at DESC, id DESC LIMIT ?",
                (*key, cutoff, before, text, limit),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def find_reply(self, key: Key, message_id: str = "", index: str = "") -> dict[str, Any] | None:
        """按消息 ID 优先、QQ 引用索引兜底查找被引用消息。"""
        conditions = []
        if message_id:
            conditions.append(("message_id=?", message_id))
        if index:
            conditions.append(("json_extract(payload,'$.msg_idx')=?", index))
        if not conditions:
            return None
        cutoff = int(time.time()) - HISTORY_DAYS * 86400
        with self.database.read() as connection:
            for condition, value in conditions:
                row = connection.execute(
                    "SELECT payload FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=? "
                    f"AND created_at>=? AND {condition} ORDER BY id DESC LIMIT 1",
                    (*key, cutoff, value),
                ).fetchone()
                if row is not None:
                    return json.loads(row[0])
        return None

    def recall(self, platform: str, bot_id: str, message_id: str, revision: int) -> list[tuple[Key, dict[str, Any]]]:
        changed = []
        with self.database.write() as connection:
            rows = connection.execute(
                "SELECT * FROM history WHERE platform=? AND bot_id=? AND message_id=?",
                (platform, bot_id, message_id),
            ).fetchall()
            for row in rows:
                key = (row["platform"], row["bot_id"], row["kind"], row["target_id"])
                item = json.loads(row["payload"])
                item.update(recalled=1, revision=revision)
                connection.execute(
                    "UPDATE history SET payload=?,revision=? WHERE id=?",
                    (json.dumps(item, ensure_ascii=False), revision, item["id"]),
                )
                connection.execute(
                    "UPDATE history_activity SET revision=MAX(revision,?) "
                    "WHERE platform=? AND bot_id=? AND kind=? AND target_id=?",
                    (revision, *key),
                )
                changed.append((key, item))
            connection.execute("UPDATE history_state SET value=MAX(value,?) WHERE name='high_water'", (revision,))
        self._update_cache(changed)
        return changed

    def cursor(self, key: Key) -> int:
        with self.database.read() as connection:
            row = connection.execute(
                "SELECT revision FROM history_activity WHERE platform=? AND bot_id=? AND kind=? AND target_id=?",
                key,
            ).fetchone()
        return int(row[0]) if row else 0

    def changes(self, key: Key, cursor: int, limit: int = 101) -> list[dict[str, Any]]:
        cutoff_time = int(time.time()) - HISTORY_DAYS * 86400
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT payload FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=? "
                "AND revision>? AND created_at>=? ORDER BY revision LIMIT ?",
                (*key, cursor, cutoff_time, limit),
            ).fetchall()
            cutoff = connection.execute(
                "SELECT id FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=? "
                "AND created_at>=? ORDER BY id DESC LIMIT 1 OFFSET 99",
                (*key, cutoff_time),
            ).fetchone()
        return self._expire_media([json.loads(row[0]) for row in rows], cutoff[0] if cutoff else None)

    def media_sources(self) -> set[str]:
        # 每个会话按复合索引截取 100 条；一次 SQL 返回媒体字段，避免逐会话往返和解析正文。
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT json_extract(h.payload,'$.media') AS media FROM history_activity a
                JOIN history h ON h.id IN (
                    SELECT recent.id FROM history recent
                    WHERE recent.platform=a.platform AND recent.bot_id=a.bot_id
                      AND recent.kind=a.kind AND recent.target_id=a.target_id
                      AND recent.created_at>=?
                    ORDER BY recent.id DESC LIMIT 100
                )
                WHERE json_array_length(h.payload,'$.media')>0
                """,
                (int(time.time()) - HISTORY_DAYS * 86400,),
            ).fetchall()
        sources: set[str] = set()
        for row in rows:
            for value in json.loads(row["media"]):
                if isinstance(value, str):
                    sources.add(value)
                elif isinstance(value, dict):
                    for field in ("src", "thumb"):
                        reference = value.get(field)
                        if isinstance(reference, str) and reference:
                            sources.add(reference)
        return sources

    def prune(self) -> None:
        cutoff = int(time.time()) - HISTORY_DAYS * 86400
        while True:
            with self.database.write() as connection:
                over = self._used_bytes(connection) > HISTORY_BYTES - 16 * 1024 * 1024
                rows = connection.execute(
                    "SELECT id,platform,bot_id,kind,target_id FROM history "
                    + ("" if over else "WHERE created_at<? ")
                    + ("ORDER BY id LIMIT 500" if over else "ORDER BY created_at,id LIMIT 500"),
                    () if over else (cutoff,),
                ).fetchall()
                if not rows:
                    break
                connection.executemany("DELETE FROM history WHERE id=?", [(row["id"],) for row in rows])
                keys = {(row["platform"], row["bot_id"], row["kind"], row["target_id"]) for row in rows}
                for key in keys:
                    latest = connection.execute(
                        "SELECT payload FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=? "
                        "ORDER BY id DESC LIMIT 1",
                        key,
                    ).fetchone()
                    if latest is None:
                        connection.execute(
                            "DELETE FROM history_activity WHERE platform=? AND bot_id=? AND kind=? AND target_id=?",
                            key,
                        )
                    else:
                        item = json.loads(latest[0])
                        connection.execute(
                            "UPDATE history_activity SET activity_id=?,last_seen=(SELECT MAX(created_at) FROM history "
                            "WHERE platform=? AND bot_id=? AND kind=? AND target_id=?),name=? "
                            "WHERE platform=? AND bot_id=? AND kind=? AND target_id=?",
                            (item["id"], *key, self._name(key, item), *key),
                        )
            self._invalidate(keys)

    def maintain(self) -> None:
        self.database.maintain()

    @staticmethod
    def _used_bytes(connection: sqlite3.Connection) -> int:
        return (
            connection.execute("PRAGMA page_count").fetchone()[0]
            - connection.execute("PRAGMA freelist_count").fetchone()[0]
        ) * connection.execute("PRAGMA page_size").fetchone()[0]
