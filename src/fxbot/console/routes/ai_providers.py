"""AI 模型配置路由：厂商（vendors）与模型（models）两级管理。"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from loguru import logger
from fastapi import Depends, APIRouter

from ..auth import bearer_auth
from ...config import SYSTEM_DEFAULTS, get_manager
from ...chat.providers import list_providers
from ...chat.providers.layout import migrate_chat_layout, resolve_provider_configs

router = APIRouter(prefix="/ai_chat", tags=["fxbot-ai-providers"], dependencies=[Depends(bearer_auth)])

_CAPABILITIES = {"chat", "embedding", "stt", "tts"}
_NAME_PATTERN = re.compile(r"[\w.-]{1,64}")
_DEFAULT_TIMEOUT = 60
_DEFAULT_EMBEDDING_DIM = 1536
_DEFAULT_EMBED_BATCH_LIMIT = 25
_DEFAULT_TTS_VOICE = "alloy"
_MASK_CHARS = frozenset("*•·")


def _is_masked_secret(value: str) -> bool:
    """全为掩码字符的值视为未提交，避免把脱敏占位写回配置。"""
    stripped = str(value or "").strip()
    return bool(stripped) and set(stripped) <= _MASK_CHARS


def _ok(data: Any = None) -> dict[str, Any]:
    """返回成功响应。"""
    result: dict[str, Any] = {"success": True}
    if data is not None:
        result["data"] = data
    return result


def _fail(message: str) -> dict[str, Any]:
    """返回操作失败响应。"""
    return {"success": False, "message": message}


def _capability_of(meta: Any) -> str:
    """读取注册元数据中的能力类型。"""
    provider_type = getattr(meta, "provider_type", "")
    return str(getattr(provider_type, "value", provider_type) or "")


def _api_type_of(full_type: str, capability: str) -> str:
    """从注册名还原接口类型，约定为 f"{接口}_{能力}"。"""
    suffix = f"_{capability}"
    return full_type[: -len(suffix)] if full_type.endswith(suffix) else full_type


def _type_options() -> list[dict[str, Any]]:
    """返回声明的接口类型组合，不在配置页加载 SDK。"""
    options: list[dict[str, Any]] = []
    for full_type, meta in sorted(list_providers().items()):
        capability = _capability_of(meta)
        if capability not in _CAPABILITIES:
            continue
        defaults = meta.default_config or {}
        options.append(
            {
                "type": _api_type_of(full_type, capability),
                "provider_type": capability,
                "label": meta.desc or meta.display_name or full_type,
                "default_base_url": str(defaults.get("base_url") or ""),
                "default_timeout": defaults.get("timeout", _DEFAULT_TIMEOUT),
                "default_embedding_dim": defaults.get("embedding_dim"),
                "default_embed_batch_limit": defaults.get("embed_batch_limit"),
                "default_voice": defaults.get("voice"),
            }
        )
    return options


def _vendor_type_options() -> list[dict[str, Any]]:
    """返回厂商可选的接口协议类型（跨能力去重）。"""
    seen: dict[str, dict[str, Any]] = {}
    for item in _type_options():
        api_type = str(item["type"])
        if api_type in seen:
            continue
        seen[api_type] = {
            "type": api_type,
            "label": str(item["label"]),
            "default_base_url": str(item["default_base_url"]),
            "default_timeout": item["default_timeout"],
        }
    return [seen[key] for key in sorted(seen)]


def _vendor_types() -> dict[str, dict[str, Any]]:
    return {item["type"]: item for item in _vendor_type_options()}


def _supports(vendor_type: str, capability: str) -> bool:
    return any(
        item["type"] == vendor_type and item["provider_type"] == capability
        for item in _type_options()
    )


def _type_labels() -> dict[tuple[str, str], str]:
    """返回接口类型到展示名的映射。"""
    return {
        (str(item["type"]), str(item["provider_type"])): str(item["label"])
        for item in _type_options()
    }


def _chat_config() -> dict[str, Any]:
    """读取 AI 对话配置。"""
    return get_manager().get_system()["chat"]


def _ensure_layout(chat: dict[str, Any]) -> None:
    """确保配置使用 vendors + models 结构（就地迁移旧 providers）。"""
    migrate_chat_layout(chat)
    if not isinstance(chat.get("vendors"), dict):
        chat["vendors"] = {}
    if not isinstance(chat.get("models"), dict):
        chat["models"] = {}
    if not isinstance(chat.get("providers"), dict):
        chat["providers"] = {}


def _provider_configs(chat: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """返回运行时有效的模型配置表（兼容旧 providers）。"""
    return resolve_provider_configs(chat)


def _save_chat(chat: dict[str, Any]) -> None:
    """保存 AI 对话配置。"""
    system = get_manager().get_system()
    system["chat"] = chat
    get_manager().register("system", SYSTEM_DEFAULTS).save(system)


def _first_chat_provider(configs: dict[str, dict[str, Any]]) -> str:
    """返回第一个对话模型名称。"""
    for name in sorted(configs):
        if str(configs[name].get("provider_type") or "") == "chat":
            return name
    return ""


def _parse_name(raw: Any, label: str = "名称") -> str:
    """校验厂商/模型名称。"""
    name = str(raw or "").strip()
    if not name:
        raise ValueError(f"请输入{label}")
    if _NAME_PATTERN.fullmatch(name) is None:
        raise ValueError(f"{label}支持中英文、数字、下划线、点和短横线（1-64 字符）")
    return name


def _parse_float(raw: Any, label: str, *, maximum: float) -> float:
    """解析并校验正数。"""
    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label}格式不正确") from exc
    if not 0 < value <= maximum:
        raise ValueError(f"{label}需在 0-{maximum:g} 之间")
    return value


def _parse_vendor(payload: dict[str, Any], *, existing: dict[str, Any] | None) -> dict[str, Any]:
    """校验并构造厂商配置；更新时保留未识别的扩展字段。"""
    vendor_types = _vendor_types()
    api_type = str(payload.get("type") or (existing or {}).get("type") or "").strip()
    option = vendor_types.get(api_type)
    if option is None:
        raise ValueError("请选择可用的厂商接口类型")

    base_url = str(payload.get("base_url") or option["default_base_url"] or "").strip().rstrip("/")
    if not base_url:
        raise ValueError("请输入 Base URL")
    if len(base_url) > 500:
        raise ValueError("Base URL 过长")
    if re.match(r"^https?://", base_url, re.IGNORECASE) is None:
        raise ValueError("Base URL 需以 http:// 或 https:// 开头")

    raw_key = str(payload.get("api_key") or "").strip()
    if raw_key and not _is_masked_secret(raw_key):
        api_key = raw_key
    else:
        api_key = str((existing or {}).get("api_key") or "").strip()
        if not api_key:
            raise ValueError("请输入 API Key")

    config: dict[str, Any] = {"type": api_type, "base_url": base_url, "api_key": api_key}
    if existing is None:
        return config
    return {**existing, **config}


def _parse_model(
    payload: dict[str, Any],
    *,
    existing: dict[str, Any] | None,
    vendors: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """校验并构造模型配置（引用厂商，不含密钥与地址）。"""
    vendor_name = str(payload.get("vendor") or (existing or {}).get("vendor") or "").strip()
    vendor = vendors.get(vendor_name)
    if not isinstance(vendor, dict):
        raise ValueError("请选择厂商")

    capability = str(payload.get("provider_type") or (existing or {}).get("provider_type") or "").strip()
    if capability not in _CAPABILITIES:
        raise ValueError("请选择模型能力")
    vendor_type = str(vendor.get("type") or "")
    if not _supports(vendor_type, capability):
        raise ValueError("当前厂商接口类型不支持该模型能力")

    option = next(
        (item for item in _type_options() if item["type"] == vendor_type and item["provider_type"] == capability),
        None,
    )
    if option is None:
        raise ValueError("请选择可用的接口类型")

    model = str(payload.get("model") or (existing or {}).get("model") or "").strip()
    if not model:
        raise ValueError("请输入模型名称")
    if len(model) > 200:
        raise ValueError("模型名称过长")

    raw_timeout = payload.get("timeout")
    if raw_timeout in (None, ""):
        raw_timeout = (existing or {}).get("timeout") or option["default_timeout"] or _DEFAULT_TIMEOUT
    timeout = _parse_float(raw_timeout, "超时时间", maximum=600)
    config: dict[str, Any] = {
        "vendor": vendor_name,
        "provider_type": capability,
        "model": model,
        "timeout": timeout,
    }

    if capability == "embedding":
        raw_dim = payload.get("embedding_dim")
        if raw_dim in (None, ""):
            raw_dim = (existing or {}).get("embedding_dim") or option["default_embedding_dim"] or _DEFAULT_EMBEDDING_DIM
        try:
            embedding_dim = int(raw_dim)
        except (TypeError, ValueError) as exc:
            raise ValueError("向量维度格式不正确") from exc
        if not 1 <= embedding_dim <= 65536:
            raise ValueError("向量维度需在 1-65536 之间")
        config["embedding_dim"] = embedding_dim

        raw_limit = payload.get("embed_batch_limit")
        if raw_limit in (None, ""):
            raw_limit = (
                (existing or {}).get("embed_batch_limit")
                or option.get("default_embed_batch_limit")
                or _DEFAULT_EMBED_BATCH_LIMIT
            )
        try:
            embed_batch_limit = int(raw_limit)
        except (TypeError, ValueError) as exc:
            raise ValueError("单次批量上限格式不正确") from exc
        if not 1 <= embed_batch_limit <= 2048:
            raise ValueError("单次批量上限需在 1-2048 之间")
        config["embed_batch_limit"] = embed_batch_limit
    else:
        config.pop("embedding_dim", None)

    if capability == "tts":
        voice = str(payload.get("voice") or (existing or {}).get("voice") or option["default_voice"] or _DEFAULT_TTS_VOICE).strip()
        if len(voice) > 64:
            raise ValueError("音色名称过长")
        config["voice"] = voice
    else:
        config.pop("voice", None)

    if existing is None:
        return config
    merged = {**existing, **config}
    if capability != "embedding":
        merged.pop("embedding_dim", None)
        merged.pop("embed_batch_limit", None)
    if capability != "tts":
        merged.pop("voice", None)
    return merged


@router.get("/providers")
async def get_ai_providers() -> dict[str, Any]:
    """列出厂商、模型配置、可用接口类型与默认对话模型。"""
    chat = _chat_config()
    view = deepcopy(chat)
    _ensure_layout(view)
    configs = _provider_configs(view)
    default_name = str(chat.get("provider") or "")
    labels = _type_labels()
    providers: list[dict[str, Any]] = []
    for name in sorted(configs):
        config = configs[name]
        api_type = str(config.get("type") or "")
        capability = str(config.get("provider_type") or "")
        providers.append(
            {
                "name": name,
                "vendor": str(config.get("vendor") or ""),
                "type": api_type,
                "type_label": labels.get((api_type, capability), api_type),
                "provider_type": capability,
                "base_url": str(config.get("base_url") or ""),
                "model": str(config.get("model") or ""),
                "timeout": config.get("timeout", _DEFAULT_TIMEOUT),
                "embedding_dim": config.get("embedding_dim"),
                "embed_batch_limit": config.get("embed_batch_limit"),
                "voice": config.get("voice"),
                "has_api_key": bool(str(config.get("api_key") or "").strip()),
                "is_default": name == default_name,
            }
        )
    vendors_view = view.get("vendors") if isinstance(view.get("vendors"), dict) else {}
    models_view = view.get("models") if isinstance(view.get("models"), dict) else {}
    vendor_types = _vendor_types()
    vendors: list[dict[str, Any]] = []
    for name in sorted(vendors_view):
        vendor = vendors_view[name]
        if not isinstance(vendor, dict):
            continue
        api_type = str(vendor.get("type") or "")
        vendors.append(
            {
                "name": name,
                "type": api_type,
                "type_label": str(vendor_types.get(api_type, {}).get("label") or api_type),
                "base_url": str(vendor.get("base_url") or ""),
                "has_api_key": bool(str(vendor.get("api_key") or "").strip()),
                "model_count": sum(
                    1 for model in models_view.values()
                    if isinstance(model, dict) and str(model.get("vendor") or "") == name
                ),
            }
        )
    return _ok(
        {
            "providers": providers,
            "vendors": vendors,
            "types": _type_options(),
            "vendor_types": _vendor_type_options(),
            "default_provider": default_name,
        }
    )


@router.post("/vendor")
async def create_ai_vendor(payload: dict[str, Any]) -> dict[str, Any]:
    """新增厂商。"""
    try:
        name = _parse_name(payload.get("name"), "厂商名称")
    except ValueError as exc:
        return _fail(str(exc))
    chat = _chat_config()
    _ensure_layout(chat)
    vendors = chat["vendors"]
    if name in vendors:
        return _fail("已存在同名厂商")
    try:
        vendors[name] = _parse_vendor(payload, existing=None)
    except ValueError as exc:
        return _fail(str(exc))
    try:
        _save_chat(chat)
    except ValueError as exc:
        return _fail(str(exc))
    except Exception:
        logger.opt(exception=True).error(f"[Console] 新增厂商失败: name={name}")
        return _fail("保存失败，请稍后再试")
    return _ok()


@router.put("/vendor/{name}")
async def update_ai_vendor(name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """更新厂商，名称不可修改。"""
    chat = _chat_config()
    _ensure_layout(chat)
    vendors = chat["vendors"]
    existing = vendors.get(name)
    if not isinstance(existing, dict):
        return _fail("厂商不存在")
    try:
        config = _parse_vendor(payload, existing=existing)
    except ValueError as exc:
        return _fail(str(exc))
    new_type = str(config.get("type") or "")
    for model_name, model in chat["models"].items():
        if isinstance(model, dict) and str(model.get("vendor") or "") == name:
            capability = str(model.get("provider_type") or "")
            if not _supports(new_type, capability):
                return _fail(f"厂商类型不支持现有模型「{model_name}」的能力")
    vendors[name] = config
    try:
        _save_chat(chat)
    except ValueError as exc:
        return _fail(str(exc))
    except Exception:
        logger.opt(exception=True).error(f"[Console] 更新厂商失败: name={name}")
        return _fail("保存失败，请稍后再试")
    return _ok()


@router.delete("/vendor/{name}")
async def delete_ai_vendor(name: str) -> dict[str, Any]:
    """删除厂商及其下全部模型。"""
    chat = _chat_config()
    _ensure_layout(chat)
    vendors = chat["vendors"]
    if not isinstance(vendors.get(name), dict):
        return _fail("厂商不存在")
    removed = {
        model_name
        for model_name, model in chat["models"].items()
        if isinstance(model, dict) and str(model.get("vendor") or "") == name
    }
    vendors.pop(name, None)
    for model_name in removed:
        chat["models"].pop(model_name, None)
    if str(chat.get("provider") or "") in removed:
        chat["provider"] = _first_chat_provider(_provider_configs(chat))
    try:
        _save_chat(chat)
    except ValueError as exc:
        return _fail(str(exc))
    except Exception:
        logger.opt(exception=True).error(f"[Console] 删除厂商失败: name={name}")
        return _fail("删除失败，请稍后再试")
    return _ok()


@router.post("/model")
async def create_ai_model(payload: dict[str, Any]) -> dict[str, Any]:
    """新增模型配置。"""
    try:
        name = _parse_name(payload.get("name"), "模型名称")
    except ValueError as exc:
        return _fail(str(exc))
    chat = _chat_config()
    _ensure_layout(chat)
    models = chat["models"]
    if name in models or name in chat["providers"]:
        return _fail("已存在同名模型配置")
    try:
        models[name] = _parse_model(payload, existing=None, vendors=chat["vendors"])
    except ValueError as exc:
        return _fail(str(exc))
    if not str(chat.get("provider") or "").strip() and models[name].get("provider_type") == "chat":
        chat["provider"] = name
    try:
        _save_chat(chat)
    except ValueError as exc:
        return _fail(str(exc))
    except Exception:
        logger.opt(exception=True).error(f"[Console] 新增模型失败: name={name}")
        return _fail("保存失败，请稍后再试")
    return _ok()


@router.put("/model/{name}")
async def update_ai_model(name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """更新模型配置，名称不可修改。"""
    chat = _chat_config()
    _ensure_layout(chat)
    models = chat["models"]
    existing = models.get(name)
    if not isinstance(existing, dict):
        return _fail("模型配置不存在")
    try:
        config = _parse_model(payload, existing=existing, vendors=chat["vendors"])
    except ValueError as exc:
        return _fail(str(exc))
    models[name] = config
    if str(chat.get("provider") or "") == name and config.get("provider_type") != "chat":
        chat["provider"] = _first_chat_provider(_provider_configs(chat))
    try:
        _save_chat(chat)
    except ValueError as exc:
        return _fail(str(exc))
    except Exception:
        logger.opt(exception=True).error(f"[Console] 更新模型失败: name={name}")
        return _fail("保存失败，请稍后再试")
    return _ok()


@router.delete("/model/{name}")
async def delete_ai_model(name: str) -> dict[str, Any]:
    """删除模型配置；若它正被设为默认则自动切换。"""
    chat = _chat_config()
    _ensure_layout(chat)
    models = chat["models"]
    if not isinstance(models.get(name), dict):
        return _fail("模型配置不存在")
    models.pop(name, None)
    if str(chat.get("provider") or "") == name:
        chat["provider"] = _first_chat_provider(_provider_configs(chat))
    try:
        _save_chat(chat)
    except ValueError as exc:
        return _fail(str(exc))
    except Exception:
        logger.opt(exception=True).error(f"[Console] 删除模型失败: name={name}")
        return _fail("删除失败，请稍后再试")
    return _ok()


@router.post("/model/{name}/default")
async def set_default_ai_model(name: str) -> dict[str, Any]:
    """把对话模型设为默认。"""
    chat = _chat_config()
    configs = _provider_configs(chat)
    config = configs.get(name)
    if config is None:
        return _fail("模型配置不存在")
    if str(config.get("provider_type") or "") != "chat":
        return _fail("只有对话模型可以设为默认")

    chat["provider"] = name
    try:
        _save_chat(chat)
    except ValueError as exc:
        return _fail(str(exc))
    except Exception:
        logger.opt(exception=True).error(f"[Console] 设置默认模型失败: name={name}")
        return _fail("保存失败，请稍后再试")
    return _ok()


_ROUTING_TASKS: tuple[tuple[str, str, str, bool], ...] = (
    ("reply", "回复模型", "生成最终回复正文", False),
    ("planner", "规划模型", "决定动作、是否接话与主动发言", False),
    ("memory", "长期记忆模型", "A_Memorix 记忆抽取与画像整理", True),
    ("learner", "表达学习模型", "学习群友表达与黑话；留空沿用通用工具模型", True),
    ("fast_model", "快速模型", "表达选择与模型断句；留空沿用通用工具模型", True),
    ("emoji", "表情管理模型", "表情包名额已满时决定替换哪一个", True),
    ("utils", "通用工具模型", "工具结果压缩与辅助判断", False),
    ("vision", "视觉模型", "图片描述、表情识别与内容评审", False),
    ("voice", "语音识别模型", "把语音消息转成文字", True),
    ("tts", "语音合成模型", "把回复合成为语音", True),
    ("embedding", "文本嵌入模型", "长期记忆向量检索", False),
    ("image_embedding", "图片嵌入模型", "图片记忆向量化", True),
    ("web_search", "联网搜索", "通过联网服务搜索网页与读取正文", False),
)

_TASK_CAPABILITIES = {
    "web_search": "web",
    "voice": "stt",
    "tts": "tts",
    "embedding": "embedding",
    "image_embedding": "embedding",
}

_CAPABILITY_MESSAGES = {
    "web": "联网任务只能分配联网服务",
    "stt": "语音任务只能分配语音识别 Provider",
    "tts": "语音合成任务只能分配语音合成 Provider",
    "embedding": "嵌入任务只能分配嵌入 Provider",
}


def _task_capability(task: str) -> str:
    """任务需要的 Provider 能力；未单列的对话任务都走 chat。"""
    return _TASK_CAPABILITIES.get(task, "chat")


def _web_services(chat: dict[str, Any]) -> list[dict[str, Any]]:
    """联网服务列表；web_search 任务从这里选服务而不是选 Provider。"""
    web = chat.get("web")
    entries = web.get("services") if isinstance(web, dict) else None
    services = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        services.append(
            {
                "name": name,
                "adapter": str(entry.get("adapter") or "deepseek"),
                "timeout": entry.get("timeout") or 60,
                "has_api_key": bool(str(entry.get("api_key") or "").strip()),
            }
        )
    return services


def _routing_map(chat: dict[str, Any]) -> dict[str, str]:
    """读取任务到模型名称的映射。"""
    raw = chat.get("model_routing")
    if not isinstance(raw, dict):
        return {}
    return {key: str(value or "").strip() for key, value in raw.items()}


@router.get("/routing")
async def get_model_routing() -> dict[str, Any]:
    """返回任务模型分配与可选对话模型。"""
    chat = _chat_config()
    configs = _provider_configs(chat)
    routing = _routing_map(chat)
    labels = _type_labels()
    providers = [
        {
            "name": name,
            "vendor": str(config.get("vendor") or ""),
            "model": str(config.get("model") or ""),
            "type_label": labels.get(
                (str(config.get("type") or ""), str(config.get("provider_type") or "")),
                str(config.get("type") or ""),
            ),
            "provider_type": str(config.get("provider_type") or ""),
        }
        for name, config in sorted(configs.items())
        if str(config.get("provider_type") or "") in _CAPABILITIES
    ]
    default = str(chat.get("provider") or "") or _first_chat_provider(configs)
    web_services = _web_services(chat)
    web_names = {item["name"] for item in web_services}
    tasks = []
    for task, label, description, advanced in _ROUTING_TASKS:
        provider = routing.get(task, "")
        config = configs.get(provider, {}) if provider else {}
        tasks.append(
            {
                "task": task,
                "label": label,
                "description": description,
                "advanced": advanced,
                "provider": provider,
                "provider_type": _task_capability(task),
                "model": str(config.get("model") or ""),
                "configured": bool(
                    provider and (provider in web_names if task == "web_search" else provider in configs)
                ),
            }
        )
    return _ok(
        {
            "tasks": tasks,
            "providers": providers,
            "web_services": web_services,
            "default_provider": default,
        }
    )


@router.put("/routing/{task}")
async def update_model_routing(task: str, payload: dict[str, Any]) -> dict[str, Any]:
    """把单个任务绑定到对话模型；留空表示跟随默认。"""
    known = {item[0] for item in _ROUTING_TASKS}
    if task not in known:
        return _fail("未知的模型任务")
    provider = str(payload.get("provider") or "").strip()
    chat = _chat_config()
    if task == "web_search":
        if provider and provider not in {item["name"] for item in _web_services(chat)}:
            return _fail("联网服务不存在")
    elif provider:
        config = _provider_configs(chat).get(provider)
        if config is None:
            return _fail("模型配置不存在")
        capability = _task_capability(task)
        if str(config.get("provider_type") or "") != capability:
            return _fail(_CAPABILITY_MESSAGES.get(capability, "只有对话模型可以分配给任务"))
    routing = chat.get("model_routing")
    if not isinstance(routing, dict):
        routing = {}
    routing[task] = provider
    chat["model_routing"] = routing
    try:
        _save_chat(chat)
    except ValueError as exc:
        return _fail(str(exc))
    except Exception:
        logger.opt(exception=True).error(f"[Console] 保存任务模型分配失败: task={task}")
        return _fail("保存失败，请稍后再试")
    return _ok()
