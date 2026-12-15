"""数据库页后端：注册边界、只读表、复合主键、版本冲突、CSV、脱敏、备份与审计。"""

from __future__ import annotations

import uuid
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from fxbot.console import auth
from fxbot.console.routes import database

TOKEN = "database-test-token"
HEADERS = {"authorization": f"Bearer {TOKEN}"}


CORE_SCHEMA = """
CREATE TABLE membership_groups (
    id INTEGER NOT NULL,
    group_id VARCHAR NOT NULL,
    status VARCHAR NOT NULL,
    expires_at DATETIME,
    managed_by_bot VARCHAR,
    remark VARCHAR,
    last_reminder_on VARCHAR,
    expired_at DATETIME,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (group_id)
);
CREATE TABLE botops_targets (
    platform TEXT NOT NULL,
    bot_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    target_id TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    last_seen INTEGER NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (platform, bot_id, kind, target_id)
);
CREATE TABLE renew_codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code VARCHAR NOT NULL,
    duration_value INTEGER NOT NULL,
    duration_unit VARCHAR NOT NULL,
    max_use INTEGER NOT NULL,
    used_count INTEGER NOT NULL,
    expires_at DATETIME,
    status VARCHAR NOT NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    UNIQUE (code)
);
CREATE TABLE no_key (value TEXT);
CREATE TABLE schema_migrations (version TEXT NOT NULL);
"""

PLUGIN_SCHEMA = """
CREATE TABLE accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    api_key TEXT
);
"""


def _uuid() -> str:
    return str(uuid.uuid4())


class DatabaseRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        root = Path(self._temp.name)
        self.core_path = root / "fxbot.db"
        self.plugin_path = root / "plugin.db"
        self.admin_path = root / "console_admin.db"
        self.backup_dir = root / "backups"

        core = sqlite3.connect(self.core_path)
        core.executescript(CORE_SCHEMA)
        core.execute(
            "INSERT INTO renew_codes "
            "(code, duration_value, duration_unit, max_use, used_count, status, created_at, updated_at) "
            "VALUES ('SECRET-RENEW-CODE', 30, 'day', 1, 0, 'active', "
            "'2026-01-01 00:00:00.000000', '2026-01-01 00:00:00.000000')"
        )
        core.execute(
            "INSERT INTO botops_targets (platform, bot_id, kind, target_id, name, last_seen, pinned) "
            "VALUES ('onebot11', '100', 'group', '200', '测试群', 100, 0)"
        )
        core.execute("INSERT INTO no_key (value) VALUES ('row')")
        core.commit()
        core.close()

        plugin = sqlite3.connect(self.plugin_path)
        plugin.executescript(PLUGIN_SCHEMA)
        plugin.commit()
        plugin.close()

        plugin_policy = database.TablePolicy(
            actions=frozenset({"create", "update", "import", "export"}),
            create_columns=("name", "api_key"),
            update_columns=("name", "api_key"),
            sensitive=frozenset({"api_key"}),
            writer="generic",
        )
        self.registry = database.build_registry(
            core_path=self.core_path,
            plugin_databases=(
                database.PluginDatabase(
                    id="plug",
                    label="插件库",
                    path=self.plugin_path,
                    tables={"accounts": plugin_policy},
                ),
            ),
            admin_path=self.admin_path,
            backup_dir=self.backup_dir,
        )

        self.app = FastAPI()
        self.app.include_router(database.router)
        self.client = self.enterContext(TestClient(self.app, raise_server_exceptions=False))
        self.enterContext(patch.object(auth, "get_console_token", return_value=TOKEN))
        self.enterContext(patch.object(database, "get_registry", return_value=self.registry))
        self.enterContext(patch.object(database.membership_guard, "invalidate", AsyncMock()))
        self.enterContext(
            patch.object(database.account, "profile", return_value={"username": "tester"})
        )

    # ---- helpers ----

    def _tables(self) -> dict[str, dict]:
        response = self.client.get("/database/fxbot/tables", headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        return {item["name"]: item for item in response.json()["items"]}

    def _rows(self, table: str, **params) -> dict:
        response = self.client.get(
            f"/database/fxbot/table/{table}/rows", headers=HEADERS, params=params
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def _row(self, table: str, search: str) -> dict:
        rows = self._rows(table, search=search)
        self.assertEqual(rows["total"], 1, rows)
        return rows["items"][0]

    def _create_membership(self, group_id: str, **values) -> dict:
        payload = {"request_id": _uuid(), "values": {"group_id": group_id, **values}}
        response = self.client.post(
            "/database/fxbot/table/membership_groups/rows", headers=HEADERS, json=payload
        )
        return response

    def _count(self, table: str) -> int:
        return self._rows(table)["total"]

    # ---- tests ----

    def test_requires_bearer_token_and_lists_only_registered_databases(self) -> None:
        self.assertEqual(self.client.get("/database/databases").status_code, 401)
        response = self.client.get("/database/databases", headers=HEADERS)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["items"],
            [
                {"id": "fxbot", "label": database.CORE_DATABASE_LABEL},
                {"id": "plug", "label": "插件库"},
            ],
        )
        for forbidden in ("history", "logs", "amemorix", "metadata", "../fxbot"):
            with self.subTest(forbidden=forbidden):
                self.assertEqual(
                    self.client.get(f"/database/{forbidden}/tables", headers=HEADERS).status_code,
                    404,
                )

    def test_registry_rejects_forbidden_plugin_paths(self) -> None:
        forbidden = next(iter(database._forbidden_paths()))
        with self.assertRaises(ValueError):
            database.build_registry(
                core_path=self.core_path,
                plugin_databases=(
                    database.PluginDatabase(id="bad", label="bad", path=forbidden, tables={}),
                ),
                admin_path=self.admin_path,
                backup_dir=self.backup_dir,
            )

    def test_read_only_tables_expose_no_write_actions_and_mask_sensitive_columns(self) -> None:
        tables = self._tables()
        self.assertEqual(tables["renew_codes"]["actions"], ["export"])
        self.assertEqual(tables["no_key"]["actions"], ["export"])
        self.assertNotIn("schema_migrations", tables)

        schema = self.client.get("/database/fxbot/table/renew_codes", headers=HEADERS).json()
        self.assertEqual(schema["actions"], ["export"])
        code_column = next(column for column in schema["columns"] if column["name"] == "code")
        self.assertTrue(code_column["sensitive"])
        self.assertFalse(code_column["writable"])

        row = self._rows("renew_codes")["items"][0]
        self.assertEqual(row["values"]["code"], database.MASK)
        self.assertEqual(row["masked_fields"], ["code"])

        denied = self.client.post(
            "/database/fxbot/table/renew_codes/rows",
            headers=HEADERS,
            json={"request_id": _uuid(), "values": {"code": "new"}},
        )
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.client.get("/database/fxbot/backups", headers=HEADERS).json()["items"], [])

    def test_membership_write_delete_version_conflict_and_idempotency(self) -> None:
        request_id = _uuid()
        response = self.client.post(
            "/database/fxbot/table/membership_groups/rows",
            headers=HEADERS,
            json={
                "request_id": request_id,
                "values": {
                    "group_id": "group-1",
                    "status": "active",
                    "expires_at": "2027-01-01T00:00:00Z",
                    "remark": "=1+1",
                },
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        created = response.json()
        self.assertEqual(created["affected"], 1)
        self.assertEqual(created["task_id"], request_id)
        self.assertTrue(created["backup_id"])
        self.assertEqual(created["row"]["values"]["group_id"], "group-1")
        self.assertEqual(created["row"]["values"]["expires_at"], "2027-01-01 00:00:00.000000")

        # 相同 request_id 与相同请求返回原结果，不重复备份或写入。
        duplicate = self.client.post(
            "/database/fxbot/table/membership_groups/rows",
            headers=HEADERS,
            json={
                "request_id": request_id,
                "values": {
                    "group_id": "group-1",
                    "status": "active",
                    "expires_at": "2027-01-01T00:00:00Z",
                    "remark": "=1+1",
                },
            },
        )
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(duplicate.json()["backup_id"], created["backup_id"])
        self.assertEqual(len(self.client.get("/database/fxbot/backups", headers=HEADERS).json()["items"]), 1)

        # 相同 request_id 不同请求必须是 409。
        mismatch = self.client.post(
            "/database/fxbot/table/membership_groups/rows",
            headers=HEADERS,
            json={"request_id": request_id, "values": {"group_id": "group-2"}},
        )
        self.assertEqual(mismatch.status_code, 409)

        row = self._row("membership_groups", "group-1")
        pk = row["pk"]
        version = row["version"]
        wrong = self.client.put(
            f"/database/fxbot/table/membership_groups/rows/{pk}",
            headers=HEADERS,
            json={"request_id": _uuid(), "version": "deadbeef", "values": {"remark": "changed"}},
        )
        self.assertEqual(wrong.status_code, 409)
        self.assertTrue(wrong.json()["detail"])

        updated = self.client.put(
            f"/database/fxbot/table/membership_groups/rows/{pk}",
            headers=HEADERS,
            json={"request_id": _uuid(), "version": version, "values": {"remark": "changed"}},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["row"]["values"]["remark"], "changed")

        new_version = self._row("membership_groups", "group-1")["version"]
        wrong_delete = self.client.delete(
            f"/database/fxbot/table/membership_groups/rows/{pk}",
            headers=HEADERS,
            params={"request_id": _uuid(), "version": version},
        )
        self.assertEqual(wrong_delete.status_code, 409)
        deleted = self.client.delete(
            f"/database/fxbot/table/membership_groups/rows/{pk}",
            headers=HEADERS,
            params={"request_id": _uuid(), "version": new_version},
        )
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(self._count("membership_groups"), 0)

        audits = self.registry.admin.audits("fxbot")
        self.assertTrue(any(a["operation"] == "create" and a["result"] == "succeeded" for a in audits))
        self.assertTrue(any(a["operation"] == "update" and a["result"] == "failed" for a in audits))
        self.assertTrue(any(a["operation"] == "delete" and a["result"] == "succeeded" for a in audits))
        for audit in audits:
            self.assertEqual(audit["operator"], "tester")
            if audit["result"] == "succeeded":
                self.assertTrue(audit["backup_id"])

        task = self.client.get(f"/database/fxbot/tasks/{request_id}", headers=HEADERS).json()
        self.assertEqual(task["status"], "succeeded")
        self.assertEqual(task["result"]["backup_id"], created["backup_id"])

    def test_composite_primary_key_and_column_whitelist(self) -> None:
        row = self._row("botops_targets", "测试群")
        self.assertIsNotNone(row["pk"])
        self.assertEqual(set(row["values"]), {"platform", "bot_id", "kind", "target_id", "name", "last_seen", "pinned"})

        updated = self.client.put(
            f"/database/fxbot/table/botops_targets/rows/{row['pk']}",
            headers=HEADERS,
            json={"request_id": _uuid(), "version": row["version"], "values": {"pinned": True}},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["row"]["values"]["pinned"], 1)

        denied = self.client.put(
            f"/database/fxbot/table/botops_targets/rows/{row['pk']}",
            headers=HEADERS,
            json={
                "request_id": _uuid(),
                "version": updated.json()["row"]["version"],
                "values": {"name": "改名"},
            },
        )
        self.assertEqual(denied.status_code, 403)

    def test_sensitive_plugin_values_are_masked_and_placeholder_cannot_be_written(self) -> None:
        created = self.client.post(
            "/database/plug/table/accounts/rows",
            headers=HEADERS,
            json={"request_id": _uuid(), "values": {"name": "alice", "api_key": "sk-secret"}},
        )
        self.assertEqual(created.status_code, 200, created.text)
        row = created.json()["row"]
        self.assertEqual(row["values"]["api_key"], database.MASK)
        self.assertEqual(row["masked_fields"], ["api_key"])

        masked_write = self.client.put(
            f"/database/plug/table/accounts/rows/{row['pk']}",
            headers=HEADERS,
            json={
                "request_id": _uuid(),
                "version": row["version"],
                "values": {"api_key": database.MASK},
            },
        )
        self.assertEqual(masked_write.status_code, 400)

        exported = self.client.get("/database/plug/table/accounts/export.csv", headers=HEADERS)
        self.assertEqual(exported.status_code, 200)
        self.assertIn(database.MASK, exported.text)
        self.assertNotIn("sk-secret", exported.text)

        preview = self.client.post(
            "/database/plug/table/accounts/import.csv?mode=preview",
            headers=HEADERS,
            files={"file": ("accounts.csv", b"name,api_key\nbob,sk-other\n", "text/csv")},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        errors = preview.json()["errors"]
        self.assertTrue(any("敏感列" in error["message"] for error in errors))

        audit_text = " ".join(str(audit) for audit in self.registry.admin.audits("plug"))
        self.assertNotIn("sk-secret", audit_text)
        self.assertIn("api_key", audit_text)

    def test_csv_preview_commit_and_transaction_rollback(self) -> None:
        content = "group_id,status,remark\ng-csv-1,active,first\ng-csv-2,active,second\n".encode()
        preview = self.client.post(
            "/database/fxbot/table/membership_groups/import.csv?mode=preview",
            headers=HEADERS,
            files={"file": ("groups.csv", content, "text/csv")},
        )
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertEqual(body["row_count"], 2)
        self.assertEqual(body["errors"], [])
        self.assertGreater(body["expires_at"], 0)

        commit = self.client.post(
            "/database/fxbot/table/membership_groups/import.csv"
            f"?mode=commit&preview_id={body['preview_id']}&request_id={_uuid()}",
            headers=HEADERS,
        )
        self.assertEqual(commit.status_code, 200, commit.text)
        self.assertEqual(commit.json()["affected"], 2)
        self.assertEqual(self._count("membership_groups"), 2)

        invalid = (
            "group_id,status,expires_at\n"
            "g-bad,active,not-a-date\n"
        ).encode()
        bad_preview = self.client.post(
            "/database/fxbot/table/membership_groups/import.csv?mode=preview",
            headers=HEADERS,
            files={"file": ("bad.csv", invalid, "text/csv")},
        )
        self.assertEqual(bad_preview.status_code, 200)
        bad_body = bad_preview.json()
        self.assertTrue(bad_body["errors"])
        bad_commit = self.client.post(
            "/database/fxbot/table/membership_groups/import.csv"
            f"?mode=commit&preview_id={bad_body['preview_id']}&request_id={_uuid()}",
            headers=HEADERS,
        )
        self.assertEqual(bad_commit.status_code, 400)

        # 预检后数据库出现同名行，提交必须整批回滚，不能留下半批。
        race = "group_id,status\ng-race-a,active\ng-race-b,active\n".encode()
        race_preview = self.client.post(
            "/database/fxbot/table/membership_groups/import.csv?mode=preview",
            headers=HEADERS,
            files={"file": ("race.csv", race, "text/csv")},
        ).json()
        self.assertEqual(race_preview["errors"], [])
        direct = sqlite3.connect(self.core_path)
        direct.execute(
            "INSERT INTO membership_groups (group_id, status, created_at, updated_at) "
            "VALUES ('g-race-a', 'active', '2026-01-01 00:00:00.000000', '2026-01-01 00:00:00.000000')"
        )
        direct.commit()
        direct.close()
        race_commit = self.client.post(
            "/database/fxbot/table/membership_groups/import.csv"
            f"?mode=commit&preview_id={race_preview['preview_id']}&request_id={_uuid()}",
            headers=HEADERS,
        )
        self.assertEqual(race_commit.status_code, 409)
        # 直接插入的 g-race-a 仍在；整批中的 g-race-b 不能留下。
        self.assertEqual(self._rows("membership_groups", search="g-race")["total"], 1)
        self.assertEqual(self._rows("membership_groups", search="g-race-b")["total"], 0)
        self.assertEqual(self._count("membership_groups"), 3)

    def test_csv_export_escapes_formula_injection(self) -> None:
        created = self._create_membership("formula-group", remark="=1+1")
        self.assertEqual(created.status_code, 200, created.text)
        exported = self.client.get(
            "/database/fxbot/table/membership_groups/export.csv", headers=HEADERS
        )
        self.assertEqual(exported.status_code, 200)
        self.assertIn("'=1+1", exported.text)

    def test_backup_failure_refuses_write_and_records_failed_audit(self) -> None:
        with patch.object(
            database,
            "_create_online_backup",
            side_effect=database.BackupError("备份不可用"),
        ):
            response = self._create_membership("no-backup-group")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self._count("membership_groups"), 0)
        audits = self.registry.admin.audits("fxbot")
        failed = [audit for audit in audits if audit["result"] == "failed"]
        self.assertTrue(failed)
        self.assertIsNone(failed[-1]["backup_id"])

    def test_backup_retention_keeps_latest_twenty(self) -> None:
        for _ in range(database.BACKUP_KEEP + 1):
            database._create_online_backup(self.registry, self.registry.get("fxbot"))
        records = self.registry.admin.list_backups("fxbot")
        self.assertEqual(len(records), database.BACKUP_KEEP)
        files = list(self.backup_dir.glob("*.db"))
        self.assertEqual(len(files), database.BACKUP_KEEP)

        manual = self.client.post(
            "/database/fxbot/backup", headers=HEADERS, json={"request_id": _uuid()}
        )
        self.assertEqual(manual.status_code, 200, manual.text)
        self.assertTrue(manual.json()["backup_id"])
        listed = self.client.get("/database/fxbot/backups", headers=HEADERS).json()["items"]
        self.assertEqual(len(listed), database.BACKUP_KEEP)
        self.assertIn(manual.json()["backup_id"], {item["id"] for item in listed})

    def test_pagination_search_order_and_filter_validation(self) -> None:
        for index in range(3):
            self.assertEqual(self._create_membership(f"page-{index}").status_code, 200)
        page = self._rows(
            "membership_groups",
            page=1,
            per_page=2,
            order='[{"column":"group_id","direction":"desc"}]',
        )
        self.assertEqual(page["total"], 3)
        self.assertEqual(len(page["items"]), 2)
        self.assertEqual(page["items"][0]["values"]["group_id"], "page-2")

        filtered = self._rows(
            "membership_groups",
            filters='[{"column":"group_id","operator":"eq","value":"page-1"}]',
        )
        self.assertEqual(filtered["total"], 1)

        bad_filter = self.client.get(
            "/database/fxbot/table/membership_groups/rows",
            headers=HEADERS,
            params={"filters": '[{"column":"id","operator":"contains","value":"1"}]'},
        )
        self.assertEqual(bad_filter.status_code, 400)
        bad_page = self.client.get(
            "/database/fxbot/table/membership_groups/rows",
            headers=HEADERS,
            params={"per_page": "500"},
        )
        self.assertEqual(bad_page.status_code, 400)

    def test_csv_size_and_row_limits_are_enforced(self) -> None:
        big = b"group_id\n" + b"x" * (database.MAX_CSV_BYTES + 1)
        response = self.client.post(
            "/database/fxbot/table/membership_groups/import.csv?mode=preview",
            headers=HEADERS,
            files={"file": ("big.csv", big, "text/csv")},
        )
        self.assertIn(response.status_code, {400, 413})

        many = ("group_id\n" + "\n".join(f"g-{index}" for index in range(database.MAX_CSV_ROWS + 1))).encode()
        response = self.client.post(
            "/database/fxbot/table/membership_groups/import.csv?mode=preview",
            headers=HEADERS,
            files={"file": ("many.csv", many, "text/csv")},
        )
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
