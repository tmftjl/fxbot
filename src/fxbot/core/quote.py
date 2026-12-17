"""统一引用身份、本地历史读取、平台补查和合并转发展开。"""

from __future__ import annotations

import asyncio
from copy import deepcopy
from typing import Any, Literal
from dataclasses import replace, dataclass

import httpx
from loguru import logger

from .media import media_preview
from .types import Event, Message, BotClient, ReplyTarget, QuotedMessage, MessageSegment, UnsupportedCapability
from .errors import ActionFailed
from ..utils.cache import cache
from .capabilities import Capability, CapabilityKey, LocalQuoteReader

RESOURCE_ERRORS = (UnsupportedCapability, ActionFailed, TimeoutError, OSError, httpx.HTTPError)
_QUOTE_READ_ERRORS = (*RESOURCE_ERRORS, ValueError)
_UNAVAILABLE = "_fxbot_quote_unavailable"
_SCOPE = CapabilityKey[object]("quote_scope")
MAX_FORWARD_DEPTH = 3
MAX_FORWARD_NODES = 100
MAX_FORWARD_CHARS = 12000


@dataclass(frozen=True)
class QuoteResolution:
    status: Literal["found", "absent", "unsupported", "failed"]
    quote: QuotedMessage | None = None


def _scope(bot: BotClient) -> object:
    """不持有连接的实例令牌，缓存过期后也不会延长 Bot 生命周期。"""
    if _SCOPE not in bot.capabilities:
        bot.capabilities = bot.capabilities.provide(_SCOPE, object())
    return bot.capabilities.require(_SCOPE)


def mark_quote_failed(bot: BotClient, event: Event) -> None:
    """同一事件的辅助预取失败后，后续处理不重复请求。"""
    event.metadata.setdefault(_UNAVAILABLE, set()).add(_scope(bot))


def reply_message_id(event: Event) -> str | None:
    """规范引用身份优先；未提供时读取原始消息中的引用段。"""
    if event.reply is not None and event.reply.message_id:
        return event.reply.message_id
    for segment in (event.original_message or event.message).segments:
        if segment.type == "reply" and segment.data.get("message_id"):
            return str(segment.data["message_id"])
    return None


def reply_sender_id(event: Event) -> str | None:
    """只读取事件已确认的引用作者，不为身份判断查询正文。"""
    return event.reply.user_id if event.reply is not None else None


def find_local_quote(
    history: LocalQuoteReader, key: tuple[str, str, str, str], message_id: str = "", index: str = ""
) -> dict[str, Any] | None:
    """控制台与业务共用的精确查询；不按正文猜测消息身份。"""
    return history.find_reply(key, message_id, index)


def history_message(parts: list[dict[str, Any]]) -> Message:
    """把历史展示段还原为核心消息；媒体只接受历史保存的来源。"""
    segments = []
    for part in parts:
        kind = part["type"]
        data = {key: deepcopy(value) for key, value in part.items() if key != "type"}
        if kind in {"image", "video", "voice", "file"}:
            source = data.pop("src", "")
            if source.startswith("preview:"):
                preview = media_preview(source.removeprefix("preview:"))
                source = preview[0] if preview is not None else b""
            data["file"] = source
        elif kind == "forward":
            authors, users = data.get("authors", []), data.get("user_ids", [])
            if "items" in data:
                data["messages"] = [
                    {
                        "name": authors[i] if i < len(authors) else "",
                        "user_id": users[i] if i < len(users) else "",
                        "content": history_message(items),
                    }
                    for i, items in enumerate(data.pop("items")[:MAX_FORWARD_NODES])
                ]
        segments.append(MessageSegment(kind, data))
    return Message(segments)


def local_quote(item: dict[str, Any]) -> QuotedMessage:
    message = history_message(item.get("segments", []))
    if not message.segments and item.get("text"):
        message = Message.text(item["text"])
    return QuotedMessage(
        str(item.get("message_id") or ""),
        str(item.get("user_id") or "") or None,
        str(item.get("user_name") or ""),
        message,
    )


