"""统计事件、日聚合、日用户去重与模型调用明细的 SQLite 持久化。

表结构以《控制台重构方案》第 6 节为准。时间统一存 UTC 秒或 UTC 时间串，
日桶按 Asia/Shanghai 计算。所有同步 SQL 都只在统计工作线程中执行，调用方
通过 :mod:`fxbot.runtime.stats_service` 的异步接口访问。
"""

from __future__ import annotations

import json
import hashlib
import sqlite3
from time import time
from typing import Any
from pathlib import Path
from datetime import date, time as dt_time, datetime, timezone, timedelta
from collections.abc import Iterable

from ..utils.tz import SHANGHAI_TZ
from ..utils.paths import database_path
from ..db.resources import SQLiteDatabase

SCHEMA_VERSION = 1
LEGACY_DIMENSION = "历史未区分"
EVENT_RETENTION_DAYS = 90
MODEL_RETENTION_DAYS = 30
DAILY_RETENTION_DAYS = 365
MAX_RANGE_DAYS = 365
_TS_FMT = "%Y-%m-%d %H:%M:%S.%f"

SCHEMA = """
CREATE TABLE IF NOT EXISTS dashboard_user_first_seen (
    platform TEXT NOT NULL, bot_id TEXT NOT NULL, user_id TEXT NOT NULL,
    first_seen INTEGER NOT NULL, PRIMARY KEY(platform,bot_id,user_id)
);
CREATE TABLE IF NOT EXISTS stats_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stats_event (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_key TEXT NOT NULL,
    correlation_id TEXT NOT NULL DEFAULT '',
    ts INTEGER NOT NULL,
    platform TEXT NOT NULL DEFAULT '',
    bot_id TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT '',
    target_id TEXT NOT NULL DEFAULT '',
    direction TEXT NOT NULL DEFAULT '',
    event_type TEXT NOT NULL DEFAULT '',
    route TEXT NOT NULL DEFAULT '',
    plugin TEXT NOT NULL DEFAULT '',
    command TEXT NOT NULL DEFAULT '',
    user_id TEXT NOT NULL DEFAULT '',
    message_id TEXT NOT NULL DEFAULT '',
    media_type TEXT NOT NULL DEFAULT '',
    text_len INTEGER NOT NULL DEFAULT 0,
    success INTEGER NOT NULL DEFAULT 1,
    error TEXT NOT NULL DEFAULT '',
    latency_ms INTEGER
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_stats_event_key ON stats_event(event_key);
CREATE INDEX IF NOT EXISTS ix_stats_event_ts ON stats_event(ts);
CREATE INDEX IF NOT EXISTS ix_stats_event_correlation ON stats_event(correlation_id);
CREATE INDEX IF NOT EXISTS ix_stats_event_target_ts ON stats_event(platform, bot_id, kind, target_id, ts);
CREATE INDEX IF NOT EXISTS ix_stats_event_type_ts ON stats_event(event_type, ts);

CREATE TABLE IF NOT EXISTS stats_daily (
    day TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT '',
    bot_id TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT '',
    target_id TEXT NOT NULL DEFAULT '',
    direction TEXT NOT NULL DEFAULT '',
    route TEXT NOT NULL DEFAULT '',
    plugin TEXT NOT NULL DEFAULT '',
    count INTEGER NOT NULL DEFAULT 0,
    success INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    denied INTEGER NOT NULL DEFAULT 0,
    text_count INTEGER NOT NULL DEFAULT 0,
    image_count INTEGER NOT NULL DEFAULT 0,
    video_count INTEGER NOT NULL DEFAULT 0,
    voice_count INTEGER NOT NULL DEFAULT 0,
    file_count INTEGER NOT NULL DEFAULT 0,
    active_users INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, platform, bot_id, kind, target_id, direction, route, plugin)
);

CREATE INDEX IF NOT EXISTS ix_stats_daily_day ON stats_daily(day);
CREATE INDEX IF NOT EXISTS ix_stats_daily_target ON stats_daily(platform, bot_id, kind, target_id, day);
CREATE INDEX IF NOT EXISTS ix_stats_daily_route ON stats_daily(route, day);

CREATE TABLE IF NOT EXISTS stats_daily_user (
    day TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT '',
    bot_id TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT '',
    target_id TEXT NOT NULL DEFAULT '',
    route TEXT NOT NULL DEFAULT '',
    plugin TEXT NOT NULL DEFAULT '',
    user_id TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, platform, bot_id, kind, target_id, route, plugin, user_id)
);

CREATE INDEX IF NOT EXISTS ix_stats_daily_user_day ON stats_daily_user(day, user_id);
CREATE INDEX IF NOT EXISTS ix_stats_daily_user_target ON stats_daily_user(day, platform, bot_id, kind, target_id);

CREATE TABLE IF NOT EXISTS model_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    call_id TEXT NOT NULL,
    task_name TEXT NOT NULL DEFAULT '',
    ts INTEGER NOT NULL,
    tenant TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    input_tokens INTEGER,
    output_tokens INTEGER,
    cache_read_tokens INTEGER,
    cache_write_tokens INTEGER,
    latency_ms INTEGER,
    success INTEGER NOT NULL DEFAULT 1,
    error TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'live',
    request_count INTEGER NOT NULL DEFAULT 1,
    failure_count INTEGER NOT NULL DEFAULT 0,
    success_duration REAL NOT NULL DEFAULT 0
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_model_usage_call ON model_usage(call_id);
CREATE INDEX IF NOT EXISTS ix_model_usage_ts ON model_usage(ts);
CREATE INDEX IF NOT EXISTS ix_model_usage_task_ts ON model_usage(task_name, ts);
CREATE INDEX IF NOT EXISTS ix_model_usage_provider_ts ON model_usage(provider, model, ts);

CREATE TABLE IF NOT EXISTS stats_gap (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    kind TEXT NOT NULL DEFAULT '',
    count INTEGER NOT NULL DEFAULT 0,
    detail TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS ix_stats_gap_ts ON stats_gap(ts);
"""

