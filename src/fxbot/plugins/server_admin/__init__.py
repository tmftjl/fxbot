"""超级用户的服务器运维插件：通过 cc 前缀直连 API 或 ACP 引擎执行任务与服务器命令。"""

from __future__ import annotations

from typing import Callable

from loguru import logger

from ...core import Message, HandlerContext, MessageSegment
from ...config import get_manager as get_config_manager
from .ui_schema import get_ui_schema
from .cc_service import (
    manager as cc_manager,
    sender_for,
    session_key,
    file_sender_for,
    image_sender_for,
    render_markdown_pngs,
)
from ...chat.media import load_images
from ...core.quote import quote_text, quote_preview, resolve_quote, quote_snapshot
from ...permission import is_superuser_event
from ...core.plugin import PluginMetadata, on_regex
from ...chat.message_adapter import image_sources_for_event

__plugin_extensions__ = {"console.config": get_ui_schema}

__plugin_meta__ = PluginMetadata(
    name="服务器运维",
    description="超级用户的 cc 引擎会话：直连 API 或 Claude Code / Codex 执行任务，内置服务器命令工具与审批。",
    usage=(
        "cc <任务> 交给当前引擎执行；cc engine [api|claude|codex] 切换引擎；"
        "cc new / clear / stop / status / queue / sessions / resume / doctor；"
        "api 引擎执行需要确认的命令时回复 cc 确认执行（或 cc 确认执行 永久）。"
    ),
    type="application",
)

# ---- 引擎（cc 前缀，仅超级用户，私聊群聊都可用） ----

_CC_HELP = (
    "cc 命令：\n"
    "cc <任务>        交给当前引擎执行\n"
    "cc new          重置会话（清上下文）\n"
    "cc clear        清空工作目录（会话保留）\n"
    "cc stop         打断当前任务\n"
    "cc status       查看会话状态\n"
    "cc engine [name] 查看或切换引擎（api / claude / codex）\n"
    "cc queue / cc dequeue <n>  查看或取消排队任务\n"
    "cc sessions     列出可恢复会话或 api 历史\n"
    "cc resume <id>  恢复指定会话\n"
    "cc doctor       检查引擎配置与依赖\n"
    "cc 确认执行 / cc 确认执行 永久   确认 api 引擎待执行的服务器命令\n"
    "cc 允许 / cc 允许 永久 / cc 拒绝（或 allow / allow always / deny）   审批 ACP 工具调用"
)


async def _cc_rule(context: HandlerContext) -> bool:
    """只允许超级用户使用，私聊和群聊都放行。"""
    try:
        system = get_config_manager().get_system()["system"]
        return is_superuser_event(system, context.event)
    except Exception:
        logger.opt(exception=True).debug("[ServerAdmin] Claude Code 超级用户校验失败")
        return False


def _cc_authorize(context: HandlerContext) -> Callable[[], bool]:
    """给执行器用的持续授权检查：命令运行期间仍要求触发事件的用户是超级用户。"""
    event = context.event

    def check() -> bool:
        try:
            system = get_config_manager().get_system()["system"]
            return is_superuser_event(system, event)
        except Exception:
            logger.opt(exception=True).debug("[ServerAdmin] Claude Code 执行授权校验失败")
            return False

    return check


async def _send_cc_help(context: HandlerContext) -> None:
    """优先发送与 #服务器帮助 同款的帮助图。"""
    try:
        from ..help import help_image

        image = await help_image("server_admin")
    except Exception:
        image = b""
    if image:
        await context.send(Message([MessageSegment.image(image)]))
        return
    await context.send(_CC_HELP)


CC_PATTERN = r"^[cC]{2}[ \t　 ]*(\S[\s\S]*)$"

cc_cmd = on_regex(
    CC_PATTERN,
    name="cc",
    display_name="Claude Code",
    level="superuser",
    scene="all",
    priority=6,
    block=True,
    rule=_cc_rule,
)


@cc_cmd.handle()
async def _handle_cc(context: HandlerContext) -> None:
    """cc 前缀入口：控制命令或提交任务。"""
    try:
        groups = context.match.groups if isinstance(context.match.groups, tuple) else ()
        text = str(groups[0] or "").strip() if groups else ""
        key = session_key(context.event)
        lowered = text.lower()
        if lowered in {"new", "reset"}:
            await context.send(await cc_manager.reset(key))
            return
        if lowered == "clear":
            await context.send(await cc_manager.clear(key))
            return
        if lowered == "stop":
            await context.send(await cc_manager.stop(key))
            return
        if lowered == "status":
            await context.send(cc_manager.status(key))
            return
        if lowered == "engine" or lowered.startswith(("engine ", "eng ")) or lowered == "eng":
            parts = text.split(maxsplit=1)
            arg = parts[1].strip() if len(parts) > 1 else ""
            await context.send(cc_manager.engines(key) if not arg else await cc_manager.switch_engine(key, arg))
            return
        if lowered == "doctor":
            markdown = cc_manager.doctor_markdown()
            try:
                doctor_images = await render_markdown_pngs(markdown, "CC")
            except Exception:
                doctor_images = []
            if doctor_images:
                for image in doctor_images:
                    await context.send(Message([MessageSegment.image(image)]))
            else:
                await context.send(markdown)
            return
        if lowered in {"sessions", "session"}:
            await context.send(await cc_manager.sessions(key))
            return
        if lowered in {"queue", "q"}:
            await context.send(cc_manager.queue_info(key))
            return
        if lowered.startswith(("dequeue ", "dq ")):
            parts = text.split(maxsplit=1)
            await context.send(await cc_manager.dequeue(key, parts[1] if len(parts) > 1 else ""))
            return
        if lowered == "resume":
            await context.send("用法：cc resume <序号|session_id>")
            return
        if lowered.startswith("resume "):
            sid = text.split(maxsplit=1)[1] if len(text.split(maxsplit=1)) > 1 else ""
            await context.send(await cc_manager.resume(key, sid))
            return
        if text.startswith("允许") or lowered.startswith(("allow", "approve")):
            kind = "allow_always" if ("永久" in text or "always" in lowered) else "allow_once"
            await context.send(cc_manager.resolve(key, kind))
            return
        if text.startswith("拒绝") or lowered in {"deny", "reject"}:
            await context.send(cc_manager.resolve(key, "reject_once"))
            return
        quote = await resolve_quote(context.bot, context.event)
        sources = await image_sources_for_event(context.bot, context.event, quote)
        images = await load_images(sources) if sources else []
        if not text and not images:
            return
        application = getattr(getattr(context, "app_services", None), "application", None)
        task = text
        if quote is not None:
            header = quote_preview({**quote_snapshot(quote), "text": ""})
            body = quote_text(quote).strip()
            task = f"{header}\n{body}\n\n[当前任务]\n{text}" if body else f"{header}\n\n[当前任务]\n{text}"
        started, message = await cc_manager.start(
            key,
            task,
            sender_for(context.bot, context.event),
            image_sender_for(context.bot, context.event),
            file_sender_for(context.bot, context.event),
            images=images,
            application=application,
            authorize=_cc_authorize(context),
        )
        if message:
            await context.send(message)
    except Exception:
        logger.opt(exception=True).warning("[ServerAdmin] Claude Code 命令失败")
