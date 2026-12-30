"""QQ 官方回调事件到核心事件的确定性转换。"""

from __future__ import annotations

import re
import json
import base64
from copy import deepcopy
from typing import Any
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit

from yarl import URL
from loguru import logger
from pydantic import TypeAdapter

from ...core import Event, Message, ReplyTarget, SessionTarget, MessageSegment, strip_self_mentions
from .event_models import EVENT_CLASSES

_PATH_ROOT = URL("https://api.bot.qq.com")

MESSAGE_TYPES = {
    "C2C_MESSAGE_CREATE",
    "GROUP_AT_MESSAGE_CREATE",
    "GROUP_MESSAGE_CREATE",
    "AT_MESSAGE_CREATE",
    "MESSAGE_CREATE",
    "DIRECT_MESSAGE_CREATE",
}
NOTICE_TYPES = {
    "FRIEND_ADD": "friend_added",
    "FRIEND_DEL": "friend_removed",
    "C2C_MSG_REJECT": "private_messages_rejected",
    "C2C_MSG_RECEIVE": "private_messages_received",
    "GROUP_ADD_ROBOT": "bot_group_joined",
    "GROUP_DEL_ROBOT": "bot_group_left",
    "GROUP_MSG_REJECT": "group_messages_rejected",
    "GROUP_MSG_RECEIVE": "group_messages_received",
    "GROUP_MEMBER_ADD": "member_joined",
    "GROUP_MEMBER_REMOVE": "member_left",
    "GROUP_JOIN_REQUEST": "group_join_requested",
    "INTERACTION_CREATE": "interaction",
    "MESSAGE_AUDIT_PASS": "message_audit_passed",
    "MESSAGE_AUDIT_REJECT": "message_audit_rejected",
}


