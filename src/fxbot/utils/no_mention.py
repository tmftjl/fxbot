"""QQ 官方群免@引导按钮：构造键盘、发送按钮并处理点击回调。"""

from __future__ import annotations

import io
from typing import Any
from pathlib import Path

import httpx
from PIL import Image, UnidentifiedImageError
from loguru import logger

from ..core import Capability, UnsupportedCapability
from ..core.types import Event, Message, MessageSegment
from ..core.errors import ActionFailed
from ..core.router import HandlerContext

GUIDE_FILE = Path(__file__).resolve().parent.parent / "resources" / "no_mention_guide.png"
BUTTON_DATA = "no_mention:hint"
COMMAND_HINT = "#开启免@"
HINT = "如需不@回复，点击机器人头像–>点击右上角设置–>打开图片上的获取全部消息（群主才可以设置）"
MENU_TEXT = "免@回复"
_ALL_SETTINGS = {"all", "only_mention", "mention_and_context"}

_GUIDE: bytes | None = None


def _guide() -> bytes | None:
    """读取免@设置引导图；缺失时返回 None。"""
    global _GUIDE
    if _GUIDE is None:
        try:
            _GUIDE = GUIDE_FILE.read_bytes()
        except OSError:
            logger.opt(exception=True).debug("[NoMention] 引导图读取失败")
            _GUIDE = b""
    return _GUIDE or None


def _keyboard() -> dict[str, Any]:
    """QQ 官方群指令按钮：点击后在输入框填入 @机器人 + 开启免@ 命令。"""
    return {
        "content": {
            "rows": [
                {
                    "buttons": [
                        {
                            "id": "no_mention.hint",
                            "render_data": {"label": "开启免@", "visited_label": "开启免@", "style": 0},
                            "action": {
                                "type": 2,
                                "permission": {"type": 2},
                                "data": COMMAND_HINT,
                                "enter": True,
                                "reply": False,
                                "unsupport_tips": "当前客户端不支持此按钮",
                            },
                        }
                    ]
                }
            ]
        }
    }


async def group_receives_all_messages(bot: Any, group_id: str) -> bool | None:
    """查询群是否已开启获取全部消息；平台不支持或失败时返回 None。"""
    if Capability.GROUP_MESSAGE_SETTING not in bot.capabilities:
        return None
    try:
        setting = await bot.capabilities.require(Capability.GROUP_MESSAGE_SETTING).group_recv_msg_setting(group_id)
    except (ActionFailed, UnsupportedCapability, TimeoutError, OSError, httpx.HTTPError):
        logger.opt(exception=True).debug("[NoMention] 群消息接收范围查询失败")
        return None
    if setting not in _ALL_SETTINGS:
        return None
    return setting == "all"


async def _send_button_message(bot: Any, event: Event) -> None:
    menu = Message(
        [
            MessageSegment("qq:markdown", {"content": MENU_TEXT}),
            MessageSegment("qq:keyboard", _keyboard()),
        ]
    )
    try:
        await bot.send(event.target, menu)
    except ActionFailed:
        logger.opt(exception=True).warning("[NoMention] 免@按钮发送失败")


async def send_no_mention_button(bot: Any, event: Event) -> None:
    """QQ 官方群回复后再补一条带「开启免@」按钮的键盘消息；已开启免@时不发。"""
    if bot.platform != "qq" or event.target.kind != "group":
        return
    if await group_receives_all_messages(bot, event.target.target_id) is True:
        return
    await _send_button_message(bot, event)


def _image_markdown(image: bytes, url: str) -> str:
    """生成 QQ Markdown 内嵌图片语法。"""
    try:
        with Image.open(io.BytesIO(image)) as probe:
            width, height = probe.size
    except (OSError, UnidentifiedImageError):
        return f"![img]({url})"
    if width <= 0 or height <= 0:
        return f"![img]({url})"
    return f"![img #{width}px #{height}px]({url})"


async def _try_send_combined(bot: Any, event: Event, image: bytes, text: str) -> bool:
    """上传素材图并发送单条 Markdown(文字+图片+按钮)；发送后立即删除素材释放配额。"""
    if Capability.MEDIA_MATERIAL not in bot.capabilities:
        return False
    provider = bot.capabilities.require(Capability.MEDIA_MATERIAL)
    image_id: str | None = None
    try:
        image_id, url = await provider.upload_media_image(image)
        content = _image_markdown(image, url)
        if text.strip():
            content = f"{text.rstrip()}\n{content}"
        menu = Message(
            [
                MessageSegment("qq:markdown", {"content": content}),
                MessageSegment("qq:keyboard", _keyboard()),
            ]
        )
        await bot.send(event.target, menu)
        return True
    except Exception:
        logger.opt(exception=True).warning("[NoMention] Markdown 图文按钮发送失败，回退分条发送")
        return False
    finally:
        if image_id:
            try:
                await provider.delete_media_image(image_id)
            except Exception:
                logger.opt(exception=True).debug("[NoMention] 贴图素材清理失败")


async def send_image_with_no_mention_button(bot: Any, event: Event, image: bytes, text: str = "") -> None:
    """发送图片；QQ 官方群优先合并成带「开启免@」按钮的单条图文，失败则回退为图片+按钮。"""
    segments = ([MessageSegment.text(text)] if text else []) + [MessageSegment.image(image)]
    if bot.platform == "qq" and event.target.kind == "group":
        if await group_receives_all_messages(bot, event.target.target_id) is not True:
            if await _try_send_combined(bot, event, image, text):
                return
            await bot.send(event.target, Message(segments))
            await _send_button_message(bot, event)
            return
    await bot.send(event.target, Message(segments))


def button_data(event: Event) -> str | None:
    """从 QQ 交互事件中取出回调按钮的 data。"""
    if event.event_type != "interaction" or event.metadata.get("qq_event_type") != "INTERACTION_CREATE":
        return None
    raw = event.metadata.get("qq_data")
    if not isinstance(raw, dict) or not isinstance(raw.get("data"), dict):
        return None
    resolved = raw["data"].get("resolved")
    if not isinstance(resolved, dict):
        return None
    value = resolved.get("button_data")
    return value if isinstance(value, str) else None


async def has_no_mention_button(context: HandlerContext) -> bool:
    return button_data(context.event) == BUTTON_DATA


async def _ack_interaction(context: HandlerContext) -> None:
    """回调按钮需在 3 秒内确认，失败只记日志，不影响实际回复。"""
    interaction_id = context.event.metadata.get("interaction_id")
    if not isinstance(interaction_id, str) or not interaction_id:
        return
    from ..platforms.qq import QQ_API

    if QQ_API not in context.bot.capabilities:
        return
    try:
        await context.bot.capabilities.require(QQ_API).put_interaction(interaction_id=interaction_id, code=0)
    except (ActionFailed, TimeoutError, OSError, httpx.HTTPError):
        logger.opt(exception=True).warning("[NoMention] 免@按钮回调确认失败")


async def reply_no_mention_command(context: HandlerContext) -> None:
    """指令按钮触发：已开启免@时不再提示，否则回复提示文字和设置截图。"""
    if await group_receives_all_messages(context.bot, context.event.target.target_id) is True:
        await context.finish()
    segments = [MessageSegment.text(HINT)]
    guide = _guide()
    if guide:
        segments.append(MessageSegment.image(guide))
    await context.finish(Message(segments))


async def reply_no_mention(context: HandlerContext) -> None:
    """兼容旧消息上的回调按钮：确认点击后按当前状态回复提示。"""
    await _ack_interaction(context)
    await reply_no_mention_command(context)
