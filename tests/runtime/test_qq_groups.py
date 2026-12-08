"""QQ 适配器群目录：按 Bot 隔离、增删与群信息落库。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fxbot.platforms.qq.groups import QQGroupDirectory


class QQGroupDirectoryTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "qq_groups.db"
        self.groups = QQGroupDirectory("APP", self.path)

    def test_ensure_save_and_remove(self) -> None:
        self.assertTrue(self.groups.ensure("GROUP"))
        self.assertFalse(self.groups.ensure("GROUP"))
        self.assertEqual(self.groups.get("GROUP"), {
            "group_id": "GROUP", "name": "", "member_num": None, "checked_at": 0,
        })
        self.groups.save_info("GROUP", name="测试群", member_num=12)
        row = self.groups.get("GROUP")
        self.assertEqual(row["name"], "测试群")
        self.assertEqual(row["member_num"], 12)
        self.assertGreater(row["checked_at"], 0)
        self.groups.remove("GROUP")
        self.assertIsNone(self.groups.get("GROUP"))
        self.assertEqual(self.groups.rows(), [])

    def test_bots_share_file_but_not_rows(self) -> None:
        other = QQGroupDirectory("OTHER", self.path)
        self.groups.ensure("GROUP")
        other.ensure("GROUP")
        self.assertEqual([row["group_id"] for row in self.groups.rows()], ["GROUP"])
        self.assertEqual([row["group_id"] for row in other.rows()], ["GROUP"])
        other.save_info("GROUP", name="另一个群")
        self.assertEqual(self.groups.get("GROUP")["name"], "")
        self.assertEqual(other.get("GROUP")["name"], "另一个群")
