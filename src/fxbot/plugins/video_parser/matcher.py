"""视频解析的原生路由和完整请求生命周期。"""

from __future__ import annotations

import json
import asyncio
from pathlib import Path

import httpx
from loguru import logger

from fxbot.core.errors import ActionFailed

from . import state, config
from ...core import Event, Message, Capability, HandlerContext, MessageSegment
from .sender import (
    BUTTON_UPLOAD,
    BUTTON_DISABLE,
    BUTTON_NO_UPLOAD,
    GROUP_FILE_SOFT_LIMIT,
    send_media_result,
)
from .parsers import ParseError, find_url, parse_url, can_parse_url
from .downloader import (
    DownloadError,
    download_file,
    download_video,
    download_images,
    create_download_dir,
    cleanup_download_dir,
)
from ...core.plugin import on_event, on_regex, on_message
from ...core.application import Application
from ...permission.authorization import Authorizer

BUTTON_ACTIONS = {BUTTON_DISABLE: "disable", BUTTON_NO_UPLOAD: "no_upload", BUTTON_UPLOAD: "upload"}


def button_action(event: Event) -> str | None:
    """从 QQ 交互事件中取出本插件按钮对应的动作。"""
    if event.event_type != "interaction" or event.metadata.get("qq_event_type") != "INTERACTION_CREATE":
        return None
    raw = event.metadata.get("qq_data")
    if not isinstance(raw, dict) or not isinstance(raw.get("data"), dict):
        return None
    resolved = raw["data"].get("resolved")
    if not isinstance(resolved, dict):
        return None
    value = resolved.get("button_data")
    return BUTTON_ACTIONS.get(value) if isinstance(value, str) else None


async def _ack_interaction(context: HandlerContext) -> None:
    """回调按钮需在 3 秒内确认，失败只记日志，不影响实际处理。"""
    interaction_id = context.event.metadata.get("interaction_id")
    if not isinstance(interaction_id, str) or not interaction_id:
        return
    from ...platforms.qq import QQ_API

    if QQ_API not in context.bot.capabilities:
        return
    try:
        await context.bot.capabilities.require(QQ_API).put_interaction(interaction_id=interaction_id, code=0)
    except (ActionFailed, TimeoutError, OSError, httpx.HTTPError):
        logger.opt(exception=True).warning("视频解析按钮回调确认失败")


def find_event_url(event: Event) -> str | None:
    for segment in (event.original_message or event.message).segments:
        if segment.type != "onebot11:json":
            continue
        raw = segment.data.get("data")
        if not isinstance(raw, str):
            continue
        try:
            card = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(card, dict) or not isinstance(card.get("meta"), dict):
            continue
        for key, field in (("detail_1", "qqdocurl"), ("news", "jumpUrl"), ("music", "jumpUrl")):
            value = card["meta"].get(key)
            if isinstance(value, dict) and isinstance(value.get(field), str) and can_parse_url(value[field]):
                return value[field]
    return find_url(event.message.plain_text())


