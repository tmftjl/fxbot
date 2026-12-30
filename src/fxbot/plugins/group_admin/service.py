"""群管理动作的真实身份校验与单次执行。"""

from __future__ import annotations

from dataclasses import dataclass

from loguru import logger

from fxbot.core.errors import ActionFailed

from ...core import Event, BotClient, Capability, SessionTarget, UnsupportedCapability
from ...permission import PermLevel
from ...core.application import Application
from ...permission.authorization import Authorizer


def bot_mention_ids(event: Event, bot: BotClient | None) -> set[str]:
    """收集机器人在当前消息里被 @ 时对应的 ID，避免把 Bot 自己当成操作目标。"""
    ids = {str(event.bot_id)}
    if bot is not None:
        ids.add(str(getattr(bot, "bot_id", "")))
    for segment in (event.original_message or event.message).segments:
        if segment.type == "mention" and segment.data.get("is_bot"):
            ids.add(str(segment.data.get("user_id") or ""))
    raw = event.metadata.get("qq_data")
    if isinstance(raw, dict):
        payload = raw.get("d") if isinstance(raw.get("d"), dict) else raw
        for entry in payload.get("mentions") or []:
            if isinstance(entry, dict) and entry.get("is_you"):
                ids.add(str(entry.get("id") or ""))
    ids.discard("")
    return ids


@dataclass(frozen=True)
class ServiceResult:
    success: bool
    message: str


class Rejected(ValueError):
    """可以直接回复操作者的明确拒绝原因。"""