_EVENT_INSERT = """
INSERT OR IGNORE INTO stats_event (
    event_key, correlation_id, ts, platform, bot_id, kind, target_id,
    direction, event_type, route, plugin, command,
    user_id, message_id, media_type, text_len, success, error, latency_ms
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

_MODEL_INSERT = """
INSERT OR IGNORE INTO model_usage (
    call_id, task_name, ts, tenant, provider, model,
    input_tokens, output_tokens, cache_read_tokens, cache_write_tokens,
    latency_ms, success, error, source, request_count, failure_count, success_duration
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

_DAILY_UPSERT = """
INSERT INTO stats_daily (
    day, platform, bot_id, kind, target_id, direction, route, plugin,
    count, success, failed, denied, text_count,
    image_count, video_count, voice_count, file_count, active_users
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (day, platform, bot_id, kind, target_id, direction, route, plugin)
DO UPDATE SET
    count = count + excluded.count,
    success = success + excluded.success,
    failed = failed + excluded.failed,
    denied = denied + excluded.denied,
    text_count = text_count + excluded.text_count,
    image_count = image_count + excluded.image_count,
    video_count = video_count + excluded.video_count,
    voice_count = voice_count + excluded.voice_count,
    file_count = file_count + excluded.file_count
"""

_MEDIA_COLUMNS = {
    "text": "text_count",
    "image": "image_count",
    "video": "video_count",
    "voice": "voice_count",
    "file": "file_count",
}


def day_of(ts: int | float) -> str:
    """把 UTC 秒转换成北京时间日桶。"""
    return datetime.fromtimestamp(int(ts), timezone.utc).astimezone(SHANGHAI_TZ).strftime("%Y-%m-%d")


def day_bounds(from_day: str, to_day: str) -> tuple[int, int]:
    """返回 [from 00:00, to+1 00:00) 的北京时间对应的 UTC 秒。"""
    start = datetime.combine(date.fromisoformat(from_day), dt_time.min, SHANGHAI_TZ)
    end = datetime.combine(date.fromisoformat(to_day) + timedelta(days=1), dt_time.min, SHANGHAI_TZ)
    return int(start.timestamp()), int(end.timestamp())


def _text(value: Any, limit: int = 500) -> str:
    """未知值统一为空串；错误文本截断，避免保存完整上游响应。"""
    if value is None:
        return ""
    return str(value)[:limit]


def _integer(value: Any) -> int | None:
    """可选整数字段：缺失或非法返回 None，不把未知填成 0。"""
    if value is None or isinstance(value, bool):
        return int(value) if isinstance(value, bool) else None
    try:
        result = int(value)
    except (TypeError, ValueError):
        return None
    return max(0, result)


class StatsStore:
    """统计持久化与查询；实例内部通过 SQLiteDatabase 串行写入。"""

    def __init__(self, path: Path | None = None) -> None:
        """绑定数据库文件并确保统计表存在。"""
        self.path = path or database_path()
        self.database = SQLiteDatabase(self.path)
        self._initialize()

    def _initialize(self) -> None:
        """建表并写入 schema 版本；后续升级按版本号顺序执行。"""
        self.database.initialize(SCHEMA)
        with self.database.write() as connection:
            version = int(self._get_meta(connection, "schema_version", "0") or 0)
            if version > SCHEMA_VERSION:
                raise RuntimeError(f"统计 schema 版本 {version} 高于当前程序支持的 {SCHEMA_VERSION}")
            if version < SCHEMA_VERSION:
                # v1 的完整 DDL 已由上面的 SCHEMA 幂等建立，这里只记录版本。
                self._set_meta(connection, "schema_version", str(SCHEMA_VERSION))
            old_boundary = self._get_meta(connection, "legacy_model_cutover_at")
            connection.execute("""INSERT INTO dashboard_user_first_seen
                SELECT platform,bot_id,user_id,MIN(ts) FROM stats_event
                WHERE event_type='message_received' AND user_id!=''
                GROUP BY platform,bot_id,user_id
                ON CONFLICT(platform,bot_id,user_id) DO UPDATE SET
                    first_seen=MIN(first_seen,excluded.first_seen)""")
            if old_boundary is None:
                # 当前分钟完整归旧分钟桶，新明细从下一分钟开始，避免切开同一桶。
                has_legacy = connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='model_task_usage'"
                ).fetchone()
                boundary = (int(time()) // 60 + int(bool(has_legacy))) * 60
                self._set_meta(connection, "legacy_model_cutover_at", str(boundary))
            elif int(old_boundary) % 60:
                # 修复旧秒级边界：交叠分钟完整使用仍在保留的旧聚合。
                boundary = (int(old_boundary) // 60 + 1) * 60
                connection.execute("DELETE FROM model_usage WHERE source='live' AND ts>=? AND ts<?",
                                   (int(old_boundary) // 60 * 60, boundary))
                self._set_meta(connection, "legacy_model_cutover_at", str(boundary))

    # ---------- 元数据 ----------

    @staticmethod
    def _get_meta(connection: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
        row = connection.execute("SELECT value FROM stats_meta WHERE key = ?", (key,)).fetchone()
        return str(row[0]) if row is not None else default

    @staticmethod
    def _set_meta(connection: sqlite3.Connection, key: str, value: str) -> None:
        connection.execute(
            "INSERT INTO stats_meta(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def meta(self, key: str, default: str | None = None) -> str | None:
        """读取统计元数据。"""
        with self.database.read() as connection:
            return self._get_meta(connection, key, default)

    def set_meta(self, key: str, value: str) -> None:
        """写入统计元数据；仅用于切换点、导入版本等低频维护信息。"""
        with self.database.write() as connection:
            self._set_meta(connection, key, value)

    def aggregation_watermark(self) -> int:
        """返回已经聚合进日桶的最大事件 ID。"""
        return int(self.meta("aggregation_watermark", "0") or 0)

    # ---------- 批量写入 ----------

    def write_batch(
        self,
        events: Iterable[dict[str, Any]],
        models: Iterable[dict[str, Any]],
        gaps: Iterable[dict[str, Any]],
    ) -> dict[str, int]:
        """在一个事务中写入事件、模型调用和采集缺口。"""
        inserted_events = inserted_models = inserted_gaps = 0
        with self.database.write() as connection:
            for event in events:
                if event.get("event_type") == "message_received" and event.get("user_id"):
                    connection.execute("""INSERT INTO dashboard_user_first_seen VALUES (?,?,?,?)
                        ON CONFLICT(platform,bot_id,user_id) DO UPDATE SET
                            first_seen=MIN(first_seen,excluded.first_seen)""",
                        (event.get("platform", ""), event.get("bot_id", ""), event["user_id"], int(event.get("ts") or time())))
                cursor = connection.execute(
                    _EVENT_INSERT,
                    (
                        _text(event.get("event_key"), 255),
                        _text(event.get("correlation_id"), 255),
                        int(event.get("ts") or time()),
                        _text(event.get("platform"), 100),
                        _text(event.get("bot_id"), 100),
                        _text(event.get("kind"), 32),
                        _text(event.get("target_id"), 255),
                        _text(event.get("direction"), 16),
                        _text(event.get("event_type"), 64),
                        _text(event.get("route"), 255),
                        _text(event.get("plugin"), 255),
                        _text(event.get("command"), 255),
                        _text(event.get("user_id"), 255),
                        _text(event.get("message_id"), 255),
                        _text(event.get("media_type"), 255),
                        max(0, int(event.get("text_len") or 0)),
                        1 if event.get("success", True) else 0,
                        _text(event.get("error"), 500),
                        _integer(event.get("latency_ms")),
                    ),
                )
                inserted_events += max(0, cursor.rowcount)
            for model in models:
                cursor = connection.execute(
                    _MODEL_INSERT,
                    (
                        _text(model.get("call_id"), 255),
                        _text(model.get("task_name"), 100),
                        int(model.get("ts") or time()),
                        _text(model.get("tenant"), 255),
                        _text(model.get("provider"), 255),
                        _text(model.get("model"), 255),
                        _integer(model.get("input_tokens")),
                        _integer(model.get("output_tokens")),
                        _integer(model.get("cache_read_tokens")),
                        _integer(model.get("cache_write_tokens")),
                        _integer(model.get("latency_ms")),
                        1 if model.get("success", True) else 0,
                        _text(model.get("error"), 500),
                        _text(model.get("source"), 16) or "live",
                        max(1, int(model.get("request_count") or 1)),
                        max(0, int(model.get("failure_count") or 0)),
                        max(0.0, float(model.get("success_duration") or 0.0)),
                    ),
                )
                inserted_models += max(0, cursor.rowcount)
            for gap in gaps:
                connection.execute(
                    "INSERT INTO stats_gap(ts, kind, count, detail) VALUES (?, ?, ?, ?)",
                    (
                        int(gap.get("ts") or time()),
                        _text(gap.get("kind"), 64),
                        max(1, int(gap.get("count") or 1)),
                        _text(gap.get("detail"), 500),
                    ),
                )
                inserted_gaps += 1
        return {"events": inserted_events, "models": inserted_models, "gaps": inserted_gaps}

    # ---------- 聚合 ----------

    def aggregate(self, limit: int = 1000, max_batches: int = 50) -> int:
        """按持久化水位把原始事件累加进日桶，桶更新与水位同事务提交。"""
        total = 0
        for _ in range(max(1, max_batches)):
            with self.database.write() as connection:
                watermark = int(self._get_meta(connection, "aggregation_watermark", "0") or 0)
                rows = connection.execute(
                    "SELECT * FROM stats_event WHERE id > ? ORDER BY id LIMIT ?",
                    (watermark, max(1, limit)),
                ).fetchall()
                if not rows:
                    return total
                for row in rows:
                    self._apply_event(connection, row)
                self._set_meta(connection, "aggregation_watermark", str(rows[-1]["id"]))
                total += len(rows)
                if len(rows) < limit:
                    return total
        return total

    def _apply_event(self, connection: sqlite3.Connection, row: sqlite3.Row) -> None:
        """把一条原始事件映射到日桶；无法归入消息量的生命周期事件只保留原始明细。"""
        event_type = str(row["event_type"])
        success = bool(row["success"])
        direction = str(row["direction"] or "")
        count = success_count = failed = denied = 0
        if event_type == "message_received":
            direction = direction or "in"
            if direction == "in":
                count = success_count = 1
        elif event_type == "send":
            direction = direction or "out"
            if success:
                count = success_count = 1
            else:
                failed = 1
        elif event_type == "route_result":
            if success:
                success_count = 1
            elif "denied" in str(row["error"]).lower():
                denied = 1
            else:
                failed = 1
        else:
            # 群事件、WS 事件等只保留原始明细，不并入消息量口径。
            return

        media = {key: 0 for key in _MEDIA_COLUMNS if key != "text"}
        text_count = 0
        if count:
            text_count = 1 if int(row["text_len"] or 0) > 0 else 0
            for token in str(row["media_type"] or "").split(","):
                token = token.strip()
                if token in media:
                    media[token] += 1

        key = (
            day_of(int(row["ts"])),
            str(row["platform"]),
            str(row["bot_id"]),
            str(row["kind"]),
            str(row["target_id"]),
            direction,
            str(row["route"]),
            str(row["plugin"]),
        )
        connection.execute(
            _DAILY_UPSERT,
            (
                *key,
                count,
                success_count,
                failed,
                denied,
                text_count,
                media["image"],
                media["video"],
                media["voice"],
                media["file"],
                0,
            ),
        )
        if event_type == "message_received" and direction == "in" and str(row["user_id"]):
            self._record_active_user(connection, key, str(row["user_id"]))

    @staticmethod
    def _record_active_user(
        connection: sqlite3.Connection,
        key: tuple[str, str, str, str, str, str, str, str],
        user_id: str,
    ) -> None:
        """同一天同一归属只保留一个用户；新增用户时同步日桶 active_users。"""
        day, platform, bot_id, kind, target_id, direction, route, plugin = key
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO stats_daily_user
                (day, platform, bot_id, kind, target_id, route, plugin, user_id, count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (day, platform, bot_id, kind, target_id, route, plugin, user_id),
        )
        if cursor.rowcount:
            connection.execute(
                """
                UPDATE stats_daily SET active_users = active_users + 1
                WHERE day = ? AND platform = ? AND bot_id = ? AND kind = ? AND target_id = ?
                  AND direction = ? AND route = ? AND plugin = ?
                """,
                (day, platform, bot_id, kind, target_id, direction, route, plugin),
            )
        else:
            connection.execute(
                """
                UPDATE stats_daily_user SET count = count + 1
                WHERE day = ? AND platform = ? AND bot_id = ? AND kind = ? AND target_id = ?
                  AND route = ? AND plugin = ? AND user_id = ?
                """,
                (day, platform, bot_id, kind, target_id, route, plugin, user_id),
            )

    def recompute_day(self, day: str) -> int:
        """从原始事件重算某一天的实时桶；保留历史未区分导入行。

        调用前必须先 :meth:`aggregate` 到最新水位，否则重算后水位落后会造成二次累加。
        """
        start, end = day_bounds(day, day)
        with self.database.write() as connection:
            connection.execute(
                """
                DELETE FROM stats_daily
                WHERE day = ? AND NOT (
                    platform = ? AND bot_id = ? AND route = ? AND plugin = ?
                )
                """,
                (day, LEGACY_DIMENSION, LEGACY_DIMENSION, LEGACY_DIMENSION, LEGACY_DIMENSION),
            )
            connection.execute("DELETE FROM stats_daily_user WHERE day = ?", (day,))
            rows = connection.execute(
                "SELECT * FROM stats_event WHERE ts >= ? AND ts < ? ORDER BY id",
                (start, end),
            ).fetchall()
            for row in rows:
                self._apply_event(connection, row)
            return len(rows)

    def cleanup(
        self,
        *,
        now_ts: int | None = None,
        batch: int = 1000,
        event_days: int = EVENT_RETENTION_DAYS,
        model_days: int = MODEL_RETENTION_DAYS,
        daily_days: int = DAILY_RETENTION_DAYS,
    ) -> dict[str, int]:
        """分批删除过期原始明细与日聚合；调用方应先完成聚合。"""
        current = int(now_ts or time())
        event_cutoff = current - event_days * 86400
        model_cutoff = current - model_days * 86400
        day_cutoff = (datetime.fromtimestamp(current, timezone.utc).astimezone(SHANGHAI_TZ).date()
                      - timedelta(days=daily_days)).isoformat()
        removed = {"events": 0, "models": 0, "daily": 0, "users": 0, "gaps": 0}
        with self.database.write() as connection:
            while True:
                cursor = connection.execute(
                    "DELETE FROM stats_event WHERE id IN "
                    "(SELECT id FROM stats_event WHERE ts < ? LIMIT ?)",
                    (event_cutoff, batch),
                )
                removed["events"] += max(0, cursor.rowcount)
                if cursor.rowcount < batch:
                    break
            while True:
                cursor = connection.execute(
                    "DELETE FROM model_usage WHERE id IN "
                    "(SELECT id FROM model_usage WHERE ts < ? LIMIT ?)",
                    (model_cutoff, batch),
                )
                removed["models"] += max(0, cursor.rowcount)
                if cursor.rowcount < batch:
                    break
            cursor = connection.execute("DELETE FROM stats_daily WHERE day < ?", (day_cutoff,))
            removed["daily"] = max(0, cursor.rowcount)
            cursor = connection.execute("DELETE FROM stats_daily_user WHERE day < ?", (day_cutoff,))
            removed["users"] = max(0, cursor.rowcount)
            cursor = connection.execute("DELETE FROM stats_gap WHERE ts < ?", (event_cutoff,))
            removed["gaps"] = max(0, cursor.rowcount)
        return removed

    # ---------- 查询 ----------

    @staticmethod
    def _daily_filter(query: dict[str, str], alias: str = "") -> tuple[str, list[Any]]:
        prefix = f"{alias}." if alias else ""
        clauses = [f"{prefix}day BETWEEN ? AND ?"]
        params: list[Any] = [query["from"], query["to"]]
        for field in ("platform", "bot_id", "kind", "target_id"):
            value = str(query.get(field) or "")
            if value:
                clauses.append(f"{prefix}{field} = ?")
                params.append(value)
        return " AND ".join(clauses), params

    def overview(self, query: dict[str, str]) -> dict[str, Any]:
        """汇总所选日期范围内的消息量、活跃对象与模型调用。"""
        start_ts, end_ts = day_bounds(query["from"], query["to"])
        where, params = self._daily_filter(query)
        with self.database.read() as connection:
            row = connection.execute(
                f"""
                SELECT
                    COALESCE(SUM(CASE WHEN direction = 'in' THEN count ELSE 0 END), 0) AS received,
                    COALESCE(SUM(CASE WHEN direction = 'out' THEN count ELSE 0 END), 0) AS sent,
                    COALESCE(SUM(failed), 0) AS failed,
                    COALESCE(SUM(denied), 0) AS denied,
                    COALESCE(SUM(CASE WHEN platform <> ? THEN 1 ELSE 0 END), 0) AS live_rows,
                    COALESCE(SUM(CASE WHEN platform = ? THEN 1 ELSE 0 END), 0) AS legacy_rows
                FROM stats_daily WHERE {where}
                """,
                [LEGACY_DIMENSION, LEGACY_DIMENSION, *params],
            ).fetchone()
            active_users = connection.execute(
                f"SELECT COUNT(DISTINCT user_id) FROM stats_daily_user WHERE {where}",
                params,
            ).fetchone()[0]
            active_groups = connection.execute(
                f"SELECT COUNT(DISTINCT target_id) FROM stats_daily_user WHERE {where} AND kind = 'group'",
                params,
            ).fetchone()[0]
            model = connection.execute(
                """
                SELECT COALESCE(SUM(request_count), 0) AS calls,
                       COALESCE(SUM(failure_count), 0) AS failures,
                       SUM(input_tokens) AS input_tokens,
                       SUM(output_tokens) AS output_tokens,
                       COALESCE(SUM(CASE WHEN source = 'legacy' THEN 1 ELSE 0 END), 0) AS legacy_rows,
                       COALESCE(SUM(CASE WHEN source = 'live' THEN 1 ELSE 0 END), 0) AS live_rows
                FROM model_usage WHERE ts >= ? AND ts < ?
                """,
                (start_ts, end_ts),
            ).fetchone()
        daily_live = bool(row["live_rows"])
        has_legacy = bool(row["legacy_rows"]) or bool(model["legacy_rows"])
        # 消息指标只有在存在实时日桶时才把 0 当作真实零值；仅旧数据时保持未知。
        return {
            "received": int(row["received"]) if daily_live else (None if has_legacy else 0),
            "sent": int(row["sent"]),
            "failed": int(row["failed"]) if daily_live else (None if has_legacy else 0),
            "denied": int(row["denied"]) if daily_live else (None if has_legacy else 0),
            "active_users": int(active_users) if daily_live else (None if has_legacy else 0),
            "active_groups": int(active_groups) if daily_live else (None if has_legacy else 0),
            "model_calls": int(model["calls"]),
            "model_failures": int(model["failures"]),
            "input_tokens": None if model["input_tokens"] is None else int(model["input_tokens"]),
            "output_tokens": None if model["output_tokens"] is None else int(model["output_tokens"]),
        }

    def dashboard(self, day: str, *, platform: str = "", bot_id: str = "") -> dict[str, Any]:
        """返回指定日期的 DAU/MAU/新增与活跃群组概览。"""
        try:
            target = date.fromisoformat(day)
        except (TypeError, ValueError) as error:
            raise ValueError("date 必须是 YYYY-MM-DD") from error
        month_start = (target - timedelta(days=29)).isoformat()
        user_clauses = ["user_id <> ''"]
        user_params: list[Any] = []
        group_clauses = ["direction = 'in'", "kind = 'group'", "count > 0"]
        group_params: list[Any] = []
        if platform:
            user_clauses.append("platform = ?")
            user_params.append(platform)
            group_clauses.append("platform = ?")
            group_params.append(platform)
        if bot_id:
            user_clauses.append("bot_id = ?")
            user_params.append(bot_id)
            group_clauses.append("bot_id = ?")
            group_params.append(bot_id)
        user_where = " AND ".join(user_clauses)
        group_where = " AND ".join(group_clauses)
        with self.database.read() as connection:
            dau = int(
                connection.execute(
                    f"SELECT COUNT(DISTINCT user_id) FROM stats_daily_user "
                    f"WHERE day = ? AND {user_where}",
                    [day, *user_params],
                ).fetchone()[0]
                or 0
            )
            mau = int(
                connection.execute(
                    f"SELECT COUNT(DISTINCT user_id) FROM stats_daily_user "
                    f"WHERE day BETWEEN ? AND ? AND {user_where}",
                    [month_start, day, *user_params],
                ).fetchone()[0]
                or 0
            )
            new_users = int(
                connection.execute(
                    f"""
                    SELECT COUNT(*) FROM (
                        SELECT user_id
                        FROM stats_daily_user
                        WHERE {user_where}
                        GROUP BY user_id
                        HAVING MIN(day) = ?
                    )
                    """,
                    [*user_params, day],
                ).fetchone()[0]
                or 0
            )
            dag = int(
                connection.execute(
                    f"SELECT COUNT(DISTINCT target_id) FROM stats_daily "
                    f"WHERE day = ? AND {group_where}",
                    [day, *group_params],
                ).fetchone()[0]
                or 0
            )
            mag = int(
                connection.execute(
                    f"SELECT COUNT(DISTINCT target_id) FROM stats_daily "
                    f"WHERE day BETWEEN ? AND ? AND {group_where}",
                    [month_start, day, *group_params],
                ).fetchone()[0]
                or 0
            )
        return {
            "date": day,
            "dau": dau,
            "mau": mau,
            "new_users": new_users,
            "retained_users": max(0, dau - new_users),
            "other_monthly_users": max(0, mau - dau),
            "dag": dag,
            "mag": mag,
        }

    def model_usage(self, hours: int = 24) -> dict[str, Any]:
        """按任务和模型汇总近 N 小时的模型调用明细（新 model_usage 表）。"""
        window = max(1, min(int(hours), 30 * 24))
        end_ts = int(time())
        start_ts = end_ts - window * 3600
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT COALESCE(task_name, '') AS task_name,
                       COALESCE(model, '') AS model_name,
                       COALESCE(provider, '') AS provider_name,
                       COALESCE(SUM(request_count), 0) AS request_count,
                       COALESCE(SUM(failure_count), 0) AS failure_count,
                       COALESCE(SUM(CASE WHEN source = 'legacy' THEN success_duration ELSE 0 END), 0)
                         + COALESCE(SUM(CASE WHEN source = 'live' AND success = 1
                                             AND latency_ms IS NOT NULL
                                             THEN latency_ms / 1000.0 ELSE 0 END), 0) AS duration
                FROM model_usage
                WHERE ts >= ? AND ts <= ?
                GROUP BY task_name, model_name, provider_name
                ORDER BY request_count DESC
                """,
                (start_ts, end_ts),
            ).fetchall()
        tasks: dict[str, dict[str, Any]] = {}
        for row in rows:
            task_name = str(row["task_name"] or "chat")
            task = tasks.setdefault(
                task_name,
                {"task_name": task_name, "request_count": 0, "failure_count": 0, "duration": 0.0, "models": []},
            )
            request_count = int(row["request_count"] or 0)
            failure_count = int(row["failure_count"] or 0)
            duration = float(row["duration"] or 0.0)
            task["request_count"] += request_count
            task["failure_count"] += failure_count
            task["duration"] += duration
            successes = request_count - failure_count
            task["models"].append(
                {
                    "model_name": str(row["model_name"] or ""),
                    "provider_name": str(row["provider_name"] or ""),
                    "request_count": request_count,
                    "failure_count": failure_count,
                    "avg_duration": duration / successes if successes > 0 else None,
                    "failure_rate": failure_count / request_count if request_count else 0.0,
                }
            )
        items: list[dict[str, Any]] = []
        for task in tasks.values():
            successes = task["request_count"] - task["failure_count"]
            items.append(
                {
                    "task_name": task["task_name"],
                    "request_count": task["request_count"],
                    "failure_count": task["failure_count"],
                    "avg_duration": task["duration"] / successes if successes > 0 else None,
                    "failure_rate": task["failure_count"] / task["request_count"]
                    if task["request_count"]
                    else 0.0,
                    "models": task["models"][:20],
                }
            )
        items.sort(key=lambda item: item["request_count"], reverse=True)
        return {
            "hours": window,
            "request_count": sum(item["request_count"] for item in items),
            "tasks": items,
        }

    def daily_page(
        self,
        query: dict[str, str],
        *,
        limit: int,
        after: tuple[str, str, str, str, str] | None = None,
    ) -> tuple[list[dict[str, Any]], tuple[str, str, str, str, str] | None, bool]:
        """按可见维度聚合日桶；route/plugin/direction 在接口层合并。"""
        where, params = self._daily_filter(query)
        clauses = [where]
        values = list(params)
        if after is not None:
            clauses.append("(day, platform, bot_id, kind, target_id) > (?, ?, ?, ?, ?)")
            values.extend(after)
        sql = f"""
            SELECT d.day, d.platform, d.bot_id, d.kind, d.target_id,
                   COALESCE(SUM(CASE WHEN d.direction = 'in' THEN d.count ELSE 0 END), 0) AS received,
                   COALESCE(SUM(CASE WHEN d.direction = 'out' THEN d.count ELSE 0 END), 0) AS sent,
                   COALESCE(SUM(d.failed), 0) AS failed,
                   COALESCE(SUM(d.denied), 0) AS denied,
                   COALESCE(SUM(CASE WHEN d.platform <> ? THEN 1 ELSE 0 END), 0) AS live_rows,
                   (SELECT COUNT(DISTINCT u.user_id) FROM stats_daily_user u
                    WHERE u.day = d.day AND u.platform = d.platform AND u.bot_id = d.bot_id
                      AND u.kind = d.kind AND u.target_id = d.target_id) AS active_users
            FROM stats_daily d
            WHERE {' AND '.join(clauses)}
            GROUP BY d.day, d.platform, d.bot_id, d.kind, d.target_id
            ORDER BY d.day, d.platform, d.bot_id, d.kind, d.target_id
            LIMIT ?
        """
        with self.database.read() as connection:
            rows = connection.execute(sql, [LEGACY_DIMENSION, *values, limit + 1]).fetchall()
        has_more = len(rows) > limit
        rows = rows[:limit]
        items: list[dict[str, Any]] = []
        for row in rows:
            live = bool(row["live_rows"])
            received = int(row["received"])
            items.append(
                {
                    "day": str(row["day"]),
                    "platform": str(row["platform"]),
                    "bot_id": str(row["bot_id"]),
                    "kind": str(row["kind"]),
                    "target_id": str(row["target_id"]),
                    "received": received if live else None,
                    "sent": int(row["sent"]),
                    "failed": int(row["failed"]) if live else None,
                    "denied": int(row["denied"]) if live else None,
                    "active_users": int(row["active_users"]) if live else None,
                    "active_groups": (1 if received else 0) if live and str(row["kind"]) == "group"
                    else (0 if live else None),
                    "model_calls": 0,
                    "model_failures": 0,
                    "input_tokens": None,
                    "output_tokens": None,
                }
            )
        next_after = None
        if has_more and items:
            last = items[-1]
            next_after = (last["day"], last["platform"], last["bot_id"], last["kind"], last["target_id"])
        return items, next_after, has_more

    def ranking(self, dimension: str, query: dict[str, str], limit: int) -> list[dict[str, Any]]:
        """按入站消息量返回群、用户或路由排行。"""
        where, params = self._daily_filter(query)
        with self.database.read() as connection:
            if dimension == "user":
                rows = connection.execute(
                    f"""
                    SELECT user_id AS key, SUM(count) AS total
                    FROM stats_daily_user WHERE {where}
                    GROUP BY user_id ORDER BY total DESC, key ASC LIMIT ?
                    """,
                    [*params, limit],
                ).fetchall()
                return [
                    {"key": str(row["key"]), "name": str(row["key"]), "count": int(row["total"])}
                    for row in rows
                ]
            if dimension == "route":
                rows = connection.execute(
                    f"""
                    SELECT route AS key, SUM(count) AS total
                    FROM stats_daily WHERE direction = 'in' AND {where}
                    GROUP BY route ORDER BY total DESC, key ASC LIMIT ?
                    """,
                    [*params, limit],
                ).fetchall()
                return [
                    {
                        "key": str(row["key"]) or "(未标记)",
                        "name": str(row["key"]) or "未标记",
                        "count": int(row["total"]),
                    }
                    for row in rows
                ]
            rows = connection.execute(
                f"""
                SELECT target_id AS key, SUM(count) AS total
                FROM stats_daily WHERE direction = 'in' AND kind = 'group' AND {where}
                GROUP BY target_id ORDER BY total DESC, key ASC LIMIT ?
                """,
                [*params, limit],
            ).fetchall()
            names: dict[str, str] = {}
            keys = [str(row["key"]) for row in rows]
            if keys:
                try:
                    placeholders = ",".join("?" for _ in keys)
                    for row in connection.execute(
                        f"""
                        SELECT target_id, name FROM botops_targets
                        WHERE kind = 'group' AND target_id IN ({placeholders})
                        ORDER BY last_seen DESC
                        """,
                        keys,
                    ):
                        names.setdefault(str(row["target_id"]), str(row["name"] or ""))
                except sqlite3.OperationalError:
                    pass
            return [
                {
                    "key": str(row["key"]),
                    "name": names.get(str(row["key"])) or str(row["key"]),
                    "count": int(row["total"]),
                }
                for row in rows
            ]

    def coverage(self, query: dict[str, str]) -> dict[str, Any]:
        """描述统计来源、切换点和当前范围的数据缺口。"""
        where, params = self._daily_filter(query)
        start_ts, end_ts = day_bounds(query["from"], query["to"])
        with self.database.read() as connection:
            row = connection.execute(
                f"""
                SELECT COALESCE(SUM(CASE WHEN platform <> ? THEN 1 ELSE 0 END), 0) AS live_rows,
                       COALESCE(SUM(CASE WHEN platform = ? THEN 1 ELSE 0 END), 0) AS legacy_rows
                FROM stats_daily WHERE {where}
                """,
                [LEGACY_DIMENSION, LEGACY_DIMENSION, *params],
            ).fetchone()
            model_rows = connection.execute(
                """
                SELECT COALESCE(SUM(CASE WHEN source = 'legacy' THEN 1 ELSE 0 END), 0) AS legacy_rows,
                       COALESCE(SUM(CASE WHEN source = 'live' THEN 1 ELSE 0 END), 0) AS live_rows
                FROM model_usage WHERE ts >= ? AND ts < ?
                """,
                (start_ts, end_ts),
            ).fetchone()
            missing: list[str] = []
            if row["legacy_rows"]:
                legacy_rows = connection.execute(
                    f"""
                    SELECT DISTINCT platform, bot_id, kind, target_id, route, plugin
                    FROM stats_daily WHERE {where} AND platform = ?
                    """,
                    [*params, LEGACY_DIMENSION],
                ).fetchall()
                for field in ("platform", "bot_id", "kind", "target_id", "route", "plugin"):
                    if any(str(item[field]) == LEGACY_DIMENSION for item in legacy_rows):
                        missing.append(field)
                missing.append("user_id")
            if model_rows["legacy_rows"]:
                missing.append("model_tokens")
            gaps = int(
                connection.execute(
                    "SELECT COUNT(*) FROM stats_gap WHERE ts >= ? AND ts < ?",
                    (start_ts, end_ts),
                ).fetchone()[0]
            )
            cutover_raw = self._get_meta(connection, "cutover_at")
        has_live = bool(row["live_rows"]) or bool(model_rows["live_rows"])
        has_legacy = bool(row["legacy_rows"]) or bool(model_rows["legacy_rows"])
        source = "mixed" if has_live and has_legacy else "legacy" if has_legacy else "events"
        return {
            "source": source,
            "cutover_at": int(cutover_raw) if cutover_raw and str(cutover_raw).isdigit() else None,
            "complete": gaps == 0 and not missing,
            "missing_dimensions": missing,
        }

    def gap_count(self, start_ts: int, end_ts: int) -> int:
        """返回时间范围内的采集缺口数量。"""
        with self.database.read() as connection:
            return int(
                connection.execute(
                    "SELECT COUNT(*) FROM stats_gap WHERE ts >= ? AND ts < ?",
                    (start_ts, end_ts),
                ).fetchone()[0]
            )

    # ---------- 旧数据导入 ----------

    def import_legacy_sends(self, source: Path, *, now_ts: int | None = None) -> dict[str, Any]:
        """把 status_message_cache.json 的发送日汇总导入历史未区分桶。

        重复执行按“总量差值替换”处理：同一日的旧桶会被最新快照替换，不会累加。
        """
        raw_bytes = source.read_bytes()
        data = json.loads(raw_bytes.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("旧发送统计缓存必须是对象")
        totals: dict[str, dict[str, int]] = {}
        history = data.get("history")
        if isinstance(history, dict):
            for day, value in history.items():
                if isinstance(value, dict):
                    totals[str(day)] = {
                        "sent": int(value.get("sent") or 0),
                        "group": int(value.get("group") or 0),
                        "private": int(value.get("private") or 0),
                    }
        current_day = str(data.get("date") or "")
        bots = data.get("bots")
        if current_day and isinstance(bots, dict):
            sent = group = private = 0
            for entry in bots.values():
                if not isinstance(entry, dict):
                    continue
                sent += int(entry.get("sent") or 0)
                group += int((entry.get("group") or {}).get("count") or 0)
                private += int((entry.get("private") or {}).get("count") or 0)
            if sent or group or private:
                totals[current_day] = {"sent": sent, "group": group, "private": private}
        digest = hashlib.sha256(raw_bytes).hexdigest()
        imported = 0
        skipped = 0
        with self.database.write() as connection:
            for day, values in sorted(totals.items()):
                try:
                    date.fromisoformat(day)
                except ValueError:
                    skipped += 1
                    continue
                previous = self._get_meta(connection, f"legacy_send_day:{day}")
                current = json.dumps(values, sort_keys=True)
                if previous == current:
                    skipped += 1
                    continue
                connection.execute(
                    """
                    DELETE FROM stats_daily
                    WHERE day = ? AND platform = ? AND bot_id = ? AND route = ? AND plugin = ?
                    """,
                    (day, LEGACY_DIMENSION, LEGACY_DIMENSION, LEGACY_DIMENSION, LEGACY_DIMENSION),
                )
                sent = values["sent"]
                group = values["group"]
                private = values["private"]
                parts = [("group", group), ("private", private)]
                residual = sent - group - private
                if residual > 0:
                    parts.append(("", residual))
                for kind, amount in parts:
                    if amount <= 0:
                        continue
                    connection.execute(
                        _DAILY_UPSERT,
                        (
                            day,
                            LEGACY_DIMENSION,
                            LEGACY_DIMENSION,
                            kind,
                            LEGACY_DIMENSION,
                            "out",
                            LEGACY_DIMENSION,
                            LEGACY_DIMENSION,
                            amount,
                            amount,
                            0,
                            0,
                            0,
                            0,
                            0,
                            0,
                            0,
                            0,
                        ),
                    )
                self._set_meta(connection, f"legacy_send_day:{day}", current)
                imported += 1
            self._set_meta(connection, "legacy_send_source_sha256", digest)
            self._set_meta(connection, "legacy_send_import_version", "1")
            self._set_meta(connection, "legacy_send_imported_at", str(int(now_ts or time())))
            if not self._get_meta(connection, "cutover_at"):
                self._set_meta(connection, "cutover_at", str(int(now_ts or time())))
            cutover = self._get_meta(connection, "cutover_at")
        return {
            "days": len(totals),
            "imported": imported,
            "skipped": skipped,
            "sha256": digest,
            "cutover_at": int(cutover) if cutover and cutover.isdigit() else None,
        }

    def import_legacy_model_usage(self, *, now_ts: int | None = None) -> dict[str, Any]:
        """把 model_task_usage 分钟聚合导入 model_usage 的历史聚合行。

        旧表是分钟聚合，不展开成逐次调用：每行保留 request_count/failure_count/
        success_duration，call_id 由桶维度确定，token 与耗时明细为 NULL。
        """
        current = int(now_ts or time())
        with self.database.write() as connection:
            exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'model_task_usage'"
            ).fetchone()
            if exists is None:
                return {"inserted": 0, "skipped": 0, "reason": "model_task_usage 不存在"}
            cutover_raw = self._get_meta(connection, "legacy_model_cutover_at")
            if cutover_raw is None:
                boundary = (current // 60 + 1) * 60
                self._set_meta(connection, "legacy_model_cutover_at", str(boundary))
                cutover_raw = str(boundary)
            cutover = int(cutover_raw)
            # 只导入已经封口的分钟；切换当分钟稍后由维护任务补入。
            cutoff = min(cutover, current // 60 * 60)
            cutoff_text = datetime.fromtimestamp(cutoff, timezone.utc).strftime(_TS_FMT)
            rows = connection.execute(
                "SELECT * FROM model_task_usage WHERE bucket_time < ? ORDER BY bucket_time",
                (cutoff_text,),
            ).fetchall()
            inserted = skipped = 0
            for row in rows:
                bucket = str(row["bucket_time"])
                try:
                    # model_task_usage 的 bucket_time 是 to_naive_utc 写入的 UTC 墙钟。
                    parsed = datetime.strptime(bucket, _TS_FMT)  # noqa: DTZ007
                except ValueError:
                    try:
                        parsed = datetime.fromisoformat(bucket)
                    except ValueError:
                        skipped += 1
                        continue
                ts = int(parsed.replace(tzinfo=timezone.utc).timestamp())
                call_id = "legacy-model:{}:{}:{}:{}".format(
                    bucket,
                    row["task_name"],
                    row["model_identifier"],
                    row["provider_name"],
                )
                cursor = connection.execute(
                    _MODEL_INSERT + """
                    ON CONFLICT(call_id) DO UPDATE SET
                        request_count=excluded.request_count,
                        failure_count=excluded.failure_count,
                        success_duration=excluded.success_duration,
                        success=excluded.success
                    WHERE model_usage.source='legacy' AND (
                        model_usage.request_count!=excluded.request_count OR
                        model_usage.failure_count!=excluded.failure_count OR
                        model_usage.success_duration!=excluded.success_duration
                    )
                    """,
                    (
                        call_id,
                        str(row["task_name"]),
                        ts,
                        "",
                        str(row["provider_name"]),
                        str(row["model_name"]),
                        None,
                        None,
                        None,
                        None,
                        None,
                        1 if int(row["failure_count"] or 0) < int(row["request_count"] or 0) else 0,
                        "",
                        "legacy",
                        int(row["request_count"] or 0),
                        int(row["failure_count"] or 0),
                        float(row["success_duration"] or 0.0),
                    ),
                )
                if cursor.rowcount:
                    inserted += 1
                else:
                    skipped += 1
            self._set_meta(connection, "legacy_model_imported_at", str(current))
            self._set_meta(connection, "legacy_model_rows", str(inserted))
            cutover_value = int(self._get_meta(connection, "legacy_model_cutover_at") or current)
        return {
            "inserted": inserted,
            "skipped": skipped,
            "cutover_at": cutover_value,
        }
