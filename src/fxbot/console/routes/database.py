"""数据库页后端：注册库、只读边界、分页读写、CSV、备份与审计。

本模块遵守方案 A：数据库页不是通用 SQL 编辑器。

- 只接受注册表内的固定 database id，不接受任意文件路径；
- 表/列/排序/筛选全部由实际 schema 与逐表策略白名单校验；
- 系统表、无主键表、未登记表默认只读，敏感列默认脱敏；
- 行写入与整批 CSV 导入在写前做 SQLite 在线备份，备份失败拒绝写入；
- 每个写任务通过 ``request_id`` 幂等，审计记录不保存在业务库中，页面无法删除。
"""

from __future__ import annotations

import io
import re
import csv
import json
import math
import time
import uuid
import base64
import asyncio
import hashlib
import secrets
import sqlite3
import threading
from typing import Any, Mapping, Iterator, Sequence
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import field, dataclass
from email.parser import BytesParser
from email.policy import HTTP as HTTP_POLICY
from urllib.parse import quote

from loguru import logger
from fastapi import Depends, Request, APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from .. import account
from ..auth import bearer_auth
from ...utils.paths import data_dir, database_path
from ...membership.guard import membership_guard

router = APIRouter(prefix="/database", tags=["fxbot-database"], dependencies=[Depends(bearer_auth)])

CORE_DATABASE_ID = "fxbot"
CORE_DATABASE_LABEL = "FxBot 核心库"

MASK = "******"
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
MAX_CSV_BYTES = 10 * 1024 * 1024
MAX_CSV_ROWS = 10000
PREVIEW_TTL_SECONDS = 600
BACKUP_KEEP = 20
MAX_ORDER_COLUMNS = 8
MAX_FILTER_COLUMNS = 16

ACTION_ORDER = ("create", "update", "delete", "import", "export")
WRITE_ACTIONS = frozenset({"create", "update", "delete", "import"})
EXPORT_ONLY = frozenset({"export"})

SENSITIVE_NAME = re.compile(
    r"(^|_)(token|secret|password|passwd|api_?key|access_?key|private_?key|"
    r"cookie|credential|authorization|auth)(_|$)",
    re.IGNORECASE,
)

# 未逐表登记但明显属于个人身份/消息标识的列，默认也脱敏。
SENSITIVE_EXACT = frozenset(
    {
        "user_id",
        "sender_id",
        "operator_user_id",
        "person_id",
        "session_id",
        "session_persist_id",
        "openid",
        "unionid",
        "message_id",
    }
)

# 逐表敏感列。返回与 CSV 导出使用同一规则；未列出的表仍会应用字段名启发式。
SENSITIVE_COLUMNS: dict[str, frozenset[str]] = {
    "renew_codes": frozenset({"code"}),
    "renew_records": frozenset({"code", "group_id", "operator_user_id"}),
    "session_bot": frozenset({"self_id"}),
    "session_scene": frozenset({"scene_id", "scene_data"}),
    "session_user": frozenset({"user_id", "user_data"}),
    "session_identity": frozenset({"member_data"}),
    "chat_person": frozenset(
        {"person_id", "user_id", "person_name", "user_nickname", "group_cardname", "memory_points"}
    ),
    "chat_message": frozenset(
        {
            "platform_event_id",
            "platform_message_id",
            "reply_to_message_id",
            "sender_id",
            "sender_name",
            "content",
            "payload",
            "delete_operator",
        }
    ),
    "chat_recall_tombstone": frozenset({"platform_message_id", "delete_operator"}),
    "chat_turn": frozenset({"trigger_message_ids", "author_ids", "request_digest", "generated_text", "error"}),
    "chat_turn_item": frozenset(
        {"content", "payload", "source_message_id", "tool_call_id", "platform_message_id"}
    ),
    "chat_job_cursor": frozenset({"last_error"}),
    "chat_style": frozenset({"rules", "examples", "summary"}),
    "chat_jargon": frozenset({"term", "meaning", "evidence"}),
    "chat_expression": frozenset({"situation", "style", "contributions"}),
    "chat_planner_sample": frozenset({"features"}),
    "chat_emoji": frozenset({"path", "description", "tags"}),
    "chat_trace": frozenset({"request_preview", "error"}),
    "meme_generation_records": frozenset({"session_persist_id"}),
    "group_analysis_reports": frozenset({"summary", "image_path"}),
    "stats_event": frozenset({"user_id", "message_id", "error"}),
    "model_usage": frozenset({"error"}),
}

# 审计里的主键也要脱敏；这些列即使不是业务敏感列，也不应明文落审计。
AUDIT_SENSITIVE = frozenset(
    {
        "target_id",
        "bot_id",
        "user_id",
        "group_id",
        "person_id",
        "self_id",
        "sender_id",
        "code",
        "scene_id",
        "session_id",
    }
)

HIDDEN_TABLES = frozenset(
    {
        "membership_notify_tasks",
        "schema_migrations",
        "alembic_version",
        "storage_format_migrations",
        "console_db_audit",
        "console_db_task",
        "console_db_backup",
        "console_db_csv_preview",
    }
)
HIDDEN_PREFIXES = ("sqlite_", "console_db_")


@dataclass(frozen=True, slots=True)
class TablePolicy:
    """单表权限。actions 含 create/update/delete/import/export。"""

    actions: frozenset[str]
    create_columns: tuple[str, ...] = ()
    update_columns: tuple[str, ...] = ()
    sensitive: frozenset[str] = frozenset()
    writer: str | None = None
    hidden: bool = False


@dataclass(frozen=True, slots=True)
class PluginDatabase:
    """插件显式登记项：固定 id、固定路径、展示名和表权限。

    没有登记项时数据库页只显示核心库。插件不得依赖磁盘扫描自动出现。
    """

    id: str
    label: str
    path: Path
    tables: Mapping[str, TablePolicy] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RegisteredDatabase:
    """注册表解析后的只读描述。"""

    id: str
    label: str
    path: Path
    policies: Mapping[str, TablePolicy]
    default_policy: TablePolicy


# 当前没有插件库。插件接入时在此追加显式登记项，不能在本模块扫描磁盘。
PLUGIN_DATABASES: tuple[PluginDatabase, ...] = ()


CORE_POLICIES: dict[str, TablePolicy] = {
    "membership_groups": TablePolicy(
        actions=frozenset({"create", "update", "delete", "import", "export"}),
        create_columns=("group_id", "status", "expires_at", "managed_by_bot", "remark"),
        update_columns=("status", "expires_at", "managed_by_bot", "remark"),
        writer="membership_groups",
    ),
    "botops_targets": TablePolicy(
        actions=frozenset({"update", "export"}),
        update_columns=("pinned",),
        writer="botops_targets",
    ),
    "renew_codes": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"code"})),
    "renew_records": TablePolicy(
        actions=EXPORT_ONLY, sensitive=frozenset({"code", "group_id", "operator_user_id"})
    ),
    "qq_groups": TablePolicy(actions=EXPORT_ONLY),
    "session_bot": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"self_id"})),
    "session_scene": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"scene_id", "scene_data"})),
    "session_user": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"user_id", "user_data"})),
    "session_identity": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"member_data"})),
    "chat_person": TablePolicy(
        actions=EXPORT_ONLY,
        sensitive=frozenset(
            {"person_id", "user_id", "person_name", "user_nickname", "group_cardname", "memory_points"}
        ),
    ),
    "chat_message": TablePolicy(actions=EXPORT_ONLY, sensitive=SENSITIVE_COLUMNS["chat_message"]),
    "chat_recall_tombstone": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"platform_message_id"})),
    "chat_turn": TablePolicy(actions=EXPORT_ONLY, sensitive=SENSITIVE_COLUMNS["chat_turn"]),
    "chat_turn_item": TablePolicy(actions=EXPORT_ONLY, sensitive=SENSITIVE_COLUMNS["chat_turn_item"]),
    "chat_session_state": TablePolicy(actions=EXPORT_ONLY),
    "chat_job_cursor": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"last_error"})),
    "chat_style": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"rules", "examples", "summary"})),
    "chat_jargon": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"term", "meaning", "evidence"})),
    "chat_expression": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"situation", "style", "contributions"})),
    "chat_planner_sample": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"features"})),
    "chat_emoji": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"path", "description", "tags"})),
    "chat_trace": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"request_preview", "error"})),
    "meme_generation_records": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"session_persist_id"})),
    "group_analysis_reports": TablePolicy(actions=EXPORT_ONLY),
    # 统计表由统计服务维护；第一版只读且按敏感规则脱敏。
    "stats_event": TablePolicy(actions=EXPORT_ONLY, sensitive=SENSITIVE_COLUMNS["stats_event"]),
    "stats_daily": TablePolicy(actions=EXPORT_ONLY),
    "model_usage": TablePolicy(actions=EXPORT_ONLY, sensitive=frozenset({"error"})),
}

DEFAULT_READ_POLICY = TablePolicy(actions=EXPORT_ONLY)


class BackupError(RuntimeError):
    """SQLite 在线备份失败；调用方必须拒绝写入。"""


class WriteError(Exception):
    """预期内的写入失败，携带 HTTP 状态、备份 ID 和可脱敏审计主键。"""

    def __init__(
        self,
        status_code: int,
        detail: str,
        *,
        backup_id: str | None = None,
        audit_pk: Mapping[str, Any] | None = None,
    ) -> None:
        self.status_code = status_code
        self.detail = detail
        self.backup_id = backup_id
        self.audit_pk: dict[str, Any] = dict(audit_pk or {})
        super().__init__(detail)


@dataclass(frozen=True, slots=True)
class ColumnMeta:
    name: str
    type: str
    notnull: bool
    default: Any
    pk: int
    generated: bool


@dataclass(frozen=True, slots=True)
class TableMeta:
    name: str
    columns: tuple[ColumnMeta, ...]
    primary_key: tuple[str, ...]
    create_sql: str

    @property
    def by_name(self) -> dict[str, ColumnMeta]:
        return {column.name: column for column in self.columns}


@dataclass(slots=True)
class _PendingWrite:
    registry: "DatabaseRegistry"
    db_id: str
    request_id: str
    operation: str
    table: str
    fields: tuple[str, ...]
    audit_pk: dict[str, Any]
    result: dict[str, Any]
    invalidations: list[str]
    completed: bool = False


# ---------------------------------------------------------------------------
# 注册表
# ---------------------------------------------------------------------------


def _forbidden_paths() -> set[Path]:
    """明确禁止登记的库：历史、日志和 A-Memorix metadata。"""
    root = data_dir()
    return {
        (root / "db" / "history.db").resolve(),
        (root / "db" / "logs.db").resolve(),
        (root / "metadata" / "metadata.db").resolve(),
    }


def _validate_database_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(value or "")):
        raise ValueError("数据库 ID 必须是 1-64 位字母、数字、下划线或连字符")
    return str(value)


