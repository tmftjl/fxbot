"""检查 Epic 免费游戏、调用原生接口领取并推送结果。"""

from __future__ import annotations

import asyncio
from typing import Any
from datetime import datetime, timezone
from dataclasses import field, dataclass

from loguru import logger

from .api import (
    EpicError,
    EpicClient,
    OfferPrice,
    EpicAuthExpired,
    EpicUnauthorized,
    create_client,
    format_rfc3339,
    owned_entitlement,
)
from .store import EpicStore, store
from ...core import Message, SessionTarget, MessageSegment
from .discover import FreeGame, Discovery, discover_free_games
from .constants import (
    PUSH_HEADER,
    PUSH_FEATURE,
    DEFAULT_LOCALE,
    DEFAULT_COUNTRY,
    OWNERSHIP_POLL_ATTEMPTS,
    OWNERSHIP_POLL_INTERVAL,
    RECORD_RETENTION_SECONDS,
)

NOTIFY_STATUSES = frozenset({"claimed", "owned", "failed", "unresolved", "price_rejected"})
ACCOUNT_DELAY_SECONDS = 3.0

STATUS_LABELS = {
    "claimed": "已领取",
    "owned": "已拥有",
    "failed": "领取失败",
    "unresolved": "未解析",
    "price_rejected": "已跳过（非 0 元）",
}

STATUS_PREFIXES = {
    "claimed": "✅ 已领取",
    "owned": "📦 已拥有",
    "failed": "❌ 领取失败",
    "unresolved": "⚠️ 未解析",
    "price_rejected": "⚠️ 已跳过（非 0 元）",
}


@dataclass(frozen=True, slots=True)
class ClaimResult:
    game: FreeGame
    status: str
    detail: str = ""


@dataclass(frozen=True, slots=True)
class RunSummary:
    status: str
    text: str
    results: tuple[ClaimResult, ...] = ()
    pushed: bool = False


@dataclass(slots=True)
class RunCache:
    """同一轮多账号共享的公开数据：免费列表（含神秘游戏解析）、catalog item 与价格。"""

    discoveries: dict[tuple[str, str], Discovery] = field(default_factory=dict)
    catalog: dict[tuple[str, str, str, str], list[str]] = field(default_factory=dict)
    prices: dict[tuple[str, str, str], OfferPrice] = field(default_factory=dict)


def _result_line(result: ClaimResult) -> str:
    line = f"{STATUS_PREFIXES.get(result.status, result.status)}：《{result.game.title}》"
    if result.detail and result.status not in {"claimed", "owned"}:
        line += f" - {result.detail}"
    return line


def format_push(results: list[ClaimResult] | tuple[ClaimResult, ...]) -> str:
    lines = [PUSH_HEADER]
    lines.extend(_result_line(result) for result in results)
    return "\n".join(lines)


def format_manual(results: list[ClaimResult] | tuple[ClaimResult, ...]) -> str:
    if not results:
        return "Epic 当前没有正在赠送的免费游戏。"
    lines = ["Epic 周免检查结果："]
    lines.extend(_result_line(result) for result in results)
    claimed = sum(1 for result in results if result.status == "claimed")
    if claimed:
        lines.append(f"本次成功领取 {claimed} 个游戏。")
    return "\n".join(lines)


def _result_summary(results: list[ClaimResult]) -> str:
    if not results:
        return "无正在赠送的免费游戏"
    text = "；".join(f"{result.game.title}：{STATUS_LABELS.get(result.status, result.status)}" for result in results)
    return text[:500]


