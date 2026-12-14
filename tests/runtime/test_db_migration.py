"""旧 bot_ops.db / qq_groups.db 合并进 fxbot.db。"""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from fxbot.runtime.db_migration import migrate_legacy_databases

BOT_OPS_SCHEMA = """
CREATE TABLE botops_targets (
    platform TEXT NOT NULL, bot_id TEXT NOT NULL, kind TEXT NOT NULL,
    target_id TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
    last_seen INTEGER NOT NULL, pinned INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (platform, bot_id, kind, target_id)
);
"""

QQ_GROUPS_SCHEMA = """
CREATE TABLE qq_groups (
    bot_id TEXT NOT NULL, group_id TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
    member_num INTEGER, checked_at INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (bot_id, group_id)
);
"""


class LegacyDatabaseMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.target = self.folder / "fxbot.db"

    def test_merges_targets_and_groups_and_keeps_backup(self) -> None:
        bot_ops = self.folder / "bot_ops.db"
        with closing(sqlite3.connect(bot_ops)) as connection:
            connection.execute(BOT_OPS_SCHEMA)
            connection.execute(
                "INSERT INTO botops_targets VALUES ('onebot11','100','group','300','群',123,1)"
            )
            connection.commit()
        qq_groups = self.folder / "qq_groups.db"
        with closing(sqlite3.connect(qq_groups)) as connection:
            connection.execute(QQ_GROUPS_SCHEMA)
            connection.execute("INSERT INTO qq_groups VALUES ('app','g1','群一',42,456)")
            connection.commit()

        copied = migrate_legacy_databases(self.target)

        self.assertEqual(copied, {"botops_targets": 1, "qq_groups": 1})
        with closing(sqlite3.connect(self.target)) as connection:
            self.assertEqual(
                connection.execute("SELECT target_id, pinned FROM botops_targets").fetchall(),
                [("300", 1)],
            )
            self.assertEqual(
                connection.execute("SELECT group_id, member_num FROM qq_groups").fetchall(),
                [("g1", 42)],
            )
        self.assertTrue((self.folder / "bot_ops.db.migrated").exists())
        self.assertTrue((self.folder / "qq_groups.db.migrated").exists())

        # 再跑一次不会重复插，也不会再改旧文件
        self.assertEqual(migrate_legacy_databases(self.target), {})

    def test_legacy_groups_table_is_converted(self) -> None:
        bot_ops = self.folder / "bot_ops.db"
        with closing(sqlite3.connect(bot_ops)) as connection:
            connection.execute(
                "CREATE TABLE botops_groups (platform TEXT, bot_id TEXT, group_id TEXT, "
                "name TEXT, last_seen INTEGER)"
            )
            connection.execute("INSERT INTO botops_groups VALUES ('qq','app','g2','旧群',789)")
            connection.commit()

        migrate_legacy_databases(self.target)

        with closing(sqlite3.connect(self.target)) as connection:
            self.assertEqual(
                connection.execute("SELECT kind, target_id, name FROM botops_targets").fetchall(),
                [("group", "g2", "旧群")],
            )
