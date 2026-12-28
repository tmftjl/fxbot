"""Epic OAuth（SISU PKCE + DPoP）、商店、授权库与领取接口调用。"""

from __future__ import annotations

import re
import socket
from typing import Any
from datetime import datetime, timezone, timedelta
from dataclasses import dataclass
from urllib.parse import quote, parse_qs, urlsplit, urlencode

import httpx

from .dpop import DPoPSigner, random_token, pkce_challenge
from .constants import (
    TOKEN_URL,
    LAUNCHER_UA,
    SISU_SCOPES,
    CATALOG_BASE,
    EXCHANGE_URL,
    REDIRECT_PATH,
    STOREFRONT_UA,
    DEFAULT_LOCALE,
    FREE_GAMES_URL,
    SISU_CLIENT_ID,
    DEFAULT_COUNTRY,
    ENTITLEMENT_BASE,
    STORE_CONTENT_URL,
    STORE_GRAPHQL_URL,
    SISU_CLIENT_SECRET,
    NATIVE_PURCHASE_BASE,
    TOKEN_REFRESH_SKEW_SECONDS,
)
from ...utils.http import get_shared_async_client

STORE_SEARCH_QUERY = """query ResolveFreeGameOffer(
  $keywords: String!, $country: String!, $locale: String!, $allowCountries: String!
) {
  Catalog {
    searchStore(keywords: $keywords, country: $country, allowCountries: $allowCountries, locale: $locale, count: 20) {
      elements {
        title
        id
        namespace
        productSlug
        urlSlug
        isCodeRedemptionOnly
        offerType
        seller { id name }
        offerMappings { pageSlug pageType }
        catalogNs { mappings { pageSlug pageType } }
      }
    }
  }
}"""

OFFER_PRICE_QUERY = """query getOfferPrice($namespace: String!, $offerId: String!, $country: String!) {
  Catalog {
    catalogOffer(namespace: $namespace, id: $offerId) {
      id
      title
      price(country: $country) {
        totalPrice {
          originalPrice
          discountPrice
          currencyCode
          fmtPrice(locale: "zh-CN") { originalPrice discountPrice }
        }
      }
    }
  }
}"""


class EpicError(Exception):
    """Epic 调用失败的统一基类。"""


class EpicAuthExpired(EpicError):
    """refresh token 失效或被吊销，需要重新授权。"""


class EpicUnauthorized(EpicError):
    """访问令牌被接口拒绝，可尝试强制刷新一次。"""


class EpicApiError(EpicError):
    """接口返回了非预期结果。"""


class _TokenEndpointError(EpicError):
    def __init__(self, status: int, code: str = "", description: str = "") -> None:
        self.status = status
        self.code = code
        self.description = description
        message = f"HTTP {status}"
        if code:
            message += f"：{code}"
        if description:
            message += f"（{description}）"
        super().__init__(message)


def parse_rfc3339(value: Any) -> datetime | None:
    """解析 Epic 返回的 RFC3339 时间，兼容纳秒小数位。"""
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    text = re.sub(r"(\.\d{6})\d+", r"\1", text)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def format_rfc3339(value: datetime | None) -> str:
    if value is None:
        return ""
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def mask_account_id(account_id: str) -> str:
    if not account_id:
        return ""
    if len(account_id) <= 6:
        return "***"
    return "***" + account_id[-6:]


def _field(value: Any, key: str) -> Any:
    """Epic 响应大小写不统一（catalog / Catalog），按忽略大小写读取字段。"""
    if not isinstance(value, dict):
        return None
    if key in value:
        return value[key]
    lowered = key.lower()
    for name, item in value.items():
        if isinstance(name, str) and name.lower() == lowered:
            return item
    return None