class EpicClaimer:
    """串行执行令牌刷新与领取，避免 refresh token 被并发轮换。"""

    def __init__(self, store: EpicStore) -> None:
        self.store = store
        self._lock = asyncio.Lock()

    async def run(
        self,
        client: EpicClient,
        user_id: str,
        *,
        notifications: Any = None,
        now: datetime | None = None,
        cache: RunCache | None = None,
    ) -> RunSummary:
        async with self._lock:
            account = self.store.load_account(user_id)
            if account is None:
                return RunSummary("no_account", "尚未绑定 Epic 账号，请先发送 #epic授权。")
            current = now or datetime.now(timezone.utc)
            shared = cache if cache is not None else RunCache()
            try:
                account, rotated = await client.ensure_fresh(account)
                if rotated:
                    self.store.save_account(user_id, account)
                try:
                    return await self._run_claim(client, user_id, account, notifications, current, shared)
                except EpicUnauthorized:
                    account, _ = await client.ensure_fresh(account, force=True)
                    self.store.save_account(user_id, account)
                    try:
                        return await self._run_claim(client, user_id, account, notifications, current, shared)
                    except EpicUnauthorized as exc:
                        return await self._auth_expired(
                            user_id, f"接口持续拒绝访问（{exc}）", notifications, current
                        )
            except EpicAuthExpired as exc:
                return await self._auth_expired(user_id, str(exc), notifications, current)
            except EpicError as exc:
                logger.warning("[epic_freebies] 用户 {} 检查失败：{}", user_id, exc)
                self.store.update_meta(user_id, last_check=format_rfc3339(current), last_error=str(exc))
                return RunSummary("error", f"检查 Epic 免费游戏失败：{exc}")

    async def _run_claim(
        self,
        client: EpicClient,
        user_id: str,
        account: dict[str, Any],
        notifications: Any,
        now: datetime,
        cache: RunCache,
    ) -> RunSummary:
        country = str(account.get("country") or DEFAULT_COUNTRY)
        locale = str(account.get("locale") or DEFAULT_LOCALE)
        discovery = await self._discovery(client, cache, country, locale, now)
        entitlements = await client.fetch_entitlements(account)
        results: list[ClaimResult] = []
        for game in discovery.active:
            results.append(await self._process_game(client, account, game, entitlements, country, locale, cache))
        newly: list[ClaimResult] = []
        for result in results:
            if result.status not in NOTIFY_STATUSES:
                continue
            end_ts = result.game.end.timestamp() if result.game.end else 0.0
            record_key = f"{result.game.key}/{int(end_ts)}"
            previous = self.store.get_record(user_id, record_key)
            previous_status = str(previous.get("status") or "") if previous else ""
            if previous_status in {"claimed", "owned"}:
                continue
            if result.status == "owned" and previous is not None:
                continue
            if previous_status == result.status:
                continue
            self.store.set_record(
                user_id,
                record_key,
                {
                    "title": result.game.title,
                    "status": result.status,
                    "end_ts": end_ts,
                    "notified_at": format_rfc3339(now),
                },
            )
            newly.append(result)
        pushed = False
        if newly and notifications is not None:
            pushed = await self._push(notifications, format_push(newly), user_id)
        self.store.cleanup_records(now.timestamp() - RECORD_RETENTION_SECONDS, user_id)
        self.store.update_meta(
            user_id,
            last_check=format_rfc3339(now),
            last_result=_result_summary(results),
            last_error="",
        )
        return RunSummary(
            "ok" if discovery.active else "no_games",
            format_manual(results),
            tuple(results),
            pushed,
        )

    async def _discovery(
        self, client: EpicClient, cache: RunCache, country: str, locale: str, now: datetime
    ) -> Discovery:
        """免费列表与神秘游戏解析每轮只查一次，多账号复用。"""
        key = (country, locale)
        cached = cache.discoveries.get(key)
        if cached is not None:
            return cached
        discovery = await discover_free_games(client, country, locale, now=now)
        cache.discoveries[key] = discovery
        return discovery

    async def _catalog_ids(
        self,
        client: EpicClient,
        cache: RunCache,
        account: dict[str, Any],
        game: FreeGame,
        country: str,
        locale: str,
    ) -> list[str]:
        key = (game.namespace, game.offer_id, country, locale)
        cached = cache.catalog.get(key)
        if cached is not None:
            return cached
        ids = await client.catalog_item_ids(account, game.namespace, game.offer_id, country, locale)
        cache.catalog[key] = ids
        return ids

    async def _price(
        self, client: EpicClient, cache: RunCache, namespace: str, offer_id: str, country: str
    ) -> OfferPrice:
        """价格校验走公开商店接口，同一轮同 offer 只查一次。"""
        key = (namespace, offer_id, country)
        cached = cache.prices.get(key)
        if cached is not None:
            return cached
        price = await client.verify_price(namespace, offer_id, country)
        cache.prices[key] = price
        return price

    async def _process_game(
        self,
        client: EpicClient,
        account: dict[str, Any],
        game: FreeGame,
        entitlements: list[dict[str, Any]],
        country: str,
        locale: str,
        cache: RunCache,
    ) -> ClaimResult:
        if game.unresolved:
            return ClaimResult(game, "unresolved", game.unresolved_reason or "未找到匹配的真实商店 offer")
        catalog_ids = list(game.catalog_item_ids)
        try:
            for item_id in await self._catalog_ids(client, cache, account, game, country, locale):
                if item_id not in catalog_ids:
                    catalog_ids.append(item_id)
        except EpicUnauthorized:
            raise
        except EpicError as exc:
            logger.warning("[epic_freebies] 《{}》补充 catalog item 失败：{}", game.title, exc)
        if owned_entitlement(entitlements, game.namespace, game.offer_id, catalog_ids) is not None:
            return ClaimResult(game, "owned")
        try:
            price = await self._price(client, cache, game.namespace, game.offer_id, country)
        except EpicError as exc:
            return ClaimResult(game, "failed", f"价格校验失败：{exc}")
        if price.discount_price != 0:
            price_text = price.formatted_price or str(price.discount_price)
            return ClaimResult(game, "price_rejected", f"当前价格 {price_text}，不是 0 元")
        try:
            claim = await client.claim_offer(account, game.namespace, game.offer_id)
        except EpicUnauthorized:
            raise
        except EpicError as exc:
            return ClaimResult(game, "failed", f"下单失败：{exc}")
        try:
            granted = await client.wait_for_ownership(
                account,
                game.namespace,
                game.offer_id,
                catalog_ids,
                attempts=OWNERSHIP_POLL_ATTEMPTS,
                interval=OWNERSHIP_POLL_INTERVAL,
            )
        except EpicUnauthorized:
            raise
        except EpicError as exc:
            return ClaimResult(game, "failed", f"下单后查询授权库失败：{exc}")
        if granted is not None:
            return ClaimResult(game, "claimed", claim.order_id)
        return ClaimResult(game, "failed", f"下单返回 {claim.summary()}，但授权库未查到该游戏")

    async def _push(self, notifications: Any, text: str, user_id: str) -> bool:
        if not self.store.has_subscription(user_id):
            return False
        sent = False
        message = Message([MessageSegment.text(text)])

        def still_subscribed() -> bool:
            return self.store.has_subscription(user_id)

        for bot in notifications.application.bots:
            target = SessionTarget(bot.platform, bot.bot_id, "private", user_id)
            try:
                if await notifications.send(PUSH_FEATURE, target, message, valid=still_subscribed):
                    sent = True
                    break
            except Exception:
                logger.opt(exception=True).warning("[epic_freebies] 推送到 {} 失败", target.key())
        return sent

    async def _auth_expired(
        self, user_id: str, reason: str, notifications: Any, now: datetime
    ) -> RunSummary:
        self.store.update_meta(user_id, last_check=format_rfc3339(now), last_error=reason)
        text = f"{PUSH_HEADER} Epic 授权已失效，自动领取已暂停，请重新发送 #epic授权 完成绑定。\n原因：{reason}"
        record_key = f"auth_expired/{now.strftime('%Y-%m-%d')}"
        pushed = False
        if self.store.get_record(user_id, record_key) is None:
            self.store.set_record(
                user_id,
                record_key,
                {
                    "title": "授权失效",
                    "status": "auth_expired",
                    "end_ts": now.timestamp() + 86400,
                    "notified_at": format_rfc3339(now),
                },
            )
            if notifications is not None:
                pushed = await self._push(notifications, text, user_id)
        return RunSummary("auth_expired", text, pushed=pushed)


    async def run_all(
        self,
        *,
        notifications: Any = None,
        client: EpicClient | None = None,
        now: datetime | None = None,
        delay: float = ACCOUNT_DELAY_SECONDS,
    ) -> list[RunSummary]:
        """按绑定用户逐个领取，账号之间串行并保留间隔，降低同 IP 风控压力。"""
        user_ids = self.store.account_ids()
        if not user_ids:
            return []
        epic_client = client or await create_client()
        current = now or datetime.now(timezone.utc)
        shared = RunCache()
        summaries: list[RunSummary] = []
        for index, user_id in enumerate(user_ids):
            summaries.append(
                await self.run(epic_client, user_id, notifications=notifications, now=current, cache=shared)
            )
            if index + 1 < len(user_ids) and delay > 0:
                await asyncio.sleep(delay)
        return summaries


claimer = EpicClaimer(store)


async def claim_and_push(notifications: Any) -> list[RunSummary]:
    """定时任务入口：依次检查所有绑定账号，只推送新出现的领取结果。"""
    return await claimer.run_all(notifications=notifications)
