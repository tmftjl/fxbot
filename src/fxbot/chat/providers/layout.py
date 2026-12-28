"""兼容旧导入路径；Provider 配置解析已移到配置层。"""

from __future__ import annotations

from ...config.provider_layout import migrate_chat_layout, resolve_provider_configs

__all__ = ["migrate_chat_layout", "resolve_provider_configs"]