def build_registry(
    *,
    core_path: Path | None = None,
    plugin_databases: Sequence[PluginDatabase] | None = None,
    admin_path: Path | None = None,
    backup_dir: Path | None = None,
) -> "DatabaseRegistry":
    """构造注册表；测试可注入临时核心库、插件库、审计库与备份目录。"""
    core = (core_path or database_path()).resolve()
    forbidden = _forbidden_paths()
    if core in forbidden:
        raise ValueError("核心库路径与禁止登记的数据库冲突")

    databases: dict[str, RegisteredDatabase] = {
        CORE_DATABASE_ID: RegisteredDatabase(
            id=CORE_DATABASE_ID,
            label=CORE_DATABASE_LABEL,
            path=core,
            policies=CORE_POLICIES,
            default_policy=DEFAULT_READ_POLICY,
        )
    }
    seen_paths = {core}
    for plugin in (PLUGIN_DATABASES if plugin_databases is None else plugin_databases):
        db_id = _validate_database_id(plugin.id)
        if db_id == CORE_DATABASE_ID:
            raise ValueError("插件库不能使用核心库 ID")
        if db_id in databases:
            raise ValueError(f"数据库 ID 重复: {db_id}")
        path = Path(plugin.path).resolve()
        if path in forbidden:
            raise ValueError("禁止登记历史、日志或 A-Memorix 数据库")
        if path in seen_paths:
            raise ValueError("同一个数据库文件不能重复登记")
        seen_paths.add(path)
        databases[db_id] = RegisteredDatabase(
            id=db_id,
            label=str(plugin.label or db_id),
            path=path,
            policies=dict(plugin.tables),
            default_policy=DEFAULT_READ_POLICY,
        )

    base = data_dir("db")
    return DatabaseRegistry(
        databases=databases,
        admin_path=(admin_path or base / "console_admin.db").resolve(),
        backup_dir=(backup_dir or base / "backups").resolve(),
    )


class DatabaseRegistry:
    """注册库、固定路径、审计/任务/备份元数据入口。"""

    def __init__(self, *, databases: Mapping[str, RegisteredDatabase], admin_path: Path, backup_dir: Path) -> None:
        self.databases = dict(databases)
        self.admin_path = admin_path
        self.backup_dir = backup_dir
        self.admin = _AdminStore(admin_path)

    def list_databases(self) -> list[dict[str, str]]:
        return [{"id": db.id, "label": db.label} for db in self.databases.values()]

    def get(self, database_id: str) -> RegisteredDatabase:
        """只按注册 id 解析；未知 id 一律 404，不尝试拼接路径。"""
        database = self.databases.get(str(database_id))
        if database is None:
            raise HTTPException(status_code=404, detail="数据库未登记")
        return database


_registry: DatabaseRegistry | None = None
_registry_lock = threading.Lock()
_write_scope: ContextVar[list[sqlite3.Connection] | None] = ContextVar("console_write_scope", default=None)
_write_tasks: set[asyncio.Task] = set()


def get_registry() -> DatabaseRegistry:
    """进程级默认注册表；Coordinator 也可在集成时替换模块级入口。"""
    global _registry
    if _registry is None:
        with _registry_lock:
            if _registry is None:
                _registry = build_registry()
    return _registry


# ---------------------------------------------------------------------------
# 内部审计 / 任务 / 备份 / CSV 预检元数据
# ---------------------------------------------------------------------------


_ADMIN_SCHEMA = """
CREATE TABLE IF NOT EXISTS console_db_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    operator TEXT NOT NULL,
    database_id TEXT NOT NULL,
    table_name TEXT NOT NULL,
    primary_key TEXT NOT NULL,
    operation TEXT NOT NULL,
    fields TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    result TEXT NOT NULL,
    backup_id TEXT,
    detail TEXT
);
CREATE INDEX IF NOT EXISTS idx_console_db_audit_db_time
    ON console_db_audit(database_id, created_at);

CREATE TABLE IF NOT EXISTS console_db_task (
    database_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    status TEXT NOT NULL,
    status_code INTEGER,
    result TEXT,
    error TEXT,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (database_id, task_id)
);

CREATE TABLE IF NOT EXISTS console_db_backup (
    id TEXT PRIMARY KEY,
    database_id TEXT NOT NULL,
    path TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_console_db_backup_db_time
    ON console_db_backup(database_id, created_at);

CREATE TABLE IF NOT EXISTS console_db_csv_preview (
    id TEXT PRIMARY KEY,
    database_id TEXT NOT NULL,
    table_name TEXT NOT NULL,
    operator TEXT NOT NULL,
    filename TEXT NOT NULL,
    content BLOB NOT NULL,
    expires_at INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
"""


class _AdminStore:
    """独立于业务库的审计、任务、备份索引和 CSV 预检快照。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._ready = False

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=5000")
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _ensure(self) -> None:
        if self._ready:
            return
        with self._lock:
            if self._ready:
                return
            connection = self._connect()
            try:
                connection.executescript(_ADMIN_SCHEMA)
                columns = {row[1] for row in connection.execute("PRAGMA table_info(console_db_audit)")}
                if "task_id" not in columns:
                    connection.execute("ALTER TABLE console_db_audit ADD COLUMN task_id TEXT")
                connection.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS console_audit_task "
                    "ON console_db_audit(database_id,task_id)"
                )
                connection.execute(
                    "UPDATE console_db_task SET status='failed', status_code=409, "
                    "error='服务已重启，请查询提交凭据并核对结果后再提交新任务' WHERE status='running'"
                )
                connection.commit()
            finally:
                connection.close()
            self._ready = True

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        self._ensure()
        with self._lock:
            connection = self._connect()
            try:
                with connection:
                    yield connection
            finally:
                connection.close()

    # ---- task ----

    def get_task(self, database_id: str, task_id: str) -> dict[str, Any] | None:
        with self._open() as connection:
            row = connection.execute(
                "SELECT * FROM console_db_task WHERE database_id=? AND task_id=?",
                (database_id, task_id),
            ).fetchone()
        return dict(row) if row is not None else None

    def start_task(self, database_id: str, task_id: str, fingerprint: str) -> bool:
        now = int(time.time())
        try:
            with self._open() as connection:
                connection.execute(
                    """
                    INSERT INTO console_db_task
                        (database_id, task_id, fingerprint, status, created_at, updated_at)
                    VALUES (?, ?, ?, 'running', ?, ?)
                    """,
                    (database_id, task_id, fingerprint, now, now),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def complete_task(self, database_id: str, task_id: str, result: Mapping[str, Any]) -> None:
        with self._open() as connection:
            connection.execute(
                """
                UPDATE console_db_task
                SET status='succeeded', status_code=200, result=?, error=NULL, updated_at=?
                WHERE database_id=? AND task_id=?
                """,
                (json.dumps(result, ensure_ascii=False), int(time.time()), database_id, task_id),
            )

    def fail_task(self, database_id: str, task_id: str, status_code: int, error: str) -> None:
        with self._open() as connection:
            connection.execute(
                """
                UPDATE console_db_task
                SET status='failed', status_code=?, error=?, updated_at=?
                WHERE database_id=? AND task_id=?
                """,
                (int(status_code), str(error), int(time.time()), database_id, task_id),
            )

    # ---- audit ----

    def record_audit(
        self,
        operator: str,
        database_id: str,
        table: str,
        primary_key: str,
        operation: str,
        fields: str,
        result: str,
        backup_id: str | None,
        detail: str | None,
        task_id: str | None = None,
    ) -> None:
        with self._open() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO console_db_audit
                    (operator, database_id, table_name, primary_key, operation,
                     fields, created_at, result, backup_id, detail, task_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    operator,
                    database_id,
                    table,
                    primary_key,
                    operation,
                    fields,
                    int(time.time()),
                    result,
                    backup_id,
                    detail,
                    task_id,
                ),
            )

    def audits(self, database_id: str | None = None) -> list[dict[str, Any]]:
        """测试与排障读取；没有对外路由。"""
        with self._open() as connection:
            if database_id is None:
                rows = connection.execute("SELECT * FROM console_db_audit ORDER BY id").fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM console_db_audit WHERE database_id=? ORDER BY id", (database_id,)
                ).fetchall()
        return [dict(row) for row in rows]

    # ---- backup index ----

    def add_backup(self, backup_id: str, database_id: str, path: str, created_at: int) -> None:
        with self._open() as connection:
            connection.execute(
                "INSERT INTO console_db_backup (id, database_id, path, created_at) VALUES (?, ?, ?, ?)",
                (backup_id, database_id, path, int(created_at)),
            )

    def list_backups(self, database_id: str) -> list[dict[str, Any]]:
        with self._open() as connection:
            rows = connection.execute(
                """
                SELECT id, database_id, path, created_at
                FROM console_db_backup
                WHERE database_id=?
                ORDER BY created_at DESC, rowid DESC
                """,
                (database_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_backup(self, backup_id: str) -> None:
        with self._open() as connection:
            connection.execute("DELETE FROM console_db_backup WHERE id=?", (backup_id,))

    # ---- CSV preview ----

    def save_preview(
        self,
        preview_id: str,
        database_id: str,
        table: str,
        operator: str,
        filename: str,
        content: bytes,
        expires_at: int,
    ) -> None:
        with self._open() as connection:
            connection.execute(
                """
                INSERT INTO console_db_csv_preview
                    (id, database_id, table_name, operator, filename, content, expires_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    preview_id,
                    database_id,
                    table,
                    operator,
                    filename,
                    sqlite3.Binary(content),
                    int(expires_at),
                    int(time.time()),
                ),
            )

    def get_preview(self, preview_id: str) -> dict[str, Any] | None:
        with self._open() as connection:
            row = connection.execute(
                "SELECT * FROM console_db_csv_preview WHERE id=?", (preview_id,)
            ).fetchone()
        return dict(row) if row is not None else None

    def purge_expired_previews(self) -> None:
        with self._open() as connection:
            connection.execute("DELETE FROM console_db_csv_preview WHERE expires_at < ?", (int(time.time()),))


# ---------------------------------------------------------------------------
# 在线备份
# ---------------------------------------------------------------------------


def _prune_backups(registry: DatabaseRegistry, database_id: str) -> None:
    records = registry.admin.list_backups(database_id)
    for record in records[BACKUP_KEEP:]:
        try:
            Path(record["path"]).unlink(missing_ok=True)
        except OSError:
            logger.opt(exception=True).warning("[DB] 删除过期备份文件失败")
        registry.admin.delete_backup(str(record["id"]))


