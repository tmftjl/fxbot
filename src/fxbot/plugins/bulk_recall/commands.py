"""按成员批量撤回群消息的原生命令。"""

from __future__ import annotations

import re
import asyncio

from loguru import logger

from ...core import Capability, HandlerContext, UnsupportedCapability
from ...core.errors import ActionFailed
from ...core.plugin import on_message, on_regex
from ...core.quote import reply_message_id
from ...permission import PermLevel
from ...utils.duration import parse_duration

_PATTERN = r"^[#＃]撤回\s*(\d+)\s*(分钟|小时|秒钟?|分|秒|时|天|[smhdSMHD])?\s*(.*)$"
# (platform, bot_id, group_id, user_id) -> (开始时间, 截止时间)（秒）
_WATCHES: dict[tuple[str, str, str, str], tuple[int, int]] = {}

recall_matcher = on_regex(
    _PATTERN,
    name="recall",
    display_name="批量撤回",
    level="admin",
    scene="group",
    priority=4,
    block=True,
)


def _parse_command(context: HandlerContext) -> tuple[str, int, str]:
    """返回 («watch»|«count», 数值, 目标参数)。"""
    number = int(context.match.group(1))
    unit = context.match.group(2)
    rest = context.match.group(3).strip()
    if number <= 0:
        raise ValueError("撤回数量或时长必须大于 0")
    if unit:
        return "watch", parse_duration(f"{number}{unit}", default=0), rest
    return "count", number, rest


def _format_duration(seconds: int) -> str:
    for unit, size in (("天", 86400), ("小时", 3600), ("分钟", 60)):
        if seconds % size == 0:
            return f"{seconds // size}{unit}"
    return f"{seconds}秒"


def _watch_key(event) -> tuple[str, str, str, str]:
    return (event.platform, event.bot_id, event.target.target_id, event.user_id)


def _active_watch(event) -> bool:
    key = _watch_key(event)
    window = _WATCHES.get(key)
    if window is None:
        return False
    start, expires = window
    timestamp = int(event.occurred_at.timestamp())
    if timestamp > expires:
        _WATCHES.pop(key, None)
        return False
    return start <= timestamp


def _purge_watches(now: int) -> None:
    for key, (_start, expires) in list(_WATCHES.items()):
        if expires <= now:
            _WATCHES.pop(key, None)


async def _resolve_target(context: HandlerContext, rest: str) -> str:
    """优先取 @ 目标，其次引用消息作者，最后允许直接提供用户 ID。"""
    bot, event = context.bot, context.event
    original = event.original_message or event.message
    mentions = [
        str(user_id)
        for user_id in original.mentions()
        if user_id and str(user_id) not in {bot.bot_id, "all"}
    ]
    if mentions:
        return mentions[0]

    reply_id = reply_message_id(event)
    if reply_id is not None:
        history = getattr(context.app_services, "history", None)
        if history is not None:
            key = (event.platform, event.bot_id, event.target.kind, event.target.target_id)
            index = str(event.metadata.get("qq_reply_index") or "")
            item = await asyncio.to_thread(history.find_reply, key, reply_id, index)
            if item and item.get("user_id"):
                return str(item["user_id"])
        try:
            quoted = await bot.capabilities.require(Capability.REPLY).get_reply(event)
        except (UnsupportedCapability, ActionFailed, TimeoutError, OSError, ValueError):
            quoted = None
        if quoted is not None and quoted.sender_id:
            return str(quoted.sender_id)

    numeric = re.search(r"(?<!\d)(\d{5,})(?!\d)", rest)
    return numeric.group(1) if numeric else ""


async def _allowed_target(context: HandlerContext, target_id: str) -> bool:
    """拒绝撤回机器人管理员、超管或权限不低于操作者的成员消息。"""
    authorizer = getattr(context.app_services, "authorizer", None)
    if authorizer is None:
        return True
    event = context.event
    operator_level = authorizer.level(event)
    target_level = authorizer.member_level(event.target, target_id)
    if Capability.GROUP_ROLE in context.bot.capabilities:
        try:
            role = await context.bot.capabilities.require(Capability.GROUP_ROLE).member_role(
                event.target.target_id, target_id
            )
        except (ActionFailed, UnsupportedCapability, TimeoutError, OSError, ValueError):
            role = None
        if role is not None:
            target_level = max(target_level, PermLevel.from_role(role))
    return target_level < PermLevel.BOT_ADMIN and operator_level > target_level


