"""复读：超级管理员在群里说什么，Bot 就发什么。"""

from __future__ import annotations

from ...core import Event, Message, HandlerContext, MessageSegment
from .config import is_enabled
from .ui_schema import get_ui_schema
from ...core.plugin import PluginMetadata, on_message

__plugin_extensions__ = {"console.config": get_ui_schema}

__plugin_meta__ = PluginMetadata(
    name="复读",
    description="超级管理员在群聊发送消息时，Bot 原样复读。",
    usage="在控制台插件配置里打开「启用复读」后，超级管理员在群聊发送的消息会被 Bot 原样发出。",
)

repeat_message = on_message(
    name="repeat",
    display_name="复读",
    level="superuser",
    scene="group",
    priority=5,
    block=False,
)


def _reply_id(event: Event) -> str | None:
    """OneBot11 的引用在消息段里，QQ 只在 event.reply 上，两处都取。"""
    for segment in event.message.segments:
        if segment.type == "reply" and segment.data.get("message_id"):
            return str(segment.data["message_id"])
    if event.reply is not None and event.reply.message_id:
        return str(event.reply.message_id)
    return None


def echo_of(event: Event) -> Message | None:
    """保留文字、图片、@ 和引用回复；@全体与其他消息段不复读。"""
    content: list[MessageSegment] = []
    for segment in event.message.segments:
        if segment.type == "text":
            text = segment.text_value()
            if text:
                content.append(MessageSegment.text(text))
        elif segment.type == "mention":
            user_id = segment.data.get("user_id")
            if user_id is not None and str(user_id):
                content.append(MessageSegment.mention(str(user_id), str(segment.data.get("name") or "")))
        elif segment.type == "image":
            source = segment.data.get("url") or segment.data.get("file")
            if isinstance(source, bytes) or (isinstance(source, str) and source):
                content.append(MessageSegment.image(source))
    if not content:
        return None
    reply_id = _reply_id(event)
    if reply_id is not None:
        content.insert(0, MessageSegment.reply(reply_id))
    return Message(content)


@repeat_message.handle()
async def handle_repeat(context: HandlerContext) -> None:
    """开关打开时原样复读本条群消息；权限已由响应器限定为超级管理员。"""
    if not is_enabled():
        return
    echoed = echo_of(context.event)
    if echoed is not None:
        await context.send(echoed)
