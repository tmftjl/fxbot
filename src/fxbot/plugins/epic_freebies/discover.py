"""免费游戏发现、神秘游戏占位 offer 解析与时段筛选。"""

from __future__ import annotations

from typing import Any
from datetime import datetime, timezone
from dataclasses import replace, dataclass

from .api import EpicError, EpicClient, parse_rfc3339
from .constants import DEFAULT_LOCALE, DEFAULT_COUNTRY


@dataclass(frozen=True, slots=True)
class FreeGame:
    title: str
    namespace: str
    offer_id: str
    feed_namespace: str
    feed_offer_id: str
    product_slug: str
    slug: str
    offer_source: str
    catalog_item_ids: tuple[str, ...]
    is_code_redemption_only: bool
    unresolved: bool
    unresolved_reason: str
    discount_price: int
    original_price: int
    currency: str
    start: datetime | None
    end: datetime | None

    @property
    def key(self) -> str:
        return f"{self.namespace}/{self.offer_id}"


@dataclass(frozen=True, slots=True)
class Discovery:
    country: str
    locale: str
    checked_at: datetime
    active: tuple[FreeGame, ...]
    upcoming: tuple[FreeGame, ...]


@dataclass(frozen=True, slots=True)
class ResolvedOffer:
    namespace: str
    offer_id: str
    title: str
    slug: str
    is_code_redemption_only: bool
    source: str


