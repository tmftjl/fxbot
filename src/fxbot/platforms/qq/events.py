"""QQ 官方两种传输共用的事件流，不处理 Webhook 或网关协议。"""

from __future__ import annotations

import asyncio
from dataclasses import replace

import httpx
from loguru import logger

from fxbot.core.errors import BotOffline, ActionFailed

from .audit import audit_result
from .codec import parse_event
from ...core import ReplyTarget
from .models import User
from .recent import remember_event
from ...core.quote import resolve_quote, mark_quote_failed

GROUP_INFO_INTERVAL = 2.2
"""群信息按 30 QPM 限速查询，避免触发官方接口限流。"""


class QQEventStream:
    """每条事件独立启动任务；不做队列等待和并发上限。"""

    def __init__(self, application, client, *, bot_user_id: str, manage_group_info: bool = False):
        self.application, self.client = application, client
        self.bot_user_id = bot_user_id
        self.bot_username = None
        self.closed = False
        self._started = False
        self._tasks: set[asyncio.Task] = set()
        self._known_groups: set[str] = set()
        self._manage_group_info = manage_group_info
        self._info_queue: asyncio.Queue[str] = asyncio.Queue()
        self._queued_groups: set[str] = set()
        self._info_task: asyncio.Task | None = None

    @property
    def started(self) -> bool:
        return self._started

    def start(self, close):
        if self.closed or self._started:
            raise RuntimeError("QQ 事件流不能重复启动")
        if self.bot_username:
            self.client.bot_name = self.bot_username
        self.application.register(self.client, close=close)
        self._started = True
        if self._info_task is None or self._info_task.done():
            self._info_task = self.application.spawn(
                self._query_group_info(), name=f"qq:{self.client.bot_id}:group-info"
            )
        logger.info("[QQ] Bot {} 已连接", self.client.bot_id)

    def receive(self, payload: dict):
        if self.closed or not self._started:
            raise BotOffline("QQ 事件流未运行")
        try:
            event = parse_event(
                payload, bot_id=self.client.bot_id, bot_user_id=self.bot_user_id, bot_username=self.bot_username
            )
        except Exception:
            logger.opt(exception=True).warning("QQ 事件解析失败，跳过当前事件: {}", payload)
            return
        if event.metadata.get("qq_event_type", "").startswith("MESSAGE_AUDIT_"):
            audit_result.add_result(event)
        task = self.application.spawn(self._run(payload, event), name=f"qq:{self.client.bot_id}:event")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(self, payload: dict, event) -> None:
        """补全频道 Bot 身份后分发，不增加额外的回执和去重。"""
        if event.target.kind == "channel" or event.target.target_id.startswith("dms/"):
            try:
                if not self.bot_user_id:
                    profile = await self.client.api.request("GET", "/users/@me")
                    self.bot_user_id = User.model_validate(profile).id
                    self.bot_username = profile.get("username")
                    if self.bot_username:
                        self.client.bot_name = self.bot_username
                    event = parse_event(
                        payload, bot_id=self.client.bot_id, bot_user_id=self.bot_user_id, bot_username=self.bot_username
                    )
            except (ActionFailed, httpx.HTTPError, ValueError):
                logger.exception("QQ 频道 Bot 身份查询失败，本次事件未分发")
                return
            if event.is_message and event.reply is not None:
                try:
                    quoted = await resolve_quote(self.client, event)
                except Exception:
                    logger.opt(exception=True).warning("QQ 引用预取失败，继续分发当前消息")
                    mark_quote_failed(self.client, event)
                    quoted = None
                if quoted is not None:
                    event = replace(
                        event,
                        reply=ReplyTarget(event.reply.message_id, quoted.sender_id, quoted.sender_name),
                        to_me=event.to_me or quoted.sender_id == self.bot_user_id,
                    )
        remember_event(self.client, event)
        await self.application.router.dispatch(self.client, event)
        # 分发完成后再维护群目录，避免数据库 IO 改变事件处理顺序。
        await self._track_group(event)

    async def _track_group(self, event) -> None:
        """用事件维护适配器群目录：加群登记、退群删除、漏掉的加群事件自愈。"""
        target = event.target
        if target.kind != "group" or not target.target_id:
            return
        group_id = target.target_id
        if event.metadata.get("qq_event_type") == "GROUP_DEL_ROBOT":
            self._known_groups.discard(group_id)
            await asyncio.to_thread(self.client.groups.remove, group_id)
            return
        if group_id in self._known_groups:
            return
        row = await asyncio.to_thread(self.client.groups.get, group_id)
        if row is None:
            await asyncio.to_thread(self.client.groups.ensure, group_id)
        self._known_groups.add(group_id)
        # 加群事件始终补名；WebSocket 模式还覆盖“通过其它事件首次见到的无名群”。
        if event.metadata.get("qq_event_type") == "GROUP_ADD_ROBOT":
            self._queue_group_info(group_id)
        elif self._manage_group_info and (row is None or not row.get("name")):
            self._queue_group_info(group_id)

    def _queue_group_info(self, group_id: str) -> None:
        if group_id in self._queued_groups:
            return
        self._queued_groups.add(group_id)
        self._info_queue.put_nowait(group_id)

    async def _query_group_info(self) -> None:
        """按限速补全新见到群的名称和人数；失败只保留空名，不阻塞事件分发。"""
        # 启动时先把已有记录里缺名字的群补一遍，不依赖它们之后是否还有事件。
        if self._manage_group_info:
            try:
                rows = await asyncio.to_thread(self.client.groups.rows)
                for row in rows:
                    if not row.get("name"):
                        self._queue_group_info(row["group_id"])
            except Exception:
                logger.opt(exception=True).warning("[QQ] 读取群目录失败，跳过启动补名")
        while not self.closed:
            group_id = await self._info_queue.get()
            self._queued_groups.discard(group_id)
            try:
                row = await asyncio.to_thread(self.client.groups.get, group_id)
                if row is not None and not row.get("name"):
                    data = await self.client.actions.get_group_info(group_id=group_id)
                    name = str(data.get("group_name") or "").strip()
                    if name:
                        member_num = data.get("group_member_num")
                        await asyncio.to_thread(
                            self.client.groups.save_info,
                            group_id,
                            name=name,
                            member_num=member_num if type(member_num) is int else None,
                        )
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.opt(exception=True).debug("[QQ] 查询群信息失败: {}", group_id)
            await asyncio.sleep(GROUP_INFO_INTERVAL)

    def disconnect(self):
        """临时断线只注销在线身份，不取消已接收的事件。"""
        self._started = False
        self.application.unregister(self.client)

    async def close(self):
        self.closed = True
        self.disconnect()
        tasks = tuple(self._tasks)
        for task in tasks:
            self.application.cancel(task)
        if self._info_task is not None:
            self.application.cancel(self._info_task)
            tasks = (*tasks, self._info_task)
            self._info_task = None
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
