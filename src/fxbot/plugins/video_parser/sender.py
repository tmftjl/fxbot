"""解析媒体优先以合并转发发送；平台不支持时降级为逐条发送。"""

from __future__ import annotations

from pathlib import Path

from loguru import logger

from . import state
from .types import VideoResult
from ...core import Message, HandlerContext, MessageSegment
from .config import cfg_general
from ...utils.tz import as_shanghai
from ...core.errors import ActionFailed
from ...core.capabilities import Capability

# QQ 官方媒体上传配额错误；用户看不到日志，必须回一条可读的原因。
QUOTA_HINTS = {
    40093002: "QQ 今日可发送的文件容量已用完，请明天再试或换更小的文件。",
    40093003: "QQ 群文件已满，请群管理员清理群文件后再试。",
}


BUTTON_DISABLE = "video_parser:disable"
BUTTON_NO_UPLOAD = "video_parser:no_upload"
BUTTON_UPLOAD = "video_parser:upload"
COMMAND_DISABLE = "#关闭解析"
COMMAND_NO_UPLOAD = "#禁止上传群文件"
COMMAND_UPLOAD = "#开启上传群文件"
# QQ 官方群视频软上限：超过后会自动降级为群文件上传。
GROUP_FILE_SOFT_LIMIT = 30 * 1024 * 1024


def _summary(result: VideoResult) -> str:
    lines = [f"{result.platform} | {result.display_title}"]
    if result.author_name:
        lines.append(f"作者：{result.author_name}")
    if result.published_at:
        lines.append(f"发布时间：{as_shanghai(result.published_at):%Y-%m-%d %H:%M}")
    if result.duration:
        lines.append(f"时长：{int(result.duration)} 秒")
    lines.extend(result.extra_lines)
    return "\n".join(lines)


def _button(button_id: str, label: str, visited_label: str, command: str) -> dict[str, object]:
    return {
        "id": button_id,
        "render_data": {"label": label, "visited_label": visited_label, "style": 0},
        "action": {
            # type=2 为指令按钮：点击后在输入框填入 @机器人 + 指令，不产生 INTERACTION_CREATE。
            "type": 2,
            # permission.type=1 只允许群主/管理员点击，身份由平台判断；代码侧仍由命令权限校验。
            "permission": {"type": 1},
            "data": command,
            "enter": True,
            "reply": False,
            "unsupport_tips": "当前客户端不支持此按钮",
        },
    }


def _summary_message(context: HandlerContext, result: VideoResult, *, large_video: bool) -> Message:
    """QQ 官方群聊用 markdown+键盘承载摘要，平台不支持时由调用方降级。"""
    text = _summary(result)
    if context.bot.platform != "qq" or context.event.target.kind != "group":
        return Message.text(text)
    buttons = [_button("video_parser.disable", "关闭解析", "已关闭", COMMAND_DISABLE)]
    if large_video:
        if state.is_upload_enabled(context.event.target):
            buttons.append(_button("video_parser.no_upload", "禁止上传群文件", "已禁止", COMMAND_NO_UPLOAD))
            text = (
                f"{text}\n\n提示：视频超过 30MB 会以群文件形式上传，"
                "不想占用群文件可点下方「禁止上传群文件」。"
            )
        else:
            buttons.append(_button("video_parser.upload", "开启上传群文件", "已开启", COMMAND_UPLOAD))
            text = (
                f"{text}\n\n提示：本群已禁止上传群文件，超过 30MB 的视频只发送摘要，"
                "点下方「开启上传群文件」可恢复。"
            )
    keyboard = {"content": {"rows": [{"buttons": buttons}]}}
    return Message([MessageSegment("qq:markdown", {"content": text}), MessageSegment("qq:keyboard", keyboard)])


def _quota_hint(exc: ActionFailed) -> str | None:
    """只认平台明确的配额错误码，其他失败照常抛出。"""
    code = getattr(exc, "code", None)
    if isinstance(code, bool) or not isinstance(code, int):
        return None
    return QUOTA_HINTS.get(code)


def _fallback_text(result: VideoResult, hint: str) -> str:
    lines = [f"媒体发送失败：{hint}"]
    if result.source_url:
        lines.append(f"原内容：{result.source_url}")
    return "\n".join(lines)


async def _deliver(context: HandlerContext, messages: list[Message], *, result: VideoResult | None = None) -> None:
    """能合并转发就合并，否则按原顺序逐条发送；配额不足时回一条原因而不是静默失败。"""
    if Capability.FORWARD_SEND in context.bot.capabilities:
        await context.bot.capabilities.require(Capability.FORWARD_SEND).send_forward(context.event.target, messages)
        return
    hinted = False
    for message in messages:
        try:
            await context.send(message)
        except ActionFailed as exc:
            hint = _quota_hint(exc) if result is not None else None
            if hint is None:
                raise
            logger.opt(exception=True).warning("视频解析媒体发送受配额限制: {}", exc)
            if hinted:
                continue
            hinted = True
            try:
                await context.send(Message.text(_fallback_text(result, hint)))
            except ActionFailed:
                logger.opt(exception=True).debug("视频解析配额提示发送失败")


def _video_segment(context: HandlerContext, video_path: Path) -> MessageSegment:
    """与原版一致：本地路径交给平台读取；开启 base64 时内联字节。"""
    if cfg_general()["use_base64"]:
        data: dict[str, object] = {"file": video_path.read_bytes()}
        if context.bot.platform == "qq":
            # QQ 官方按文件名识别富媒体类型，字节内联时需要显式带上文件名。
            data["name"] = video_path.name
        return MessageSegment("video", data)
    if context.bot.platform == "qq":
        return MessageSegment("video", {"file": video_path})
    return MessageSegment("video", {"file": video_path.resolve().as_uri()})


async def send_media_result(
    context: HandlerContext,
    result: VideoResult,
    *,
    video_path: Path | None = None,
    image_paths: list[Path] | None = None,
    audio_path: Path | None = None,
    large_video: bool | None = None,
) -> None:
    """按摘要、封面、视频、图片、音频的顺序发送解析结果。"""
    if large_video is None:
        large_video = video_path is not None and video_path.stat().st_size > GROUP_FILE_SOFT_LIMIT
    media: list[Message] = []
    if result.cover_url and cfg_general()["send_cover"]:
        media.append(Message([MessageSegment.image(result.cover_url)]))
    if video_path is not None:
        media.append(Message([_video_segment(context, video_path)]))
    media.extend(Message([MessageSegment.image(path.read_bytes())]) for path in image_paths or [])
    if audio_path is not None:
        media.append(Message([MessageSegment.voice(audio_path.read_bytes())]))
    summary = _summary_message(context, result, large_video=large_video)
    if context.bot.platform == "qq" and context.event.target.kind == "group":
        # 先单独发摘要，携带按钮的 markdown 消息失败时退回纯文本，解析结果照常发送。
        try:
            await context.send(summary)
        except ActionFailed:
            logger.opt(exception=True).warning("视频解析摘要按钮发送失败，改为纯文本")
            await context.send(Message.text(_summary(result)))
        await _deliver(context, media, result=result)
        return
    await _deliver(context, [summary, *media], result=result)


async def send_video_result(context: HandlerContext, result: VideoResult, video_path: Path) -> None:
    await send_media_result(context, result, video_path=video_path)


async def send_image_result(context: HandlerContext, result: VideoResult, image_paths: list[Path]) -> None:
    await send_media_result(context, result, image_paths=image_paths)