@recall_matcher.handle()
async def handle_recall(context: HandlerContext) -> None:
    try:
        mode, amount, rest = _parse_command(context)
    except (ValueError, KeyError):
        await context.finish("撤回格式无效，请使用 #撤回10 或 #撤回10m")

    target_id = await _resolve_target(context, rest)
    if not target_id:
        await context.finish("请 @ 目标成员、引用对方的消息，或提供用户 ID")
    if not await _allowed_target(context, target_id):
        await context.finish("你权限太低了，杂口杂口~~")
    if Capability.RECALL not in context.bot.capabilities:
        await context.finish("当前平台不支持撤回消息")

    event = context.event
    now = int(event.occurred_at.timestamp())
    if mode == "watch":
        _purge_watches(now)
        _WATCHES[(event.platform, event.bot_id, event.target.target_id, target_id)] = (now, now + amount)
        await context.finish(
            f"已开启自动撤回：接下来 {_format_duration(amount)}内该成员的新消息会被自动撤回"
        )

    history = getattr(context.app_services, "history", None)
    if history is None:
        await context.finish("本地历史不可用，无法批量撤回")
    try:
        items = await asyncio.to_thread(
            history.recent_messages_by_user,
            event.platform,
            event.bot_id,
            event.target.target_id,
            kind=event.target.kind,
            user_id=target_id,
            before=now + 1,
            limit=amount + 1,
        )
    except (OSError, ValueError):
        await context.finish("查询本地历史失败，请稍后重试")

    items = [
        item for item in items
        if str(item.get("message_id") or "") and str(item.get("message_id") or "") != event.message_id
    ][-amount:]
    if not items:
        await context.finish("未找到该成员可撤回的消息")

    recall = context.bot.capabilities.require(Capability.RECALL)
    success = failed = 0
    last_error = ""
    for item in reversed(items):
        message_id = str(item["message_id"])
        try:
            await recall.delete_message(message_id, target=event.target)
        except UnsupportedCapability:
            await context.finish("当前平台不支持撤回消息")
        except (ActionFailed, TimeoutError, OSError, ValueError) as error:
            failed += 1
            last_error = last_error or str(error) or "撤回失败"
        else:
            success += 1

    if success == 0 and failed:
        await context.finish(f"撤回失败：{last_error}")
    if failed:
        await context.finish(f"已撤回 {success} 条消息，失败 {failed} 条")
    await context.finish(f"已撤回 {success} 条消息")


async def matches_watch(context: HandlerContext) -> bool:
    return _active_watch(context.event)


watch_matcher = on_message(
    name="watch",
    display_name="自动撤回新消息",
    scene="group",
    priority=0,
    block=True,
    rule=matches_watch,
)


@watch_matcher.handle()
async def handle_watch(context: HandlerContext) -> None:
    """自动撤回被监控成员在开启期间发送的新消息。"""
    event = context.event
    if not _active_watch(event):
        return
    message_id = str(event.message_id or "")
    if not message_id:
        await context.finish()
    if Capability.RECALL not in context.bot.capabilities:
        await context.finish()
    try:
        await context.bot.capabilities.require(Capability.RECALL).delete_message(message_id, target=event.target)
    except UnsupportedCapability:
        await context.finish()
    except (ActionFailed, TimeoutError, OSError, ValueError) as error:
        logger.opt(exception=True).warning("[bulk_recall] 自动撤回消息失败: {}", error)
    else:
        history = getattr(context.app_services, "history", None)
        mark = getattr(history, "mark_recalled", None)
        if callable(mark):
            try:
                await asyncio.to_thread(mark, event.platform, event.bot_id, message_id)
            except Exception:
                logger.opt(exception=True).debug("[bulk_recall] 更新本地撤回状态失败")
    await context.finish()
