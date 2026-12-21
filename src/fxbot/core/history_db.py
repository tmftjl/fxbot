"""长期文本归档、限时富媒体缓存与近期页缓存。"""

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
from ..config import get_manager
from .history_payload import MEMORY_SECONDS, media_cache_hours, segments_text, text_archive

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
CREATE TABLE IF NOT EXISTS history_rich (
    id INTEGER PRIMARY KEY, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS history_rich_expiry ON history_rich(expires_at);
CREATE TABLE IF NOT EXISTS history_counts (
    platform TEXT NOT NULL, bot_id TEXT NOT NULL, kind TEXT NOT NULL, target_id TEXT NOT NULL,
    message_count INTEGER NOT NULL, PRIMARY KEY(platform,bot_id,kind,target_id)
);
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
        self._rich_memory: dict[int, dict[str, Any]] = {}
        self._rich_keys: dict[int, Key] = {}
        self._media_cache_hours = media_cache_hours()
        self._unsubscribe_config = get_manager().subscribe(self._reload_cache_config)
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
        self._migrate_archive()
        self._migrate_text_placeholders()

    def _reload_cache_config(self) -> None:
        self._media_cache_hours = media_cache_hours()

    def _migrate_archive(self) -> None:
        with self.database.read() as connection:
            migrated = connection.execute("SELECT 1 FROM history_state WHERE name='text_archive_v1'").fetchone()
        if migrated:
            return
        last_id = 0
        hours = self._media_cache_hours
        while True:
            with self.database.write() as connection:
                rows = connection.execute(
                    "SELECT id,payload,platform,bot_id,kind,target_id FROM history WHERE id>? ORDER BY id LIMIT 500", (last_id,)
                ).fetchall()
                if not rows:
                    connection.execute(
                        "INSERT OR REPLACE INTO history_counts SELECT platform,bot_id,kind,target_id,COUNT(*) "
                        "FROM history GROUP BY platform,bot_id,kind,target_id"
                    )
                    connection.execute("INSERT INTO history_state VALUES ('text_archive_v1',1)")
                    break
                for row in rows:
                    item = json.loads(row["payload"])
                    key = (row["platform"], row["bot_id"], row["kind"], row["target_id"])
                    self._store_rich(connection, key, item, hours)
                    connection.execute("UPDATE history SET payload=? WHERE id=?", (
                        json.dumps(text_archive(item), ensure_ascii=False), row["id"],
                    ))
                last_id = rows[-1]["id"]

    def _migrate_text_placeholders(self) -> None:
        """为旧记录补齐图片、表情等非文本占位，并同步富媒体缓存里的文本。"""
        with self.database.read() as connection:
            if connection.execute("SELECT 1 FROM history_state WHERE name='text_placeholders_v1'").fetchone():
                return
        last_id = 0
        while True:
            with self.database.write() as connection:
                rows = connection.execute(
                    "SELECT id,payload FROM history WHERE id>? ORDER BY id LIMIT 500", (last_id,)
                ).fetchall()
                if not rows:
                    connection.execute("INSERT OR REPLACE INTO history_state VALUES ('text_placeholders_v1',1)")
                    break
                for row in rows:
                    item = json.loads(row["payload"])
                    text = segments_text(item.get("segments") or [])
                    if not text or text == str(item.get("text") or ""):
                        continue
                    item["text"] = text
                    connection.execute(
                        "UPDATE history SET payload=? WHERE id=?",
                        (json.dumps(item, ensure_ascii=False, separators=(",", ":")), row["id"]),
                    )
                    connection.execute(
                        "UPDATE history_rich SET payload=json_set(payload,'$.text',?) WHERE id=?",
                        (text, row["id"]),
                    )
                last_id = rows[-1]["id"]

    def _store_rich(self, connection: sqlite3.Connection, key: Key, item: dict[str, Any], hours: int) -> None:
        now = time.time()
        if item["created_at"] >= now - MEMORY_SECONDS:
            with self._cache_lock:
                self._rich_memory[item["id"]] = deepcopy(item)
                self._rich_keys[item["id"]] = key
        expires = item["created_at"] + hours * 3600
        if hours and expires > now:
            connection.execute("INSERT OR REPLACE INTO history_rich VALUES (?,?,?,?)", (
                item["id"], item["created_at"], expires, json.dumps(item, ensure_ascii=False),
            ))

    def _restore_rich(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not items:
            return items
        now = time.time()
        hours = self._media_cache_hours
        rich: dict[int, dict[str, Any]] = {}
        if hours:
            ids = [item["id"] for item in items]
            with self.database.read() as connection:
                rows = connection.execute(
                    f"SELECT id,payload FROM history_rich WHERE id IN ({','.join('?' for _ in ids)}) "
                    "AND expires_at>? AND created_at>=?", (*ids, now, now - hours * 3600),
                ).fetchall()
            rich = {row["id"]: json.loads(row["payload"]) for row in rows}
        with self._cache_lock:
            for item in items:
                memory = self._rich_memory.get(item["id"])
                if memory is not None and memory["created_at"] >= now - MEMORY_SECONDS:
                    rich[item["id"]] = deepcopy(memory)
        result = []
        for archived in items:
            item = rich.get(archived["id"], archived)
            item["revision"] = archived["revision"]
            item["recalled"] = archived["recalled"]
            result.append(item)
        return result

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
                "SELECT platform,bot_id,kind,target_id,activity_id,last_seen,name FROM history_activity",
            ).fetchall()
        return [dict(row) for row in rows]

    def summaries(self, platform: str, bot_id: str) -> list[dict[str, Any]]:
        """按会话汇总当前 Bot 的保留期消息数和最后一条消息负载。"""
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT a.kind, a.target_id, a.last_seen, a.name AS activity_name, h.payload,
                       COALESCE(c.message_count,0) AS message_count
                FROM history_activity a LEFT JOIN history h ON h.id=a.activity_id
                LEFT JOIN history_counts c ON c.platform=a.platform AND c.bot_id=a.bot_id
                    AND c.kind=a.kind AND c.target_id=a.target_id
                WHERE a.platform=? AND a.bot_id=?
                """, (platform, bot_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def append(self, key: Key, item: dict[str, Any]) -> bool:
        return bool(self.append_many([(key, item)]))

    def append_many(self, records: list[tuple[Key, dict[str, Any]]]) -> list[dict[str, Any]]:
        inserted = []
        committed = []
        hours = self._media_cache_hours
        with self.database.write() as connection:
            for key, item in records:
                cursor = connection.execute(
                    "INSERT OR IGNORE INTO history VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        item["id"],
                        *key,
                        item["message_id"],
                        item["created_at"],
                        json.dumps(text_archive(item), ensure_ascii=False, separators=(",", ":")),
                        item["revision"],
                    ),
                )
                if cursor.rowcount:
                    connection.execute(
                        "INSERT INTO history_counts VALUES (?,?,?,?,1) "
                        "ON CONFLICT(platform,bot_id,kind,target_id) DO UPDATE SET message_count=message_count+1",
                        key,
                    )
                    self._store_rich(connection, key, item, hours)
                    inserted.append(item)
                    committed.append((key, item))
                    connection.execute(
                        ACTIVITY_UPSERT, (*key, item["id"], item["created_at"], self._name(key, item), item["revision"])
                    )
            if inserted:
                connection.execute(
                    "UPDATE history_state SET value=MAX(value,?) WHERE name='high_water'",
                    (max(item["revision"] for item in inserted),),
                )
        self._update_cache(committed)
        return inserted

    def _update_cache(self, records: list[tuple[Key, dict[str, Any]]]) -> None:
        with self._cache_lock:
            self._cancel_pending({key for key, _ in records})
            for key, item in records:
                cached = self._recent.get(key)
                if cached is None:
                    continue
                items, cursor, complete = cached
                by_id = {row["id"]: row for row in items}
                old = by_id.get(item["id"])
                if old is not None and old["revision"] > item["revision"]:
                    continue
                if not item["recalled"] or item["id"] in by_id:
                    by_id[item["id"]] = text_archive(item)
                ordered = sorted(by_id.values(), key=lambda row: row["id"], reverse=True)
                self._recent[key] = (
                    ordered[:101],
                    max(cursor, item["revision"]),
                    complete and len(ordered) <= 101,
                )

    def close(self) -> None:
        if self._unsubscribe_config is not None:
            self._unsubscribe_config()
            self._unsubscribe_config = None
        self._invalidate()
        with self._cache_lock:
            self._rich_memory.clear()
            self._rich_keys.clear()

    def drop_platform(self, platform: str) -> None:
        """丢弃某个平台的旧历史，供适配器接管时清理默认库。"""
        with self.database.write() as connection:
            connection.execute("DELETE FROM history_rich WHERE id IN (SELECT id FROM history WHERE platform=?)", (platform,))
            connection.execute("DELETE FROM history WHERE platform=?", (platform,))
            connection.execute("DELETE FROM history_activity WHERE platform=?", (platform,))
            connection.execute("DELETE FROM history_counts WHERE platform=?", (platform,))
        self._invalidate()
        with self._cache_lock:
            self._forget_rich({key for key in self._rich_keys.values() if key[0] == platform})

    def remove(self, key: Key) -> None:
        with self.database.write() as connection:
            connection.execute("DELETE FROM history_rich WHERE id IN (SELECT id FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=?)", key)
            connection.execute("DELETE FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=?", key)
            connection.execute(
                "DELETE FROM history_activity WHERE platform=? AND bot_id=? AND kind=? AND target_id=?", key
            )
            connection.execute(
                "DELETE FROM history_counts WHERE platform=? AND bot_id=? AND kind=? AND target_id=?", key
            )
        self._invalidate({key})
        with self._cache_lock:
            self._forget_rich({key})

    def _forget_rich(self, keys: set[Key]) -> None:
        removed = [identity for identity, key in self._rich_keys.items() if key in keys]
        for identity in removed:
            self._rich_memory.pop(identity, None)
            self._rich_keys.pop(identity, None)

    def page(
        self,
        key: Key,
        limit: int,
        before: int | None = None,
        after: int | None = None,
        *,
        ascending: bool = False,
    ) -> tuple[list[dict[str, Any]], int, bool]:
        latest = before is None and after is None and not ascending
        pending = _PendingPage()
        cached_result = None
        with self._cache_lock:
            cached = self._recent.get(key) if latest else None
            if cached:
                items, cursor, complete = cached
                fresh = items
                if len(fresh) >= limit or complete:
                    self._recent.move_to_end(key)
                    cached_result = (deepcopy(fresh[:limit]), cursor)
            if latest and cached_result is None:
                self._loading.setdefault(key, set()).add(pending)
        if cached_result is not None:
            return self._restore_rich(cached_result[0]), cached_result[1], True
        try:
            count = max(101, limit) if latest else limit
            items, cursor = self._read_page(key, count, before, after, ascending=ascending)
            if latest:
                with self._cache_lock:
                    if pending.valid:
                        self._recent[key] = (deepcopy(items[:101]), cursor, len(items) < count and len(items) <= 101)
                        self._recent.move_to_end(key)
                        while len(self._recent) > 128:
                            self._recent.popitem(last=False)
            return self._restore_rich(items[:limit]), cursor, False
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
        *,
        ascending: bool = False,
    ) -> tuple[list[dict[str, Any]], int]:
        where = "platform=? AND bot_id=? AND kind=? AND target_id=?"
        params: list[Any] = [*key]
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
        return [json.loads(row[0]) for row in rows], cursor

    def messages(
        self, key: Key, limit: int, before: int | None = None, after: int | None = None
    ) -> list[dict[str, Any]]:
        return self.page(key, limit, before, after)[0]

    def range_messages(self, key: Key, start: int, end: int, limit: int) -> list[dict[str, Any]]:
        """取时间窗口内最新的 limit 条消息，按时间升序返回。"""
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT payload FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=? "
                "AND created_at>=? AND created_at<? ORDER BY created_at DESC, id DESC LIMIT ?",
                (*key, start, end, limit),
            ).fetchall()
        return [json.loads(row[0]) for row in reversed(rows)]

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
        now = time.time()
        found: dict[int, dict[str, Any]] = {}
        with self._cache_lock:
            for identity, item in self._rich_memory.items():
                if (self._rich_keys.get(identity) == key
                        and max(cutoff, now - MEMORY_SECONDS) <= item["created_at"] <= before
                        and any(fileid in str(value.get("src") or "") for value in item.get("media", [])
                                if isinstance(value, dict))):
                    found[identity] = deepcopy(item)
        hours = self._media_cache_hours
        if hours:
            with self.database.read() as connection:
                rows = connection.execute(
                    "SELECT r.payload FROM history h JOIN history_rich r ON r.id=h.id "
                    "WHERE h.platform=? AND h.bot_id=? AND h.kind=? AND h.target_id=? "
                    "AND h.created_at BETWEEN ? AND ? AND r.expires_at>? AND r.created_at>=? AND EXISTS ("
                    "SELECT 1 FROM json_each(json_extract(r.payload,'$.media')) "
                    "WHERE instr(json_extract(value,'$.src'), ?) > 0) "
                    "ORDER BY h.created_at DESC, h.id DESC LIMIT ?",
                    (*key, cutoff, before, now, now - hours * 3600, fileid, limit),
                ).fetchall()
            for row in rows:
                item = json.loads(row[0])
                found[item["id"]] = item
        return sorted(found.values(), key=lambda item: item["id"], reverse=True)[:limit]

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
        with self.database.read() as connection:
            for condition, value in conditions:
                row = connection.execute(
                    "SELECT payload FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=? "
                    f"AND {condition} ORDER BY id DESC LIMIT 1",
                    (*key, value),
                ).fetchone()
                if row is not None:
                    item = json.loads(row[0])
                    break
            else:
                return None
        return self._restore_rich([item])[0]

    def locate(
        self,
        key: Key,
        message_id: str = "",
        index: str = "",
        before: int = 20,
        after: int = 20,
    ) -> dict[str, Any] | None:
        """定位被引用消息及其前后上下文，返回按时间升序的消息与补史游标。"""
        conditions = []
        if message_id:
            conditions.append(("message_id=?", message_id))
        if index:
            conditions.append(("json_extract(payload,'$.msg_idx')=?", index))
        if not conditions:
            return None
        where = "platform=? AND bot_id=? AND kind=? AND target_id=?"
        with self.database.read() as connection:
            target = None
            for condition, value in conditions:
                row = connection.execute(
                    f"SELECT id, payload FROM history WHERE {where} AND {condition} ORDER BY id DESC LIMIT 1",
                    (*key, value),
                ).fetchone()
                if row is not None:
                    target = row
                    break
            if target is None:
                return None
            target_id = int(target["id"])
            older = connection.execute(
                f"SELECT id, payload FROM history WHERE {where} AND id<=? ORDER BY id DESC LIMIT ?",
                (*key, target_id, max(1, min(before, 50))),
            ).fetchall()
            newer = connection.execute(
                f"SELECT id, payload FROM history WHERE {where} AND id>? ORDER BY id ASC LIMIT ?",
                (*key, target_id, max(0, min(after, 50))),
            ).fetchall()
            oldest_id = int(older[-1]["id"]) if older else target_id
            has_more = connection.execute(
                f"SELECT 1 FROM history WHERE {where} AND id<? LIMIT 1",
                (*key, oldest_id),
            ).fetchone() is not None
            cursor_row = connection.execute(
                "SELECT revision FROM history_activity WHERE platform=? AND bot_id=? AND kind=? AND target_id=?",
                key,
            ).fetchone()
        items = [json.loads(row["payload"]) for row in reversed(older)]
        items.extend(json.loads(row["payload"]) for row in newer)
        return {
            "items": self._restore_rich(items),
            "target_id": target_id,
            "next_before": oldest_id if has_more else None,
            "has_more": has_more,
            "cursor": int(cursor_row[0]) if cursor_row else 0,
        }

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
        return [(key, self._restore_rich([item])[0]) for key, item in changed]

    def cursor(self, key: Key) -> int:
        with self.database.read() as connection:
            row = connection.execute(
                "SELECT revision FROM history_activity WHERE platform=? AND bot_id=? AND kind=? AND target_id=?",
                key,
            ).fetchone()
        return int(row[0]) if row else 0

    def changes(self, key: Key, cursor: int, limit: int = 101) -> list[dict[str, Any]]:
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT payload FROM history WHERE platform=? AND bot_id=? AND kind=? AND target_id=? "
                "AND revision>? ORDER BY revision LIMIT ?", (*key, cursor, limit),
            ).fetchall()
        return self._restore_rich([json.loads(row[0]) for row in rows])

    def media_sources(self) -> set[str]:
        # 新媒体不再下载；仅保留迁移前仍有效的本地引用。
        hours = self._media_cache_hours
        items = []
        if hours:
            with self.database.read() as connection:
                rows = connection.execute(
                    "SELECT payload FROM history_rich WHERE expires_at>? AND created_at>=?",
                    (time.time(), time.time() - hours * 3600),
                ).fetchall()
            items.extend(json.loads(row[0]) for row in rows)
        with self._cache_lock:
            items.extend(deepcopy(item) for item in self._rich_memory.values()
                         if item["created_at"] >= time.time() - MEMORY_SECONDS)
        def sources(value):
            if isinstance(value, dict):
                for key, child in value.items():
                    if key in {"src", "thumb"} and isinstance(child, str):
                        yield child
                    else:
                        yield from sources(child)
            elif isinstance(value, list):
                for child in value:
                    yield from sources(child)
        return {source for item in items for source in sources(item)}

    def prune(self) -> None:
        now = time.time()
        hours = self._media_cache_hours
        with self.database.write() as connection:
            if hours:
                connection.execute("DELETE FROM history_rich WHERE expires_at<=? OR created_at<?",
                                   (now, now - hours * 3600))
            else:
                connection.execute("DELETE FROM history_rich")
        with self._cache_lock:
            self._rich_memory = {key: item for key, item in self._rich_memory.items()
                                 if item["created_at"] >= now - MEMORY_SECONDS}
            self._rich_keys = {identity: key for identity, key in self._rich_keys.items()
                               if identity in self._rich_memory}

    def maintain(self) -> None:
        self.database.maintain()