class _AmbiguousStoreOffer(EpicError):
    """商店搜索匹配到多个真实 offer，拒绝猜测。"""


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list_of_dicts(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _flex_string(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item.strip():
                return item
    return ""


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def clean_slug(value: str) -> str:
    text = value.strip()
    if text in {"", "[]", "null"}:
        return ""
    text = text.removesuffix("/home")
    return text.strip("/")


def _slug_mappings(element: dict[str, Any]) -> list[tuple[str, str]]:
    mappings: list[tuple[str, str]] = []
    for source in (_dict(element.get("catalogNs")).get("mappings"), element.get("offerMappings")):
        for item in _list_of_dicts(source):
            mappings.append((str(item.get("pageSlug") or ""), str(item.get("pageType") or "")))
    return mappings


def _expand_slug_candidates(raw: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()

    def push(value: str) -> None:
        if value and value not in seen:
            seen.add(value)
            result.append(value)

    for item in raw:
        path_slug = item.removeprefix("p/")
        push(path_slug)
        base, separator, _ = path_slug.partition("--")
        if separator and base != path_slug:
            push(base)
    return result


def _raw_slugs(element: dict[str, Any], *, include_url_slug: bool) -> list[str]:
    raw: list[str] = []

    def add(value: str) -> None:
        cleaned = clean_slug(value)
        if cleaned:
            raw.append(cleaned)

    add(_flex_string(element.get("productSlug")))
    if include_url_slug:
        add(_flex_string(element.get("urlSlug")))
    for page_slug, _ in _slug_mappings(element):
        add(page_slug)
    return _expand_slug_candidates(raw)


def product_slug_candidates(element: dict[str, Any]) -> list[str]:
    return _raw_slugs(element, include_url_slug=False)


def slug_candidates(element: dict[str, Any]) -> list[str]:
    return _raw_slugs(element, include_url_slug=True)


def normalize_store_slug(value: str) -> str:
    return clean_slug(value).removeprefix("p/").strip("/").lower()


def title_search_keywords(title: str) -> list[str]:
    text = title.strip()
    if not text:
        return []
    result = [text]
    trimmed = text.rstrip("!?.。！？：:™®© ")
    trimmed = trimmed.strip()
    if trimmed and trimmed != text:
        result.append(trimmed)
    return result


def looks_like_mystery_title(title: str) -> bool:
    lower = title.strip().lower()
    return "mystery game" in lower or "神秘游戏" in lower


def _looks_like_mystery(game: FreeGame, element: dict[str, Any]) -> bool:
    text = (game.title + " " + game.slug + " " + _flex_string(element.get("urlSlug"))).lower()
    return "mystery" in text or "神秘" in text


def _looks_like_placeholder_offer(game: FreeGame, element: dict[str, Any]) -> bool:
    if _looks_like_mystery(game, element):
        return True
    if (
        game.is_code_redemption_only
        and str(element.get("offerType") or "").strip().lower() == "others"
        and game.original_price == 0
        and game.discount_price == 0
    ):
        return True
    seller = _dict(element.get("seller"))
    return game.is_code_redemption_only and "epic dev test" in str(seller.get("name") or "").lower()


def _is_placeholder_search_element(element: dict[str, Any], feed: dict[str, Any]) -> bool:
    element_id = str(element.get("id") or "")
    namespace = str(element.get("namespace") or "")
    if not element_id or not namespace:
        return True
    if element_id == str(feed.get("id") or "") and namespace == str(feed.get("namespace") or ""):
        return True
    if str(feed.get("namespace") or "") and namespace == str(feed.get("namespace") or ""):
        return True
    if element.get("isCodeRedemptionOnly"):
        return True
    if "epic dev test" in str(_dict(element.get("seller")).get("name") or "").lower():
        return True
    return str(element.get("offerType") or "").strip().lower() == "others"


def _matches_product_slug(element: dict[str, Any], wanted: set[str]) -> str:
    for page_slug, page_type in _slug_mappings(element):
        if page_type.strip().lower() != "producthome":
            continue
        slug = normalize_store_slug(page_slug)
        if slug and slug in wanted:
            return slug
    return ""


async def _resolve_offer_graphql(
    client: EpicClient, country: str, locale: str, game: FreeGame, feed: dict[str, Any]
) -> ResolvedOffer:
    if looks_like_mystery_title(game.title):
        raise EpicError("神秘游戏标题尚未揭晓")
    keywords = title_search_keywords(game.title)
    if not keywords:
        raise EpicError("赠品标题为空")
    wanted = {normalize_store_slug(item) for item in product_slug_candidates(feed)} - {""}
    if not wanted:
        raise EpicError("没有可用的商品 slug 候选")
    last_error: EpicError | None = None
    for keyword in keywords:
        try:
            elements = await client.search_store_elements(country, locale, keyword)
        except EpicError as exc:
            last_error = exc
            continue
        matches: list[tuple[dict[str, Any], str]] = []
        seen: set[str] = set()
        for element in elements:
            if _is_placeholder_search_element(element, feed):
                continue
            slug = _matches_product_slug(element, wanted)
            if not slug:
                continue
            key = str(element.get("namespace") or "") + "\x00" + str(element.get("id") or "")
            if key in seen:
                continue
            seen.add(key)
            matches.append((element, slug))
        if not matches:
            last_error = EpicError("商店搜索没有匹配到真实基础版 offer")
            continue
        base_matches = [
            item for item in matches if str(item[0].get("offerType") or "").strip().lower() == "base_game"
        ]
        if base_matches:
            matches = base_matches
        if len(matches) > 1:
            raise _AmbiguousStoreOffer(f"商店搜索匹配到多个真实 offer（{len(matches)} 个）")
        element, slug = matches[0]
        return ResolvedOffer(
            namespace=str(element.get("namespace") or ""),
            offer_id=str(element.get("id") or ""),
            title=str(element.get("title") or ""),
            slug=slug,
            is_code_redemption_only=bool(element.get("isCodeRedemptionOnly")),
            source="store-graphql",
        )
    if last_error is not None:
        raise last_error
    raise EpicError("商店搜索没有匹配到真实基础版 offer")


async def _resolve_offer_content(client: EpicClient, locale: str, candidates: list[str]) -> ResolvedOffer:
    if not candidates:
        raise EpicError("没有可用的商品 slug 候选")
    last_error: EpicError | None = None
    for slug in candidates:
        payload = await client.fetch_store_content(locale, slug)
        if payload is None:
            last_error = EpicError(f"商城内容接口没有返回 {slug}")
            continue
        payload_namespace = str(payload.get("namespace") or "")
        for page in _list_of_dicts(payload.get("pages")):
            data = _dict(page.get("data"))
            editions = _list_of_dicts(_dict(data.get("editions")).get("editions"))
            if editions:
                pick = editions[0]
                for edition in editions:
                    edition_slug = str(edition.get("slug") or "").lstrip("/")
                    if edition_slug in {"p/" + slug, slug}:
                        pick = edition
                        break
                for edition in editions:
                    edition_slug = str(edition.get("slug") or "").lstrip("/")
                    if edition_slug == "p/" + slug:
                        pick = edition
                        break
                namespace = str(pick.get("namespace") or "") or payload_namespace
                offer_id = str(pick.get("offerId") or "")
                if offer_id and namespace:
                    return ResolvedOffer(
                        namespace=namespace,
                        offer_id=offer_id,
                        title=str(pick.get("title") or ""),
                        slug=slug,
                        is_code_redemption_only=False,
                        source="store-content",
                    )
            offer = _dict(data.get("offer"))
            offer_id = str(offer.get("id") or "")
            if offer_id:
                namespace = str(offer.get("namespace") or "") or payload_namespace
                if namespace:
                    return ResolvedOffer(
                        namespace=namespace,
                        offer_id=offer_id,
                        title=str(payload.get("productName") or ""),
                        slug=slug,
                        is_code_redemption_only=False,
                        source="store-content",
                    )
    if last_error is not None:
        raise last_error
    raise EpicError("商城内容接口没有可用版本 offer")


async def resolve_real_offer(
    client: EpicClient, country: str, locale: str, game: FreeGame, feed: dict[str, Any]
) -> ResolvedOffer:
    graphql_error: EpicError | None = None
    try:
        resolved = await _resolve_offer_graphql(client, country, locale, game, feed)
        if resolved is not None:
            return resolved
    except _AmbiguousStoreOffer:
        raise
    except EpicError as exc:
        graphql_error = exc
    content_error: EpicError | None = None
    try:
        resolved = await _resolve_offer_content(client, locale, slug_candidates(feed))
        if resolved is not None:
            return resolved
    except EpicError as exc:
        content_error = exc
    if graphql_error is not None and content_error is not None:
        raise EpicError(f"商店搜索解析失败：{graphql_error}；商城内容解析失败：{content_error}") from graphql_error
    if graphql_error is not None:
        raise EpicError(f"商店搜索解析失败：{graphql_error}") from graphql_error
    if content_error is not None:
        raise EpicError(f"商城内容解析失败：{content_error}") from content_error
    raise EpicError("未找到匹配的真实商店 offer")


def merge_resolved_offer(game: FreeGame, resolved: ResolvedOffer, force: bool) -> FreeGame:
    if not resolved.namespace or not resolved.offer_id:
        return game
    if force or resolved.namespace != game.feed_namespace:
        source = resolved.source or "store-content"
        return replace(
            game,
            namespace=resolved.namespace,
            offer_id=resolved.offer_id,
            is_code_redemption_only=resolved.is_code_redemption_only,
            offer_source=f"{source}:{resolved.slug}",
            catalog_item_ids=(),
            unresolved_reason="",
        )
    return game


def _windows(groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for group in groups:
        result.extend(_list_of_dicts(group.get("promotionalOffers")))
    return result


def _window_bounds(window: dict[str, Any]) -> tuple[datetime, datetime] | None:
    start = parse_rfc3339(window.get("startDate"))
    end = parse_rfc3339(window.get("endDate"))
    if start is None or end is None:
        return None
    return start, end


def _discount_percentage(window: dict[str, Any]) -> float | None:
    setting = _dict(window.get("discountSetting"))
    value = setting.get("discountPercentage")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _select_active_free_window(
    groups: list[dict[str, Any]], now: datetime
) -> tuple[dict[str, Any], datetime, datetime] | None:
    for window in _windows(groups):
        bounds = _window_bounds(window)
        if bounds is None:
            continue
        start, end = bounds
        if not (start <= now < end):
            continue
        if _discount_percentage(window) != 0:
            continue
        return window, start, end
    return None


def _select_next_free_window(
    groups: list[dict[str, Any]], now: datetime
) -> tuple[dict[str, Any], datetime, datetime] | None:
    best: tuple[dict[str, Any], datetime, datetime] | None = None
    for window in _windows(groups):
        bounds = _window_bounds(window)
        if bounds is None:
            continue
        start, end = bounds
        if not start > now:
            continue
        if _discount_percentage(window) != 0:
            continue
        if best is None or start < best[1]:
            best = (window, start, end)
    return best


def _feed_game(element: dict[str, Any]) -> FreeGame:
    namespace = str(element.get("namespace") or "")
    offer_id = str(element.get("id") or "")
    total = _dict(_dict(_dict(element.get("price")).get("totalPrice")))
    catalog_items: list[str] = []
    for item in _list_of_dicts(element.get("items")):
        item_id = str(item.get("id") or "")
        item_namespace = str(item.get("namespace") or "")
        if item_id and (not item_namespace or item_namespace == namespace) and item_id not in catalog_items:
            catalog_items.append(item_id)
    return FreeGame(
        title=str(element.get("title") or ""),
        namespace=namespace,
        offer_id=offer_id,
        feed_namespace=namespace,
        feed_offer_id=offer_id,
        product_slug=clean_slug(_flex_string(element.get("productSlug"))),
        slug=clean_slug(_flex_string(element.get("urlSlug"))),
        offer_source="freeGamesPromotions",
        catalog_item_ids=tuple(catalog_items),
        is_code_redemption_only=bool(element.get("isCodeRedemptionOnly")),
        unresolved=False,
        unresolved_reason="",
        discount_price=_int(total.get("discountPrice")),
        original_price=_int(total.get("originalPrice")),
        currency=str(total.get("currencyCode") or ""),
        start=None,
        end=None,
    )


async def discover_free_games(
    client: EpicClient,
    country: str = DEFAULT_COUNTRY,
    locale: str = DEFAULT_LOCALE,
    *,
    now: datetime | None = None,
) -> Discovery:
    """拉取免费游戏 feed，解析当前与即将开始的 0% 赠送。"""
    checked_at = now or datetime.now(timezone.utc)
    elements = await client.fetch_free_games_elements(country, locale)
    active: list[FreeGame] = []
    upcoming: list[FreeGame] = []
    seen_active: set[str] = set()
    seen_upcoming: set[str] = set()
    for element in elements:
        game = _feed_game(element)
        promotions = _dict(element.get("promotions"))
        groups = _list_of_dicts(promotions.get("promotionalOffers"))
        upcoming_groups = _list_of_dicts(promotions.get("upcomingPromotionalOffers"))
        active_window = _select_active_free_window(groups, checked_at)
        if active_window is not None:
            _, start, end = active_window
            game = replace(game, start=start, end=end)
            if _looks_like_placeholder_offer(game, element):
                try:
                    resolved = await resolve_real_offer(client, country, locale, game, element)
                except Exception as exc:
                    game = replace(
                        game,
                        unresolved=True,
                        offer_source="unresolved",
                        catalog_item_ids=(),
                        unresolved_reason=str(exc) or "未找到匹配的真实商店 offer",
                    )
                else:
                    game = merge_resolved_offer(game, resolved, True)
            key = f"{game.namespace}/{game.offer_id}"
            if key not in seen_active:
                seen_active.add(key)
                active.append(game)
            continue
        next_window = _select_next_free_window(upcoming_groups, checked_at)
        if next_window is not None:
            _, start, end = next_window
            game = replace(game, start=start, end=end)
            key = f"{game.feed_namespace}/{game.feed_offer_id}"
            if key not in seen_upcoming:
                seen_upcoming.add(key)
                upcoming.append(game)
    return Discovery(country, locale, checked_at, tuple(active), tuple(upcoming))