def _create_online_backup(registry: DatabaseRegistry, database: RegisteredDatabase) -> str:
    """SQLite 在线备份生成一致快照；任何失败都转成 BackupError。"""
    if not database.path.is_file():
        raise BackupError("数据库文件不可用，已拒绝写入")
    backup_id = secrets.token_hex(16)
    registry.backup_dir.mkdir(parents=True, exist_ok=True)
    target = registry.backup_dir / f"{database.id}-{int(time.time())}-{backup_id}.db"
    source_connection: sqlite3.Connection | None = None
    target_connection: sqlite3.Connection | None = None
    try:
        source_connection = sqlite3.connect(
            database.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5
        )
        target_connection = sqlite3.connect(target, timeout=5)
        source_connection.backup(target_connection)
        check = target_connection.execute("PRAGMA quick_check").fetchone()
        if check is None or str(check[0]).lower() != "ok":
            raise sqlite3.DatabaseError("备份完整性检查失败")
        target_connection.commit()
    except (sqlite3.Error, OSError) as exc:
        target.unlink(missing_ok=True)
        logger.opt(exception=True).error("[DB] 数据库页写前备份失败: {}", database.id)
        raise BackupError("数据库备份失败，已拒绝写入") from exc
    finally:
        if target_connection is not None:
            target_connection.close()
        if source_connection is not None:
            source_connection.close()

    registry.admin.add_backup(backup_id, database.id, str(target), int(time.time()))
    _prune_backups(registry, database.id)
    return backup_id


def _backup_or_fail(registry: DatabaseRegistry, database: RegisteredDatabase) -> str:
    """备份失败必须转为 503 并拒绝写入，而不是伪装成普通参数错误。"""
    try:
        return _create_online_backup(registry, database)
    except BackupError as error:
        raise WriteError(503, str(error)) from None


def _mark_backup(
    error: WriteError, backup_id: str | None, audit_pk: Mapping[str, Any] | None = None
) -> WriteError:
    if error.backup_id is None:
        error.backup_id = backup_id
    if not error.audit_pk and audit_pk:
        error.audit_pk = dict(audit_pk)
    return error


# ---------------------------------------------------------------------------
# SQLite 元数据与权限
# ---------------------------------------------------------------------------


