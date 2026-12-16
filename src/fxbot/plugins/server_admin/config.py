"""服务器运维配置：固定默认行为，只保留 API 引擎配置和永久允许命令。"""

from __future__ import annotations

import re
from pathlib import Path

from loguru import logger

from ...config import get_manager
from .ui_schema import DEFAULTS
from ...utils.paths import data_dir

REG = get_manager().register("server_admin", DEFAULTS, clean_extra=True)

MAX_CONFIRMED = 200
PERMISSION_MODE = "auto"
BLOCKED_COMMANDS: tuple[str, ...] = (
    r"\brm\s+(?:--?[a-zA-Z][a-zA-Z-]*\s+)*(?:/|\*|/\*|~|\$HOME)(?:\s|$|[;&|])",
    r"--no-preserve-root",
    r"\b(?:mkfs(?:\.\w+)?|mkswap|wipefs|blkdiscard)\b",
    r"\b(?:fdisk|parted|sgdisk)\s+/dev/",
    r"\bdd\b[^\n]*\bof\s*=\s*/dev/(?:sd|hd|vd|nvme|mmcblk|disk)",
    r"(?:>|tee\s+)\s*/dev/(?:sd|hd|vd|nvme|mmcblk|disk)",
    r":\s*\(\s*\)\s*\{[^}]*:\s*\|\s*:",
)
CC_IDLE_SECONDS = 1800
CC_KEEP_CONTEXT = False
CC_PERMISSION_MODE = "ask"
CC_SHOW_THINKING = False
CC_OUTPUT_FORMAT = "image"
CC_SESSION_SCOPE = "single"
CC_RENDER_SCALE = 2
CC_TOOL_DISPLAY = "off"
CC_APPROVE_TIMEOUT = 60
CC_BUSY_BEHAVIOR = "queue"


def confirmed_commands() -> list[str]:
    """人工选择「永久允许」后记住的完整命令；配置不可读时返回空表。"""
    rules = REG.load()
    if REG._last_error is not None:
        return []
    return [str(item).strip() for item in rules.get("confirmed_commands") or [] if str(item).strip()]


def remember_command(command: str) -> bool:
    """把人工确认过的完整命令写入持久清单，下次直接执行；返回是否已记住。"""
    text = command.strip()
    if not text:
        return False
    rules = REG.load()
    if REG._last_error is not None:
        return False
    current = [str(item).strip() for item in rules.get("confirmed_commands") or [] if str(item).strip()]
    if text in current:
        return True
    rules["confirmed_commands"] = [*current, text][-MAX_CONFIRMED:]
    try:
        REG.save(rules)
    except Exception:
        logger.opt(exception=True).error("[ServerAdmin] 保存永久允许命令失败")
        return False
    return True


def permission_mode() -> str:
    """固定的命令权限模式：auto，跟随请求判断。"""
    return PERMISSION_MODE


def blocked_reason(command: str) -> str:
    """命中内置禁用规则时返回该规则。"""
    for rule in BLOCKED_COMMANDS:
        try:
            if re.search(rule, command, re.IGNORECASE | re.MULTILINE):
                return rule
        except re.error:
            logger.warning(f"[ServerAdmin] 无效的命令黑名单规则已忽略: {rule}")
    return ""


CC_ENGINE_COMMANDS: dict[str, tuple[str, ...]] = {
    "claude": ("npx", "-y", "@agentclientprotocol/claude-agent-acp@0.112.0"),
    "codex": ("npx", "-y", "@agentclientprotocol/codex-acp@2.0.1"),
}
CC_ENGINES = ("api", *CC_ENGINE_COMMANDS)


def cc_agent_command(engine: str = "claude") -> list[str]:
    """ACP 适配器启动命令，按引擎固定版本。"""
    command = CC_ENGINE_COMMANDS.get(engine) or CC_ENGINE_COMMANDS["claude"]
    return list(command)


def cc_api_config() -> dict[str, str]:
    """直连 API 引擎配置；配置不可读时沿用默认值。"""
    rules = REG.load()
    if REG._last_error is not None:
        rules = {}
    values = {
        key: str(rules.get(key, DEFAULTS[key]) or "").strip()
        for key in ("cc_api_base_url", "cc_api_key", "cc_api_model")
    }
    if not values["cc_api_base_url"]:
        values["cc_api_base_url"] = str(DEFAULTS["cc_api_base_url"])
    return values


def cc_api_provider_config() -> dict[str, object]:
    """把直连 API 配置组装成 Provider 管理器可用的快照配置。"""
    values = cc_api_config()
    return {
        "type": "openai",
        "provider_type": "chat",
        "base_url": values["cc_api_base_url"],
        "api_key": values["cc_api_key"] or "not-configured",
        "model": values["cc_api_model"],
        "timeout": 120,
        "max_retries": 0,
    }


def cc_api_configured() -> bool:
    """直连 API 是否至少填了模型名。"""
    return bool(cc_api_config()["cc_api_model"])


def cc_workdir(key: str) -> Path:
    """按用户派生的独立工作目录，固定放在项目数据目录下。"""
    safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", key)[:60] or "user"
    workdir = (data_dir("claude_code") / "workdir" / safe).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    return workdir


def cc_idle_seconds() -> int:
    """空闲回收秒数。"""
    return CC_IDLE_SECONDS


def cc_show_thinking() -> bool:
    """是否回发 agent 的思考片段。"""
    return CC_SHOW_THINKING


def cc_keep_context() -> bool:
    """空闲回收时是否保留会话上下文。"""
    return CC_KEEP_CONTEXT


def cc_permission_mode() -> str:
    """Claude Code 工具权限：ask 或 allow。"""
    return CC_PERMISSION_MODE


def cc_output_format() -> str:
    """Claude Code 输出格式：image / text / auto。"""
    return CC_OUTPUT_FORMAT


def cc_render_scale() -> int:
    """渲染像素密度 1~3。"""
    return CC_RENDER_SCALE


def cc_tool_display() -> str:
    """工具调用显示档位：off / brief / full。"""
    return CC_TOOL_DISPLAY


def cc_approve_timeout() -> int:
    """权限请求等待人工回复的秒数。"""
    return CC_APPROVE_TIMEOUT


def cc_busy_behavior() -> str:
    """忙时行为：queue 排队或 reject 拒绝。"""
    return CC_BUSY_BEHAVIOR


def cc_engine(key: str) -> str:
    """该用户当前选择的引擎，未知值回退 claude。"""
    from . import cc_store

    engine = cc_store.get_engine(key)
    return engine if engine in CC_ENGINES else "claude"


def cc_session_scope() -> str:
    """Claude Code 会话范围：single 全平台共用一个，user 按平台用户隔离。"""
    return CC_SESSION_SCOPE
