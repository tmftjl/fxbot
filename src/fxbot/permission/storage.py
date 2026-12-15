"""运行时 JSON 权限配置存储。

全局权限与系统配置同目录：`data/config/system/permissions.json`（仅 top / bot_admins）；
每个插件目录下的 `permissions.json` 保存该插件的 top / commands。内存和
控制台接口仍聚合为原有 `{top, sub_plugins}` 结构，调用方无需改变。
"""

from __future__ import annotations

import json
from typing import Any
from pathlib import Path

from loguru import logger

from .types import perm_entry_default
from .validation import validate_permissions
from ..utils.cache import cache
from ..utils.paths import config_dir, plugins_dir
from ..config.storage import ConfigStorage


def _fingerprint(data: dict[str, Any]) -> str:
    """只用于判重，排序后紧凑序列化，不受缩进和插入顺序影响。"""
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class PermissionStorage:
    """权限配置文件存储：全局文件 + 每插件独立权限文件。"""

    def __init__(self) -> None:
        self._root = config_dir()
        self._path = self._root / "system" / "permissions.json"
        self._cache_key = ("permissions",)
        self._dirty = False
        self._persisted: str | None = None

    @property
    def path(self) -> Path:
        """全局权限配置文件路径。"""
        return self._path

    def _plugin_root(self) -> Path:
        """返回插件配置根目录；全局权限位于其 system 子目录。"""
        if self._path.parent.name == "system":
            return self._path.parent.parent
        return self._path.parent

    def _plugin_path(self, plugin: str) -> Path:
        """返回插件权限文件；插件名必须直接作为配置目录名。"""
        name = str(plugin or "")
        if not name or name in {".", ".."} or "/" in name or "\\" in name:
            raise ValueError(f"插件权限目录名无效: {plugin!r}")
        return self._plugin_root() / name / "permissions.json"

    def _write_json(self, path: Path, data: dict[str, Any]) -> None:
        ConfigStorage(path.parent.name, path.name, path=path).write(data)

    @staticmethod
    def _is_plugin(name: str) -> bool:
        """只有真实插件目录才使用独立权限文件；核心功能仍放全局文件。"""
        return (plugins_dir() / name / "__init__.py").is_file()

    def _migrate_legacy(self) -> None:
        """迁移旧布局：插件权限拆到插件目录，全局权限移到 system 目录。"""
        root = self._plugin_root()
        old_global = root / "permissions.json"
        migrated_global = False
        if old_global.exists() and old_global != self._path:
            old_raw = json.loads(old_global.read_text(encoding="utf-8"))
            validate_permissions(old_raw)
            if not self._path.exists():
                self._write_json(self._path, old_raw)
                migrated_global = True
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        legacy = raw.get("sub_plugins")
        legacy_nodes = {
            str(key): value
            for key, value in (legacy.items() if isinstance(legacy, dict) else ())
            if isinstance(value, dict)
        }
        changed = False
        obsolete_files: list[Path] = []
        core_nodes = {key: value for key, value in legacy_nodes.items() if not self._is_plugin(key)}
        # 兼容上一轮把核心命名空间写进目录的情况，搬回 system 权限文件。
        if root.is_dir():
            for file in list(root.glob("*/permissions.json")):
                name = file.parent.name
                if name == "system" or self._is_plugin(name):
                    continue
                try:
                    node = json.loads(file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    raise ValueError(f"权限文件无法迁移，原文件已保留: {file}") from None
                if not isinstance(node, dict):
                    raise ValueError(f"权限文件必须是对象，原文件已保留: {file}")
                if isinstance(node, dict) and name not in core_nodes:
                    core_nodes[name] = node
                obsolete_files.append(file)
                changed = True
        for plugin, node in legacy_nodes.items():
            if not self._is_plugin(plugin):
                continue
            target = self._plugin_path(plugin)
            if not target.exists():
                self._write_json(target, node)
            changed = True
        if changed:
            global_data = {key: value for key, value in raw.items() if key != "sub_plugins"}
            if core_nodes:
                global_data["sub_plugins"] = core_nodes
            self._write_json(self._path, global_data)
        for file in obsolete_files:
            file.unlink()
        if migrated_global:
            old_global.unlink()

    def ensure(self) -> None:
        """确保 system 权限文件存在，并把旧版聚合权限拆分到插件目录。"""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._migrate_legacy()
        if not self._path.exists():
            self._write_json(self._path, {"top": perm_entry_default()})

    def _read(self) -> dict[str, Any]:
        """读取系统权限并合并各插件目录中的权限文件。"""
        raw = json.loads(self._path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("权限配置必须是对象")
        global_data = {key: value for key, value in raw.items() if key != "sub_plugins"}
        sub_plugins: dict[str, dict[str, Any]] = {}
        root = self._plugin_root()
        if root.is_dir():
            for file in sorted(root.glob("*/permissions.json")):
                name = file.parent.name
                if name == "system" or not self._is_plugin(name):
                    continue
                try:
                    node = json.loads(file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    logger.opt(exception=True).warning("[Permission] 插件权限文件无法读取: {}", file)
                    continue
                if isinstance(node, dict):
                    sub_plugins[name] = node
        # 兼容 system 权限文件里的核心命名空间和未迁移旧数据。
        legacy = raw.get("sub_plugins")
        if isinstance(legacy, dict):
            for plugin, node in legacy.items():
                if isinstance(node, dict):
                    sub_plugins.setdefault(plugin, node)
        data = {**global_data, "sub_plugins": sub_plugins}
        validate_permissions(data)
        self._persisted = _fingerprint(data)
        return data

    def load(self) -> dict[str, Any]:
        """加载权限配置，按进程内缓存复用。"""
        self.ensure()
        return cache.remember(self._cache_key, self._read)

    def reload(self) -> None:
        """从磁盘重新加载权限配置。"""
        self.ensure()
        cache.set(self._cache_key, self._read())
        self._dirty = False

    def save(self, data: dict[str, Any]) -> None:
        """保存权限配置：插件写各自目录，核心命名空间留在全局文件。"""
        validate_permissions(data)
        global_data = {key: value for key, value in data.items() if key != "sub_plugins"}
        sub_plugins = data.get("sub_plugins")
        plugin_nodes: dict[str, dict[str, Any]] = {}
        core_nodes: dict[str, dict[str, Any]] = {}
        if isinstance(sub_plugins, dict):
            for plugin, node in sub_plugins.items():
                if not isinstance(node, dict):
                    continue
                if self._is_plugin(plugin):
                    plugin_nodes[plugin] = node
                else:
                    core_nodes[plugin] = node
        if core_nodes:
            global_data["sub_plugins"] = core_nodes
        self._write_json(self._path, global_data)
        for plugin, node in plugin_nodes.items():
            self._write_json(self._plugin_path(plugin), node)
        # 已从聚合配置里删除的插件，同步删除它的独立权限文件，避免下次被重新载入。
        root = self._plugin_root()
        if root.is_dir():
            for file in root.glob("*/permissions.json"):
                name = file.parent.name
                if name == "system" or name in plugin_nodes:
                    continue
                file.unlink(missing_ok=True)
        cache.set(self._cache_key, data)
        self._dirty = False
        self._persisted = _fingerprint(data)

    def mark_dirty(self, data: dict[str, Any]) -> None:
        """标记权限配置为待写入。"""
        validate_permissions(data)
        cache.set(self._cache_key, data)
        self._dirty = True

    def flush(self) -> None:
        """写入待保存的权限配置。

        指纹只与上次成功读取或写入的快照比较，用于跳过本进程内无意义的重复写入；
        不检测外部对文件的实时修改，也不提供并发写入保护。
        """
        if self._dirty:
            data = cache.get(self._cache_key)
            if data is not None:
                if _fingerprint(data) == self._persisted:
                    self._dirty = False
                    return
                self.save(data)


_global_storage = PermissionStorage()


def get_storage() -> PermissionStorage:
    """获取全局权限存储。"""
    return _global_storage