def _quote(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _is_hidden_table(table: str) -> bool:
    lowered = str(table).lower()
    return lowered in HIDDEN_TABLES or lowered.startswith(HIDDEN_PREFIXES)


def _policy_for(database: RegisteredDatabase, table: str) -> TablePolicy:
    if _is_hidden_table(table):
        raise HTTPException(status_code=404, detail="表不存在或不可展示")
    policy = database.policies.get(table, database.default_policy)
    if policy.hidden:
        raise HTTPException(status_code=404, detail="表不存在或不可展示")
    return policy


def _table_actions(meta: TableMeta, policy: TablePolicy) -> list[str]:
    allowed = policy.actions
    if not meta.primary_key:
        # 无稳定主键的表只读，不能做行定位、更新、删除或 CSV 新增。
        allowed = allowed & EXPORT_ONLY
    return [action for action in ACTION_ORDER if action in allowed]


def _sensitive_columns(table: str, policy: TablePolicy) -> frozenset[str]:
    names = set(policy.sensitive)
    names.update(SENSITIVE_COLUMNS.get(table, frozenset()))
    return frozenset(name for name in names if isinstance(name, str))


def _column_is_sensitive(table: str, column: str, policy: TablePolicy) -> bool:
    return (
        column in _sensitive_columns(table, policy)
        or str(column).lower() in SENSITIVE_EXACT
        or bool(SENSITIVE_NAME.search(str(column)))
    )


def _connect_read(database: RegisteredDatabase) -> sqlite3.Connection:
    if not database.path.is_file():
        raise HTTPException(status_code=503, detail="数据库不可用")
    try:
        connection = sqlite3.connect(
            database.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=5000")
        connection.execute("PRAGMA query_only=ON")
        return connection
    except sqlite3.Error:
        logger.opt(exception=True).error("[DB] 打开数据库失败: {}", database.id)
        raise HTTPException(status_code=503, detail="数据库不可用") from None


@contextmanager
def _read_connection(database: RegisteredDatabase) -> Iterator[sqlite3.Connection]:
    connection = _connect_read(database)
    try:
        yield connection
    finally:
        connection.close()


@contextmanager
def _write_connection(database: RegisteredDatabase) -> Iterator[sqlite3.Connection]:
    if not database.path.is_file():
        raise HTTPException(status_code=503, detail="数据库不可用")
    try:
        connection = sqlite3.connect(str(database.path), timeout=5, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=5000")
    except sqlite3.Error:
        logger.opt(exception=True).error("[DB] 打开数据库写入失败: {}", database.id)
        raise HTTPException(status_code=503, detail="数据库不可用") from None
    try:
        connection.execute("BEGIN IMMEDIATE")
        yield connection
        scope = _write_scope.get()
        if scope is None:
            connection.commit()
        else:
            scope.append(connection)
    except BaseException:
        connection.rollback()
        raise
    finally:
        if connection not in (_write_scope.get() or []):
            connection.close()


def _table_meta(connection: sqlite3.Connection, table: str) -> TableMeta:
    try:
        row = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="表不存在")
        create_sql = str(row[0] or "")
        info = connection.execute(f"PRAGMA table_xinfo({_quote(table)})").fetchall()
    except sqlite3.Error:
        logger.opt(exception=True).error("[DB] 读取表结构失败")
        raise HTTPException(status_code=503, detail="数据库不可用") from None

    columns: list[ColumnMeta] = []
    primary_key: list[str] = []
    autoincrement = "AUTOINCREMENT" in create_sql.upper()
    for item in info:
        name = str(item["name"])
        hidden = int(item["hidden"] or 0)
        if hidden == 1:
            # 虚拟表的隐藏列不参与展示；生成列（2/3）保留并标记。
            continue
        declared = str(item["type"] or "")
        pk = int(item["pk"] or 0)
        generated = hidden in {2, 3}
        if "GENERATED" in create_sql.upper():
            pattern = re.compile(
                rf'(?is)(?:"{re.escape(name)}"|`{re.escape(name)}`|\[{re.escape(name)}\]|\b{re.escape(name)}\b)'
                r"\s+[^,]*?GENERATED\s+ALWAYS"
            )
            generated = bool(pattern.search(create_sql))
        if pk and autoincrement and declared.upper().startswith("INT"):
            generated = True
        columns.append(
            ColumnMeta(
                name=name,
                type=declared,
                notnull=bool(item["notnull"]) or bool(pk),
                default=item["dflt_value"],
                pk=pk,
                generated=generated,
            )
        )
        if pk:
            primary_key.append((pk, name))
    primary_key.sort()
    return TableMeta(
        name=table,
        columns=tuple(columns),
        primary_key=tuple(name for _, name in primary_key),
        create_sql=create_sql,
    )


def _visible_table_names(connection: sqlite3.Connection) -> list[str]:
    rows = connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    return [str(row[0]) for row in rows if not _is_hidden_table(str(row[0]))]


# ---------------------------------------------------------------------------
# 值、行、主键与脱敏
# ---------------------------------------------------------------------------


def _sqlite_now() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S.%f")


def _affinity(column_type: str) -> str:
    declared = str(column_type or "").upper()
    if "INT" in declared:
        return "INTEGER"
    if any(token in declared for token in ("REAL", "FLOA", "DOUB", "NUMERIC", "DECIMAL")):
        return "REAL"
    if "BOOL" in declared:
        return "BOOLEAN"
    if any(token in declared for token in ("DATE", "TIME")):
        return "DATETIME"
    if any(token in declared for token in ("BLOB", "BINARY")):
        return "BLOB"
    if any(token in declared for token in ("CHAR", "CLOB", "TEXT", "VARCHAR")):
        return "TEXT"
    return "TEXT"


def _normalize_datetime(value: Any) -> str:
    text = str(value).strip()
    if not text:
        raise ValueError("时间不能为空")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("时间格式无效，请使用 ISO 8601") from exc
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed.strftime("%Y-%m-%d %H:%M:%S.%f")


def _coerce_value(column: ColumnMeta, value: Any, *, csv_mode: bool = False) -> Any:
    """把请求/CSV 值转换为 SQLite 可绑定值；失败抛 WriteError(400)。"""
    if isinstance(value, str) and value == MASK:
        raise WriteError(400, "脱敏占位符不能写回，请提供新值或显式置空")
    if value is None:
        if column.notnull and not column.pk:
            raise WriteError(400, f"字段 {column.name} 不能为空")
        return None
    kind = _affinity(column.type)
    if kind == "BLOB":
        raise WriteError(400, f"字段 {column.name} 是二进制字段，数据库页不支持写入")
    if kind == "DATETIME":
        if not isinstance(value, str):
            raise WriteError(400, f"字段 {column.name} 需要 ISO 8601 时间字符串")
        try:
            return _normalize_datetime(value)
        except ValueError as exc:
            raise WriteError(400, f"字段 {column.name}: {exc}") from None
    if kind == "BOOLEAN":
        if isinstance(value, bool):
            return 1 if value else 0
        if type(value) is int and value in (0, 1):
            return value
        if csv_mode and isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in {"1", "true", "yes", "on"}:
                return 1
            if lowered in {"0", "false", "no", "off"}:
                return 0
        raise WriteError(400, f"字段 {column.name} 需要布尔值")
    if kind == "INTEGER":
        if type(value) is int:
            return value
        if csv_mode and isinstance(value, str):
            text = value.strip()
            if re.fullmatch(r"[+-]?\d+", text):
                return int(text)
        raise WriteError(400, f"字段 {column.name} 需要整数")
    if kind == "REAL":
        if type(value) in {int, float}:
            number = float(value)
            if not math.isfinite(number):
                raise WriteError(400, f"字段 {column.name} 需要有限数值")
            return value if type(value) is int else number
        if csv_mode and isinstance(value, str):
            try:
                number = float(value.strip())
            except ValueError:
                raise WriteError(400, f"字段 {column.name} 需要数值") from None
            if not math.isfinite(number):
                raise WriteError(400, f"字段 {column.name} 需要有限数值")
            return number
        raise WriteError(400, f"字段 {column.name} 需要数值")
    # TEXT 及未识别类型
    if not isinstance(value, str):
        raise WriteError(400, f"字段 {column.name} 需要字符串")
    return value


def _coerce_pk(column: ColumnMeta, value: Any) -> Any:
    kind = _affinity(column.type)
    if kind in {"INTEGER", "BOOLEAN"}:
        if type(value) is not int:
            raise HTTPException(status_code=400, detail="主键类型无效")
        return value
    if kind == "REAL":
        if type(value) not in {int, float}:
            raise HTTPException(status_code=400, detail="主键类型无效")
        return value
    if kind == "BLOB":
        raise HTTPException(status_code=400, detail="不支持二进制主键")
    if not isinstance(value, str):
        raise HTTPException(status_code=400, detail="主键类型无效")
    return value


def _normalize_for_json(value: Any) -> Any:
    if isinstance(value, bytes):
        return "base64:" + base64.b64encode(value).decode("ascii")
    if isinstance(value, bool):
        return value
    return value


def _row_version(meta: TableMeta, values: Mapping[str, Any]) -> str:
    payload = [[column.name, _normalize_for_json(values.get(column.name))] for column in meta.columns]
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _encode_primary_key(meta: TableMeta, values: Mapping[str, Any]) -> str:
    payload = {name: _normalize_for_json(values[name]) for name in meta.primary_key}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_primary_key(meta: TableMeta, token: str) -> dict[str, Any]:
    if not isinstance(token, str) or not token:
        raise HTTPException(status_code=400, detail="主键编码无效")
    try:
        padded = token + "=" * (-len(token) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except (ValueError, UnicodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="主键编码无效") from None
    if not isinstance(payload, dict) or set(payload) != set(meta.primary_key):
        raise HTTPException(status_code=400, detail="主键编码与表结构不匹配")
    columns = meta.by_name
    return {name: _coerce_pk(columns[name], payload[name]) for name in meta.primary_key}


def _db_value(value: Any) -> Any:
    if isinstance(value, bytes):
        return "base64:" + base64.b64encode(value).decode("ascii")
    if isinstance(value, bool):
        return value
    return value


def _database_row(meta: TableMeta, raw: Mapping[str, Any], policy: TablePolicy) -> dict[str, Any]:
    values: dict[str, Any] = {}
    masked: list[str] = []
    for column in meta.columns:
        value = _db_value(raw.get(column.name))
        if _column_is_sensitive(meta.name, column.name, policy) and value is not None:
            values[column.name] = MASK
            masked.append(column.name)
        else:
            values[column.name] = value
    return {
        "pk": _encode_primary_key(meta, raw) if meta.primary_key else None,
        "version": _row_version(meta, raw),
        "values": values,
        "masked_fields": masked,
    }


def _require_action(policy: TablePolicy, meta: TableMeta, action: str) -> None:
    if action not in _table_actions(meta, policy):
        raise WriteError(403, "该表不允许此操作")


def _require_writer(policy: TablePolicy) -> str:
    if policy.writer not in {"membership_groups", "botops_targets", "generic"}:
        raise WriteError(403, "该表未登记写入处理器")
    return str(policy.writer)


def _validate_values(
    meta: TableMeta,
    policy: TablePolicy,
    values: Any,
    *,
    create: bool,
    csv_mode: bool = False,
) -> dict[str, Any]:
    if not isinstance(values, dict) or not values:
        raise WriteError(400, "写入字段不能为空")
    allowed = set(policy.create_columns if create else policy.update_columns)
    columns = meta.by_name
    cleaned: dict[str, Any] = {}
    for name, value in values.items():
        key = str(name)
        column = columns.get(key)
        if column is None:
            raise WriteError(400, f"未知字段: {key}")
        if key not in allowed:
            raise WriteError(403, f"字段 {key} 不允许写入")
        if column.generated:
            raise WriteError(403, f"字段 {key} 由数据库生成")
        if policy.writer == "botops_targets" and key == "pinned":
            if isinstance(value, bool):
                cleaned[key] = 1 if value else 0
            elif type(value) is int and value in (0, 1):
                cleaned[key] = value
            else:
                raise WriteError(400, "字段 pinned 需要布尔值")
            continue
        cleaned[key] = _coerce_value(column, value, csv_mode=csv_mode)
    if not create and not cleaned:
        raise WriteError(400, "没有需要修改的字段")
    return cleaned


# ---------------------------------------------------------------------------
# 行读写
# ---------------------------------------------------------------------------


def _required_columns(meta: TableMeta, policy: TablePolicy, *, create: bool) -> list[str]:
    if not create:
        return []
    # membership_groups 的领域服务为 status 提供默认值，CSV 只强制 group_id。
    if meta.name == "membership_groups" and policy.writer == "membership_groups":
        return ["group_id"]
    allowed = set(policy.create_columns)
    required: list[str] = []
    for column in meta.columns:
        if column.name not in allowed or column.generated:
            continue
        if not column.notnull or column.default is not None:
            continue
        if not meta.primary_key:
            required.append(column.name)
        elif column.name in meta.primary_key:
            # 复合主键必须完整；单列整数主键可以由 SQLite 生成，其余主键必须提供。
            if len(meta.primary_key) > 1 or _affinity(column.type) != "INTEGER":
                required.append(column.name)
    return required


def _fetch_row(connection: sqlite3.Connection, meta: TableMeta, pk: Mapping[str, Any]) -> sqlite3.Row:
    where = " AND ".join(f"{_quote(name)} = ?" for name in meta.primary_key)
    row = connection.execute(
        f"SELECT * FROM {_quote(meta.name)} WHERE {where}",
        tuple(pk[name] for name in meta.primary_key),
    ).fetchone()
    if row is None:
        raise WriteError(404, "记录不存在")
    return row


def _check_version(meta: TableMeta, row: Mapping[str, Any], version: Any) -> None:
    if not isinstance(version, str) or not version:
        raise WriteError(400, "缺少原行版本")
    current = _row_version(meta, row)
    if not secrets.compare_digest(current, version):
        raise WriteError(409, "记录已被修改，请刷新后重试")


def _parse_filters(raw: str) -> list[dict[str, Any]]:
    if not raw:
        return []
    try:
        items = json.loads(raw)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="筛选条件不是有效 JSON") from None
    if not isinstance(items, list) or len(items) > MAX_FILTER_COLUMNS:
        raise HTTPException(status_code=400, detail="筛选条件格式无效")
    parsed: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            raise HTTPException(status_code=400, detail="筛选条件格式无效")
        column = item.get("column")
        operator = item.get("operator")
        if not isinstance(column, str) or operator not in {"eq", "contains", "is_null"}:
            raise HTTPException(status_code=400, detail="筛选条件格式无效")
        parsed.append({"column": column, "operator": operator, "value": item.get("value")})
    return parsed


def _parse_order(raw: str) -> list[dict[str, str]]:
    if not raw:
        return []
    try:
        items = json.loads(raw)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="排序条件不是有效 JSON") from None
    if not isinstance(items, list) or len(items) > MAX_ORDER_COLUMNS:
        raise HTTPException(status_code=400, detail="排序条件格式无效")
    parsed: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            raise HTTPException(status_code=400, detail="排序条件格式无效")
        column = item.get("column")
        direction = str(item.get("direction") or "asc").lower()
        if not isinstance(column, str) or direction not in {"asc", "desc"}:
            raise HTTPException(status_code=400, detail="排序条件格式无效")
        if column in seen:
            raise HTTPException(status_code=400, detail="排序列不能重复")
        seen.add(column)
        parsed.append({"column": column, "direction": direction})
    return parsed


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _where_clause(
    meta: TableMeta,
    policy: TablePolicy,
    search: str,
    filters: Sequence[Mapping[str, Any]],
) -> tuple[str, list[Any]]:
    columns = meta.by_name
    clauses: list[str] = []
    params: list[Any] = []

    raw_search = str(search or "").strip()
    if raw_search:
        searchable = [
            column.name
            for column in meta.columns
            if _affinity(column.type) != "BLOB" and not _column_is_sensitive(meta.name, column.name, policy)
        ]
        if not searchable:
            raise HTTPException(status_code=400, detail="该表没有可搜索字段")
        needle = f"%{_escape_like(raw_search)}%"
        search_sql = " OR ".join(
            f"CAST({_quote(name)} AS TEXT) LIKE ? ESCAPE '\\'" for name in searchable
        )
        clauses.append(f"({search_sql})")
        params.extend([needle] * len(searchable))

    for item in filters:
        column_name = str(item["column"])
        column = columns.get(column_name)
        if column is None:
            raise HTTPException(status_code=400, detail=f"未知筛选字段: {column_name}")
        operator = item["operator"]
        if operator == "contains" and _affinity(column.type) not in {"TEXT", "DATETIME"}:
            raise HTTPException(status_code=400, detail=f"字段 {column_name} 不支持 contains")
        if operator == "is_null":
            clauses.append(f"{_quote(column_name)} IS NULL")
            continue
        value = item.get("value")
        if value is None:
            raise HTTPException(status_code=400, detail=f"字段 {column_name} 的筛选值不能为空")
        # 筛选值按列的存储类型宽松转换，避免把数字作为字符串比较。
        affinity = _affinity(column.type)
        if affinity in {"INTEGER", "REAL", "BOOLEAN"}:
            try:
                if affinity == "INTEGER":
                    value = int(value)
                elif affinity == "REAL":
                    value = float(value)
                elif isinstance(value, str):
                    lowered = value.strip().lower()
                    if lowered in {"1", "true", "yes", "on"}:
                        value = 1
                    elif lowered in {"0", "false", "no", "off"}:
                        value = 0
                    else:
                        raise ValueError("布尔值无效")
                else:
                    value = 1 if bool(value) else 0
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail=f"字段 {column_name} 的筛选值类型无效") from None
        elif not isinstance(value, str):
            value = str(value)
        if operator == "contains":
            clauses.append(f"CAST({_quote(column_name)} AS TEXT) LIKE ? ESCAPE '\\'")
            params.append(f"%{_escape_like(str(value))}%")
        else:
            clauses.append(f"{_quote(column_name)} = ?")
            params.append(value)

    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def _read_rows(
    database: RegisteredDatabase,
    table: str,
    page: int,
    per_page: int,
    search: str,
    order_raw: str,
    filters_raw: str,
) -> dict[str, Any]:
    if page < 1:
        raise HTTPException(status_code=400, detail="页码必须从 1 开始")
    if per_page < 1 or per_page > MAX_PAGE_SIZE:
        raise HTTPException(status_code=400, detail=f"每页条数必须在 1-{MAX_PAGE_SIZE} 之间")
    order_items = _parse_order(order_raw)
    filter_items = _parse_filters(filters_raw)
    with _read_connection(database) as connection:
        meta = _table_meta(connection, table)
        policy = _policy_for(database, table)
        where, params = _where_clause(meta, policy, search, filter_items)
        total = int(
            connection.execute(f"SELECT COUNT(*) FROM {_quote(table)}{where}", params).fetchone()[0]
        )
        columns = meta.by_name
        order_sql: list[str] = []
        used: set[str] = set()
        for item in order_items:
            name = item["column"]
            if name not in columns:
                raise HTTPException(status_code=400, detail=f"未知排序列: {name}")
            used.add(name)
            order_sql.append(f"{_quote(name)} {item['direction'].upper()}")
        for name in meta.primary_key:
            if name not in used:
                order_sql.append(f"{_quote(name)} ASC")
        if not order_sql:
            order_sql.append("rowid ASC")
        offset = (page - 1) * per_page
        rows = connection.execute(
            f"SELECT * FROM {_quote(table)}{where} ORDER BY {', '.join(order_sql)} LIMIT ? OFFSET ?",
            [*params, per_page, offset],
        ).fetchall()
    return {
        "items": [_database_row(meta, dict(row), policy) for row in rows],
        "total": total,
        "page": page,
        "per_page": per_page,
    }


# ---------------------------------------------------------------------------
# 写入处理器
# ---------------------------------------------------------------------------


