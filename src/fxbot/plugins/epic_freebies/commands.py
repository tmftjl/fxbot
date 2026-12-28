"""Epic 周免领取命令、授权流程与个人推送订阅。"""

from __future__ import annotations

import re
import time
from typing import Any
from datetime import datetime

from .api import (
    EpicError,
    create_login,
    create_client,
    parse_rfc3339,
    parse_callback,
    mask_account_id,
)
from .store import EpicStore, store as default_store
from ...core import HandlerContext
from .claimer import EpicClaimer, claimer as default_claimer
from .discover import discover_free_games
from .constants import DEFAULT_LOCALE, DEFAULT_COUNTRY, AUTH_WINDOW_SECONDS
from ...utils.tz import SHANGHAI_TZ
from ...core.plugin import on_regex

HELP_TEXT = "\n".join(
    [
        "Epic 周免自动领取命令：",
        "#epic授权：绑定你自己的 Epic 账号（生成登录授权链接）",
        "#epic授权 <回调链接>：粘贴浏览器跳转后的完整链接完成授权",
        "#epic状态：查看授权、推送订阅与上次领取结果",
        "#epic赠送：查看当前与即将开始的免费游戏",
        "#epic领取：立即检查并领取一次",
        "#epic订阅 / #epic取消订阅：开关领取结果的私聊推送",
        "#epic解绑：清除本地保存的 Epic 凭据",
    ]
)