def forward_node_message(node: dict[str, Any]) -> Message:
    data = node.get("data", node)
    content = data.get("content", data.get("message"))
    if isinstance(content, Message):
        return deepcopy(content)
    if isinstance(content, str):
        return Message.text(content)
    parts = content if isinstance(content, list) else data.get("segments", [])
    if not parts:
        return Message.text(str(data.get("text") or ""))
    if all(isinstance(part, MessageSegment) for part in parts):
        return Message(deepcopy(parts))
    if any("data" not in part for part in parts):
        return history_message(parts)
    return Message([MessageSegment(part["type"], deepcopy(part["data"])) for part in parts])


async def forward_nodes(bot: BotClient, segment: MessageSegment) -> list[dict[str, Any]]:
    """读取内联转发或按转发 ID 查询；查询成功缓存 60 秒。"""
    data = segment.data
    if "messages" in data or "nodes" in data:
        return deepcopy(data.get("messages", data.get("nodes", [])))
    if data.get("content"):
        return [deepcopy(data)]
    forward_id = data.get("id")
    if not forward_id or Capability.FORWARD not in bot.capabilities:
        return []
    key = ("quote_forward", _scope(bot), str(forward_id))
    saved = cache.get(key)
    if saved is not None:
        return deepcopy(saved)
    nodes = await bot.capabilities.require(Capability.FORWARD).get_forward_messages(str(forward_id))
    if nodes:
        cache.set(key, deepcopy(nodes), ttl=60)
    return nodes


async def expand_quote(bot: BotClient, event: Event, quote: QuotedMessage) -> QuotedMessage:
    """按深度、节点总数和字数上限展开，保留外层消息 ID。"""
    remaining = MAX_FORWARD_NODES
    chars = MAX_FORWARD_CHARS
    seen: set[str] = set()

    async def expand(message: Message, depth: int) -> Message:
        nonlocal remaining, chars
        parts = []
        for segment in message.segments:
            if segment.type not in {"forward", "node"}:
                if depth and segment.type == "text":
                    text = segment.text_value()[:chars]
                    chars -= len(text)
                    segment = MessageSegment.text(text)
                parts.append(segment)
                continue
            forward_id = str(segment.data.get("id") or "")
            if depth >= MAX_FORWARD_DEPTH or remaining <= 0 or chars <= 0 or (forward_id and forward_id in seen):
                parts.append(MessageSegment.text("[合并转发：已达到展开限制]"))
                continue
            if forward_id:
                seen.add(forward_id)
            try:
                nodes = await forward_nodes(bot, segment)
            except _QUOTE_READ_ERRORS:
                logger.opt(exception=True).warning("[Quote] 合并转发读取失败：{}", forward_id)
                nodes = []
            expanded = []
            for node in nodes:
                if remaining <= 0 or chars <= 0:
                    break
                remaining -= 1
                raw = node.get("data", node)
                sender = raw.get("sender", {})
                expanded.append(
                    {
                        "name": str(raw.get("name") or raw.get("nickname") or sender.get("nickname") or ""),
                        "user_id": str(raw.get("user_id") or sender.get("user_id") or ""),
                        "content": await expand(forward_node_message(node), depth + 1),
                    }
                )
            parts.append(
                MessageSegment(
                    "forward",
                    {
                        **segment.data,
                        "messages": expanded,
                        "unavailable": not nodes,
                        "limited": len(expanded) < len(nodes) or chars <= 0,
                    },
                )
            )
        return Message(parts)

    return replace(quote, message=await expand(deepcopy(quote.message), 0))