def _membership_row_values(cleaned: Mapping[str, Any], *, create: bool) -> dict[str, Any]:
    values = dict(cleaned)
    if create:
        group_id = values.get("group_id")
        if not isinstance(group_id, str) or not group_id.strip():
            raise WriteError(400, "group_id 不能为空")
        values["group_id"] = group_id.strip()
        values.setdefault("status", "active")
    status = values.get("status")
    if status is not None and (not isinstance(status, str) or not status.strip()):
        raise WriteError(400, "status 不能为空")
    return values


def _create_membership_group(
    connection: sqlite3.Connection, meta: TableMeta, policy: TablePolicy, cleaned: Mapping[str, Any]
) -> dict[str, Any]:
    values = _membership_row_values(cleaned, create=True)
    duplicate = connection.execute(
        f"SELECT 1 FROM {_quote(meta.name)} WHERE group_id=?", (values["group_id"],)
    ).fetchone()
    if duplicate is not None:
        raise WriteError(409, "group_id 已存在")
    now = _sqlite_now()
    values["created_at"] = now
    values["updated_at"] = now
    columns = list(values)
    placeholders = ", ".join("?" for _ in columns)
    try:
        cursor = connection.execute(
            f"INSERT INTO {_quote(meta.name)} ({', '.join(_quote(name) for name in columns)}) "
            f"VALUES ({placeholders})",
            [values[name] for name in columns],
        )
    except sqlite3.IntegrityError:
        raise WriteError(409, "记录冲突，请刷新后重试") from None
    pk = {"id": int(cursor.lastrowid)}
    return pk


def _update_membership_group(
    connection: sqlite3.Connection,
    meta: TableMeta,
    policy: TablePolicy,
    pk: Mapping[str, Any],
    version: Any,
    cleaned: Mapping[str, Any],
) -> dict[str, Any]:
    values = _membership_row_values(cleaned, create=False)
    current = _fetch_row(connection, meta, pk)
    _check_version(meta, dict(current), version)
    values["updated_at"] = _sqlite_now()
    assignments = ", ".join(f"{_quote(name)} = ?" for name in values)
    where = " AND ".join(f"{_quote(name)} = ?" for name in meta.primary_key)
    cursor = connection.execute(
        f"UPDATE {_quote(meta.name)} SET {assignments} WHERE {where}",
        [*values.values(), *(pk[name] for name in meta.primary_key)],
    )
    if cursor.rowcount != 1:
        raise WriteError(404, "记录不存在")
    return {"group_id": str(current["group_id"])}


def _delete_membership_group(
    connection: sqlite3.Connection,
    meta: TableMeta,
    pk: Mapping[str, Any],
    version: Any,
) -> dict[str, Any]:
    current = _fetch_row(connection, meta, pk)
    _check_version(meta, dict(current), version)
    where = " AND ".join(f"{_quote(name)} = ?" for name in meta.primary_key)
    cursor = connection.execute(
        f"DELETE FROM {_quote(meta.name)} WHERE {where}",
        tuple(pk[name] for name in meta.primary_key),
    )
    if cursor.rowcount != 1:
        raise WriteError(404, "记录不存在")
    return {"group_id": str(current["group_id"])}


def _update_botops_target(
    connection: sqlite3.Connection,
    meta: TableMeta,
    pk: Mapping[str, Any],
    version: Any,
    values: Mapping[str, Any],
) -> None:
    if set(values) != {"pinned"}:
        raise WriteError(403, "botops_targets 只允许修改 pinned")
    raw = values["pinned"]
    if not isinstance(raw, bool) and type(raw) is not int:
        raise WriteError(400, "pinned 需要布尔值")
    pinned = 1 if bool(raw) else 0
    current = _fetch_row(connection, meta, pk)
    _check_version(meta, dict(current), version)
    where = " AND ".join(f"{_quote(name)} = ?" for name in meta.primary_key)
    cursor = connection.execute(
        f"UPDATE {_quote(meta.name)} SET pinned = ? WHERE {where}",
        (pinned, *(pk[name] for name in meta.primary_key)),
    )
    if cursor.rowcount != 1:
        raise WriteError(404, "记录不存在")


def _insert_generic(
    connection: sqlite3.Connection,
    meta: TableMeta,
    policy: TablePolicy,
    cleaned: Mapping[str, Any],
) -> dict[str, Any]:
    required = _required_columns(meta, policy, create=True)
    missing = [name for name in required if name not in cleaned]
    if missing:
        raise WriteError(400, f"缺少必填字段: {', '.join(missing)}")
    if not cleaned:
        raise WriteError(400, "没有可写入字段")
    columns = list(cleaned)
    placeholders = ", ".join("?" for _ in columns)
    try:
        cursor = connection.execute(
            f"INSERT INTO {_quote(meta.name)} ({', '.join(_quote(name) for name in columns)}) "
            f"VALUES ({placeholders})",
            [cleaned[name] for name in columns],
        )
    except sqlite3.IntegrityError:
        raise WriteError(409, "记录冲突，请刷新后重试") from None
    if meta.primary_key:
        supplied = all(name in cleaned for name in meta.primary_key)
        if supplied:
            return {name: cleaned[name] for name in meta.primary_key}
        if len(meta.primary_key) == 1 and cursor.lastrowid is not None:
            return {meta.primary_key[0]: int(cursor.lastrowid)}
    return {}


def _update_generic(
    connection: sqlite3.Connection,
    meta: TableMeta,
    policy: TablePolicy,
    pk: Mapping[str, Any],
    version: Any,
    cleaned: Mapping[str, Any],
) -> None:
    current = _fetch_row(connection, meta, pk)
    _check_version(meta, dict(current), version)
    assignments = ", ".join(f"{_quote(name)} = ?" for name in cleaned)
    where = " AND ".join(f"{_quote(name)} = ?" for name in meta.primary_key)
    cursor = connection.execute(
        f"UPDATE {_quote(meta.name)} SET {assignments} WHERE {where}",
        [*cleaned.values(), *(pk[name] for name in meta.primary_key)],
    )
    if cursor.rowcount != 1:
        raise WriteError(404, "记录不存在")


def _delete_generic(
    connection: sqlite3.Connection,
    meta: TableMeta,
    pk: Mapping[str, Any],
    version: Any,
) -> None:
    current = _fetch_row(connection, meta, pk)
    _check_version(meta, dict(current), version)
    where = " AND ".join(f"{_quote(name)} = ?" for name in meta.primary_key)
    cursor = connection.execute(
        f"DELETE FROM {_quote(meta.name)} WHERE {where}",
        tuple(pk[name] for name in meta.primary_key),
    )
    if cursor.rowcount != 1:
        raise WriteError(404, "记录不存在")


def _action_create(
    registry: DatabaseRegistry,
    database: RegisteredDatabase,
    table: str,
    values: Any,
) -> tuple[dict[str, Any], str, dict[str, Any], list[str], list[str]]:
    with _read_connection(database) as connection:
        meta = _table_meta(connection, table)
        policy = _policy_for(database, table)
    _require_action(policy, meta, "create")
    writer = _require_writer(policy)
    cleaned = _validate_values(meta, policy, values, create=True)
    backup_id = _backup_or_fail(registry, database)
    try:
        with _write_connection(database) as connection:
            meta = _table_meta(connection, table)
            if writer == "membership_groups":
                pk = _create_membership_group(connection, meta, policy, cleaned)
            else:
                pk = _insert_generic(connection, meta, policy, cleaned)
            row = _fetch_row(connection, meta, pk)
            result_row = _database_row(meta, dict(row), policy)
    except WriteError as error:
        raise _mark_backup(error, backup_id) from None
    except sqlite3.Error:
        logger.opt(exception=True).error("[DB] 数据库写入失败")
        raise _mark_backup(WriteError(503, "数据库写入失败，请稍后重试"), backup_id) from None
    result = {
        "task_id": "",
        "backup_id": backup_id,
        "affected": 1,
        "row": result_row,
        "warnings": [],
    }
    invalidations = [str(cleaned["group_id"])] if writer == "membership_groups" else []
    return result, backup_id, pk, invalidations, sorted(cleaned)


def _action_update(
    registry: DatabaseRegistry,
    database: RegisteredDatabase,
    table: str,
    pk_token: str,
    version: Any,
    values: Any,
) -> tuple[dict[str, Any], str, dict[str, Any], list[str], list[str]]:
    with _read_connection(database) as connection:
        meta = _table_meta(connection, table)
        policy = _policy_for(database, table)
        pk = _decode_primary_key(meta, pk_token)
    _require_action(policy, meta, "update")
    writer = _require_writer(policy)
    cleaned = _validate_values(meta, policy, values, create=False)
    backup_id = _backup_or_fail(registry, database)
    invalidations: list[str] = []
    try:
        with _write_connection(database) as connection:
            meta = _table_meta(connection, table)
            if writer == "membership_groups":
                info = _update_membership_group(connection, meta, policy, pk, version, cleaned)
                invalidations.append(info["group_id"])
            elif writer == "botops_targets":
                _update_botops_target(connection, meta, pk, version, cleaned)
            else:
                _update_generic(connection, meta, policy, pk, version, cleaned)
            row = _fetch_row(connection, meta, pk)
            result_row = _database_row(meta, dict(row), policy)
    except WriteError as error:
        raise _mark_backup(error, backup_id, pk) from None
    except sqlite3.Error:
        logger.opt(exception=True).error("[DB] 数据库更新失败")
        raise _mark_backup(WriteError(503, "数据库写入失败，请稍后重试"), backup_id, pk) from None
    result = {
        "task_id": "",
        "backup_id": backup_id,
        "affected": 1,
        "row": result_row,
        "warnings": [],
    }
    return result, backup_id, pk, invalidations, sorted(cleaned)


def _action_delete(
    registry: DatabaseRegistry,
    database: RegisteredDatabase,
    table: str,
    pk_token: str,
    version: Any,
) -> tuple[dict[str, Any], str, dict[str, Any], list[str], list[str]]:
    with _read_connection(database) as connection:
        meta = _table_meta(connection, table)
        policy = _policy_for(database, table)
        pk = _decode_primary_key(meta, pk_token)
    _require_action(policy, meta, "delete")
    writer = _require_writer(policy)
    backup_id = _backup_or_fail(registry, database)
    invalidations: list[str] = []
    try:
        with _write_connection(database) as connection:
            meta = _table_meta(connection, table)
            if writer == "membership_groups":
                info = _delete_membership_group(connection, meta, pk, version)
                invalidations.append(info["group_id"])
            else:
                _delete_generic(connection, meta, pk, version)
    except WriteError as error:
        raise _mark_backup(error, backup_id, pk) from None
    except sqlite3.Error:
        logger.opt(exception=True).error("[DB] 数据库删除失败")
        raise _mark_backup(WriteError(503, "数据库写入失败，请稍后重试"), backup_id, pk) from None
    result = {
        "task_id": "",
        "backup_id": backup_id,
        "affected": 1,
        "row": None,
        "warnings": [],
    }
    return result, backup_id, pk, invalidations, []


