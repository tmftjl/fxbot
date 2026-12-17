"""view_forward_message：展开合并转发消息。"""

from __future__ import annotations

import asyncio
from typing import Any

from fxbot.core.errors import ActionFailed

from .types import ToolError, ToolContext
from ...core import Capability, MessageSegment, UnsupportedCapability
from .runtime import ToolRuntime
from .registry import tool
from ...core.quote import (
    MAX_FORWARD_DEPTH,
    read_quote,
    local_quote,
    forward_nodes,
    find_local_quote,
    reply_message_id,
    forward_node_message,
)
from ..memory.repository import chat_repository

MAX_NODES = 100
MAX_CHARS = 4000


async def _root_segment(context: ToolContext, runtime: ToolRuntime, msg_id: str) -> MessageSegment:
    """只允许读取当前消息、当前引用或本会话已记录消息中的转发。"""
    bot, event = runtime.require_bot(), runtime.require_event()
    message = event.original_message or event.message
    if msg_id and msg_id != event.message_id:
        if msg_id == reply_message_id(event):
            resolution = await read_quote(bot, event)
            quote = resolution.quote
            if quote is None:
                if resolution.status in {"unsupported", "absent"} and Capability.FORWARD in bot.capabilities:
                    ids = await bot.capabilities.require(Capability.FORWARD).get_forward_ids(msg_id)
                    if ids:
                        return MessageSegment("forward", {"id": ids[0]})
                    raise ToolError("指定消息里没有合并转发。")
                raise ToolError("引用消息正文不可用。")
            message = quote.message
        else:
            if not context.session_id or await chat_repository.message_by_identity(context.session_id, msg_id) is None:
                raise ToolError("只能读取当前会话内已记录的消息。")
            item = None
            if Capability.LOCAL_QUOTES in bot.capabilities:
                item = await asyncio.to_thread(
                    find_local_quote,
                    bot.capabilities.require(Capability.LOCAL_QUOTES),
                    (event.platform, event.bot_id, event.target.kind, event.target.target_id),
                    msg_id,
                )
            if item is not None:
                message = local_quote(item).message
            elif Capability.FORWARD in bot.capabilities:
                ids = await bot.capabilities.require(Capability.FORWARD).get_forward_ids(msg_id)
                if ids:
                    return MessageSegment("forward", {"id": ids[0]})
                raise ToolError("指定消息里没有合并转发。")
            else:
                raise ToolError("本地没有转发正文，当前平台不支持查询。")
    for segment in message.segments:
        if segment.type == "forward":
            return segment
    raise ToolError("指定消息里没有合并转发。")


def _path(value: Any) -> list[int]:
    """校验嵌套转发路径。"""
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise ToolError("path 必须是由非负整数组成的数组。")
    if len(value) >= MAX_FORWARD_DEPTH:
        raise ToolError(f"合并转发最多读取 {MAX_FORWARD_DEPTH} 层。")
    steps: list[int] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int) or item < 0:
            raise ToolError("path 必须是由非负整数组成的数组。")
        steps.append(item)
    return steps


async def _nodes_at(runtime: ToolRuntime, root: MessageSegment, path: list[int]) -> list[dict[str, Any]]:
    """按 path 逐层展开，返回目标层的节点。"""
    bot = runtime.require_bot()
    nodes = await forward_nodes(bot, root)
    for depth, step in enumerate(path):
        if step >= len(nodes):
            raise ToolError(f"path 第 {depth + 1} 个序号 {step} 超出范围，当前层共 {len(nodes)} 条。")
        nested = [part for part in forward_node_message(nodes[step]).segments if part.type == "forward"]
        if not nested:
            raise ToolError(f"path 第 {depth + 1} 个序号指向的不是嵌套转发。")
        nodes = await forward_nodes(bot, nested[0])
    return [
        {
            **node,
            "text": forward_node_message(node).plain_text(),
            "forwards": [
                part.data.get("id") or "inline"
                for part in forward_node_message(node).segments
                if part.type == "forward"
            ],
        }
        for node in nodes[:MAX_NODES]
    ]


def _render(nodes: list[dict[str, Any]], path: list[int]) -> str:
    """按「昵称(ID)：正文」逐条列出，嵌套转发标注下一步 path。"""
    lines = [f"【合并转发消息：共 {len(nodes)} 条】"]
    used = 0
    for index, node in enumerate(nodes):
        if index >= MAX_NODES:
            lines.append(f"（超过 {MAX_NODES} 条，后面的消息未显示）")
            break
        name = str(node.get("name") or "未知用户")
        user_id = str(node.get("user_id") or "")
        who = f"{name}({user_id})" if user_id else name
        line = f"{index + 1}. {who}：{node.get('text') or '（空消息）'}"
        if node.get("forwards"):
            next_path = [*path, index]
            line += f"（含嵌套转发，用 path={next_path} 继续展开）"
        used += len(line)
        if used > MAX_CHARS:
            lines.append("（内容过长，已截断）")
            break
        lines.append(line)
    return "\n".join(lines)


@tool(
    name="view_forward_message",
    title="查看合并转发",
    description=(
        "读取合并转发消息的完整内容。消息里出现「[合并转发消息]」时用它展开；"
        "遇到嵌套转发时，按返回内容里的 path 再次调用继续展开。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "msg_id": {
                "type": "string",
                "description": "转发消息所在消息的 ID；省略时查看当前消息里的转发。",
            },
            "path": {
                "type": "array",
                "items": {"type": "integer", "minimum": 0},
                "description": "嵌套转发路径，使用上一次返回内容里的 path。",
            },
        },
    },
)
async def view_forward_message_tool(
    context: ToolContext,
    runtime: ToolRuntime,
    msg_id: str = "",
    path: Any = None,
) -> str:
    """展开转发的顶层节点，或按 path 展开嵌套层。"""
    steps = _path(path)
    try:
        root = await _root_segment(context, runtime, str(msg_id or "").strip())
        nodes = await _nodes_at(runtime, root, steps)
    except ToolError:
        raise
    except UnsupportedCapability:
        raise ToolError("当前平台不支持读取合并转发消息。")
    except (ActionFailed, TimeoutError, OSError):
        raise ToolError("读取合并转发消息失败，可能是转发已过期。")
    if not nodes:
        raise ToolError("这条合并转发里没有消息。")
    return _render(nodes, steps)