def _time(value: object) -> datetime:
    value = TypeAdapter(datetime).validate_python(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value


def _occurred_at(value: object) -> datetime:
    # QQ 消息和交互中的时间字段保留原始字符串；无法解析时核心事件使用接收时间。
    try:
        return _time(value)
    except ValueError:
        return datetime.now(timezone.utc)


def _notice(payload: dict, bot_id: str, raw_data: dict) -> Event:
    kind, data = payload["t"], payload.get("d")
    if not isinstance(data, dict):
        raise ValueError("QQ 通知必须包含 d 对象")
    if kind == "INTERACTION_CREATE":
        if type(data.get("chat_type")) is not int:
            raise ValueError("QQ 交互 chat_type 必须为整数")
        if data.get("chat_type") == 0:
            user = data["data"]["resolved"].get("user_id") or ""
            target = SessionTarget("qq", bot_id, "channel", data.get("channel_id") or "")
        elif data.get("chat_type") == 1:
            user = data.get("group_member_openid") or ""
            target = SessionTarget("qq", bot_id, "group", data.get("group_openid") or "")
        elif data.get("chat_type") == 2:
            user = data.get("user_openid") or ""
            target = SessionTarget("qq", bot_id, "private", user)
        else:
            user = ""
            target = SessionTarget("qq", bot_id, "guild", data.get("guild_id") or "")
        timestamp = data.get("timestamp")
        interaction_id = data.get("id")
        metadata: dict[str, Any] = {"interaction_id": interaction_id}
    elif kind.startswith("MESSAGE_AUDIT_"):
        if data.get("group_openid"):
            target = SessionTarget("qq", bot_id, "group", (data["group_openid"]))
            user = (data["user_openid"]) if data.get("user_openid") else bot_id
        elif data.get("user_openid"):
            user = data["user_openid"]
            target = SessionTarget("qq", bot_id, "private", user)
        else:
            user = ""
            target = SessionTarget("qq", bot_id, "channel", data.get("channel_id") or "")
        timestamp = data.get("audit_time")
        metadata = {"audit_id": (data.get("audit_id"))}
    elif kind.startswith("GROUP_"):
        user = (
            data.get("op_member_openid")
            if kind in {"GROUP_ADD_ROBOT", "GROUP_DEL_ROBOT", "GROUP_MSG_REJECT", "GROUP_MSG_RECEIVE"}
            else data.get("member_openid")
        )
        target = SessionTarget("qq", bot_id, "group", (data.get("group_openid")))
        timestamp = data.get("apply_at") if kind == "GROUP_JOIN_REQUEST" else data.get("timestamp")
        metadata = {}
        if kind == "GROUP_JOIN_REQUEST":
            metadata["join_request_id"] = data.get("join_request_id")
        if data.get("op_member_openid"):
            metadata["operator_id"] = data["op_member_openid"]
    else:
        user = data.get("openid")
        target = SessionTarget("qq", bot_id, "private", user)
        timestamp = data.get("timestamp")
        metadata = {}
    metadata.update(qq_event_type=kind, qq_data=deepcopy(raw_data))
    username = data.get("username") or ""
    if not isinstance(username, str):
        raise ValueError("QQ 通知用户名必须是字符串")
    return Event(
        (payload["id"]) if payload.get("id") is not None else None,
        None,
        NOTICE_TYPES[kind],
        "qq",
        bot_id,
        user,
        username,
        target,
        metadata=metadata,
        to_me=False,
        occurred_at=_occurred_at(timestamp),
    )


def api_path(*parts: str) -> str:
    """按官方 URL 路径拼接，不额外限制官方 ID 的内容。"""
    return _PATH_ROOT.joinpath(*parts).raw_path


def media_url(value) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("QQ 媒体地址缺失")
    return value if urlsplit(value).hostname else "https://" + value


def parse_message(data: dict, *, guild: bool = False) -> Message:
    content = data.get("content")
    if content is None:
        content = ""
    if not isinstance(content, str):
        raise ValueError("QQ 消息文本必须为字符串")
    segments = [MessageSegment("mention_all")] if guild and data.get("mention_everyone") else []
    content = re.sub(r"<qqbot-at-everyone\s/>", "", content.replace("@everyone", ""))
    offset = 0
    pattern = (
        r'<@!?(?P<at>\w+)>|<qqbot-at-user id="(?P<at_id>\w+)"\s/>'
        r'|<emoji:(?P<emoji>\w+)>'
        r'|<faceType=(?P<face_type>\d+),faceId="(?P<face_id>[^"]*)",ext="(?P<face_ext>[^"]*)">'
        r'|<#!?(?P<channel>\w+)>'
    )
    for match in re.finditer(pattern, content):
        if match.start() > offset:
            segments.append(MessageSegment.text(_unescape(content[offset : match.start()])))
        if match.group("at") or match.group("at_id"):
            user_id = match.group("at") or match.group("at_id")
            segments.append(
                MessageSegment("mention_all") if user_id == "all" else MessageSegment.mention(user_id)
            )
        elif match.group("emoji"):
            segments.append(MessageSegment("qq:emoji", {"id": match.group("emoji")}))
        elif match.group("face_type") is not None:
            face_type = match.group("face_type")
            text = _face_text(match.group("face_ext"))
            if text is not None:
                segments.append(MessageSegment.text(text))
            elif face_type != "6":
                # 极端情况下 ext 缺失：保留确定的 faceId，不用通用占位符。
                face_id = match.group("face_id")
                label = f"[表情:{face_id}]" if face_id else match.group(0)
                segments.append(MessageSegment.text(label))
        elif match.group("channel"):
            segments.append(MessageSegment("qq:mention_channel", {"channel_id": match.group("channel")}))
        offset = match.end()
    if offset < len(content):
        segments.append(MessageSegment.text(_unescape(content[offset:])))
    attachments = data.get("attachments")
    if attachments is None:
        attachments = []
    if not isinstance(attachments, list):
        raise ValueError("QQ attachments 必须为数组")
    for item in attachments:
        if not isinstance(item, dict):
            raise ValueError("QQ 媒体信息格式无效")
        if item.get("url") is None:
            continue
        url = media_url(item.get("url"))
        dimensions = {
            key: item[key] for key in ("width", "height")
            if type(item.get(key)) is int and item[key] > 0
        }
        if guild:
            segments.append(MessageSegment("image", {"file": url, "url": url, "name": "", **dimensions}))
            continue
        if not isinstance(item.get("content_type"), str):
            raise ValueError("QQ 媒体信息格式无效")
        mime = item["content_type"]
        kind = (
            "image"
            if mime.startswith("image/")
            else "voice"
            if mime.startswith("audio/")
            else "video"
            if mime.startswith("video/")
            else "file"
        )
        segments.append(MessageSegment(kind, {"file": url, "url": url, "name": item.get("filename", ""), **dimensions}))
    if guild:
        segments.extend(MessageSegment("qq:embed", item) for item in data.get("embeds") or [])
        if data.get("ark"):
            segments.append(MessageSegment("qq:ark", data["ark"]))
    return Message(segments)


def _unescape(value: str) -> str:
    return value.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


_CHAT_RECORD_NODE = re.compile(r"^=== 消息 \d+ ===\s*$")


def _record_signature(block: list[str]) -> str:
    """比较聊天记录块时忽略节点序号和附件 URL 中的临时 key。"""
    text = "\n".join(block[1:]).strip()
    return re.sub(r"URL:\S+", "URL:<url>", text)


def _dedupe_chat_record(content: str) -> str:
    """QQ 官方 102 偶尔把整段聊天记录写两遍；只折叠前后完全相同的两半。"""
    lines = content.splitlines()
    start = 0
    while start < len(lines) and not _CHAT_RECORD_NODE.match(lines[start].strip()):
        start += 1
    if start >= len(lines):
        return content
    header = lines[:start]
    blocks: list[list[str]] = []
    current: list[str] = []
    for line in lines[start:]:
        if _CHAT_RECORD_NODE.match(line.strip()):
            if current:
                blocks.append(current)
            current = [line]
        else:
            current.append(line)
    if current:
        blocks.append(current)
    if len(blocks) < 4 or len(blocks) % 2:
        return content
    half = len(blocks) // 2
    if [_record_signature(block) for block in blocks[:half]] != [
        _record_signature(block) for block in blocks[half:]
    ]:
        return content
    output = list(header)
    for index, block in enumerate(blocks[:half], 1):
        output.append(f"=== 消息 {index} ===")
        output.extend(block[1:])
    return "\n".join(output).rstrip() + "\n"


def _face_text(ext: str) -> str | None:
    """解析 QQ face 标记的 ext，取官方给出的精确展示文本。"""
    if not ext:
        return None
    try:
        data = json.loads(base64.b64decode(ext).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    text = data.get("text") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip():
        return None
    return _unescape(text)


def _ext_index(ext: list, name: str) -> str | None:
    """从 `message_scene.ext` 的 key=value 里取出消息索引。"""
    prefix = f"{name}="
    for value in ext:
        if isinstance(value, str) and value.startswith(prefix):
            index = value.removeprefix(prefix)
            if index:
                return index
    return None


def _quoted_element(elements: list, reference_index: str | None, current_index: str | None) -> dict | None:
    """挑出被引用的消息元素。

    线上事件里 `ref_msg_idx` 有两种形态：与 `msg_elements[].msg_idx` 相同的
    `REFIDX_...`，以及匹配不上的 `TMP_...`；后者连元素的 `msg_idx` 都可能缺失。
    按 QQ 官方约定，`message_type=103` 时 `msg_elements[0]` 就是被引用消息，所以
    精确索引匹配不上时退回唯一非本条元素，再退回首元素。
    """
    items = [element for element in elements if isinstance(element, dict)]
    if reference_index:
        for element in items:
            if element.get("msg_idx") is not None and str(element["msg_idx"]) == str(reference_index):
                return element
    candidates = [
        element
        for element in items
        if current_index is None
        or element.get("msg_idx") is None
        or str(element["msg_idx"]) != str(current_index)
    ]
    if len(candidates) == 1:
        return candidates[0]
    return items[0] if items else None


def _log_reply_shape(
    bot_id: str, event_type: str, data: dict, message: Message, reply: ReplyTarget | None
) -> None:
    """临时诊断：打印群消息的引用相关原始字段，确认线上引用形态后删除。"""
    scene = data.get("message_scene")
    ext = scene.get("ext") if isinstance(scene, dict) else None
    scene_log = scene
    if isinstance(scene, dict) and isinstance(ext, list):
        # auth_token 不外落，诊断只需要引用索引
        scene_log = {
            **scene,
            "ext": [
                "auth_token=***" if isinstance(item, str) and item.startswith("auth_token=") else item
                for item in ext
            ],
        }
    elements = data.get("msg_elements")
    mentions = data.get("mentions") or []
    quoteish = (
        data.get("message_reference") is not None
        or data.get("message_type") == 103
        or (isinstance(ext, list) and any(isinstance(item, str) and item.startswith("ref_msg_idx=") for item in ext))
        or bool(elements)
    )
    commandish = any(
        segment.type == "text" and segment.text_value().lstrip().startswith(("ww", "#", "＃", "/"))
        for segment in message.segments
    )
    if not quoteish and not (mentions and commandish):
        return
    def sanitize(value, depth: int = 0):
        """诊断只保留字段形态；凭证打码，长字符串截断。"""
        if depth > 8:
            return "..."
        if isinstance(value, str):
            if value.startswith("auth_token="):
                return "auth_token=***"
            return value if len(value) <= 300 else f"{value[:300]}...({len(value)})"
        if isinstance(value, dict):
            return {
                key: "***" if "token" in str(key).lower() else sanitize(item, depth + 1)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [sanitize(item, depth + 1) for item in value]
        return value

    mention_shapes = [
        {"id": item.get("id"), "scope": item.get("scope"), "is_you": item.get("is_you")}
        for item in mentions
        if isinstance(item, dict)
    ]

    def ext_value(name: str) -> str | None:
        prefix = f"{name}="
        for item in ext if isinstance(ext, list) else ():
            if isinstance(item, str) and item.startswith(prefix):
                return item[len(prefix):]
        return None

    logger.info(
        "[QQ] 引用诊断 bot={} event={} message_id={} type={} keys={} reference={} msg_idx={} "
        "ref_msg_idx={} scene={} elements={} mentions={} segments={} reply={}",
        bot_id,
        event_type,
        data.get("id"),
        data.get("message_type"),
        sorted(data),
        data.get("message_reference"),
        ext_value("msg_idx"),
        ext_value("ref_msg_idx"),
        scene_log,
        sanitize(elements),
        mention_shapes,
        [(segment.type, segment.text_value()[:40]) for segment in message.segments],
        None if reply is None else {
            "message_id": reply.message_id,
            "user_id": reply.user_id,
            "user_name": reply.user_name,
        },
    )
    logger.info("[QQ] 引用诊断原始数据 bot={} event={} data={}", bot_id, event_type, sanitize(data))


def parse_event(payload: dict, *, bot_id: str, bot_user_id: str = "", bot_username: str | None = None) -> Event:
    if not isinstance(payload, dict) or payload.get("op") != 0 or type(payload.get("op")) is not int:
        raise ValueError("QQ 事件必须为 Dispatch 帧")
    event_type, data = payload.get("t"), payload.get("d")
    raw_data = deepcopy(data)
    if event_type in EVENT_CLASSES:
        model = EVENT_CLASSES[event_type].model_validate(
            {"event_id": payload.get("id"), **(data if isinstance(data, dict) else {})}
        )
        data = model.model_dump(exclude_none=True)
        payload = {**payload, "d": data}
    if event_type in NOTICE_TYPES:
        return _notice(payload, bot_id, raw_data)
    if event_type not in MESSAGE_TYPES:
        data = data if isinstance(data, dict) else {}
        message = data.get("message") or {}
        user = data.get("user_id") or data.get("author_id") or data.get("op_user_id") or ""
        channel = data.get("channel_id") or message.get("channel_id")
        guild = data.get("guild_id") or message.get("guild_id") or ""
        return Event(
            payload.get("id"),
            None,
            event_type.lower(),
            "qq",
            bot_id,
            user,
            "",
            SessionTarget("qq", bot_id, "channel" if channel else "guild", channel or guild),
            metadata={"qq_event_type": event_type, "qq_data": raw_data if isinstance(raw_data, dict) else {}},
        )
    if not isinstance(data, dict) or not isinstance(data.get("author"), dict):
        raise ValueError("QQ 消息缺少 author")
    author = data["author"]
    if event_type == "C2C_MESSAGE_CREATE":
        user = author.get("user_openid")
        target = SessionTarget("qq", bot_id, "private", user)
    elif event_type in {"GROUP_AT_MESSAGE_CREATE", "GROUP_MESSAGE_CREATE"}:
        user = author.get("member_openid")
        target = SessionTarget("qq", bot_id, "group", (data.get("group_openid")))
    else:
        user = author.get("id")
        channel, guild = (data.get("channel_id")), (data.get("guild_id"))
        target = (
            SessionTarget("qq", bot_id, "private", f"dms/{quote(guild, safe='')}/{quote(user, safe='')}")
            if event_type == "DIRECT_MESSAGE_CREATE"
            else SessionTarget("qq", bot_id, "channel", channel)
        )
    message_id = data.get("id")
    timestamp = data.get("timestamp")
    occurred_at = _occurred_at(timestamp)
    guild_message = target.kind == "channel" or event_type == "DIRECT_MESSAGE_CREATE"
    if data.get("message_type") == 102 and isinstance(data.get("content"), str):
        data = {**data, "content": _dedupe_chat_record(data["content"])}
    message = parse_message(data, guild=guild_message)
    if event_type.startswith("GROUP_") and message.segments and message.segments[0].type == "text":
        message.segments[0].data["text"] = message.segments[0].text_value().lstrip()
    mentions = data.get("mentions") or []
    if target.kind == "group":
        users = {entry["id"]: entry for entry in mentions if entry["scope"] == "single"}
        if not message.mentions():
            for mention in users.values():
                part = MessageSegment.mention(mention["id"], mention["username"])
                part.data["is_bot"] = mention["is_you"]
                if mention["is_you"]:
                    message.segments.insert(0, part)
                else:
                    message.segments.append(part)
        else:
            for part in message.segments:
                if part.type == "mention" and (mention := users.get(part.data["user_id"])):
                    part.data.update(name=mention["username"], is_bot=mention["is_you"])
    to_me = event_type in {
        "C2C_MESSAGE_CREATE",
        "GROUP_AT_MESSAGE_CREATE",
        "AT_MESSAGE_CREATE",
        "DIRECT_MESSAGE_CREATE",
    }
    if guild_message and bot_user_id:
        to_me = to_me or any(mention["id"] == bot_user_id for mention in mentions)
    role = author.get("member_role")
    if role is not None and role not in {"member", "admin", "owner"}:
        raise ValueError("QQ 群成员角色无效")
    metadata = {"qq_event_type": event_type, "qq_data": raw_data}
    if data.get("message_type") is not None:
        metadata["qq_message_type"] = data["message_type"]
    if target.kind == "group" and role is not None:
        metadata["sender_role"] = role
    if event_type in {"AT_MESSAGE_CREATE", "MESSAGE_CREATE", "DIRECT_MESSAGE_CREATE"}:
        metadata.update(guild_id=guild, channel_id=channel)
    reference = data.get("message_reference")
    reply = None
    quoted = None
    if reference is not None:
        if not isinstance(reference, dict):
            raise ValueError("QQ 引用信息无效")
        reply = ReplyTarget((reference.get("message_id")))
    scene = data.get("message_scene") or {}
    ext = scene.get("ext") if isinstance(scene, dict) else None
    if ext is not None and not isinstance(ext, list):
        raise ValueError("QQ 引用消息结构无效")
    ext = ext or []
    reference_index = _ext_index(ext, "ref_msg_idx")
    if reference_index is not None:
        metadata["qq_reply_index"] = reference_index
    if data.get("message_type") == 103:
        elements = data.get("msg_elements") or []
        if not isinstance(elements, list):
            raise ValueError("QQ 引用消息结构无效")
        current_index = _ext_index(ext, "msg_idx")
        if current_index is None and data.get("msg_idx") is not None:
            current_index = str(data["msg_idx"])
        quoted = _quoted_element(elements, reference_index, current_index)
        if quoted is not None:
            quoted_index = str(quoted["msg_idx"]) if quoted.get("msg_idx") is not None else reference_index
            metadata["qq_reply"] = deepcopy(quoted)
            reply_author = quoted.get("author") or {}
            author_key = "member_openid" if target.kind == "group" else "user_openid"
            reply = ReplyTarget(
                quoted_index or "",
                (reply_author[author_key]) if reply_author.get(author_key) else None,
                reply_author.get("username") or "",
            )
            if reply_author.get("bot") and reply_author.get("username") == bot_username:
                to_me = True
            if target.kind == "group":
                index = 0
                while (
                    index < len(message.segments)
                    and message.segments[index].type == "text"
                    and not message.segments[index].text_value().strip()
                ):
                    index += 1
                if index < len(message.segments) and message.segments[index].type == "mention":
                    mentioned = message.segments[index].data["user_id"]
                    authors = {
                        value for key in ("id", "member_openid", "user_openid") if (value := reply_author.get(key))
                    }
                    known_mentions = {entry.get("id") for entry in mentions if entry.get("scope") == "single"}
                    if mentioned in (authors if authors else known_mentions):
                        if message.segments[index].data.get("is_bot"):
                            to_me = True
                        del message.segments[: index + 1]
                        if message.segments and message.segments[0].type == "text":
                            message.segments[0].data["text"] = message.segments[0].text_value().lstrip()
        elif reference_index is not None and reply is None:
            # QQ 可能只给引用索引，不回传 msg_elements；缓存仍能补出原文。
            reply = ReplyTarget(reference_index)
    elif reference_index is not None and reply is None:
        # 非 103 事件（如全量群消息）也可能带 ref_msg_idx，但没有内联原文；
        # 先记下索引，由历史库按 msg_idx 补全。
        reply = ReplyTarget(reference_index)
    if target.kind == "group":
        _log_reply_shape(bot_id, event_type, data, message, reply)
    if target.kind == "group" and event_type != "GROUP_AT_MESSAGE_CREATE":
        for part in message.segments:
            if part.type == "mention" and part.data.get("is_bot"):
                part.data["user_id"] = bot_user_id or bot_id
    original = deepcopy(message)
    if event_type == "GROUP_AT_MESSAGE_CREATE":
        # GROUP_AT_MESSAGE_CREATE 本身即“@机器人”，QQ 只给机器人 openid。
        # 标记 is_bot，让下游（如 gscore）统一换成 bot_id，否则会被当成 @ 了别人。
        self_mention = MessageSegment.mention(bot_user_id or bot_id, bot_username or "")
        self_mention.data["is_bot"] = True
        original.segments.insert(0, self_mention)
    else:

        def at_me(part):
            return part.type == "mention" and part.data["user_id"] == (bot_user_id or bot_id)

        if message.segments and at_me(message.segments[0]):
            to_me = True
            message.segments.pop(0)
            if message.segments and message.segments[0].type == "text":
                message.segments[0].data["text"] = message.segments[0].text_value().lstrip()
                if not message.segments[0].text_value():
                    message.segments.pop(0)
        elif message.segments:
            index = -1
            if (
                message.segments[-1].type == "text"
                and not message.segments[-1].text_value().strip()
                and len(message.segments) > 1
            ):
                index = -2
            if at_me(message.segments[index]):
                to_me = True
                del message.segments[index:]
    # 插件不感知 @ 机器人自身：消息与原始副本都移除自 @，to_me 已在上方计算。
    bot_ids = {str(bot_id)}
    if bot_user_id:
        bot_ids.add(str(bot_user_id))
    strip_self_mentions(message, bot_ids, bot_flag="is_bot")
    strip_self_mentions(original, bot_ids, bot_flag="is_bot")
    if not message.segments:
        message.segments.append(MessageSegment.text(""))
    event_id = payload.get("id")
    username = author.get("username") or ""
    if not isinstance(username, str):
        raise ValueError("QQ 用户名必须为字符串")
    return Event(
        event_id,
        message_id,
        "message",
        "qq",
        bot_id,
        user,
        username,
        target,
        message,
        reply,
        metadata,
        to_me,
        original,
        occurred_at,
    )