# ---------------------------------------------------------------------------
# 写任务 / 审计
# ---------------------------------------------------------------------------


def _parse_request_id(value: Any) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=400, detail="request_id 必须是 UUID") from None


def _fingerprint(operation: str, database_id: str, table: str, payload: Any) -> str:
    encoded = json.dumps(
        {
            "operation": operation,
            "database": database_id,
            "table": table,
            "payload": payload,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _operator() -> str:
    try:
        return str(account.profile().get("username") or account.USERNAME)
    except Exception:
        return account.USERNAME


def _mask_audit_pk(table: str, pk: Mapping[str, Any]) -> dict[str, Any]:
    sensitive = set(SENSITIVE_COLUMNS.get(table, frozenset())) | AUDIT_SENSITIVE
    return {
        str(name): (MASK if (name in sensitive and value is not None) else value)
        for name, value in pk.items()
    }


def _safe_audit(
    registry: DatabaseRegistry,
    database_id: str,
    table: str,
    operation: str,
    pk: Mapping[str, Any],
    fields: Sequence[str],
    result: str,
    backup_id: str | None,
    detail: str | None = None,
) -> None:
    try:
        registry.admin.record_audit(
            _operator(),
            database_id,
            table,
            json.dumps(_mask_audit_pk(table, pk), ensure_ascii=False, sort_keys=True, default=str),
            operation,
            json.dumps(sorted({str(name) for name in fields}), ensure_ascii=False),
            result,
            backup_id,
            detail,
        )
    except Exception:
        logger.opt(exception=True).warning("[DB] 数据库页审计写入失败")


def _existing_task_result(
    registry: DatabaseRegistry, database_id: str, request_id: str, fingerprint: str
) -> dict[str, Any] | None:
    task = _committed_task(registry.get(database_id), request_id) or registry.admin.get_task(database_id, request_id)
    if task is None:
        return None
    if not secrets.compare_digest(str(task["fingerprint"]), fingerprint):
        raise HTTPException(status_code=409, detail="request_id 已被其他写入使用")
    if task["status"] == "succeeded":
        _restore_commit_mirror(registry, database_id, request_id, task)
        return json.loads(str(task["result"] or "{}"))
    if task["status"] == "failed":
        raise HTTPException(
            status_code=int(task["status_code"] or 500),
            detail=str(task["error"] or "写入失败"),
        )
    raise HTTPException(status_code=409, detail="相同 request_id 的写入仍在处理中")


def _committed_task(database: RegisteredDatabase, request_id: str) -> dict[str, Any] | None:
    with _read_connection(database) as connection:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='console_db_commit'"
        ).fetchone()
        if not exists:
            return None
        row = connection.execute(
            "SELECT fingerprint, result, invalidations, audit FROM console_db_commit WHERE task_id=?", (request_id,)
        ).fetchone()
    if row is None:
        return None
    return {**dict(row), "status": "succeeded"}


def _restore_commit_mirror(registry: DatabaseRegistry, database_id: str,
                           request_id: str, task: Mapping[str, Any]) -> None:
    if "audit" not in task:
        return
    try:
        registry.admin.start_task(database_id, request_id, str(task["fingerprint"]))
        registry.admin.complete_task(database_id, request_id, json.loads(task["result"]))
        audit = json.loads(task["audit"])
        registry.admin.record_audit(
            audit["operator"], database_id, audit["table"], json.dumps(audit["pk"], ensure_ascii=False),
            audit["operation"], json.dumps(audit["fields"], ensure_ascii=False),
            "succeeded", audit["backup_id"], None, task_id=request_id,
        )
    except Exception:
        # 业务库内凭据仍然有效，独立审计库恢复后可再次重建副本。
        logger.opt(exception=True).warning("[DB] 提交凭据副本恢复失败: {}", request_id)


def _durable_action(database: RegisteredDatabase, request_id: str, fingerprint: str,
                    operation: str, table: str, action: Any):
    """业务变更和成功凭据在同一库、同一事务提交；另库审计只是可重建副本。"""
    connections: list[sqlite3.Connection] = []
    token = _write_scope.set(connections)
    try:
        outcome = action()
        result, backup_id, audit_pk, invalidations, audit_fields = outcome
        result.update(task_id=request_id, warnings=list(result.get("warnings") or []))
        if not connections:
            # 手工备份没有业务变更，不能为了记任务而修改只读业务库。
            if operation != "backup":
                raise RuntimeError("业务写任务缺少事务")
            return outcome
        if len(connections) != 1:
            raise RuntimeError("一个数据库写任务必须只使用一个业务事务")
        connection = connections[0]
        connection.execute("""CREATE TABLE IF NOT EXISTS console_db_commit (
            task_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, result TEXT NOT NULL,
            invalidations TEXT NOT NULL, audit TEXT NOT NULL, created_at INTEGER NOT NULL
        )""")
        audit = {"operator": _operator(), "table": table, "operation": operation,
                 "pk": _mask_audit_pk(table, audit_pk), "fields": sorted(audit_fields),
                 "backup_id": backup_id, "result": "succeeded"}
        connection.execute(
            "INSERT INTO console_db_commit VALUES (?,?,?,?,?,?)",
            (request_id, fingerprint, json.dumps(result, ensure_ascii=False),
             json.dumps(invalidations), json.dumps(audit, ensure_ascii=False), int(time.time())),
        )
        connection.commit()
        return outcome
    finally:
        for connection in connections:
            connection.rollback()
            connection.close()
        _write_scope.reset(token)


def _execute_write_task(
    registry: DatabaseRegistry,
    database: RegisteredDatabase,
    operation: str,
    table: str,
    request_id: str,
    fingerprint: str,
    fields: Sequence[str],
    action: Any,
) -> _PendingWrite:
    """执行一次写任务；成功返回待完成任务，失败已写入任务/审计。"""
    if not registry.admin.start_task(database.id, request_id, fingerprint):
        raise HTTPException(status_code=409, detail="相同 request_id 的写入仍在处理中")
    try:
        result, backup_id, audit_pk, invalidations, audit_fields = _durable_action(
            database, request_id, fingerprint, operation, table, action
        )
    except WriteError as error:
        registry.admin.fail_task(database.id, request_id, error.status_code, error.detail)
        _safe_audit(
            registry,
            database.id,
            table,
            operation,
            error.audit_pk,
            fields,
            "failed",
            error.backup_id,
            error.detail,
        )
        raise HTTPException(status_code=error.status_code, detail=error.detail) from None
    except HTTPException as error:
        detail = str(error.detail)
        registry.admin.fail_task(database.id, request_id, error.status_code, detail)
        _safe_audit(registry, database.id, table, operation, {}, fields, "failed", None, detail)
        raise
    except Exception:
        logger.opt(exception=True).error("[DB] 数据库页写入出现未预期错误")
        registry.admin.fail_task(database.id, request_id, 500, "写入失败")
        _safe_audit(registry, database.id, table, operation, {}, fields, "failed", None, "写入失败")
        raise HTTPException(status_code=500, detail="写入失败") from None
    result["task_id"] = request_id
    result["warnings"] = list(result.get("warnings") or [])
    return _PendingWrite(
        registry=registry,
        db_id=database.id,
        request_id=request_id,
        operation=operation,
        table=table,
        fields=tuple(audit_fields or fields),
        audit_pk=audit_pk,
        result=result,
        invalidations=invalidations,
    )


def _complete_write_task(pending: _PendingWrite) -> list[str]:
    warnings: list[str] = []
    try:
        pending.registry.admin.complete_task(pending.db_id, pending.request_id, pending.result)
    except Exception:
        logger.opt(exception=True).error("[DB] 写任务结果保存失败")
        warnings.append("写入已完成，但任务结果保存失败，请勿直接重试")
    try:
        pending.registry.admin.record_audit(
            _operator(),
            pending.db_id,
            pending.table,
            json.dumps(
                _mask_audit_pk(pending.table, pending.audit_pk),
                ensure_ascii=False,
                sort_keys=True,
                default=str,
            ),
            pending.operation,
            json.dumps(sorted(set(pending.fields)), ensure_ascii=False),
            "succeeded",
            pending.result.get("backup_id"),
            None,
            task_id=pending.request_id,
        )
    except Exception:
        logger.opt(exception=True).error("[DB] 数据库页审计写入失败")
        warnings.append("写入已完成，但审计记录失败")
    pending.completed = True
    return warnings


async def _finish_item_write(
    registry: DatabaseRegistry,
    database: RegisteredDatabase,
    *,
    operation: str,
    table: str,
    request_id: str,
    fingerprint: str,
    fields: Sequence[str],
    action: Any,
) -> dict[str, Any]:
    existing = await asyncio.to_thread(
        _existing_task_result, registry, database.id, request_id, fingerprint
    )
    if existing is not None:
        existing.setdefault("warnings", []).extend(await _recover_invalidations(database, request_id))
        return existing
    pending = await asyncio.to_thread(
        _execute_write_task, registry, database, operation, table, request_id, fingerprint, fields, action
    )
    warnings = list(pending.result.get("warnings") or [])
    for group_id in dict.fromkeys(pending.invalidations):
        try:
            await membership_guard.invalidate(group_id)
        except Exception:
            logger.opt(exception=True).warning("[DB] 会员缓存刷新失败")
            warnings.append(f"会员缓存刷新失败: {group_id}")
    pending.result["warnings"] = warnings
    completion = await asyncio.to_thread(_complete_write_task, pending)
    if completion:
        pending.result["warnings"].extend(completion)
        # 审计/任务记录失败也要尽量把最终 warnings 写回任务结果。
        try:
            await asyncio.to_thread(
                registry.admin.complete_task, pending.db_id, pending.request_id, pending.result
            )
        except Exception:
            logger.opt(exception=True).warning("[DB] 写任务结果二次保存失败")
    return pending.result


async def _recover_invalidations(database: RegisteredDatabase, request_id: str) -> list[str]:
    task = await asyncio.to_thread(_committed_task, database, request_id)
    warnings: list[str] = []
    if task:
        for group_id in json.loads(task["invalidations"]):
            try:
                await membership_guard.invalidate(group_id)
            except Exception:
                logger.opt(exception=True).warning("[DB] 恢复会员缓存失效失败: {}", group_id)
                warnings.append(f"会员缓存刷新失败: {group_id}")
    return warnings


async def _run_item_write(*args: Any, **kwargs: Any) -> dict[str, Any]:
    # 请求断开不取消已接受的写任务；持久凭据保证进程退出后也能查询提交结果。
    task = asyncio.create_task(_finish_item_write(*args, **kwargs))
    _write_tasks.add(task)
    def done(completed: asyncio.Task) -> None:
        _write_tasks.discard(completed)
        if not completed.cancelled():
            completed.exception()
    task.add_done_callback(done)
    return await asyncio.shield(task)


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


def _csv_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, bytes):
        text = "base64:" + base64.b64encode(value).decode("ascii")
    else:
        text = str(value)
    if text[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + text
    return text


def _csv_stream(database: RegisteredDatabase, table: str) -> Iterator[bytes]:
    connection = _connect_read(database)
    try:
        meta = _table_meta(connection, table)
        policy = _policy_for(database, table)
        sensitive = _sensitive_columns(table, policy)
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow([column.name for column in meta.columns])
        yield buffer.getvalue().encode("utf-8")
        buffer.seek(0)
        buffer.truncate(0)
        order_sql = (
            ", ".join(_quote(name) for name in meta.primary_key)
            if meta.primary_key
            else "rowid"
        )
        cursor = connection.execute(f"SELECT * FROM {_quote(table)} ORDER BY {order_sql}")
        for row in cursor:
            cells: list[str] = []
            for column in meta.columns:
                if column.name in sensitive or _column_is_sensitive(table, column.name, policy):
                    value = MASK if row[column.name] is not None else None
                else:
                    value = row[column.name]
                cells.append(_csv_cell(value))
            writer.writerow(cells)
            yield buffer.getvalue().encode("utf-8")
            buffer.seek(0)
            buffer.truncate(0)
    finally:
        connection.close()


def _decode_multipart(body: bytes, content_type: str) -> tuple[dict[str, str], bytes | None, str]:
    """最小 multipart 解析，避免为单一上传引入新依赖。"""
    header = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1")
    try:
        message = BytesParser(policy=HTTP_POLICY).parsebytes(header + body)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="CSV 上传表单无效") from exc
    if not message.is_multipart():
        raise HTTPException(status_code=400, detail="CSV 上传表单无效")
    fields: dict[str, str] = {}
    file_bytes: bytes | None = None
    filename = "upload.csv"
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        payload = part.get_payload(decode=True) or b""
        if name == "file" or part.get_filename() is not None:
            if file_bytes is None:
                file_bytes = payload
                filename = part.get_filename() or "upload.csv"
            continue
        charset = part.get_content_charset() or "utf-8"
        try:
            fields[str(name)] = payload.decode(charset)
        except (LookupError, UnicodeDecodeError):
            raise HTTPException(status_code=400, detail="CSV 上传表单字段不是 UTF-8") from None
    return fields, file_bytes, filename