class GroupAdminService:
    def __init__(self, application: Application, authorizer: Authorizer) -> None:
        self.application = application
        self.authorizer = authorizer

    def protected(self, target: SessionTarget, user_id: str) -> bool:
        return self.authorizer.member_level(target, user_id) >= PermLevel.BOT_ADMIN

    def _online(self, bot: BotClient, target: SessionTarget) -> None:
        if target.kind != "group" or (target.platform, target.bot_id) != (bot.platform, bot.bot_id):
            raise Rejected("只能在当前 Bot 的群聊中使用")
        if not self.application.is_registered(bot):
            raise Rejected("当前连接已失效")
        if Capability.MEMBER_MODERATION not in bot.capabilities:
            raise UnsupportedCapability("当前平台不支持群管理")

    async def _roles(
        self, bot: BotClient, event: Event, user_id: str, self_action: bool
    ) -> tuple[PermLevel, PermLevel]:
        own = PermLevel.from_role(
            await bot.capabilities.require(Capability.GROUP_ROLE).member_role(event.target.target_id, bot.bot_id)
        )
        if own < PermLevel.ADMIN:
            raise Rejected("Bot 没有群管理权限")
        # 操作者角色优先用平台随事件下发的身份，缺失时查询平台；QQ 事件自带 sender_role。
        operator = event.metadata.get("sender_role")
        if PermLevel.from_role(operator) < PermLevel.MEMBER:
            if event.platform == "qq":
                operator = "member"
            else:
                try:
                    operator = await bot.capabilities.require(Capability.GROUP_ROLE).member_role(
                        event.target.target_id, event.user_id
                    )
                except (ActionFailed, UnsupportedCapability, TimeoutError, OSError, ValueError):
                    operator = None
        operator_level = self.authorizer.member_level(event.target, event.user_id, role=operator)
        if user_id and not self_action and self.protected(event.target, user_id):
            raise Rejected("你权限太低了，杂口杂口~~")
        if user_id and event.platform != "qq":
            # QQ 官方成员信息接口可能未开通；目标能否操作交给平台接口判定。
            target_role = await bot.capabilities.require(Capability.GROUP_ROLE).member_role(
                event.target.target_id, user_id
            )
            target_role_level = PermLevel.from_role(target_role)
            if target_role_level < PermLevel.MEMBER:
                raise Rejected("无法确认目标成员身份，未执行操作")
            target_level = self.authorizer.member_level(event.target, user_id, role=target_role)
            if own <= target_role_level or (not self_action and operator_level <= target_level):
                raise Rejected("你权限太低了，杂口杂口~~")
        return own, operator_level

    async def execute(
        self,
        bot: BotClient,
        event: Event,
        action: str,
        *,
        user_id: str = "",
        duration: int = 600,
        title: str = "",
        message_id: str = "",
    ) -> ServiceResult:
        """所有入口共用身份与连接校验，权限由路由和工具入口校验，不在失败后换参数重试。"""
        self_action = action in {"self_mute", "apply_title"}
        if self_action:
            user_id = event.user_id
        try:
            self._online(bot, event.target)
            if type(duration) is not int or not 0 <= duration <= 2592000:
                raise Rejected("禁言秒数必须在 0 到 2592000 之间")
            if not isinstance(title, str) or sum(1 if ord(char) <= 127 else 2 for char in title) > 12:
                raise Rejected("头衔不能超过 6 个中文字或 12 个英文字母")
            if action in {"recall_msg", "set_essence", "unset_essence"}:
                # 消息级操作不查目标成员角色；撤回另外校验受保护发送者。
                own = PermLevel.from_role(
                    await bot.capabilities.require(Capability.GROUP_ROLE).member_role(
                        event.target.target_id, bot.bot_id
                    )
                )
                operator = PermLevel.LOW
                if own < PermLevel.ADMIN:
                    raise Rejected("Bot 没有群管理权限")
                if action == "recall_msg" and user_id and self.protected(event.target, user_id):
                    raise Rejected("你权限太低了，杂口杂口~~")
            else:
                own, operator = await self._roles(bot, event, user_id, self_action)
            if action in {"set_admin", "unset_admin"}:
                if own < PermLevel.OWNER or operator < PermLevel.OWNER:
                    raise Rejected("仅群主及具有群主身份的 Bot 可调整管理员")
            if action in {"set_title", "remove_title", "apply_title"} and own < PermLevel.OWNER:
                raise Rejected("设置头衔要求 Bot 为群主")
            self._online(bot, event.target)
            group = event.target.target_id
            if action in {"mute_member", "self_mute", "unmute_member"}:
                await bot.capabilities.require(Capability.MEMBER_MODERATION).ban(
                    group, user_id, 0 if action == "unmute_member" else duration
                )
            elif action in {"kick_member", "ban_kick_member"}:
                await bot.capabilities.require(Capability.MEMBER_MODERATION).kick(
                    group, user_id, reject_add_request=action == "ban_kick_member"
                )
            elif action in {"mute_all_on", "mute_all_off"}:
                await bot.capabilities.require(Capability.MODERATION).set_whole_ban(
                    group, enabled=action == "mute_all_on"
                )
            elif action in {"set_admin", "unset_admin"}:
                await bot.capabilities.require(Capability.MODERATION).set_admin(
                    group, user_id, enabled=action == "set_admin"
                )
            elif action in {"set_title", "remove_title", "apply_title"}:
                await bot.capabilities.require(Capability.MODERATION).set_special_title(
                    group, user_id, "" if action == "remove_title" else title
                )
            elif action == "recall_msg":
                if not message_id:
                    raise Rejected("请引用需要撤回的消息")
                await bot.capabilities.require(Capability.RECALL).delete_message(message_id)
            elif action in {"set_essence", "unset_essence"}:
                if Capability.ESSENCE not in bot.capabilities:
                    raise UnsupportedCapability("当前实现不支持精华消息")
                if not message_id:
                    raise Rejected("请引用需要操作的消息")
                await bot.capabilities.require(Capability.ESSENCE).set_essence(
                    message_id, enabled=action == "set_essence"
                )
            else:
                raise Rejected("未知群管理操作")
        except Rejected as exc:
            return ServiceResult(False, str(exc))
        except UnsupportedCapability:
            return ServiceResult(False, "当前平台不支持此操作")
        except ActionFailed as exc:
            logger.opt(exception=True).warning("群管理身份校验或动作未完成: {}", action)
            return ServiceResult(False, exc.user_message or "无法确认身份或平台拒绝操作，未重试")
        except (TimeoutError, OSError, ValueError):
            logger.opt(exception=True).warning("群管理身份校验或动作未完成: {}", action)
            return ServiceResult(False, "无法确认身份或平台拒绝操作，未重试")
        return ServiceResult(True, "操作成功")

    async def automatic_kick(self, bot: BotClient, target: SessionTarget, user_id: str) -> bool:
        """自动验证不虚构操作者，只处理已确认身份的普通成员。"""
        return await self.automatic(bot, target, user_id, "kick")

    async def automatic(
        self,
        bot: BotClient,
        target: SessionTarget,
        user_id: str,
        penalty: str,
        *,
        duration: int = 300,
        message_id: str = "",
        role: str | None = None,
    ) -> bool:
        self._online(bot, target)
        if type(duration) is not int or not 0 <= duration <= 2592000:
            raise ValueError("自动禁言时长无效")
        if not await self.authorizer.check_target("group_admin", target) or self.protected(target, user_id):
            return False
        own = await bot.capabilities.require(Capability.GROUP_ROLE).member_role(target.target_id, bot.bot_id)
        if PermLevel.from_role(own) < PermLevel.ADMIN:
            return False
        if role is None and target.platform != "qq":
            # QQ 官方成员信息接口可能未开通；目标能否处罚交给平台接口判定。
            role = await bot.capabilities.require(Capability.GROUP_ROLE).member_role(target.target_id, user_id)
        if role is not None and PermLevel.from_role(role) != PermLevel.MEMBER:
            return False
        if not await self.authorizer.check_target("group_admin", target) or self.protected(target, user_id):
            return False
        self._online(bot, target)
        if penalty == "kick":
            await bot.capabilities.require(Capability.MEMBER_MODERATION).kick(target.target_id, user_id)
        elif penalty == "mute":
            await bot.capabilities.require(Capability.MEMBER_MODERATION).ban(target.target_id, user_id, duration)
        elif penalty != "recall":
            raise ValueError("未知自动群管理处罚")
        if message_id:
            await bot.capabilities.require(Capability.RECALL).delete_message(message_id)
        return True
