"""Epic 账号凭据、待完成授权、推送订阅与领取记录持久化。"""

from __future__ import annotations

import os
from typing import Any
from pathlib import Path

from loguru import logger

from ...utils.paths import data_dir
from ...utils.json_file import read_json, write_json

ACCOUNTS_FILE = "accounts.json"
PENDING_FILE = "pending.json"
SUBSCRIPTIONS_FILE = "subscriptions.json"
STATE_FILE = "state.json"


def _empty_state() -> dict[str, Any]:
    return {"records": {}, "meta": {}}


class EpicStore:
    """按文件拆分凭据、订阅与领取记录，避免不同业务互相覆盖。"""

    def __init__(self, directory: Path | None = None) -> None:
        self._directory = directory

    @property
    def directory(self) -> Path:
        if self._directory is not None:
            return self._directory
        return data_dir("epic_freebies")

    def _path(self, name: str) -> Path:
        return self.directory / name

    def _write(self, name: str, value: object, *, private: bool = False) -> None:
        path = self._path(name)
        write_json(path, value)
        if private and os.name != "nt":
            try:
                path.chmod(0o600)
            except OSError:
                logger.warning("[epic_freebies] 无法收紧凭据文件权限: {}", path)

    # ---- 账号凭据（按 QQ 用户分别保存） ----

    def _load_accounts(self) -> dict[str, dict[str, Any]]:
        try:
            value = read_json(self._path(ACCOUNTS_FILE), dict)
        except (OSError, ValueError):
            logger.opt(exception=True).warning("[epic_freebies] 账号凭据读取失败")
            return {}
        if not isinstance(value, dict):
            return {}
        return {
            user_id: account
            for user_id, account in value.items()
            if isinstance(user_id, str) and user_id and isinstance(account, dict) and account
        }

    def account_ids(self) -> list[str]:
        return list(self._load_accounts())

    def load_account(self, user_id: str) -> dict[str, Any] | None:
        account = self._load_accounts().get(user_id)
        return dict(account) if account else None

    def save_account(self, user_id: str, account: dict[str, Any]) -> None:
        accounts = self._load_accounts()
        accounts[user_id] = dict(account)
        self._write(ACCOUNTS_FILE, accounts, private=True)

    def clear_account(self, user_id: str) -> bool:
        accounts = self._load_accounts()
        if accounts.pop(user_id, None) is None:
            return False
        if accounts:
            self._write(ACCOUNTS_FILE, accounts, private=True)
        else:
            try:
                self._path(ACCOUNTS_FILE).unlink()
            except FileNotFoundError:
                pass
        return True

    # ---- 待完成的授权流程（按用户隔离） ----

    def _load_pending_all(self) -> dict[str, dict[str, Any]]:
        try:
            value = read_json(self._path(PENDING_FILE), dict)
        except (OSError, ValueError):
            logger.opt(exception=True).warning("[epic_freebies] 待完成授权读取失败")
            return {}
        if not isinstance(value, dict):
            return {}
        return {
            user_id: item
            for user_id, item in value.items()
            if isinstance(user_id, str) and user_id and isinstance(item, dict) and item
        }

    def load_pending(self, user_id: str) -> dict[str, Any] | None:
        item = self._load_pending_all().get(user_id)
        return dict(item) if item else None

    def save_pending(self, user_id: str, pending: dict[str, Any]) -> None:
        items = self._load_pending_all()
        items[user_id] = dict(pending)
        self._write(PENDING_FILE, items, private=True)

    def clear_pending(self, user_id: str) -> None:
        items = self._load_pending_all()
        if items.pop(user_id, None) is None:
            return
        if items:
            self._write(PENDING_FILE, items, private=True)
        else:
            try:
                self._path(PENDING_FILE).unlink()
            except FileNotFoundError:
                pass

    # ---- 推送订阅（按用户，结果私聊推送） ----

    def subscriptions(self) -> list[str]:
        """返回已订阅用户的 ID 列表；旧的会话订阅记录会被忽略。"""
        try:
            value = read_json(self._path(SUBSCRIPTIONS_FILE), list)
        except (OSError, ValueError):
            logger.opt(exception=True).warning("[epic_freebies] 推送订阅读取失败")
            return []
        if not isinstance(value, list):
            return []
        result: list[str] = []
        for item in value:
            if isinstance(item, dict):
                user_id = item.get("user_id")
            elif isinstance(item, str):
                user_id = item
            else:
                continue
            if isinstance(user_id, str) and user_id and user_id not in result:
                result.append(user_id)
        return result

    def _save_subscriptions(self, user_ids: list[str]) -> None:
        self._write(SUBSCRIPTIONS_FILE, [{"user_id": user_id} for user_id in user_ids])

    def has_subscription(self, user_id: str) -> bool:
        return user_id in self.subscriptions()

    def add_subscription(self, user_id: str) -> bool:
        user_ids = self.subscriptions()
        if user_id in user_ids:
            return False
        user_ids.append(user_id)
        self._save_subscriptions(user_ids)
        return True

    def remove_subscription(self, user_id: str) -> bool:
        user_ids = self.subscriptions()
        remaining = [item for item in user_ids if item != user_id]
        if len(remaining) == len(user_ids):
            return False
        self._save_subscriptions(remaining)
        return True

    # ---- 领取记录与运行摘要 ----

    def _load_state(self) -> dict[str, Any]:
        try:
            value = read_json(self._path(STATE_FILE), _empty_state)
        except (OSError, ValueError):
            logger.opt(exception=True).warning("[epic_freebies] 领取状态读取失败")
            return _empty_state()
        if not isinstance(value, dict):
            return _empty_state()
        raw_records = value.get("records")
        raw_meta = value.get("meta")
        records: dict[str, dict[str, dict[str, Any]]] = {}
        meta: dict[str, dict[str, Any]] = {}
        if isinstance(raw_records, dict):
            for user_id, user_records in raw_records.items():
                if not isinstance(user_id, str) or not isinstance(user_records, dict):
                    continue
                # 旧版单账号记录直接摊在顶层，没有按用户分组，丢弃即可。
                if any(key in user_records for key in ("title", "status", "end_ts", "notified_at")):
                    continue
                records[user_id] = {key: item for key, item in user_records.items() if isinstance(item, dict)}
        if isinstance(raw_meta, dict):
            for user_id, user_meta in raw_meta.items():
                if isinstance(user_id, str) and isinstance(user_meta, dict):
                    meta[user_id] = dict(user_meta)
        return {"records": records, "meta": meta}

    def meta(self, user_id: str) -> dict[str, Any]:
        return dict(self._load_state()["meta"].get(user_id, {}))

    def update_meta(self, user_id: str, **values: Any) -> None:
        state = self._load_state()
        state["meta"].setdefault(user_id, {}).update(values)
        self._write(STATE_FILE, state)

    def get_record(self, user_id: str, key: str) -> dict[str, Any] | None:
        record = self._load_state()["records"].get(user_id, {}).get(key)
        return record if isinstance(record, dict) else None

    def set_record(self, user_id: str, key: str, record: dict[str, Any]) -> None:
        state = self._load_state()
        state["records"].setdefault(user_id, {})[key] = dict(record)
        self._write(STATE_FILE, state)

    def cleanup_records(self, cutoff: float, user_id: str | None = None) -> int:
        """删除结束时间早于 cutoff 的历史记录，返回删除条数。"""
        state = self._load_state()
        users = [user_id] if user_id is not None else list(state["records"])
        removed = 0
        for uid in users:
            records = state["records"].get(uid)
            if not isinstance(records, dict):
                continue
            stale = [
                key
                for key, record in records.items()
                if isinstance(record, dict)
                and isinstance(record.get("end_ts"), (int, float))
                and record["end_ts"] < cutoff
            ]
            for key in stale:
                records.pop(key, None)
                removed += 1
        if removed:
            self._write(STATE_FILE, state)
        return removed


store = EpicStore()