def _display_time(value: Any) -> str:
    parsed = value if isinstance(value, datetime) else parse_rfc3339(value)
    if parsed is None:
        return "从未"
    return parsed.astimezone(SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M")


def _display_game_time(value: datetime | None) -> str:
    if value is None:
        return ""
    return value.astimezone(SHANGHAI_TZ).strftime("%m-%d %H:%M")


class EpicCommands:
    def __init__(self, store: EpicStore, claimer: EpicClaimer) -> None:
        self.store = store
        self.claimer = claimer

    async def help(self, context: HandlerContext) -> None:
        await context.finish(HELP_TEXT)

    async def authorize(self, context: HandlerContext) -> None:
        try:
            argument = context.match.group(1).strip()
        except IndexError:
            argument = ""
        if argument:
            await self._complete_authorization(context, argument)
            return
        user_id = context.event.user_id
        login = create_login()
        self.store.save_pending(
            user_id,
            {
                "verifier": login.verifier,
                "state": login.state,
                "redirect_uri": login.redirect_uri,
                "dpop_private_key": login.dpop_private_key,
                "created_at": time.time(),
            },
        )
        text = "\n".join(
            [
                "请在浏览器打开以下链接完成 Epic 授权：",
                login.auth_url,
                "登录后会跳转到 http://127.0.0.1: 开头的回调地址，页面打不开是正常的；",
                "请复制浏览器地址栏中的完整链接，发送：",
                "#epic授权 <完整回调链接>",
                "链接 15 分钟内有效，仅发起人本人可完成。",
            ]
        )
        await context.finish(text)

    async def _complete_authorization(self, context: HandlerContext, raw_url: str) -> None:
        user_id = context.event.user_id
        pending = self.store.load_pending(user_id)
        if pending is None:
            await context.finish("没有待完成的授权，请先发送 #epic授权 获取登录链接。")
            return
        try:
            created_at = float(pending.get("created_at") or 0)
        except (TypeError, ValueError):
            created_at = 0.0
        if time.time() - created_at > AUTH_WINDOW_SECONDS:
            self.store.clear_pending(user_id)
            await context.finish("上一次授权链接已过期，请重新发送 #epic授权 获取新链接。")
            return
        expected_state = str(pending.get("state") or "")
        try:
            code = parse_callback(raw_url, expected_state)
        except EpicError as exc:
            await context.finish(f"{exc}\n请复制完整回调链接重试，或重新发送 #epic授权。")
            return
        client = await create_client()
        try:
            account = await client.exchange_authorization_code(
                code,
                str(pending.get("verifier") or ""),
                str(pending.get("redirect_uri") or ""),
                str(pending.get("dpop_private_key") or ""),
            )
        except EpicError as exc:
            await context.finish(f"授权失败：{exc}\n请重新发送 #epic授权 获取新的登录链接。")
            return
        if not account.get("account_id") or not account.get("refresh_token"):
            self.store.clear_pending(user_id)
            await context.finish("授权失败：Epic 返回的令牌不完整，请重新发送 #epic授权。")
            return
        self.store.save_account(user_id, account)
        self.store.clear_pending(user_id)
        display_name = account.get("display_name") or "未知昵称"
        masked = mask_account_id(str(account.get("account_id") or ""))
        await context.finish(
            f"Epic 授权成功：{display_name}（{masked}）\n之后会为你定时检查并自动领取周免游戏。"
        )

    async def unbind(self, context: HandlerContext) -> None:
        user_id = context.event.user_id
        removed = self.store.clear_account(user_id)
        self.store.clear_pending(user_id)
        if removed:
            await context.finish("已解绑你的 Epic 账号并清除本地凭据。")
        await context.finish("当前没有绑定 Epic 账号。")

    async def claim(self, context: HandlerContext) -> None:
        client = await create_client()
        summary = await self.claimer.run(client, context.event.user_id)
        await context.finish(summary.text)

    async def status(self, context: HandlerContext) -> None:
        user_id = context.event.user_id
        account = self.store.load_account(user_id)
        meta = self.store.meta(user_id)
        lines = ["Epic 周免自动领取状态"]
        if account:
            name = account.get("display_name") or "未知昵称"
            lines.append(f"授权：已绑定 {name}（{mask_account_id(str(account.get('account_id') or ''))}）")
            lines.append(f"令牌到期：{_display_time(account.get('expires_at'))}")
        else:
            lines.append("授权：未绑定（发送 #epic授权）")
        subscribed = self.store.has_subscription(user_id)
        lines.append(f"推送订阅：{'已订阅（结果私聊发给你）' if subscribed else '未订阅'}")
        lines.append(f"上次检查：{_display_time(meta.get('last_check'))}")
        if meta.get("last_result"):
            lines.append(f"上次结果：{meta['last_result']}")
        if meta.get("last_error"):
            lines.append(f"上次错误：{meta['last_error']}")
        await context.finish("\n".join(lines))

    async def gifts(self, context: HandlerContext) -> None:
        account = self.store.load_account(context.event.user_id) or {}
        country = str(account.get("country") or DEFAULT_COUNTRY)
        locale = str(account.get("locale") or DEFAULT_LOCALE)
        client = await create_client()
        try:
            discovery = await discover_free_games(client, country, locale)
        except EpicError as exc:
            await context.finish(f"查询 Epic 免费游戏失败：{exc}")
            return
        lines: list[str] = []
        if discovery.active:
            lines.append("Epic 当前可领取：")
            for game in discovery.active:
                end = _display_game_time(game.end)
                lines.append(f"- 《{game.title}》" + (f"（至 {end}）" if end else ""))
                if game.unresolved:
                    lines.append(f"  占位赠品尚未解析：{game.unresolved_reason}")
        else:
            lines.append("Epic 当前没有正在赠送的免费游戏。")
        if discovery.upcoming:
            lines.append("即将开始：")
            for game in discovery.upcoming:
                start = _display_game_time(game.start)
                end = _display_game_time(game.end)
                span = f"（{start} 至 {end}）" if start and end else ""
                lines.append(f"- 《{game.title}》{span}")
        await context.finish("\n".join(lines))

    async def subscribe(self, context: HandlerContext) -> None:
        created = self.store.add_subscription(context.event.user_id)
        if created:
            await context.finish("已开启 Epic 周免领取结果推送，之后会私聊发给你。")
        await context.finish("你已经开启了 Epic 周免领取结果私聊推送。")

    async def unsubscribe(self, context: HandlerContext) -> None:
        if self.store.remove_subscription(context.event.user_id):
            await context.finish("已关闭 Epic 周免领取结果私聊推送。")
        await context.finish("你没有开启 Epic 周免领取结果私聊推送。")


epic = EpicCommands(default_store, default_claimer)

authorize_matcher = on_regex(
    r"^(?:#|＃|/)epic\s*授权(?:\s+(\S+))?$",
    name="authorize",
    display_name="Epic授权",
    level="member",
    flags=re.I,
)
authorize_matcher.handle()(epic.authorize)

unbind_matcher = on_regex(
    r"^(?:#|＃|/)epic\s*解绑$",
    name="unbind",
    display_name="Epic解绑",
    level="member",
    flags=re.I,
)
unbind_matcher.handle()(epic.unbind)

claim_matcher = on_regex(
    r"^(?:#|＃|/)epic\s*领取$",
    name="claim",
    display_name="Epic立即领取",
    level="member",
    flags=re.I,
)
claim_matcher.handle()(epic.claim)

subscribe_matcher = on_regex(
    r"^(?:#|＃|/)epic\s*订阅$",
    name="subscribe",
    display_name="开启Epic周免推送",
    level="member",
    flags=re.I,
)
subscribe_matcher.handle()(epic.subscribe)

unsubscribe_matcher = on_regex(
    r"^(?:#|＃|/)epic\s*取消订阅$",
    name="unsubscribe",
    display_name="关闭Epic周免推送",
    level="member",
    flags=re.I,
)
unsubscribe_matcher.handle()(epic.unsubscribe)

status_matcher = on_regex(
    r"^(?:#|＃|/)epic\s*状态$",
    name="status",
    display_name="Epic状态",
    level="member",
    flags=re.I,
)
status_matcher.handle()(epic.status)

gifts_matcher = on_regex(
    r"^(?:#|＃|/)epic\s*(?:赠送|周免|免费游戏)$",
    name="gifts",
    display_name="Epic免费游戏",
    level="member",
    flags=re.I,
)
gifts_matcher.handle()(epic.gifts)

help_matcher = on_regex(
    r"^(?:#|＃|/)epic$",
    name="help",
    display_name="Epic帮助",
    level="member",
    flags=re.I,
)
help_matcher.handle()(epic.help)