def _summarize_error(raw: str) -> str:
    import json

    try:
        envelope = json.loads(raw)
    except ValueError:
        envelope = None
    if isinstance(envelope, dict):
        parts = []
        for key in ("errorCode", "error", "errorMessage", "error_description"):
            value = envelope.get(key)
            if value:
                parts.append(str(value))
        numeric = envelope.get("numericErrorCode")
        if numeric:
            parts.append(f"numeric={numeric}")
        if parts:
            return " | ".join(parts)
    text = raw.strip()
    return text[:300] + "..." if len(text) > 300 else text


def _is_auth_expired(error: _TokenEndpointError) -> bool:
    if error.status in (401, 403):
        return True
    text = (error.code + " " + error.description).lower()
    return any(
        marker in text
        for marker in ("invalid_grant", "invalid_refresh_token", "invalid_token", "unauthorized", "access_denied")
    )


@dataclass(frozen=True, slots=True)
class PendingLogin:
    verifier: str
    state: str
    redirect_uri: str
    auth_url: str
    dpop_private_key: str


def create_login() -> PendingLogin:
    """生成一次系统浏览器授权所需的 PKCE、state 与 DPoP 私钥。"""
    verifier = random_token(48)
    state = random_token(24)
    port = _free_loopback_port()
    redirect_uri = f"http://127.0.0.1:{port}{REDIRECT_PATH}"
    query = urlencode(
        {
            "client_id": SISU_CLIENT_ID,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scopes": SISU_SCOPES,
            "code_challenge": pkce_challenge(verifier),
            "code_challenge_method": "S256",
            "state": state,
            "lang": "zh-CN",
            "prompt": "select_account",
        }
    )
    signer = DPoPSigner.generate()
    return PendingLogin(verifier, state, redirect_uri, "https://www.epicgames.com/id/login?" + query, signer.to_pem())


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def parse_callback(raw_url: str, expected_state: str) -> str:
    """校验粘贴回来的本机回环回调地址，返回授权 code。"""
    raw = raw_url.strip().strip("\"'")
    if not raw:
        raise EpicError("没有输入回调地址")
    parts = urlsplit(raw)
    if parts.scheme not in {"http", "https"}:
        raise EpicError("需要粘贴以 http:// 开头的完整回调地址")
    if parts.path != REDIRECT_PATH:
        raise EpicError(f"回调地址路径不是 {REDIRECT_PATH}")
    query = parse_qs(parts.query)
    error = (query.get("error") or [""])[0]
    if error:
        description = (query.get("error_description") or [""])[0]
        raise EpicError(f"授权失败：{error + (': ' + description if description else '')}")
    state = (query.get("state") or [""])[0]
    if not state:
        raise EpicError("回调地址缺少 state 参数")
    if state != expected_state:
        raise EpicError("回调地址的 state 与本次授权不匹配，请复制本次登录跳转后的完整地址")
    code = (query.get("code") or [""])[0]
    if not code:
        raise EpicError("回调地址缺少 code 参数")
    return code


@dataclass(frozen=True, slots=True)
class OfferPrice:
    title: str
    discount_price: int
    original_price: int
    currency_code: str
    formatted_price: str = ""


@dataclass(frozen=True, slots=True)
class ClaimResponse:
    status_code: int
    quick_purchase_status: str = ""
    order_id: str = ""
    status: str = ""
    reason_code: str = ""
    numeric_error_code: int = 0
    error_code: str = ""
    error_message: str = ""
    message: str = ""
    raw_body: str = ""

    def summary(self) -> str:
        parts = [f"http={self.status_code}"]
        for key, value in (
            ("quickPurchaseStatus", self.quick_purchase_status),
            ("status", self.status),
            ("orderId", self.order_id),
            ("reasonCode", self.reason_code),
        ):
            if value:
                parts.append(f"{key}={value}")
        if self.numeric_error_code:
            parts.append(f"numericErrorCode={self.numeric_error_code}")
        for key, value in (
            ("errorCode", self.error_code),
            ("errorMessage", self.error_message),
            ("message", self.message),
        ):
            if value:
                parts.append(f"{key}={value}")
        if len(parts) == 1:
            text = self.raw_body.strip()
            if text:
                parts.append(text[:300] + ("..." if len(text) > 300 else ""))
        return " | ".join(parts)


