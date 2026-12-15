"""配置 HTTP 边界；表单声明和插件发现不在路由中执行。"""

from __future__ import annotations

import copy
from typing import Any

from loguru import logger
from fastapi import Depends, Request, APIRouter, HTTPException

from ..auth import bearer_auth
from ...config import get_manager
from ..schemas.system import chat_config_tab, system_config_tab
from ...config.manager import ConfigConflictError

router = APIRouter(prefix="/config", tags=["fxbot-config"], dependencies=[Depends(bearer_auth)])

MASKED_SECRET = "******"
_MASK_CHARS = frozenset("*•·")


def _is_unset_secret(value: object) -> bool:
    """空值或掩码占位都表示“未提交新密钥”，保存时沿用旧值。"""
    if not isinstance(value, str):
        return True
    stripped = value.strip()
    return not stripped or set(stripped) <= _MASK_CHARS


def _mask_chat_secrets(configs: dict[str, Any]) -> dict[str, Any]:
    """控制台配置不返回 Provider/联网服务的原始密钥。"""
    masked = copy.deepcopy(configs)
    for namespace in ("system", "chat"):
        config = masked.get(namespace)
        if not isinstance(config, dict):
            continue
        chat = config if namespace == "chat" else config.get("chat")
        if not isinstance(chat, dict):
            continue
        providers = chat.get("providers")
        if isinstance(providers, dict):
            for item in providers.values():
                if isinstance(item, dict) and str(item.get("api_key") or "").strip():
                    item["api_key"] = MASKED_SECRET
        vendors = chat.get("vendors")
        if isinstance(vendors, dict):
            for item in vendors.values():
                if isinstance(item, dict) and str(item.get("api_key") or "").strip():
                    item["api_key"] = MASKED_SECRET
        web = chat.get("web")
        services = web.get("services") if isinstance(web, dict) else None
        if isinstance(services, list):
            for item in services:
                if isinstance(item, dict) and str(item.get("api_key") or "").strip():
                    item["api_key"] = MASKED_SECRET
    return masked


def _restore_chat_secrets(payload: dict[str, Any]) -> None:
    """保存时把掩码/空密钥还原成当前配置中的真实值，避免误清空。"""
    current = get_manager().get_system().get("chat")
    incoming = payload.get("system")
    if not isinstance(current, dict) or not isinstance(incoming, dict):
        return
    chat = incoming.get("chat")
    if not isinstance(chat, dict):
        return

    providers = chat.get("providers")
    current_providers = current.get("providers")
    if isinstance(providers, dict) and isinstance(current_providers, dict):
        for name, item in providers.items():
            existing = current_providers.get(name)
            if (
                isinstance(item, dict)
                and isinstance(existing, dict)
                and _is_unset_secret(item.get("api_key"))
            ):
                item["api_key"] = str(existing.get("api_key") or "")

    vendors = chat.get("vendors")
    current_vendors = current.get("vendors")
    if isinstance(vendors, dict) and isinstance(current_vendors, dict):
        for name, item in vendors.items():
            if not isinstance(item, dict) or not _is_unset_secret(item.get("api_key")):
                continue
            existing = current_vendors.get(name)
            if existing is None:
                raise ValueError("新增或改名的厂商必须重新输入 API Key，不能沿用密钥掩码")
            if isinstance(existing, dict):
                item["api_key"] = str(existing.get("api_key") or "")

    web = chat.get("web")
    current_web = current.get("web")
    services = web.get("services") if isinstance(web, dict) else None
    current_services = current_web.get("services") if isinstance(current_web, dict) else None
    if isinstance(services, list) and isinstance(current_services, list):
        by_name = {
            str(item.get("name") or ""): item
            for item in current_services
            if isinstance(item, dict)
        }
        for item in services:
            if not isinstance(item, dict) or not _is_unset_secret(item.get("api_key")):
                continue
            existing = by_name.get(str(item.get("name") or ""))
            if existing is None:
                raise ValueError("新增或改名的联网服务必须重新输入 API Key，不能沿用密钥掩码")
            if existing is not None:
                item["api_key"] = str(existing.get("api_key") or "")


def _plugin_config_tabs(request: Request) -> list[dict[str, Any]]:
    tabs = []
    for extensions in request.app.state.runtime.plugin_extensions.values():
        factory = extensions.get("console.config")
        if factory is None:
            continue
        schema = factory()
        if not isinstance(schema, dict):
            raise TypeError("插件配置界面必须返回对象")
        tabs.append(schema)
    return tabs


def _tab_sort_key(tab: dict[str, Any]) -> tuple[int, str]:
    """按 schema 声明的顺序排列配置页。"""
    try:
        order = int(tab.get("order", 1000))
    except (TypeError, ValueError):
        order = 1000
    return order, str(tab.get("key") or "")


@router.get("/tabs")
async def get_config_tabs(request: Request) -> list[dict[str, Any]]:
    """返回控制台配置表单结构。"""
    return sorted([system_config_tab(), *_plugin_config_tabs(request)], key=_tab_sort_key)


@router.get("/chat")
async def getchat_config_tab() -> dict[str, Any]:
    """返回 AI 对话设置页的表单结构。"""
    return chat_config_tab()


@router.get("")
async def get_config() -> dict[str, Any]:
    """读取控制台配置；Provider 密钥只返回掩码。"""
    return _mask_chat_secrets(get_manager().get_console_configs())


@router.put("")
async def update_config(payload: dict[str, Any]) -> dict[str, Any]:
    """保存控制台配置；未提交的密钥沿用当前值。"""
    manager = get_manager()
    try:
        _restore_chat_secrets(payload)
        base_revisions = payload.pop("base_revisions", None)
        manager.save_console_configs(payload, base_revisions=base_revisions)
    except ConfigConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.opt(exception=True).error("[Console] 保存配置失败")
        raise HTTPException(status_code=500, detail="保存失败，请稍后再试") from exc
    # 回传保存后的修订号，客户端可以直接基于自己的快照继续提交，不必先重新拉一次配置
    return {"success": True, "revisions": manager.revisions(payload)}
