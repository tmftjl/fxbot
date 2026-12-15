"""厂商 / 模型两级配置与旧版扁平 Provider 配置之间的解析和迁移。"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any
from urllib.parse import urlsplit

_VENDOR_KEYS = ("type", "base_url", "api_key")
_MODEL_KEYS = ("provider_type", "model", "timeout", "embedding_dim", "embed_batch_limit", "voice")
_SAFE_NAME = re.compile(r"[^\w.-]")


def _vendor_lookup(vendors: dict[str, Any], config: dict[str, Any]) -> str:
    """查找是否已有同协议、同地址、同密钥的厂商。"""
    target = tuple(str(config.get(key) or "") for key in _VENDOR_KEYS)
    for name, vendor in vendors.items():
        if not isinstance(vendor, dict):
            continue
        if tuple(str(vendor.get(key) or "") for key in _VENDOR_KEYS) == target:
            return str(name)
    return ""


def _new_vendor_name(vendors: dict[str, Any], config: dict[str, Any]) -> str:
    """从地址主机名生成厂商名；冲突时追加序号。"""
    host = urlsplit(str(config.get("base_url") or "")).hostname or ""
    if host.startswith("api."):
        host = host[4:]
    base = _SAFE_NAME.sub("-", host or str(config.get("type") or "vendor")).strip(".-")[:48] or "vendor"
    candidate = base
    index = 2
    while candidate in vendors:
        candidate = f"{base}-{index}"
        index += 1
    return candidate


def migrate_chat_layout(chat: dict[str, Any]) -> bool:
    """把旧版扁平 ``providers`` 拆成 ``vendors`` + ``models``；返回是否有变化。"""
    raw_providers = chat.get("providers")
    if not isinstance(raw_providers, dict) or not raw_providers:
        return False
    vendors = chat.get("vendors") if isinstance(chat.get("vendors"), dict) else {}
    models = chat.get("models") if isinstance(chat.get("models"), dict) else {}
    remaining: dict[str, Any] = {}
    changed = False
    for name, config in raw_providers.items():
        if not isinstance(config, dict):
            remaining[str(name)] = config
            continue
        if str(name) in models:
            changed = True
            continue
        api_type = str(config.get("type") or "").strip()
        model_identifier = str(config.get("model") or "").strip()
        if not api_type or not model_identifier:
            # 不完整的旧测试/手工配置保持原样，由旧格式解析兜底。
            remaining[str(name)] = deepcopy(config)
            continue
        vendor_name = _vendor_lookup(vendors, config)
        if not vendor_name:
            vendor_name = _new_vendor_name(vendors, config)
            vendors[vendor_name] = {
                "type": api_type,
                "base_url": str(config.get("base_url") or ""),
                "api_key": str(config.get("api_key") or ""),
            }
        model = {
            key: deepcopy(config[key])
            for key in _MODEL_KEYS
            if key in config and key not in {"provider_type", "model"}
        }
        for key, value in config.items():
            if key in _VENDOR_KEYS or key in {"provider_type", "model"}:
                continue
            model.setdefault(key, deepcopy(value))
        model.update(
            vendor=vendor_name,
            provider_type=str(config.get("provider_type") or "chat"),
            model=model_identifier,
        )
        models[str(name)] = model
        changed = True
    if not changed:
        return False
    chat["vendors"] = vendors
    chat["models"] = models
    chat["providers"] = remaining
    return True


def resolve_provider_configs(chat: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """把厂商与模型合并成运行时兼容的 Provider 配置表，同时兼容旧 providers。"""
    result: dict[str, dict[str, Any]] = {}
    legacy = chat.get("providers") if isinstance(chat.get("providers"), dict) else {}
    for name, config in legacy.items():
        if isinstance(config, dict):
            result[str(name)] = deepcopy(config)

    vendors = chat.get("vendors") if isinstance(chat.get("vendors"), dict) else {}
    models = chat.get("models") if isinstance(chat.get("models"), dict) else {}
    for name, model in models.items():
        if not isinstance(model, dict):
            continue
        vendor_name = str(model.get("vendor") or "")
        vendor = vendors.get(vendor_name)
        if not isinstance(vendor, dict):
            continue
        config: dict[str, Any] = {
            "type": str(vendor.get("type") or ""),
            "base_url": str(vendor.get("base_url") or ""),
            "api_key": str(vendor.get("api_key") or ""),
        }
        for key, value in vendor.items():
            if key not in config:
                config[key] = deepcopy(value)
        config["vendor"] = vendor_name
        for key, value in model.items():
            if key == "vendor":
                continue
            config[key] = deepcopy(value)
        config.setdefault("provider_type", "chat")
        config.setdefault("timeout", 60)
        result[str(name)] = config
    return result
