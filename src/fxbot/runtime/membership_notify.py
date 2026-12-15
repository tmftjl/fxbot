"""会员批量通知任务；发送前落下状态，结果未知的条目绝不自动重发。"""

from __future__ import annotations

import json
import hashlib
import asyncio
from typing import Any
from uuid import UUID

from ..db.resources import SQLiteDatabase
from ..utils.paths import database_path


class NotifyTasks:
    def __init__(self) -> None:
        self.database = SQLiteDatabase(database_path())
        self.database.initialize("""CREATE TABLE IF NOT EXISTS membership_notify_tasks (
            id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, state TEXT NOT NULL
        )""")
        # 本进程没有发送这些任务的上下文。服务重启后不能猜测平台是否已经接收。
        with self.database.write() as connection:
            for row in connection.execute("SELECT id,state FROM membership_notify_tasks").fetchall():
                state = json.loads(row["state"])
                if state["status"] == "running":
                    for item in state["items"]:
                        if item["status"] in {"pending", "sending"}:
                            unknown = item["status"] == "sending"
                            item.update(status="unknown" if unknown else "failed", success=False,
                                        error="服务已重启，发送结果需人工核对" if unknown else "服务已重启，该群尚未发送")
                    state["status"] = "completed"
                    state["sent"] = sum(item["status"] == "succeeded" for item in state["items"])
                    state["failed"] = sum(item["status"] == "failed" for item in state["items"])
                    state["unknown"] = sum(item["status"] == "unknown" for item in state["items"])
                    connection.execute("UPDATE membership_notify_tasks SET state=? WHERE id=?",
                                       (json.dumps(state, ensure_ascii=False), row["id"]))
        self.active: dict[str, asyncio.Task] = {}

    @staticmethod
    def task_id(value: Any) -> str:
        return str(UUID(str(value)))

    def start(self, task_id: str, payload: dict[str, Any], group_ids: list[str]) -> tuple[dict, bool]:
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        with self.database.write() as connection:
            existing = connection.execute("SELECT fingerprint,state FROM membership_notify_tasks WHERE id=?", (task_id,)).fetchone()
            if existing:
                if existing["fingerprint"] != digest:
                    raise ValueError("相同通知任务 ID 不能用于不同的内容或目标")
                return json.loads(existing["state"]), False
            state = {"task_id": task_id, "status": "running", "sent": 0, "failed": 0, "unknown": 0,
                     "items": [{"group_id": group_id, "status": "pending", "success": False, "error": None}
                               for group_id in group_ids]}
            connection.execute("INSERT INTO membership_notify_tasks VALUES (?,?,?)",
                               (task_id, digest, json.dumps(state, ensure_ascii=False)))
        return state, True

    def get(self, task_id: str) -> dict | None:
        with self.database.read() as connection:
            row = connection.execute("SELECT state FROM membership_notify_tasks WHERE id=?", (task_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def save(self, state: dict) -> None:
        state["sent"] = sum(item["status"] == "succeeded" for item in state["items"])
        state["failed"] = sum(item["status"] == "failed" for item in state["items"])
        state["unknown"] = sum(item["status"] == "unknown" for item in state["items"])
        with self.database.write() as connection:
            connection.execute("UPDATE membership_notify_tasks SET state=? WHERE id=?",
                               (json.dumps(state, ensure_ascii=False), state["task_id"]))