async def _read_csv_request(request: Request) -> tuple[dict[str, str], bytes | None, str]:
    content_type = request.headers.get("content-type", "")
    length_header = request.headers.get("content-length")
    if length_header:
        try:
            if int(length_header) > MAX_CSV_BYTES + 1024 * 1024:
                raise HTTPException(status_code=400, detail="CSV 文件不能超过 10MB")
        except ValueError:
            raise HTTPException(status_code=400, detail="Content-Length 无效") from None
    body = await request.body()
    if not body:
        return {}, None, "upload.csv"
    if content_type.lower().startswith("multipart/form-data"):
        return _decode_multipart(body, content_type)
    return {}, body, "upload.csv"


def _parse_csv(content: bytes) -> tuple[list[str], list[tuple[int, list[str]]]]:
    if len(content) > MAX_CSV_BYTES:
        raise HTTPException(status_code=400, detail="CSV 文件不能超过 10MB")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="CSV 必须是 UTF-8 编码") from None
    if "\x00" in text:
        raise HTTPException(status_code=400, detail="CSV 包含非法控制字符")
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration:
        raise HTTPException(status_code=400, detail="CSV 文件为空") from None
    except csv.Error:
        raise HTTPException(status_code=400, detail="CSV 格式无效") from None
    header = [str(name).strip() for name in header]
    rows: list[tuple[int, list[str]]] = []
    try:
        for cells in reader:
            if not any(str(cell).strip() for cell in cells):
                continue
            rows.append((reader.line_num, [str(cell) for cell in cells]))
            if len(rows) > MAX_CSV_ROWS:
                raise HTTPException(status_code=400, detail=f"CSV 最多导入 {MAX_CSV_ROWS} 行")
    except csv.Error:
        raise HTTPException(status_code=400, detail="CSV 格式无效") from None
    if not rows:
        raise HTTPException(status_code=400, detail="CSV 没有数据行")
    return header, rows


def _preview_csv(
    registry: DatabaseRegistry,
    database: RegisteredDatabase,
    table: str,
    content: bytes,
    *,
    operator: str,
) -> dict[str, Any]:
    with _read_connection(database) as connection:
        meta = _table_meta(connection, table)
        policy = _policy_for(database, table)
    _require_action(policy, meta, "import")
    writer = _require_writer(policy)
    header, rows = _parse_csv(content)
    errors: list[dict[str, Any]] = []

    seen: set[str] = set()
    for name in header:
        if not name:
            errors.append({"row": 1, "field": None, "message": "列名不能为空"})
            continue
        if name in seen:
            errors.append({"row": 1, "field": name, "message": "列名重复"})
            continue
        seen.add(name)
        column = meta.by_name.get(name)
        if column is None:
            errors.append({"row": 1, "field": name, "message": "表中不存在该列"})
        elif name not in policy.create_columns:
            errors.append({"row": 1, "field": name, "message": "该列不允许通过 CSV 导入"})
        elif _column_is_sensitive(table, name, policy):
            errors.append({"row": 1, "field": name, "message": "敏感列不支持 CSV 导入"})
        elif column.generated:
            errors.append({"row": 1, "field": name, "message": "该列由数据库生成"})

    importable = [
        name
        for name in header
        if name
        and name in meta.by_name
        and name in policy.create_columns
        and not meta.by_name[name].generated
        and not _column_is_sensitive(table, name, policy)
    ]
    required = _required_columns(meta, policy, create=True)
    missing = [name for name in required if name not in importable]
    for name in missing:
        errors.append({"row": 1, "field": name, "message": "缺少必填列"})

    parsed_rows: list[tuple[int, dict[str, Any]]] = []
    for line_number, cells in rows:
        if len(cells) != len(header):
            errors.append(
                {
                    "row": line_number,
                    "field": None,
                    "message": f"列数不一致：期望 {len(header)}，实际 {len(cells)}",
                }
            )
            continue
        values: dict[str, Any] = {}
        row_failed = False
        for name, cell in zip(header, cells):
            if name not in importable:
                continue
            column = meta.by_name[name]
            try:
                values[name] = _coerce_value(column, cell, csv_mode=True)
            except WriteError as error:
                errors.append({"row": line_number, "field": name, "message": error.detail})
                row_failed = True
        if row_failed:
            continue
        missing_values = [
            name
            for name in required
            if name not in values or values.get(name) is None
        ]
        for name in missing_values:
            errors.append({"row": line_number, "field": name, "message": "缺少必填值"})
            row_failed = True
        if not row_failed:
            parsed_rows.append((line_number, values))

    # 预检冲突：核心会员表按 group_id 唯一；通用表按完整主键检查是否已存在。
    with _read_connection(database) as connection:
        if writer == "membership_groups":
            seen_groups: set[str] = set()
            valid_rows: list[tuple[int, dict[str, Any]]] = []
            for line_number, values in parsed_rows:
                group_id = str(values.get("group_id") or "").strip()
                if not group_id:
                    errors.append({"row": line_number, "field": "group_id", "message": "group_id 不能为空"})
                    continue
                values["group_id"] = group_id
                valid_rows.append((line_number, values))
            parsed_rows = valid_rows
            for line_number, values in parsed_rows:
                group_id = str(values.get("group_id") or "")
                if group_id in seen_groups:
                    errors.append(
                        {"row": line_number, "field": "group_id", "message": "文件内 group_id 重复"}
                    )
                    continue
                seen_groups.add(group_id)
                if connection.execute(
                    f"SELECT 1 FROM {_quote(meta.name)} WHERE group_id=?", (group_id,)
                ).fetchone():
                    errors.append(
                        {"row": line_number, "field": "group_id", "message": "group_id 已存在"}
                    )
        elif meta.primary_key and all(name in importable for name in meta.primary_key):
            seen_keys: set[tuple[Any, ...]] = set()
            for line_number, values in parsed_rows:
                key = tuple(values.get(name) for name in meta.primary_key)
                if key in seen_keys:
                    errors.append({"row": line_number, "field": None, "message": "文件内主键重复"})
                    continue
                seen_keys.add(key)
                where = " AND ".join(f"{_quote(name)} = ?" for name in meta.primary_key)
                if connection.execute(
                    f"SELECT 1 FROM {_quote(meta.name)} WHERE {where}", key
                ).fetchone():
                    errors.append({"row": line_number, "field": None, "message": "主键已存在"})

    preview_id = secrets.token_hex(16)
    expires_at = int(time.time()) + PREVIEW_TTL_SECONDS
    registry.admin.purge_expired_previews()
    registry.admin.save_preview(
        preview_id,
        database.id,
        table,
        operator,
        "upload.csv",
        content,
        expires_at,
    )
    return {
        "preview_id": preview_id,
        "expires_at": expires_at,
        "row_count": len(rows),
        "errors": errors,
    }