def owned_entitlement(
    entitlements: list[dict[str, Any]],
    namespace: str,
    offer_id: str,
    catalog_item_ids: list[str] | tuple[str, ...] = (),
) -> dict[str, Any] | None:
    wanted = {offer_id, *catalog_item_ids} - {""}
    for item in entitlements:
        if not isinstance(item, dict):
            continue
        if str(item.get("namespace") or "") != namespace:
            continue
        if str(item.get("status") or "").upper() == "REVOKED":
            continue
        if str(item.get("catalogItemId") or "") in wanted:
            return item
    return None


class EpicClient:
    """封装一次运行所需的 Epic HTTP 调用。"""

    def __init__(self, http: httpx.AsyncClient, *, now=None) -> None:
        self._http = http
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._nonce = ""

    def _request_headers(self, token: str | None = None, *, ua: str = LAUNCHER_UA) -> dict[str, str]:
        headers = {"User-Agent": ua, "Accept": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        return headers

    async def _send(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        content: str | None = None,
        json_body: dict[str, Any] | None = None,
        timeout: float = 30.0,
        auth: tuple[str, str] | None = None,
    ) -> httpx.Response:
        try:
            return await self._http.request(
                method,
                url,
                headers=headers,
                content=content,
                json=json_body,
                timeout=timeout,
                auth=auth,
            )
        except httpx.HTTPError as exc:
            raise EpicApiError(f"请求 Epic 失败：{exc}") from exc

    @staticmethod
    def _json(response: httpx.Response) -> Any:
        try:
            return response.json()
        except ValueError:
            return None

    # ---- OAuth ----

    async def _token_request(self, form: dict[str, str], signer: DPoPSigner) -> dict[str, Any]:
        body = urlencode(form)
        for attempt in range(2):
            proof = signer.proof("POST", TOKEN_URL, self._nonce)
            headers = {
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
                "User-Agent": LAUNCHER_UA,
                "DPoP": proof,
            }
            response = await self._send(
                "POST",
                TOKEN_URL,
                headers=headers,
                content=body,
                auth=(SISU_CLIENT_ID, SISU_CLIENT_SECRET),
            )
            nonce = response.headers.get("DPoP-Nonce", "")
            if nonce:
                self._nonce = nonce
            parsed = self._json(response)
            if isinstance(parsed, dict):
                code = str(parsed.get("error") or parsed.get("errorCode") or "")
                description = str(parsed.get("error_description") or parsed.get("errorMessage") or "")
                if 200 <= response.status_code < 300 and not code and not description:
                    if not parsed.get("access_token"):
                        raise EpicApiError("令牌响应缺少 access_token")
                    return parsed
                if (
                    (code == "use_dpop_nonce" or "dpop-nonce" in description.lower())
                    and attempt == 0
                    and nonce
                ):
                    continue
                raise _TokenEndpointError(response.status_code, code, description)
            if response.status_code in (401, 403):
                raise _TokenEndpointError(response.status_code)
            raise EpicApiError(f"令牌接口返回了非 JSON 响应（HTTP {response.status_code}）")
        raise EpicApiError("令牌接口持续要求 DPoP nonce")

    async def _mint_exchange_code(self, eas_token: str) -> str:
        endpoint = EXCHANGE_URL + "?consumingClientId=" + quote(SISU_CLIENT_ID, safe="")
        response = await self._send("GET", endpoint, headers=self._request_headers(eas_token))
        parsed = self._json(response)
        if not isinstance(parsed, dict):
            raise EpicApiError(f"兑换码接口返回了非 JSON 响应（HTTP {response.status_code}）")
        if not 200 <= response.status_code < 300:
            raise EpicApiError(f"兑换码接口失败（HTTP {response.status_code}）：{_summarize_error(response.text)}")
        consuming = str(parsed.get("consumingClientId") or "")
        if consuming and consuming != SISU_CLIENT_ID:
            raise EpicApiError("兑换码的 consumingClientId 与客户端不匹配")
        code = str(parsed.get("code") or "")
        if not code:
            raise EpicApiError("兑换码接口没有返回 code")
        return code

    def _account_from_grant(
        self, grant: dict[str, Any], dpop_pem: str, previous: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        now = self._now()
        expires = parse_rfc3339(grant.get("expires_at"))
        if expires is None:
            ttl = int(grant.get("expires_in") or 0)
            expires = now + timedelta(seconds=ttl if ttl > 0 else 3600)
        refresh_expires = parse_rfc3339(grant.get("refresh_expires_at"))
        if refresh_expires is None:
            ttl = int(grant.get("refresh_expires_in") or 0)
            refresh_expires = now + timedelta(seconds=ttl) if ttl > 0 else None
        account = dict(previous or {})
        account.update(
            {
                "account_id": str(grant.get("account_id") or account.get("account_id") or ""),
                "display_name": str(
                    grant.get("display_name") or grant.get("displayName") or account.get("display_name") or ""
                ),
                "refresh_token": str(grant.get("refresh_token") or account.get("refresh_token") or ""),
                "access_token": str(grant.get("access_token") or ""),
                "expires_at": format_rfc3339(expires),
                "refresh_expires_at": format_rfc3339(refresh_expires),
                "dpop_private_key": dpop_pem,
                "country": str(account.get("country") or DEFAULT_COUNTRY),
                "locale": str(account.get("locale") or DEFAULT_LOCALE),
                "updated_at": format_rfc3339(now),
            }
        )
        return account

    async def exchange_authorization_code(
        self, code: str, verifier: str, redirect_uri: str, dpop_pem: str
    ) -> dict[str, Any]:
        try:
            signer = DPoPSigner.from_pem(dpop_pem)
        except ValueError as exc:
            raise EpicError(f"DPoP 私钥无效：{exc}") from exc
        try:
            eas = await self._token_request(
                {
                    "grant_type": "authorization_code",
                    "code": code,
                    "code_verifier": verifier,
                    "redirect_uri": redirect_uri,
                    "token_type": "eas",
                },
                signer,
            )
        except _TokenEndpointError as exc:
            raise EpicError(f"换取授权令牌失败：{exc}") from exc
        exchange_code = await self._mint_exchange_code(str(eas.get("access_token") or ""))
        try:
            grant = await self._token_request(
                {"grant_type": "exchange_code", "exchange_code": exchange_code, "token_type": "eg1"},
                signer,
            )
        except _TokenEndpointError as exc:
            raise EpicError(f"兑换 EG1 令牌失败：{exc}") from exc
        return self._account_from_grant(grant, dpop_pem)

    async def refresh(self, account: dict[str, Any]) -> dict[str, Any]:
        refresh_token = str(account.get("refresh_token") or "").strip()
        if not refresh_token:
            raise EpicAuthExpired("缺少 refresh_token，请重新授权")
        dpop_pem = str(account.get("dpop_private_key") or "").strip()
        if not dpop_pem:
            raise EpicAuthExpired("缺少 DPoP 私钥，请重新授权")
        try:
            signer = DPoPSigner.from_pem(dpop_pem)
        except ValueError as exc:
            raise EpicAuthExpired(f"DPoP 私钥无效，请重新授权：{exc}") from exc
        try:
            grant = await self._token_request(
                {"grant_type": "refresh_token", "refresh_token": refresh_token, "token_type": "eg1"},
                signer,
            )
        except _TokenEndpointError as exc:
            if _is_auth_expired(exc):
                raise EpicAuthExpired(f"refresh token 已失效，请重新授权（{exc}）") from exc
            raise EpicApiError(f"刷新令牌失败：{exc}") from exc
        next_account = self._account_from_grant(grant, dpop_pem, previous=account)
        previous_id = str(account.get("account_id") or "")
        returned_id = str(grant.get("account_id") or "")
        if previous_id and returned_id and returned_id != previous_id:
            raise EpicApiError("刷新令牌返回了不同的账号")
        return next_account

    async def ensure_fresh(self, account: dict[str, Any], *, force: bool = False) -> tuple[dict[str, Any], bool]:
        """access_token 仍有效时复用，否则刷新并返回轮换后的账号。"""
        expires = parse_rfc3339(account.get("expires_at"))
        now = self._now()
        if (
            not force
            and account.get("access_token")
            and expires is not None
            and now + timedelta(seconds=TOKEN_REFRESH_SKEW_SECONDS) < expires
        ):
            return account, False
        return await self.refresh(account), True

    # ---- 公开商店数据 ----

    async def fetch_free_games_elements(self, country: str, locale: str) -> list[dict[str, Any]]:
        query = urlencode({"locale": locale, "country": country, "allowCountries": country})
        response = await self._send("GET", f"{FREE_GAMES_URL}?{query}", headers=self._request_headers())
        if not 200 <= response.status_code < 300:
            raise EpicApiError(f"免费游戏接口返回 HTTP {response.status_code}")
        payload = self._json(response)
        elements = _field(_field(_field(_field(payload, "data"), "catalog"), "searchStore"), "elements")
        if not isinstance(elements, list):
            raise EpicApiError("免费游戏接口响应结构不正确")
        return [item for item in elements if isinstance(item, dict)]

    async def _store_graphql(self, payload: dict[str, Any], referer_locale: str = DEFAULT_LOCALE) -> dict[str, Any]:
        """调用商店 GraphQL；普通客户端被 Cloudflare 拦截时用浏览器 TLS 指纹兜底。"""
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": STOREFRONT_UA,
            "Origin": "https://store.epicgames.com",
            "Referer": f"https://store.epicgames.com/{quote(referer_locale, safe='')}/",
        }
        response = await self._send("POST", STORE_GRAPHQL_URL, headers=headers, json_body=payload)
        if 200 <= response.status_code < 300:
            parsed = self._json(response)
            if isinstance(parsed, dict):
                return parsed
        status = response.status_code
        try:
            import curl_cffi
        except Exception as exc:
            raise EpicApiError(f"商店 GraphQL 返回 HTTP {status}，且缺少浏览器 TLS 兜底依赖") from exc
        try:
            async with curl_cffi.AsyncSession(impersonate="chrome") as session:
                fallback = await session.post(STORE_GRAPHQL_URL, headers=headers, json=payload, timeout=30)
        except Exception as exc:
            raise EpicApiError(f"商店 GraphQL 请求失败（HTTP {status}）：{exc}") from exc
        if fallback.status_code < 200 or fallback.status_code >= 300:
            raise EpicApiError(f"商店 GraphQL 返回 HTTP {fallback.status_code}")
        try:
            parsed = fallback.json()
        except ValueError as exc:
            raise EpicApiError("商店 GraphQL 返回了非 JSON 响应") from exc
        if not isinstance(parsed, dict):
            raise EpicApiError("商店 GraphQL 返回了非 JSON 响应")
        return parsed

    async def search_store_elements(self, country: str, locale: str, keywords: str) -> list[dict[str, Any]]:
        payload = {
            "query": STORE_SEARCH_QUERY,
            "variables": {
                "keywords": keywords,
                "country": country,
                "locale": locale,
                "allowCountries": country,
            },
        }
        parsed = await self._store_graphql(payload, referer_locale=locale)
        errors = parsed.get("errors")
        if isinstance(errors, list) and errors:
            message = errors[0].get("message") if isinstance(errors[0], dict) else ""
            raise EpicApiError(f"商店搜索 GraphQL 错误：{message or 'unknown'}")
        elements = _field(_field(_field(_field(parsed, "data"), "catalog"), "searchStore"), "elements")
        if not isinstance(elements, list):
            raise EpicApiError("商店搜索响应结构不正确")
        return [item for item in elements if isinstance(item, dict)]

    async def fetch_store_content(self, locale: str, slug: str) -> dict[str, Any] | None:
        endpoint = f"{STORE_CONTENT_URL}/{quote(locale, safe='')}/content/products/{quote(slug, safe='')}"
        response = await self._send("GET", endpoint, headers=self._request_headers())
        if not 200 <= response.status_code < 300:
            return None
        parsed = self._json(response)
        return parsed if isinstance(parsed, dict) else None

    # ---- 登录后的接口 ----

    async def fetch_entitlements(self, account: dict[str, Any]) -> list[dict[str, Any]]:
        token = str(account.get("access_token") or "")
        account_id = str(account.get("account_id") or "")
        page_size = 1000
        results: list[dict[str, Any]] = []
        for start in range(0, 100000, page_size):
            endpoint = (
                f"{ENTITLEMENT_BASE}/entitlement/api/account/{quote(account_id, safe='')}/entitlements"
                f"?start={start}&count={page_size}"
            )
            response = await self._send("GET", endpoint, headers=self._request_headers(token))
            if response.status_code == 401:
                raise EpicUnauthorized("授权库接口返回 401")
            if not 200 <= response.status_code < 300:
                raise EpicApiError(f"读取授权库失败（HTTP {response.status_code}）：{_summarize_error(response.text)}")
            page = self._json(response)
            if not isinstance(page, list):
                raise EpicApiError("授权库返回了非列表响应")
            results.extend(item for item in page if isinstance(item, dict))
            if len(page) < page_size:
                break
        return results

    async def catalog_item_ids(
        self,
        account: dict[str, Any],
        namespace: str,
        offer_id: str,
        country: str = DEFAULT_COUNTRY,
        locale: str = DEFAULT_LOCALE,
    ) -> list[str]:
        token = str(account.get("access_token") or "")
        endpoint = (
            f"{CATALOG_BASE}/catalog/api/shared/namespace/{quote(namespace, safe='')}/bulk/offers"
            f"?id={quote(offer_id, safe='')}&country={quote(country, safe='')}&locale={quote(locale, safe='')}"
        )
        response = await self._send("GET", endpoint, headers=self._request_headers(token))
        if response.status_code == 401:
            raise EpicUnauthorized("商品目录接口返回 401")
        if not 200 <= response.status_code < 300:
            raise EpicApiError(f"查询商品目录失败（HTTP {response.status_code}）：{_summarize_error(response.text)}")
        offers = self._json(response)
        if not isinstance(offers, dict):
            raise EpicApiError("商品目录返回了非对象响应")
        offer = offers.get(offer_id)
        if not isinstance(offer, dict):
            for candidate in offers.values():
                if isinstance(candidate, dict) and str(candidate.get("id") or "").lower() == offer_id.lower():
                    offer = candidate
                    break
        if not isinstance(offer, dict):
            raise EpicApiError(f"商品目录中没有 offer {offer_id}")
        items = offer.get("items")
        result: list[str] = []
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                item_id = str(item.get("id") or "")
                item_namespace = str(item.get("namespace") or "")
                if item_id and (not item_namespace or item_namespace == namespace) and item_id not in result:
                    result.append(item_id)
        if not result:
            raise EpicApiError(f"offer {offer_id} 没有可用的 catalog item")
        return result

    async def verify_price(self, namespace: str, offer_id: str, country: str = DEFAULT_COUNTRY) -> OfferPrice:
        """下单前强制校验 0 元价格。"""
        payload = {
            "query": OFFER_PRICE_QUERY,
            "variables": {"namespace": namespace, "offerId": offer_id, "country": country},
        }
        parsed = await self._store_graphql(payload)
        errors = parsed.get("errors")
        if isinstance(errors, list) and errors:
            raise EpicApiError("价格校验返回了 GraphQL 错误")
        offer = _field(_field(_field(parsed, "data"), "Catalog"), "catalogOffer")
        total = _field(_field(offer, "price"), "totalPrice")
        if not isinstance(offer, dict) or not isinstance(total, dict):
            raise EpicApiError("价格校验响应缺少 offer 价格")
        returned_id = str(offer.get("id") or "")
        if returned_id and returned_id.lower() != offer_id.lower():
            raise EpicApiError(f"价格校验返回了意外的 offer id：{returned_id}")
        fmt = total.get("fmtPrice") if isinstance(total.get("fmtPrice"), dict) else {}
        try:
            discount_price = int(total.get("discountPrice") or 0)
            original_price = int(total.get("originalPrice") or 0)
        except (TypeError, ValueError) as exc:
            raise EpicApiError("价格校验的价格字段不是整数") from exc
        return OfferPrice(
            title=str(offer.get("title") or ""),
            discount_price=discount_price,
            original_price=original_price,
            currency_code=str(total.get("currencyCode") or ""),
            formatted_price=str(fmt.get("discountPrice") or ""),
        )

    async def claim_offer(self, account: dict[str, Any], namespace: str, offer_id: str) -> ClaimResponse:
        """调用启动器原生免费订单接口 quickPurchase。"""
        token = str(account.get("access_token") or "")
        account_id = str(account.get("account_id") or "")
        endpoint = f"{NATIVE_PURCHASE_BASE}/api/identities/{quote(account_id, safe='')}/quickPurchase"
        payload = {
            "salesChannel": "Windows-Store-EGSLauncherV2",
            "entitlementSource": "Windows-Store-EGSLauncherV2",
            "lineOffers": [{"offerId": offer_id, "quantity": 1, "namespace": namespace}],
        }
        response = await self._send(
            "POST",
            endpoint,
            headers=self._request_headers(token),
            json_body=payload,
            timeout=45.0,
        )
        raw = response.text
        parsed = self._json(response)
        data = parsed if isinstance(parsed, dict) else {}
        nested = data.get("purchaseResponse") if isinstance(data.get("purchaseResponse"), dict) else {}
        result = ClaimResponse(
            status_code=response.status_code,
            quick_purchase_status=str(data.get("quickPurchaseStatus") or ""),
            order_id=str(data.get("orderId") or nested.get("orderId") or ""),
            status=str(data.get("status") or nested.get("status") or ""),
            reason_code=str(data.get("reasonCode") or ""),
            numeric_error_code=int(data.get("numericErrorCode") or 0),
            error_code=str(data.get("errorCode") or ""),
            error_message=str(data.get("errorMessage") or ""),
            message=str(data.get("message") or ""),
            raw_body=raw,
        )
        if response.status_code == 401:
            raise EpicUnauthorized(f"下单接口返回 401：{result.summary()}")
        if not 200 <= response.status_code < 300:
            detail = result.error_message or result.message or _summarize_error(raw)
            raise EpicApiError(f"下单接口失败（HTTP {response.status_code}）：{detail}")
        return result

    async def wait_for_ownership(
        self,
        account: dict[str, Any],
        namespace: str,
        offer_id: str,
        catalog_item_ids: list[str] | tuple[str, ...],
        *,
        attempts: int = 8,
        interval: float = 2.5,
    ) -> dict[str, Any] | None:
        """下单后轮询授权库，只有出现 ACTIVE 授权才算领取成功。"""
        import asyncio

        last_error: EpicError | None = None
        for attempt in range(1, max(attempts, 1) + 1):
            try:
                entitlements = await self.fetch_entitlements(account)
                found = owned_entitlement(entitlements, namespace, offer_id, catalog_item_ids)
                if found is not None:
                    return found
                last_error = None
            except EpicUnauthorized:
                raise
            except EpicError as exc:
                last_error = exc
            if attempt < attempts:
                await asyncio.sleep(interval)
        if last_error is not None:
            raise last_error
        return None


async def create_client(*, now=None) -> EpicClient:
    http = await get_shared_async_client()
    return EpicClient(http, now=now)
