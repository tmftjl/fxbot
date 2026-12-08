"""QQ 官方群目录：适配器自己维护、持久化到 SQLite 的群列表。"""

from __future__ import annotations

import time
from typing import Any
from pathlib import Path

from ...utils.paths import data_dir
from ...db.resources import SQLiteDatabase

DATABASE_NAME = "qq_groups.db"
"""群目录与业务库分离；控制台只读取这里的结果。"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS qq_groups (
    bot_id TEXT NOT NULL,
    group_id TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    member_num INTEGER,
    checked_at INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (bot_id, group_id)
);
"""


class QQGroupDirectory:
    """按 Bot 保存群 openid、群名和人数；写入串行，读取使用独立连接。"""

    def __init__(self, bot_id: str, path: Path | None = None) -> None:
        self.bot_id = bot_id
        self.database = SQLiteDatabase(path or (data_dir("db") / DATABASE_NAME))
        self.database.initialize(SCHEMA)

    def rows(self) -> list[dict[str, Any]]:
        with self.database.read() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    "SELECT group_id, name, member_num, checked_at FROM qq_groups "
                    "WHERE bot_id = ? ORDER BY checked_at DESC, group_id",
                    (self.bot_id,),
                ).fetchall()
            ]

    def get(self, group_id: str) -> dict[str, Any] | None:
        with self.database.read() as connection:
            row = connection.execute(
                "SELECT group_id, name, member_num, checked_at FROM qq_groups "
                "WHERE bot_id = ? AND group_id = ?",
                (self.bot_id, group_id),
            ).fetchone()
        return dict(row) if row is not None else None

    def ensure(self, group_id: str) -> bool:
        """登记群；返回是否第一次见到这个群。"""
        with self.database.write() as connection:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO qq_groups(bot_id, group_id) VALUES (?, ?)",
                (self.bot_id, group_id),
            )
            return bool(cursor.rowcount)

    def save_info(self, group_id: str, *, name: str, member_num: int | None = None) -> None:
        """只更新已登记的群；查询期间群被移除时不会再插回来。"""
        with self.database.write() as connection:
            connection.execute(
                """
                UPDATE qq_groups SET
                    name = ?,
                    member_num = COALESCE(?, member_num),
                    checked_at = ?
                WHERE bot_id = ? AND group_id = ?
                """,
                (name, member_num, int(time.time()), self.bot_id, group_id),
            )

    def remove(self, group_id: str) -> None:
        with self.database.write() as connection:
            connection.execute(
                "DELETE FROM qq_groups WHERE bot_id = ? AND group_id = ?",
                (self.bot_id, group_id),
            )