async def read_quote(bot: BotClient, event: Event) -> QuoteResolution:
    """先读本地精确记录；未收录才调用平台，失败不换来源重试。"""
    if (bot.platform, bot.bot_id) != (event.platform, event.bot_id):
        raise ValueError("引用事件不属于当前 Bot")
    message_id = reply_message_id(event)
    if not message_id:
        return QuoteResolution("absent")
    scope = _scope(bot)
    if scope in event.metadata.get(_UNAVAILABLE, ()):
        return QuoteResolution("failed")
    index = str(event.metadata.get("qq_reply_index") or "")
    raw = event.metadata.get("qq_reply")
    element_index = str(raw.get("msg_idx") or "") if isinstance(raw, dict) else ""
    if Capability.LOCAL_QUOTES in bot.capabilities:
        history = bot.capabilities.require(Capability.LOCAL_QUOTES)
        item = await asyncio.to_thread(
            find_local_quote,
            history,
            (event.platform, event.bot_id, event.target.kind, event.target.target_id),
            message_id,
            element_index or index,
        )
        if item is not None:
            return QuoteResolution("found", await expand_quote(bot, event, local_quote(item)))
    if Capability.REPLY not in bot.capabilities:
        return QuoteResolution("unsupported")
    key = ("quote_reply", scope, event.target.key(), message_id, index)
    cached = cache.get(key)
    if cached is None:
        query_event = event if event.reply is not None else replace(event, reply=ReplyTarget(message_id))
        try:
            saved = await bot.capabilities.require(Capability.REPLY).get_reply(query_event)
        except _QUOTE_READ_ERRORS:
            logger.opt(exception=True).warning("[Quote] 引用消息读取失败：{}", message_id)
            mark_quote_failed(bot, event)
            return QuoteResolution("failed")
        if saved is None:
            return QuoteResolution("absent")
        if event.platform == "qq" and saved.message_id in {index, element_index}:
            saved = replace(saved, message_id="")
        if saved.message.segments:
            cache.set(key, deepcopy(saved), ttl=60)
    else:
        saved = cached
    return QuoteResolution("found", await expand_quote(bot, event, deepcopy(saved)))


async def resolve_quote(bot: BotClient, event: Event) -> QuotedMessage | None:
    return (await read_quote(bot, event)).quote


def quote_image_segments(quote: QuotedMessage) -> list[MessageSegment]:
    result = []

    def collect(message: Message) -> None:
        for part in message.segments:
            if part.type == "image":
                result.append(part)
            elif part.type == "forward":
                for node in part.data.get("messages", []):
                    collect(forward_node_message(node))

    collect(quote.message)
    return result


async def quoted_images(bot: BotClient, quote: QuotedMessage | None) -> list[str | bytes]:
    if quote is None or Capability.MEDIA not in bot.capabilities:
        return []
    result: list[str | bytes] = []
    for part in quote_image_segments(quote):
        try:
            source = await bot.capabilities.require(Capability.MEDIA).resolve_media(part)
        except RESOURCE_ERRORS:
            logger.opt(exception=True).warning("[Quote] 引用图片不可读取")
            continue
        if source and source not in result:
            result.append(source)
    return result


def quote_text(quote: QuotedMessage) -> str:
    def render(message: Message) -> str:
        parts = []
        for part in message.segments:
            if part.type == "text":
                parts.append(part.text_value())
            elif part.type == "forward":
                parts.append("\n[合并转发]\n")
                for node in part.data.get("messages", []):
                    who = node.get("name") or node.get("user_id") or "未知用户"
                    parts.append(f"{who}：{render(forward_node_message(node))}\n")
                if part.data.get("unavailable"):
                    parts.append("[合并转发正文不可用]")
                if part.data.get("limited"):
                    parts.append("[后续节点超过展开限制]")
            elif part.type == "markdown":
                parts.append(str(part.data.get("content") or ""))
        return "".join(parts)

    return render(quote.message)


def quote_snapshot(quote: QuotedMessage | None) -> dict[str, str] | None:
    if quote is None:
        return None
    return {
        "message_id": quote.message_id,
        "sender_id": quote.sender_id or "",
        "sender_name": " ".join(quote.sender_name.split())[:32],
        "text": " ".join(quote_text(quote).split())[:500],
    }


def quote_preview(snapshot: dict[str, str] | None) -> str:
    if not snapshot:
        return ""
    name = " ".join(str(snapshot.get("sender_name") or "").split())[:32]
    sender = " ".join(str(snapshot.get("sender_id") or "").split())[:128]
    who = f"{name}({sender})" if name and sender else name or sender or "来源未知"
    text = " ".join(str(snapshot.get("text") or "").split())[:500]
    return f"[引用 {who}] {text}".rstrip()


async def read_quote_snapshot(bot: BotClient, event: Event) -> dict[str, str] | None:
    return quote_snapshot(await resolve_quote(bot, event))