class VideoParser:
    def __init__(self, application: Application, authorizer: Authorizer) -> None:
        self.application = application
        self.authorizer = authorizer
        self.login_lock = asyncio.Lock()
        self.downloads = set()

    def match(self, event: Event) -> str | None:
        if not event.is_message or not config.is_global_enabled():
            return None
        url = find_event_url(event)
        if not url or not can_parse_url(url) or not state.is_group_enabled(event.target):
            return None
        return url

    async def parse(self, context: HandlerContext) -> None:
        processing = await context.send("正在解析媒体，请稍候...")
        directory = create_download_dir()
        self.downloads.add(directory)
        try:
            result = await parse_url(context.arguments, workdir=directory)
            if not self.application.is_registered(context.bot) or not await self.authorizer.check(
                "video_parser:parse", context.event
            ):
                return
            video_path = None
            image_paths: list[Path] = []
            audio_path = None
            if result.local_video_path is not None:
                # 直播录制等解析阶段已生成的文件不再走下载器。
                if Capability.VIDEO in context.bot.capabilities:
                    video_path = result.local_video_path
                else:
                    result.extra_lines.append("当前平台不支持发送视频，仅发送直播间信息")
            elif result.video_url:
                if Capability.VIDEO not in context.bot.capabilities:
                    await context.finish("当前平台不支持视频发送")
                video_path = await download_video(result, directory=directory)
            elif result.audio_url:
                audio_path = await download_file(
                    result.audio_url,
                    suffix=".mp3",
                    headers=result.headers,
                    directory=directory,
                    backup_urls=result.audio_backup_urls,
                )
            if result.image_urls:
                image_paths = await download_images(result, directory=directory)
            large_video = video_path is not None and video_path.stat().st_size > GROUP_FILE_SOFT_LIMIT
            if large_video and not state.is_upload_enabled(context.event.target):
                logger.info("本群禁止上传群文件，超过 30MB 的视频只发送摘要")
                video_path = None
            if (
                video_path is None
                and audio_path is None
                and not image_paths
                and not result.text
                and not result.video_url
                and result.local_video_path is None
                and not result.extra_lines
            ):
                raise ParseError("解析结果没有可发送媒体")
            if not self.application.is_registered(context.bot) or not await self.authorizer.check(
                "video_parser:parse", context.event
            ):
                return
            await send_media_result(
                context,
                result,
                video_path=video_path,
                image_paths=image_paths,
                audio_path=audio_path,
                large_video=large_video,
            )
            message_id = processing.get("message_id")
            if message_id is not None:
                try:
                    await context.bot.capabilities.require(Capability.RECALL).delete_message(str(message_id))
                except (ActionFailed, TimeoutError, OSError):
                    logger.opt(exception=True).debug("解析已交付，处理中提示撤回失败")
        except (ParseError, DownloadError) as exc:
            logger.opt(exception=True).warning("视频解析失败: {}", exc)
            await context.send(f"解析失败：{exc}")
        except httpx.HTTPError:
            logger.opt(exception=True).warning("视频平台请求失败")
            await context.send("解析失败：平台请求未完成")
        except ValueError:
            logger.opt(exception=True).warning("视频平台返回数据格式无效")
            await context.send("解析失败：平台返回数据无效")
        finally:
            cleanup_download_dir(directory)
            self.downloads.discard(directory)

    async def group_toggle(self, context: HandlerContext) -> None:
        enabled = context.match.group(1) == "开启"
        state.set_group_enabled(context.event.target, enabled)
        await context.finish(f"本群视频解析已{'开启' if enabled else '关闭'}")

    async def upload_toggle(self, context: HandlerContext) -> None:
        enabled = context.match.group(1) == "开启"
        state.set_upload_enabled(context.event.target, enabled)
        if enabled:
            await context.finish("本群已恢复上传群文件")
        await context.finish("本群已禁止上传群文件，超过 30MB 的视频只发送摘要")

    async def interaction(self, context: HandlerContext) -> None:
        action = button_action(context.event)
        if action is None:
            return
        await _ack_interaction(context)
        if action == "disable":
            state.set_group_enabled(context.event.target, False)
            await context.finish("本群视频解析已关闭，发送 #开启解析 可以恢复")
        if action == "upload":
            state.set_upload_enabled(context.event.target, True)
            await context.finish("本群已恢复上传群文件")
        state.set_upload_enabled(context.event.target, False)
        await context.finish("本群已禁止上传群文件，超过 30MB 的视频只发送摘要")

    async def global_toggle(self, context: HandlerContext) -> None:
        enabled = "开启" in context.arguments
        config.set_global_enabled(enabled)
        await context.finish(f"全局视频解析已{'开启' if enabled else '关闭'}")

    async def login(self, context: HandlerContext) -> None:
        if self.login_lock.locked():
            await context.finish("B站登录正在进行，请稍后再试")
        from .parsers import bilibili

        async with self.login_lock:
            try:
                image = await bilibili.create_qrcode()
                await context.send(
                    Message([MessageSegment.text("请使用哔哩哔哩客户端扫码登录\n"), MessageSegment.image(image)])
                )
                await context.finish(await bilibili.poll_qrcode(context.send))
            except ParseError as exc:
                await context.finish(str(exc))
            finally:
                bilibili.reset_qrcode()


def parser(runtime):
    config.validate_config(config.REG.storage.read(strict=True))
    state.load_state()
    return VideoParser(runtime.application, runtime.authorizer)


async def has_url(context):
    url = context.service(parser).match(context.event)
    return url is not None


parse_matcher = on_message(name="parse", display_name="链接解析", priority=8, rule=has_url)


@parse_matcher.handle()
async def parse(context):
    from dataclasses import replace

    url = context.service(parser).match(context.event)
    if url is not None:
        await context.service(parser).parse(replace(context, match=replace(context.match, arguments=url)))


group_toggle_matcher = on_regex(
    r"^[#＃]?(开启|关闭)解析$", name="group_toggle", display_name="群解析开关", level="admin", scene="group"
)


@group_toggle_matcher.handle()
async def group_toggle(context):
    await context.service(parser).group_toggle(context)


upload_toggle_matcher = on_regex(
    r"^[#＃]?(开启|禁止|关闭)上传(?:群文件)?$",
    name="upload_toggle",
    display_name="群上传群文件开关",
    level="admin",
    scene="group",
)


@upload_toggle_matcher.handle()
async def upload_toggle(context):
    await context.service(parser).upload_toggle(context)


async def has_button(context):
    return button_action(context.event) is not None


interaction_matcher = on_event(
    "interaction",
    name="interaction_buttons",
    display_name="解析按钮回调",
    level="all",
    scene="group",
    block=True,
    rule=has_button,
)


@interaction_matcher.handle()
async def interaction_buttons(context):
    await context.service(parser).interaction(context)


global_toggle_matcher = on_regex(
    r"^[#＃]?全局(开启|关闭)解析$", name="global_toggle", display_name="全局解析开关", level="superuser"
)


@global_toggle_matcher.handle()
async def global_toggle(context):
    await context.service(parser).global_toggle(context)


bilibili_login_matcher = on_regex(
    r"^[#＃]?(?:B站|b站|哔哩哔哩)登录$", name="bilibili_login", display_name="B站登录", level="superuser"
)


@bilibili_login_matcher.handle()
async def bilibili_login(context):
    await context.service(parser).login(context)
