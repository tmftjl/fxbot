"""群管批量撤回：按成员撤回最近消息或开启定时自动撤回。"""

from __future__ import annotations

import re
import asyncio

from loguru import logger

from ...core import Capability, HandlerContext, UnsupportedCapability
from .service import bot_mention_ids
from ...core.quote import reply_message_id
from ...permission import PermLevel
from ...core.errors import ActionFailed
from ...core.plugin import on_message
from ...utils.duration import parse_duration

_PATTERN = r"^[#＃]撤回\s*(\d+)\s*(分钟|小时|秒钟?|分|秒|时|天|[smhdSMHD])?\s*(.*)$"
_CLOSE_PATTERN = re.compile(r"^[#＃]关闭撤回(?:\s*(.*))?$")
# (platform, bot_id, group_id, user_id) -> (开始时间, 截止时间)（秒）
_WATCHES: dict[tuple[str, str, str, str], tuple[int, int]] = {}


def _parse_command(text: str) -> tuple[str, int, str] | None:
    """返回 («watch»|«count», 数值, 目标参数)；不是批量撤回格式时返回 None。"""
    match = re.search(_PATTERN, text.strip())
    if match is None:
        return None
    number = int(match.group(1))
    unit = match.group(2)
    rest = (match.group(3) or "").strip()
    if number <= 0:
        raise ValueError("撤回数量或时长必须大于 0")
    if unit:
        return "watch", parse_duration(f"{number}{unit}", default=0), rest
    return "count", number, rest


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
    excluded = bot_mention_ids(event, bot) | {"all"}
    mentions = [
        str(segment.data["user_id"])
        for segment in original.segments
        if segment.type == "mention"
        and segment.data.get("user_id") is not None
        and not segment.data.get("is_bot")
        and str(segment.data["user_id"]) not in excluded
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


async def _close_watches(context: HandlerContext, rest: str) -> None:
    event = context.event
    _purge_watches(int(event.occurred_at.timestamp()))
    target_id = await _resolve_target(context, rest)
    prefix = (event.platform, event.bot_id, event.target.target_id)
    if target_id:
        key = (*prefix, target_id)
        if _WATCHES.pop(key, None) is None:
            await context.finish("该成员当前没有开启自动撤回")
        await context.finish("已关闭该成员的自动撤回")
    keys = [key for key in _WATCHES if key[:3] == prefix]
    if not keys:
        await context.finish("当前没有开启自动撤回")
    for key in keys:
        _WATCHES.pop(key, None)
    await context.finish(f"已关闭本群 {len(keys)} 个成员的自动撤回")


async def handle_bulk_recall(context: HandlerContext) -> bool:
    """处理 #撤回10 / #撤回10m / #关闭撤回 等格式；不属于这些格式时返回 False。"""
    text = context.event.message.plain_text().strip()
    close = _CLOSE_PATTERN.match(text)
    if close is not None:
        await _close_watches(context, (close.group(1) or "").strip())
        return True
    try:
        parsed = _parse_command(text)
    except ValueError:
        await context.finish("撤回格式无效，请使用 #撤回10 或 #撤回10m")
        return True
    if parsed is None:
        return False
    mode, amount, rest = parsed

    target_id = await _resolve_target(context, rest)
    if not target_id:
        await context.finish("请 @ 目标成员、引用对方的消息，或提供用户 ID")
        return True
    if not await _allowed_target(context, target_id):
        await context.finish("你权限太低了，杂口杂口~~")
        return True
    if Capability.RECALL not in context.bot.capabilities:
        await context.finish("当前平台不支持撤回消息")
        return True

    event = context.event
    now = int(event.occurred_at.timestamp())
    if mode == "watch":
        _purge_watches(now)
        _WATCHES[(event.platform, event.bot_id, event.target.target_id, target_id)] = (now, now + amount)
        await context.finish()
        return True

    history = getattr(context.app_services, "history", None)
    if history is None:
        await context.finish("本地历史不可用，无法批量撤回")
        return True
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
        return True

    items = [
        item for item in items
        if str(item.get("message_id") or "") and str(item.get("message_id") or "") != event.message_id
    ][-amount:]
    if not items:
        await context.finish("未找到该成员可撤回的消息")
        return True

    recall = context.bot.capabilities.require(Capability.RECALL)
    mark = getattr(history, "mark_recalled", None)
    success = failed = 0
    last_error = ""
    for item in reversed(items):
        message_id = str(item["message_id"])
        handled = False
        try:
            await recall.delete_message(message_id, target=event.target)
        except UnsupportedCapability:
            await context.finish("当前平台不支持撤回消息")
            return True
        except (ActionFailed, TimeoutError, OSError, ValueError) as error:
            if getattr(error, "code", None) == 40064010:
                # QQ 返回“消息已被本机器人撤回”：目标已处于撤回状态，按成功处理。
                success += 1
                handled = True
            else:
                failed += 1
                last_error = last_error or str(error) or "撤回失败"
        else:
            success += 1
            handled = True
        if handled and callable(mark):
            try:
                await asyncio.to_thread(mark, event.platform, event.bot_id, message_id)
            except Exception:
                logger.opt(exception=True).debug("[group_admin] 更新批量撤回状态失败")

    if success == 0 and failed:
        await context.finish(f"撤回失败：{last_error}")
        return True
    if failed:
        await context.finish(f"撤回失败 {failed} 条：{last_error}")
        return True
    await context.finish()
    return True


async def matches_watch(context: HandlerContext) -> bool:
    return _active_watch(context.event)


watch_matcher = on_message(
    name="recall_watch",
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
        logger.opt(exception=True).warning("[group_admin] 自动撤回消息失败: {}", error)
    else:
        history = getattr(context.app_services, "history", None)
        mark = getattr(history, "mark_recalled", None)
        if callable(mark):
            try:
                await asyncio.to_thread(mark, event.platform, event.bot_id, message_id)
            except Exception:
                logger.opt(exception=True).debug("[group_admin] 更新本地撤回状态失败")
    await context.finish()