def _action_csv_commit(
    registry: DatabaseRegistry,
    database: RegisteredDatabase,
    table: str,
    preview_id: str,
    operator: str,
) -> tuple[dict[str, Any], str, dict[str, Any], list[str], list[str]]:
    registry.admin.purge_expired_previews()
    preview = registry.admin.get_preview(preview_id)
    if preview is None:
        raise WriteError(404, "CSV 预检不存在")
    if (
        str(preview["database_id"]) != database.id
        or str(preview["table_name"]) != table
        or str(preview["operator"]) != operator
    ):
        raise WriteError(403, "CSV 预检不属于当前库表或用户")
    if int(preview["expires_at"]) < int(time.time()):
        raise WriteError(409, "CSV 预检已过期，请重新上传")
    content = bytes(preview["content"])
    with _read_connection(database) as connection:
        meta = _table_meta(connection, table)
        policy = _policy_for(database, table)
    _require_action(policy, meta, "import")
    writer = _require_writer(policy)
    header, rows = _parse_csv(content)

    # 提交前重新校验表头，避免过期/伪造预检绕过预览错误。
    seen: set[str] = set()
    for name in header:
        if not name or name in seen:
            raise WriteError(400, "CSV 表头包含空列或重复列")
        seen.add(name)
        column = meta.by_name.get(name)
        if column is None or name not in policy.create_columns or column.generated:
            raise WriteError(400, f"CSV 列 {name} 不允许导入")
        if _column_is_sensitive(table, name, policy):
            raise WriteError(400, f"敏感列 {name} 不支持 CSV 导入")
    importable = list(header)
    required = _required_columns(meta, policy, create=True)
    if any(name not in importable for name in required):
        raise WriteError(400, "CSV 预检缺少必填列")
    parsed_rows: list[dict[str, Any]] = []
    for line_number, cells in rows:
        if len(cells) != len(header):
            raise WriteError(400, f"第 {line_number} 行列数不一致")
        values: dict[str, Any] = {}
        for name, cell in zip(header, cells):
            try:
                values[name] = _coerce_value(meta.by_name[name], cell, csv_mode=True)
            except WriteError as error:
                raise WriteError(400, f"第 {line_number} 行 {name}: {error.detail}")
        if any(values.get(name) is None for name in required):
            raise WriteError(400, f"第 {line_number} 行缺少必填值")
        if writer == "membership_groups":
            group_id = str(values.get("group_id") or "").strip()
            if not group_id:
                raise WriteError(400, f"第 {line_number} 行 group_id 不能为空")
            values["group_id"] = group_id
        parsed_rows.append(values)

    backup_id = _backup_or_fail(registry, database)
    affected = 0
    invalidations: list[str] = []
    try:
        with _write_connection(database) as connection:
            meta = _table_meta(connection, table)
            try:
                for values in parsed_rows:
                    if writer == "membership_groups":
                        normalized = dict(values)
                        normalized["group_id"] = str(normalized.get("group_id") or "").strip()
                        _create_membership_group(connection, meta, policy, normalized)
                        invalidations.append(normalized["group_id"])
                    else:
                        _insert_generic(connection, meta, policy, values)
                    affected += 1
            except sqlite3.IntegrityError:
                raise WriteError(409, "CSV 导入冲突，整批已回滚", backup_id=backup_id) from None
            except sqlite3.Error:
                logger.opt(exception=True).error("[DB] CSV 导入失败")
                raise WriteError(400, "CSV 导入失败，整批已回滚", backup_id=backup_id) from None
    except WriteError as error:
        raise _mark_backup(error, backup_id) from None
    except sqlite3.Error:
        logger.opt(exception=True).error("[DB] CSV 导入失败")
        raise _mark_backup(WriteError(503, "数据库写入失败，整批已回滚"), backup_id) from None
    result = {
        "task_id": "",
        "backup_id": backup_id,
        "affected": affected,
        "row": None,
        "warnings": [],
    }
    audit_fields = sorted({name for values in parsed_rows for name in values})
    return result, backup_id, {"rows": affected}, invalidations, audit_fields


# ---------------------------------------------------------------------------
# 路由
# ---------------------------------------------------------------------------


@router.get("/databases")
async def list_databases() -> dict[str, Any]:
    """只返回显式注册的库；不扫描磁盘。"""
    return {"items": get_registry().list_databases()}


@router.get("/{db_id}/tables")
async def list_tables(db_id: str) -> dict[str, Any]:
    database = get_registry().get(db_id)

    def work() -> dict[str, Any]:
        with _read_connection(database) as connection:
            items: list[dict[str, Any]] = []
            for name in _visible_table_names(connection):
                try:
                    meta = _table_meta(connection, name)
                    policy = _policy_for(database, name)
                except Exception:
                    logger.opt(exception=True).warning("[DB] 跳过无法读取的表: {}", name)
                    continue
                items.append(
                    {
                        "name": meta.name,
                        "primary_key": list(meta.primary_key),
                        "actions": _table_actions(meta, policy),
                    }
                )
        return {"items": items}

    return await asyncio.to_thread(work)


@router.get("/{db_id}/table/{table}")
async def table_schema(db_id: str, table: str) -> dict[str, Any]:
    database = get_registry().get(db_id)

    def work() -> dict[str, Any]:
        with _read_connection(database) as connection:
            meta = _table_meta(connection, table)
            policy = _policy_for(database, table)
        writable = set(policy.create_columns) | set(policy.update_columns)
        columns = [
            {
                "name": column.name,
                "type": column.type or "ANY",
                "nullable": not column.notnull,
                "generated": column.generated,
                "sensitive": _column_is_sensitive(table, column.name, policy),
                "writable": column.name in writable and not column.generated,
            }
            for column in meta.columns
        ]
        return {
            "name": meta.name,
            "primary_key": list(meta.primary_key),
            "actions": _table_actions(meta, policy),
            "columns": columns,
        }

    return await asyncio.to_thread(work)


@router.get("/{db_id}/table/{table}/rows")
async def read_rows(
    db_id: str,
    table: str,
    page: str = "1",
    per_page: str = str(DEFAULT_PAGE_SIZE),
    search: str = "",
    order: str = "",
    filters: str = "",
) -> dict[str, Any]:
    database = get_registry().get(db_id)
    try:
        page_value = int(page)
        per_page_value = int(per_page)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="页码和每页条数必须是整数") from None
    return await asyncio.to_thread(
        _read_rows,
        database,
        table,
        page_value,
        per_page_value,
        search,
        order,
        filters,
    )


@router.post("/{db_id}/table/{table}/rows")
async def create_row(db_id: str, table: str, payload: dict[str, Any]) -> dict[str, Any]:
    registry = get_registry()
    database = registry.get(db_id)
    request_id = _parse_request_id(payload.get("request_id"))
    values = payload.get("values")
    fields = sorted(values) if isinstance(values, dict) else []
    fingerprint = _fingerprint("create", db_id, table, {"values": values})
    return await _run_item_write(
        registry,
        database,
        operation="create",
        table=table,
        request_id=request_id,
        fingerprint=fingerprint,
        fields=fields,
        action=lambda: _action_create(registry, database, table, values),
    )


@router.put("/{db_id}/table/{table}/rows/{pk}")
async def update_row(
    db_id: str, table: str, pk: str, payload: dict[str, Any]
) -> dict[str, Any]:
    registry = get_registry()
    database = registry.get(db_id)
    request_id = _parse_request_id(payload.get("request_id"))
    version = payload.get("version")
    values = payload.get("values")
    fields = sorted(values) if isinstance(values, dict) else []
    fingerprint = _fingerprint("update", db_id, table, {"pk": pk, "version": version, "values": values})
    return await _run_item_write(
        registry,
        database,
        operation="update",
        table=table,
        request_id=request_id,
        fingerprint=fingerprint,
        fields=fields,
        action=lambda: _action_update(registry, database, table, pk, version, values),
    )


@router.delete("/{db_id}/table/{table}/rows/{pk}")
async def delete_row(
    db_id: str,
    table: str,
    pk: str,
    request_id: str = "",
    version: str = "",
) -> dict[str, Any]:
    registry = get_registry()
    database = registry.get(db_id)
    request_id_value = _parse_request_id(request_id)
    fingerprint = _fingerprint("delete", db_id, table, {"pk": pk, "version": version})
    return await _run_item_write(
        registry,
        database,
        operation="delete",
        table=table,
        request_id=request_id_value,
        fingerprint=fingerprint,
        fields=(),
        action=lambda: _action_delete(registry, database, table, pk, version),
    )


@router.post("/{db_id}/table/{table}/import.csv")
async def import_csv(
    db_id: str,
    table: str,
    request: Request,
    mode: str | None = None,
    preview_id: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    registry = get_registry()
    database = registry.get(db_id)
    fields, content, _filename = await _read_csv_request(request)
    mode_value = str(fields.get("mode") or mode or "").strip().lower()
    preview_value = str(fields.get("preview_id") or preview_id or "").strip()
    request_value = str(fields.get("request_id") or request_id or "").strip()

    if mode_value == "preview":
        if content is None:
            raise HTTPException(status_code=400, detail="请上传 CSV 文件")
        operator = await asyncio.to_thread(_operator)
        try:
            return await asyncio.to_thread(
                _preview_csv, registry, database, table, content, operator=operator
            )
        except WriteError as error:
            raise HTTPException(status_code=error.status_code, detail=error.detail) from None

    if mode_value == "commit":
        if not preview_value:
            raise HTTPException(status_code=400, detail="缺少 preview_id")
        request_id_value = _parse_request_id(request_value)
        operator = await asyncio.to_thread(_operator)
        fingerprint = _fingerprint("import", db_id, table, {"preview_id": preview_value})
        return await _run_item_write(
            registry,
            database,
            operation="import",
            table=table,
            request_id=request_id_value,
            fingerprint=fingerprint,
            fields=("csv",),
            action=lambda: _action_csv_commit(registry, database, table, preview_value, operator),
        )

    raise HTTPException(status_code=400, detail="mode 必须是 preview 或 commit")


@router.get("/{db_id}/table/{table}/export.csv")
async def export_csv(db_id: str, table: str) -> StreamingResponse:
    database = get_registry().get(db_id)

    def validate() -> None:
        with _read_connection(database) as connection:
            meta = _table_meta(connection, table)
            _policy_for(database, table)
        if "export" not in _table_actions(meta, _policy_for(database, table)):
            raise HTTPException(status_code=403, detail="该表不允许导出")

    await asyncio.to_thread(validate)
    filename = f"{database.id}-{table}.csv"
    return StreamingResponse(
        _csv_stream(database, table),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@router.get("/{db_id}/backups")
async def list_backups(db_id: str) -> dict[str, Any]:
    registry = get_registry()
    database = registry.get(db_id)

    def work() -> dict[str, Any]:
        records = registry.admin.list_backups(database.id)
        return {"items": [{"id": r["id"], "created_at": int(r["created_at"])} for r in records]}

    return await asyncio.to_thread(work)


@router.post("/{db_id}/backup")
async def manual_backup(db_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    registry = get_registry()
    database = registry.get(db_id)
    request_id = _parse_request_id(payload.get("request_id"))
    fingerprint = _fingerprint("backup", db_id, "", {})

    def action() -> tuple[dict[str, Any], str, dict[str, Any], list[str], list[str]]:
        backup_id = _backup_or_fail(registry, database)
        result = {
            "task_id": "",
            "backup_id": backup_id,
            "affected": 0,
            "row": None,
            "warnings": [],
        }
        return result, backup_id, {}, [], []

    result = await _run_item_write(
        registry,
        database,
        operation="backup",
        table="",
        request_id=request_id,
        fingerprint=fingerprint,
        fields=(),
        action=action,
    )
    return {"backup_id": result["backup_id"]}


@router.get("/{db_id}/tasks/{task_id}")
async def get_task(db_id: str, task_id: str) -> dict[str, Any]:
    registry = get_registry()
    database = registry.get(db_id)
    try:
        task_id_value = str(uuid.UUID(task_id))
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="task_id 必须是 UUID") from None

    def work() -> dict[str, Any] | None:
        committed = _committed_task(database, task_id_value)
        if committed:
            _restore_commit_mirror(registry, database.id, task_id_value, committed)
            return committed
        return registry.admin.get_task(database.id, task_id_value)

    task = await asyncio.to_thread(work)
    if task is None:
        raise HTTPException(status_code=404, detail="写任务不存在")
    if task["status"] == "succeeded":
        warnings = await _recover_invalidations(database, task_id_value)
    else:
        warnings = []
    result = json.loads(str(task["result"])) if task["result"] else None
    if result is not None:
        result.setdefault("warnings", []).extend(warnings)
    error = task.get("error")
    return {
        "id": task_id_value,
        "status": str(task["status"]),
        "result": result,
        "error": str(error) if error else None,
    }
