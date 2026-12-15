"""把旧的分库数据合并进 fxbot.db；旧文件保留为 .migrated。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from loguru import logger

from ..utils.paths import database_path

BOT_OPS_SCHEMA = """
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

QQ_GROUPS_SCHEMA = """
CREATE TABLE IF NOT EXISTS qq_groups (
    bot_id TEXT NOT NULL,
    group_id TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    member_num INTEGER,
    checked_at INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (bot_id, group_id)
);
"""


def _tables(connection: sqlite3.Connection) -> set[str]:
    return {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _rename_migrated(path: Path) -> None:
    """保留旧库用于回滚；已存在时加时间戳，不覆盖。"""
    target = path.with_name(f"{path.name}.migrated")
    if target.exists():
        target = path.with_name(f"{path.name}.migrated-{int(path.stat().st_mtime)}")
    path.rename(target)
    for suffix in ("-wal", "-shm"):
        sidecar = path.with_name(path.name + suffix)
        if sidecar.exists():
            sidecar.rename(target.with_name(target.name + suffix))
    logger.info("[DB] 旧分库已合并并保留: {} -> {}", path.name, target.name)


def _copy_bot_ops(source: Path, connection: sqlite3.Connection) -> int:
    read = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    try:
        tables = _tables(read)
        copied = 0
        if "botops_targets" in tables:
            columns = {row[1] for row in read.execute("PRAGMA table_info(botops_targets)")}
            pinned = "pinned" if "pinned" in columns else "0"
            rows = read.execute(
                "SELECT platform, bot_id, kind, target_id, name, last_seen, "
                f"{pinned} FROM botops_targets"
            )
            before = connection.total_changes
            connection.executemany(
                "INSERT OR IGNORE INTO botops_targets"
                "(platform, bot_id, kind, target_id, name, last_seen, pinned) "
                "VALUES (?,?,?,?,?,?,?)",
                rows,
            )
            copied += connection.total_changes - before
        if "botops_groups" in tables:
            rows = read.execute("SELECT platform, bot_id, group_id, name, last_seen FROM botops_groups")
            before = connection.total_changes
            connection.executemany(
                "INSERT OR IGNORE INTO botops_targets"
                "(platform, bot_id, kind, target_id, name, last_seen, pinned) "
                "VALUES (?,?,'group',?,?,?,0)",
                rows,
            )
            copied += connection.total_changes - before
        return copied
    finally:
        read.close()


def _copy_qq_groups(source: Path, connection: sqlite3.Connection) -> int:
    read = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    try:
        if "qq_groups" not in _tables(read):
            return 0
        rows = read.execute("SELECT bot_id, group_id, name, member_num, checked_at FROM qq_groups")
        before = connection.total_changes
        connection.executemany(
            "INSERT OR IGNORE INTO qq_groups"
            "(bot_id, group_id, name, member_num, checked_at) VALUES (?,?,?,?,?)",
            rows,
        )
        return connection.total_changes - before
    finally:
        read.close()


def drop_legacy_model_usage(target: Path | None = None) -> None:
    """删除已废弃的 model_task_usage 分钟聚合表。"""
    path = target or database_path()
    if not path.exists():
        return
    connection = sqlite3.connect(path)
    try:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='model_task_usage'"
        ).fetchone()
        if exists is not None:
            connection.execute("DROP TABLE model_task_usage")
            connection.commit()
            logger.info("[DB] 已删除旧版模型统计表 model_task_usage")
        model_table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='model_usage'"
        ).fetchone()
        if model_table is not None:
            connection.execute("DELETE FROM model_usage WHERE source = 'legacy'")
            connection.commit()
    finally:
        connection.close()


def migrate_legacy_databases(target: Path | None = None) -> dict[str, int]:
    """把 bot_ops.db / qq_groups.db 合并进 fxbot.db；返回各表新增行数。"""
    target = target or database_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    old_bot_ops = target.parent / "bot_ops.db"
    old_qq_groups = target.parent / "qq_groups.db"
    if not old_bot_ops.exists() and not old_qq_groups.exists():
        return {}

    copied: dict[str, int] = {}
    connection = sqlite3.connect(target)
    try:
        connection.execute(BOT_OPS_SCHEMA)
        connection.execute(QQ_GROUPS_SCHEMA)
        if old_bot_ops.exists():
            copied["botops_targets"] = _copy_bot_ops(old_bot_ops, connection)
        if old_qq_groups.exists():
            copied["qq_groups"] = _copy_qq_groups(old_qq_groups, connection)
        connection.commit()
    except Exception:
        connection.rollback()
        logger.opt(exception=True).warning("[DB] 合并旧分库失败，保留原文件")
        return {}
    finally:
        connection.close()

    for path in (old_bot_ops, old_qq_groups):
        if path.exists():
            try:
                _rename_migrated(path)
            except OSError:
                logger.opt(exception=True).warning("[DB] 重命名旧分库失败: {}", path)
    return copied
