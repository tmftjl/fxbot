"""Epic 周免插件原生回归：DPoP、发现解析、领取流程、命令与推送。"""

from __future__ import annotations

import json
import base64
import hashlib
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from datetime import datetime, timezone, timedelta
from urllib.parse import parse_qs, urlsplit
from unittest.mock import AsyncMock, patch

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from fxbot.core import Event, Message, SessionTarget, HandlerContext
from fxbot.core.router import _Finished
from fxbot.core.plugins import LoadedPlugin, PluginDefinition
from fxbot.core.matching import MatchResult
from fxbot.plugins.epic_freebies import claimer as claimer_module, commands as epic_commands
from fxbot.plugins.epic_freebies.api import (
    EpicError,
    EpicClient,
    OfferPrice,
    EpicApiError,
    ClaimResponse,
    EpicAuthExpired,
    EpicUnauthorized,
    create_login,
    parse_rfc3339,
    format_rfc3339,
    parse_callback,
    owned_entitlement,
)
from fxbot.plugins.epic_freebies.dpop import DPoPSigner, b64url, pkce_challenge
from fxbot.plugins.epic_freebies.store import EpicStore
from fxbot.plugins.epic_freebies.claimer import RunSummary, EpicClaimer
from fxbot.plugins.epic_freebies.discover import (
    FreeGame,
    Discovery,
    discover_free_games,
    normalize_store_slug,
)

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def make_event(
    text: str, *, kind: str = "group", target_id: str = "300", user_id: str = "200", platform: str = "onebot11"
) -> Event:
    return Event(
        None,
        "MSG",
        "message",
        platform,
        "100",
        user_id,
        "测试用户",
        SessionTarget(platform, "100", kind, target_id),
        message=Message.text(text),
    )


def make_bot() -> SimpleNamespace:
    return SimpleNamespace(platform="onebot11", bot_id="100", send=AsyncMock())


def free_game(**overrides) -> FreeGame:
    values = {
        "title": "测试游戏",
        "namespace": "ns",
        "offer_id": "offer",
        "feed_namespace": "ns",
        "feed_offer_id": "offer",
        "product_slug": "test",
        "slug": "test",
        "offer_source": "freeGamesPromotions",
        "catalog_item_ids": (),
        "is_code_redemption_only": False,
        "unresolved": False,
        "unresolved_reason": "",
        "discount_price": 0,
        "original_price": 0,
        "currency": "USD",
        "start": NOW - timedelta(days=1),
        "end": NOW + timedelta(days=5),
    }
    values.update(overrides)
    return FreeGame(**values)


def account_record(**overrides) -> dict:
    values = {
        "account_id": "acc-123456",
        "display_name": "玩家",
        "access_token": "token-1",
        "refresh_token": "refresh-1",
        "expires_at": format_rfc3339(NOW + timedelta(hours=1)),
        "refresh_expires_at": format_rfc3339(NOW + timedelta(days=30)),
        "dpop_private_key": "PEM",
        "country": "CN",
        "locale": "zh-CN",
    }
    values.update(overrides)
    return values


def activities(start: datetime, end: datetime, discount: float = 0) -> dict:
    return {
        "promotionalOffers": [
            {
                "promotionalOffers": [
                    {
                        "startDate": format_rfc3339(start),
                        "endDate": format_rfc3339(end),
                        "discountSetting": {"discountType": "PERCENTAGE", "discountPercentage": discount},
                    }
                ]
            }
        ],
        "upcomingPromotionalOffers": [],
    }


def feed_element(**overrides) -> dict:
    element = {
        "title": "Free Game",
        "id": "offer-1",
        "namespace": "ns-1",
        "productSlug": "free-game",
        "urlSlug": "free-game",
        "isCodeRedemptionOnly": False,
        "offerType": "BASE_GAME",
        "seller": {"name": "Dev"},
        "price": {"totalPrice": {"discountPrice": 0, "originalPrice": 4999, "currencyCode": "USD"}},
        "promotions": activities(NOW - timedelta(days=1), NOW + timedelta(days=5)),
        "catalogNs": {"mappings": []},
        "offerMappings": [],
        "items": [{"id": "item-1", "namespace": "ns-1"}],
    }
    element.update(overrides)
    return element


def mock_client(handler, *, now=None) -> EpicClient:
    transport = httpx.MockTransport(handler)
    return EpicClient(httpx.AsyncClient(transport=transport), now=now or (lambda: NOW))


class DPoPTests(unittest.TestCase):
    def test_proof_is_verifiable_es256_dpop(self) -> None:
        signer = DPoPSigner.from_pem(DPoPSigner.generate().to_pem())
        proof = signer.proof("POST", "https://account.example.test/account/api/oauth/token?x=1", "nonce-1")
        header_b64, claims_b64, signature_b64 = proof.split(".")
        header = json.loads(_b64decode(header_b64))
        claims = json.loads(_b64decode(claims_b64))
        self.assertEqual(header["typ"], "dpop+jwt")
        self.assertEqual(header["alg"], "ES256")
        self.assertEqual(header["jwk"]["kty"], "EC")
        self.assertEqual(header["jwk"]["crv"], "P-256")
        self.assertNotIn("d", header["jwk"])
        self.assertEqual(claims["htm"], "POST")
        self.assertEqual(claims["htu"], "https://account.example.test/account/api/oauth/token")
        self.assertEqual(claims["nonce"], "nonce-1")
        public = ec.EllipticCurvePublicNumbers(
            int.from_bytes(_b64decode(header["jwk"]["x"]), "big"),
            int.from_bytes(_b64decode(header["jwk"]["y"]), "big"),
            ec.SECP256R1(),
        ).public_key()
        raw = _b64decode(signature_b64)
        self.assertEqual(len(raw), 64)
        der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
        public.verify(der, f"{header_b64}.{claims_b64}".encode("ascii"), ec.ECDSA(hashes.SHA256()))

    def test_pkce_challenge_and_login_link(self) -> None:
        self.assertEqual(pkce_challenge("abc"), b64url(hashlib.sha256(b"abc").digest()))
        login = create_login()
        parts = urlsplit(login.auth_url)
        query = parse_qs(parts.query)
        self.assertEqual(parts.netloc, "www.epicgames.com")
        self.assertEqual(query["state"], [login.state])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(query["redirect_uri"], [login.redirect_uri])
        self.assertTrue(login.redirect_uri.startswith("http://127.0.0.1:"))
        self.assertTrue(login.redirect_uri.endswith("/launcher/authorized"))
        self.assertIn("BEGIN PRIVATE KEY", login.dpop_private_key)
        DPoPSigner.from_pem(login.dpop_private_key)

    def test_parse_callback_variants(self) -> None:
        state = "state-1"
        code = parse_callback(f"http://127.0.0.1:1234/launcher/authorized?code=c1&state={state}", state)
        self.assertEqual(code, "c1")
        with self.assertRaises(EpicError) as wrong_path:
            parse_callback(f"http://127.0.0.1:1234/other?code=c1&state={state}", state)
        self.assertIn("/launcher/authorized", str(wrong_path.exception))
        with self.assertRaises(EpicError) as wrong_state:
            parse_callback("http://127.0.0.1:1234/launcher/authorized?code=c1&state=other", state)
        self.assertIn("state", str(wrong_state.exception))
        with self.assertRaises(EpicError):
            parse_callback(f"http://127.0.0.1:1234/launcher/authorized?state={state}", state)
        with self.assertRaises(EpicError):
            parse_callback(f"http://127.0.0.1:1234/launcher/authorized?error=denied&state={state}", state)
        with self.assertRaises(EpicError):
            parse_callback("not-a-url", state)

    def test_parse_rfc3339_handles_nanoseconds(self) -> None:
        parsed = parse_rfc3339("2026-12-31T12:00:00.123456789Z")
        self.assertEqual(parsed.microsecond, 123456)
        self.assertEqual(parsed.tzinfo, timezone.utc)
        self.assertIsNone(parse_rfc3339(""))
        self.assertIsNone(parse_rfc3339("bad"))

    def test_owned_entitlement_matches_catalog_item_and_ignores_revoked(self) -> None:
        entitlements = [
            {"namespace": "ns", "catalogItemId": "cat-1", "status": "REVOKED"},
            {"namespace": "other", "catalogItemId": "cat-1", "status": "ACTIVE"},
            {"namespace": "ns", "catalogItemId": "cat-1", "status": "ACTIVE"},
        ]
        found = owned_entitlement(entitlements, "ns", "offer", ["cat-1"])
        self.assertIsNotNone(found)
        self.assertEqual(found["status"], "ACTIVE")
        self.assertIsNone(owned_entitlement(entitlements, "ns", "offer", ["cat-2"]))

    def test_normalize_store_slug(self) -> None:
        self.assertEqual(normalize_store_slug(" p/Some-Game/ "), "some-game")
        self.assertEqual(normalize_store_slug("p/Some-Game/home"), "some-game")


class DiscoverTests(unittest.IsolatedAsyncioTestCase):
    async def test_active_upcoming_and_non_free_entries(self) -> None:
        feed = {
            "data": {
                "Catalog": {
                    "searchStore": {
                        "elements": [
                            feed_element(),
                            feed_element(
                                title="Next Game",
                                id="offer-2",
                                namespace="ns-2",
                                productSlug="next-game",
                                urlSlug="next-game",
                                items=[],
                                promotions={
                                    "promotionalOffers": [],
                                    "upcomingPromotionalOffers": [
                                        {
                                            "promotionalOffers": [
                                                {
                                                    "startDate": format_rfc3339(NOW + timedelta(days=5)),
                                                    "endDate": format_rfc3339(NOW + timedelta(days=12)),
                                                    "discountSetting": {"discountPercentage": 0},
                                                }
                                            ]
                                        }
                                    ],
                                },
                            ),
                            feed_element(
                                title="Half Off",
                                id="offer-3",
                                namespace="ns-3",
                                promotions=activities(NOW - timedelta(days=1), NOW + timedelta(days=5), 50),
                            ),
                        ]
                    }
                }
            }
        }

        async def handler(request: httpx.Request) -> httpx.Response:
            self.assertIn("freeGamesPromotions", str(request.url))
            return httpx.Response(200, json=feed)

        discovery = await discover_free_games(mock_client(handler), now=NOW)
        self.assertEqual([game.title for game in discovery.active], ["Free Game"])
        self.assertEqual([game.title for game in discovery.upcoming], ["Next Game"])
        active = discovery.active[0]
        self.assertEqual(active.key, "ns-1/offer-1")
        self.assertEqual(active.catalog_item_ids, ("item-1",))
        self.assertEqual(active.end, NOW + timedelta(days=5))
        upcoming = discovery.upcoming[0]
        self.assertEqual(upcoming.start, NOW + timedelta(days=5))

    async def test_placeholder_offer_resolved_via_store_search(self) -> None:
        placeholder = feed_element(
            title="Real Game",
            id="placeholder-offer",
            namespace="placeholder-ns",
            productSlug="p/real-game",
            urlSlug="real-game",
            isCodeRedemptionOnly=True,
            offerType="OTHERS",
            items=[],
            price={"totalPrice": {"discountPrice": 0, "originalPrice": 0, "currencyCode": "USD"}},
        )
        feed = {"data": {"catalog": {"searchStore": {"elements": [placeholder]}}}}
        search_result = {
            "data": {
                "catalog": {
                    "searchStore": {
                        "elements": [
                            {
                                "title": "Real Game",
                                "id": "real-offer",
                                "namespace": "real-ns",
                                "productSlug": "p/real-game",
                                "urlSlug": "real-game",
                                "isCodeRedemptionOnly": False,
                                "offerType": "BASE_GAME",
                                "seller": {"id": "dev", "name": "Dev"},
                                "offerMappings": [{"pageSlug": "real-game", "pageType": "productHome"}],
                                "catalogNs": {"mappings": []},
                            }
                        ]
                    }
                }
            }
        }

        async def handler(request: httpx.Request) -> httpx.Response:
            if "freeGamesPromotions" in str(request.url):
                return httpx.Response(200, json=feed)
            body = json.loads(request.content)
            self.assertIn("ResolveFreeGameOffer", body["query"])
            return httpx.Response(200, json=search_result)

        discovery = await discover_free_games(mock_client(handler), now=NOW)
        game = discovery.active[0]
        self.assertFalse(game.unresolved)
        self.assertEqual(game.namespace, "real-ns")
        self.assertEqual(game.offer_id, "real-offer")
        self.assertEqual(game.offer_source, "store-graphql:real-game")
        self.assertEqual(game.catalog_item_ids, ())

    async def test_placeholder_offer_falls_back_to_store_content(self) -> None:
        placeholder = feed_element(
            title="Real Game",
            id="placeholder-offer",
            namespace="placeholder-ns",
            productSlug="p/real-game",
            urlSlug="real-game",
            isCodeRedemptionOnly=True,
            offerType="OTHERS",
            items=[],
            price={"totalPrice": {"discountPrice": 0, "originalPrice": 0, "currencyCode": "USD"}},
        )
        feed = {"data": {"catalog": {"searchStore": {"elements": [placeholder]}}}}
        content = {
            "namespace": "content-ns",
            "productName": "Real Game",
            "pages": [
                {
                    "data": {
                        "editions": {
                            "editions": [
                                {
                                    "offerId": "content-offer",
                                    "namespace": "content-ns",
                                    "title": "Real Game",
                                    "slug": "/p/real-game",
                                }
                            ]
                        },
                        "offer": {},
                    }
                }
            ],
        }

        async def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "freeGamesPromotions" in url:
                return httpx.Response(200, json=feed)
            if "store.epicgames.com/graphql" in url:
                return httpx.Response(
                    200,
                    json={"data": {"catalog": {"searchStore": {"elements": []}}}},
                )
            if "store-content" in url:
                return httpx.Response(200, json=content)
            return httpx.Response(404)

        discovery = await discover_free_games(mock_client(handler), now=NOW)
        game = discovery.active[0]
        self.assertFalse(game.unresolved)
        self.assertEqual(game.namespace, "content-ns")
        self.assertEqual(game.offer_id, "content-offer")
        self.assertEqual(game.offer_source, "store-content:real-game")

    async def test_unresolved_placeholder_is_never_purchased(self) -> None:
        placeholder = feed_element(
            title="Mystery Game",
            id="placeholder-offer",
            namespace="placeholder-ns",
            productSlug=[],
            urlSlug=[],
            isCodeRedemptionOnly=True,
            offerType="OTHERS",
            items=[],
            price={"totalPrice": {"discountPrice": 0, "originalPrice": 0, "currencyCode": "USD"}},
        )
        feed = {"data": {"catalog": {"searchStore": {"elements": [placeholder]}}}}

        async def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "freeGamesPromotions" in url:
                return httpx.Response(200, json=feed)
            if "store.epicgames.com/graphql" in url:
                return httpx.Response(200, json={"data": {"catalog": {"searchStore": {"elements": []}}}})
            return httpx.Response(404)

        discovery = await discover_free_games(mock_client(handler), now=NOW)
        game = discovery.active[0]
        self.assertTrue(game.unresolved)
        self.assertEqual(game.offer_source, "unresolved")
        self.assertEqual(game.namespace, "placeholder-ns")
        self.assertEqual(game.catalog_item_ids, ())
        self.assertTrue(game.unresolved_reason)

    async def test_public_price_check_parses_total_price(self) -> None:
        offer_price = {
            "data": {
                "Catalog": {
                    "catalogOffer": {
                        "id": "offer-1",
                        "title": "Free Game",
                        "price": {
                            "totalPrice": {
                                "originalPrice": 4999,
                                "discountPrice": 0,
                                "currencyCode": "USD",
                                "fmtPrice": {"originalPrice": "$49.99", "discountPrice": "$0.00"},
                            }
                        },
                    }
                }
            }
        }

        async def handler(request: httpx.Request) -> httpx.Response:
            self.assertIn("getOfferPrice", json.loads(request.content)["query"])
            return httpx.Response(200, json=offer_price)

        price = await mock_client(handler).verify_price("ns-1", "offer-1", "US")
        self.assertEqual(price.discount_price, 0)
        self.assertEqual(price.original_price, 4999)
        self.assertEqual(price.formatted_price, "$0.00")

    async def test_price_check_rejects_nonzero_or_mismatched_offer(self) -> None:
        non_zero = {
            "data": {
                "Catalog": {
                    "catalogOffer": {
                        "id": "offer-1",
                        "title": "Free Game",
                        "price": {
                            "totalPrice": {
                                "originalPrice": 4999,
                                "discountPrice": 1999,
                                "currencyCode": "USD",
                                "fmtPrice": {"discountPrice": "$19.99"},
                            }
                        },
                    }
                }
            }
        }

        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=non_zero)

        price = await mock_client(handler).verify_price("ns-1", "offer-1", "US")
        self.assertEqual(price.discount_price, 1999)
        with self.assertRaises(EpicApiError):
            await mock_client(handler).verify_price("ns-1", "other-offer", "US")


class FakeClient:
    """可编程的 EpicClient 替身，覆盖领取各分支。"""

    def __init__(
        self,
        *,
        refresh_error: Exception | None = None,
        price: OfferPrice | Exception | None = None,
        claim_error: Exception | None = None,
        entitlements: list[dict] | None = None,
        owned_result: dict | None = None,
        unauthorized_once: bool = False,
    ) -> None:
        self.refresh_error = refresh_error
        self.price = price if price is not None else OfferPrice("测试游戏", 0, 4999, "USD", "$0.00")
        self.claim_error = claim_error
        self.entitlements = list(entitlements or [])
        self.owned_result = owned_result
        self.unauthorized_once = unauthorized_once
        self.forced_refresh = False
        self.calls: list[tuple] = []

    async def ensure_fresh(self, account: dict, *, force: bool = False) -> tuple[dict, bool]:
        if self.refresh_error is not None:
            raise self.refresh_error
        if force:
            self.forced_refresh = True
            updated = dict(account)
            updated["access_token"] = "token-2"
            return updated, True
        return account, False

    async def fetch_entitlements(self, account: dict) -> list[dict]:
        self.calls.append(("entitlements",))
        if self.unauthorized_once and not self.forced_refresh:
            raise EpicUnauthorized("授权库接口返回 401")
        return list(self.entitlements)

    async def catalog_item_ids(self, account: dict, namespace: str, offer_id: str, country: str, locale: str):
        self.calls.append(("catalog", namespace, offer_id))
        return [f"cat-{offer_id}"]

    async def verify_price(self, namespace: str, offer_id: str, country: str) -> OfferPrice:
        self.calls.append(("price", namespace, offer_id))
        if isinstance(self.price, Exception):
            raise self.price
        return self.price

    async def claim_offer(self, account: dict, namespace: str, offer_id: str) -> ClaimResponse:
        self.calls.append(("claim", namespace, offer_id))
        if self.claim_error is not None:
            raise self.claim_error
        return ClaimResponse(200, quick_purchase_status="SUCCESS", order_id="order-1")

    async def wait_for_ownership(self, account, namespace, offer_id, catalog_ids, *, attempts=8, interval=2.5):
        self.calls.append(("wait", namespace, offer_id, tuple(catalog_ids)))
        return self.owned_result


def fake_notifications() -> SimpleNamespace:
    return SimpleNamespace(
        application=SimpleNamespace(bots=[SimpleNamespace(platform="onebot11", bot_id="100")]),
        send=AsyncMock(return_value=True),
    )


def sent_text(notifications: SimpleNamespace) -> str:
    return notifications.send.await_args.args[2].plain_text()


class ClaimerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = EpicStore(Path(directory.name))
        self.store.save_account("200", account_record())
        self.store.add_subscription("200")
        self.claimer = EpicClaimer(self.store)

    async def run_claim(self, client: FakeClient, *, notifications=None, game: FreeGame | None = None):
        active = (game or free_game(),)
        discovery = Discovery("CN", "zh-CN", NOW, active, ())
        with patch.object(claimer_module, "discover_free_games", AsyncMock(return_value=discovery)):
            return await self.claimer.run(client, "200", notifications=notifications, now=NOW)

    async def test_successful_claim_pushes_once_and_owned_after_is_silent(self) -> None:
        notifications = fake_notifications()
        client = FakeClient(owned_result={"namespace": "ns", "catalogItemId": "cat-offer", "status": "ACTIVE"})
        summary = await self.run_claim(client, notifications=notifications)
        self.assertEqual(summary.status, "ok")
        self.assertEqual([result.status for result in summary.results], ["claimed"])
        self.assertTrue(summary.pushed)
        self.assertEqual(notifications.send.await_count, 1)
        text = sent_text(notifications)
        self.assertIn("已领取", text)
        self.assertIn("测试游戏", text)
        target = notifications.send.await_args.args[1]
        self.assertEqual((target.kind, target.target_id), ("private", "200"))
        self.assertIn(("claim", "ns", "offer"), client.calls)

        owned_client = FakeClient(
            entitlements=[{"namespace": "ns", "catalogItemId": "cat-offer", "status": "ACTIVE"}],
        )
        second = await self.run_claim(owned_client, notifications=notifications)
        self.assertEqual([result.status for result in second.results], ["owned"])
        self.assertFalse(second.pushed)
        self.assertEqual(notifications.send.await_count, 1)
        self.assertNotIn(("claim", "ns", "offer"), owned_client.calls)

    async def test_first_run_owned_game_notifies_once(self) -> None:
        notifications = fake_notifications()
        client = FakeClient(entitlements=[{"namespace": "ns", "catalogItemId": "cat-offer", "status": "ACTIVE"}])
        first = await self.run_claim(client, notifications=notifications)
        self.assertEqual([result.status for result in first.results], ["owned"])
        self.assertEqual(notifications.send.await_count, 1)
        self.assertIn("已拥有", sent_text(notifications))
        second = await self.run_claim(client, notifications=notifications)
        self.assertFalse(second.pushed)
        self.assertEqual(notifications.send.await_count, 1)

    async def test_nonzero_price_is_never_purchased(self) -> None:
        notifications = fake_notifications()
        client = FakeClient(price=OfferPrice("测试游戏", 1999, 4999, "USD", "$19.99"))
        summary = await self.run_claim(client, notifications=notifications)
        self.assertEqual([result.status for result in summary.results], ["price_rejected"])
        self.assertIn("$19.99", summary.results[0].detail)
        self.assertNotIn(("claim", "ns", "offer"), client.calls)
        self.assertIn("已跳过", sent_text(notifications))

    async def test_claim_failure_notifies_once_per_window(self) -> None:
        notifications = fake_notifications()
        client = FakeClient(claim_error=EpicApiError("下单接口失败（HTTP 429）"))
        summary = await self.run_claim(client, notifications=notifications)
        self.assertEqual([result.status for result in summary.results], ["failed"])
        self.assertIn("下单失败", summary.results[0].detail)
        self.assertEqual(notifications.send.await_count, 1)
        self.assertIn("领取失败", sent_text(notifications))
        await self.run_claim(client, notifications=notifications)
        self.assertEqual(notifications.send.await_count, 1)

    async def test_failure_then_success_notifies_both(self) -> None:
        notifications = fake_notifications()
        failing = FakeClient(claim_error=EpicApiError("boom"))
        await self.run_claim(failing, notifications=notifications)
        succeeding = FakeClient(owned_result={"namespace": "ns", "catalogItemId": "cat-offer", "status": "ACTIVE"})
        summary = await self.run_claim(succeeding, notifications=notifications)
        self.assertEqual([result.status for result in summary.results], ["claimed"])
        self.assertTrue(summary.pushed)
        self.assertEqual(notifications.send.await_count, 2)
        self.assertIn("已领取", sent_text(notifications))

    async def test_unresolved_placeholder_reports_without_purchase(self) -> None:
        notifications = fake_notifications()
        game = free_game(unresolved=True, unresolved_reason="神秘游戏标题尚未揭晓")
        client = FakeClient()
        summary = await self.run_claim(client, notifications=notifications, game=game)
        self.assertEqual([result.status for result in summary.results], ["unresolved"])
        self.assertNotIn(("claim", "ns", "offer"), client.calls)
        self.assertIn("未解析", sent_text(notifications))

    async def test_auth_expired_notifies_once_per_day(self) -> None:
        notifications = fake_notifications()
        client = FakeClient(refresh_error=EpicAuthExpired("refresh token 已失效，请重新授权"))
        first = await self.run_claim(client, notifications=notifications)
        self.assertEqual(first.status, "auth_expired")
        self.assertTrue(first.pushed)
        self.assertIn("授权已失效", sent_text(notifications))
        second = await self.run_claim(client, notifications=notifications)
        self.assertEqual(second.status, "auth_expired")
        self.assertFalse(second.pushed)
        self.assertEqual(notifications.send.await_count, 1)
        self.assertIn("refresh token", self.store.meta("200")["last_error"])

    async def test_unauthorized_triggers_one_forced_refresh(self) -> None:
        notifications = fake_notifications()
        client = FakeClient(
            owned_result={"namespace": "ns", "catalogItemId": "cat-offer", "status": "ACTIVE"},
            unauthorized_once=True,
        )
        summary = await self.run_claim(client, notifications=notifications)
        self.assertEqual(summary.status, "ok")
        self.assertEqual([result.status for result in summary.results], ["claimed"])
        self.assertTrue(client.forced_refresh)
        self.assertEqual(self.store.load_account("200")["access_token"], "token-2")
        self.assertTrue(summary.pushed)

    async def test_missing_account_and_without_subscribers(self) -> None:
        empty_store = EpicStore(self.store.directory / "empty")
        claimer = EpicClaimer(empty_store)
        summary = await claimer.run(FakeClient(), "200", now=NOW)
        self.assertEqual(summary.status, "no_account")
        self.assertFalse(summary.pushed)

        silent_store = EpicStore(self.store.directory / "silent")
        silent_store.save_account("200", account_record())
        silent_claimer = EpicClaimer(silent_store)
        client = FakeClient(owned_result={"namespace": "ns", "catalogItemId": "cat-offer", "status": "ACTIVE"})
        discovery = Discovery("CN", "zh-CN", NOW, (free_game(),), ())
        notifications = fake_notifications()
        with patch.object(claimer_module, "discover_free_games", AsyncMock(return_value=discovery)):
            summary = await silent_claimer.run(client, "200", notifications=notifications, now=NOW)
        self.assertEqual(summary.status, "ok")
        self.assertFalse(summary.pushed)
        notifications.send.assert_not_awaited()
        self.assertEqual(silent_store.meta("200")["last_result"], "测试游戏：已领取")

    async def test_no_active_games_returns_friendly_text(self) -> None:
        discovery = Discovery("CN", "zh-CN", NOW, (), ())
        with patch.object(claimer_module, "discover_free_games", AsyncMock(return_value=discovery)):
            summary = await self.claimer.run(FakeClient(), "200", notifications=fake_notifications(), now=NOW)
        self.assertEqual(summary.status, "no_games")
        self.assertIn("没有正在赠送", summary.text)
        self.assertEqual(self.store.meta("200")["last_result"], "无正在赠送的免费游戏")

    async def test_discovery_error_is_recorded(self) -> None:
        with patch.object(claimer_module, "discover_free_games", AsyncMock(side_effect=EpicApiError("网络故障"))):
            summary = await self.claimer.run(FakeClient(), "200", notifications=fake_notifications(), now=NOW)
        self.assertEqual(summary.status, "error")
        self.assertIn("网络故障", summary.text)
        self.assertIn("网络故障", self.store.meta("200")["last_error"])

    async def test_multiple_accounts_claim_and_push_separately(self) -> None:
        self.store.save_account("201", account_record(account_id="acc-654321", display_name="玩家2"))
        self.store.add_subscription("201")
        notifications = fake_notifications()
        client = FakeClient(owned_result={"namespace": "ns", "catalogItemId": "cat-offer", "status": "ACTIVE"})
        discovery = Discovery("CN", "zh-CN", NOW, (free_game(),), ())
        discover = AsyncMock(return_value=discovery)
        with patch.object(claimer_module, "discover_free_games", discover):
            summaries = await self.claimer.run_all(notifications=notifications, client=client, now=NOW, delay=0)
        self.assertEqual([summary.status for summary in summaries], ["ok", "ok"])
        self.assertEqual([summary.results[0].status for summary in summaries], ["claimed", "claimed"])
        targets = [(call.args[1].kind, call.args[1].target_id) for call in notifications.send.await_args_list]
        self.assertEqual(targets, [("private", "200"), ("private", "201")])
        self.assertEqual(notifications.send.await_count, 2)
        self.assertEqual(discover.await_count, 1)
        self.assertEqual(sum(1 for call in client.calls if call[0] == "catalog"), 1)
        self.assertEqual(sum(1 for call in client.calls if call[0] == "price"), 1)
        self.assertEqual(sum(1 for call in client.calls if call[0] == "claim"), 2)
        end_ts = int(free_game().end.timestamp())
        record_key = f"ns/offer/{end_ts}"
        self.assertEqual(self.store.get_record("200", record_key)["status"], "claimed")
        self.assertEqual(self.store.get_record("201", record_key)["status"], "claimed")
        self.assertEqual(self.store.meta("200")["last_result"], "测试游戏：已领取")
        self.assertEqual(self.store.meta("201")["last_result"], "测试游戏：已领取")

    async def test_unsubscribed_account_claims_without_push(self) -> None:
        self.store.save_account("201", account_record(account_id="acc-654321"))
        self.store.remove_subscription("200")
        notifications = fake_notifications()
        client = FakeClient(owned_result={"namespace": "ns", "catalogItemId": "cat-offer", "status": "ACTIVE"})
        discovery = Discovery("CN", "zh-CN", NOW, (free_game(),), ())
        with patch.object(claimer_module, "discover_free_games", AsyncMock(return_value=discovery)):
            summaries = await self.claimer.run_all(notifications=notifications, client=client, now=NOW, delay=0)
        self.assertEqual([summary.status for summary in summaries], ["ok", "ok"])
        self.assertFalse(any(summary.pushed for summary in summaries))
        notifications.send.assert_not_awaited()
        self.assertEqual(self.store.meta("201")["last_result"], "测试游戏：已领取")

    async def test_run_all_skips_when_no_accounts_bound(self) -> None:
        empty_store = EpicStore(self.store.directory / "empty")
        claimer = EpicClaimer(empty_store)
        summaries = await claimer.run_all(notifications=fake_notifications(), client=FakeClient(), now=NOW, delay=0)
        self.assertEqual(summaries, [])


class CommandTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = EpicStore(Path(directory.name))
        self.claimer = EpicClaimer(self.store)
        self.commands = epic_commands.EpicCommands(self.store, self.claimer)
        self.bot = make_bot()

    async def reply(
        self,
        handler,
        *,
        text: str = "",
        groups: tuple = (),
        kind: str = "group",
        target_id: str = "300",
        user_id: str = "200",
    ):
        event = make_event(text, kind=kind, target_id=target_id, user_id=user_id)
        context = HandlerContext(self.bot, event, MatchResult(groups=groups))
        with self.assertRaises(_Finished):
            await handler(context)
        return self.bot.send.await_args.args[1].plain_text()

    def test_matcher_routing_and_permission_levels(self) -> None:
        for matcher in (
            epic_commands.authorize_matcher,
            epic_commands.unbind_matcher,
            epic_commands.claim_matcher,
            epic_commands.subscribe_matcher,
            epic_commands.unsubscribe_matcher,
            epic_commands.status_matcher,
            epic_commands.gifts_matcher,
            epic_commands.help_matcher,
        ):
            self.assertEqual(matcher.options.level, "member")

        started = epic_commands.authorize_matcher.match(make_event("#epic授权"))
        self.assertIsNotNone(started)
        self.assertEqual(started.group(1), "")
        callback_url = "http://127.0.0.1:1234/launcher/authorized?code=c1&state=s1"
        complete = epic_commands.authorize_matcher.match(make_event(f"#EPIC授权 {callback_url}"))
        self.assertIsNotNone(complete)
        self.assertEqual(complete.group(1), callback_url)
        spaced_complete = epic_commands.authorize_matcher.match(make_event(f"#epic 授权 {callback_url}"))
        self.assertIsNotNone(spaced_complete)
        self.assertEqual(spaced_complete.group(1), callback_url)
        self.assertIsNotNone(epic_commands.unbind_matcher.match(make_event("#epic解绑")))
        self.assertIsNotNone(epic_commands.unbind_matcher.match(make_event("#epic 解绑")))
        self.assertIsNotNone(epic_commands.status_matcher.match(make_event("#epic状态")))
        self.assertIsNotNone(epic_commands.status_matcher.match(make_event("#epic 状态")))
        self.assertIsNotNone(epic_commands.gifts_matcher.match(make_event("#epic周免")))
        self.assertIsNotNone(epic_commands.unsubscribe_matcher.match(make_event("#epic取消订阅")))
        self.assertIsNone(epic_commands.authorize_matcher.match(make_event("#epic 其他")))

    def test_plugin_loads_matchers_and_schedule(self) -> None:
        loaded = LoadedPlugin.read(PluginDefinition("epic_freebies", "fxbot.plugins.epic_freebies"))
        self.assertEqual(loaded.metadata.name, "Epic 周免领取")
        self.assertEqual([item.name for _, item in loaded.schedules], ["claim"])
        names = {item.name for item in loaded.matchers}
        self.assertEqual(names, {"authorize", "unbind", "claim", "subscribe", "unsubscribe", "status", "gifts", "help"})

    def test_claim_schedule_is_daily_0805_shanghai(self) -> None:
        from fxbot.utils.tz import SHANGHAI_TZ
        from fxbot.core.scheduler import Daily
        from fxbot.plugins.epic_freebies import claim_plan

        schedule = claim_plan(None)
        self.assertIsInstance(schedule, Daily)
        self.assertEqual(schedule.hours, (8,))
        self.assertEqual(schedule.minute, 5)
        self.assertEqual(schedule.zone, SHANGHAI_TZ)
        loaded = LoadedPlugin.read(PluginDefinition("epic_freebies", "fxbot.plugins.epic_freebies"))
        _, declaration = loaded.schedules[0]
        self.assertIs(declaration.plan, claim_plan)
        self.assertFalse(declaration.run_on_start)

    async def test_authorize_start_saves_pending_and_prints_link(self) -> None:
        text = await self.reply(self.commands.authorize, text="#epic授权")
        self.assertIn("https://www.epicgames.com/id/login?", text)
        self.assertIn("#epic授权 <完整回调链接>", text)
        pending = self.store.load_pending("200")
        self.assertIsNotNone(pending)
        self.assertIn(pending["state"], text)
        self.assertTrue(pending["dpop_private_key"].startswith("-----BEGIN PRIVATE KEY-----"))

    async def test_authorize_complete_exchanges_code_and_saves_account(self) -> None:
        await self.reply(self.commands.authorize, text="#epic授权")
        pending = self.store.load_pending("200")
        callback = f"{pending['redirect_uri']}?code=code-1&state={pending['state']}"
        fake_client = SimpleNamespace(
            exchange_authorization_code=AsyncMock(return_value=account_record()),
        )
        with patch.object(epic_commands, "create_client", AsyncMock(return_value=fake_client)):
            text = await self.reply(
                self.commands.authorize, text=f"#epic授权 {callback}", groups=(callback,)
            )
        self.assertIn("授权成功", text)
        self.assertIn("玩家", text)
        self.assertIn("***123456", text)
        self.assertNotIn("acc-123456", text)
        args = fake_client.exchange_authorization_code.await_args.args
        self.assertEqual(args[0], "code-1")
        self.assertEqual(args[1], pending["verifier"])
        self.assertEqual(args[2], pending["redirect_uri"])
        self.assertEqual(args[3], pending["dpop_private_key"])
        self.assertEqual(self.store.load_account("200")["account_id"], "acc-123456")
        self.assertIsNone(self.store.load_pending("200"))

    async def test_authorize_complete_rejects_state_mismatch_and_expired(self) -> None:
        await self.reply(self.commands.authorize, text="#epic授权")
        pending = self.store.load_pending("200")
        callback = f"{pending['redirect_uri']}?code=code-1&state=other"
        fake_client = SimpleNamespace(exchange_authorization_code=AsyncMock())
        with patch.object(epic_commands, "create_client", AsyncMock(return_value=fake_client)):
            text = await self.reply(self.commands.authorize, text=callback, groups=(callback,))
        self.assertIn("state", text)
        fake_client.exchange_authorization_code.assert_not_awaited()
        self.assertIsNotNone(self.store.load_pending("200"))

        expired = dict(pending)
        expired["created_at"] = 1.0
        self.store.save_pending("200", expired)
        text = await self.reply(self.commands.authorize, text=callback, groups=(callback,))
        self.assertIn("已过期", text)
        self.assertIsNone(self.store.load_pending("200"))

        text = await self.reply(self.commands.authorize, text=callback, groups=(callback,))
        self.assertIn("没有待完成的授权", text)

    async def test_subscribe_unsubscribe_and_status(self) -> None:
        text = await self.reply(self.commands.subscribe, text="#epic订阅")
        self.assertIn("已开启", text)
        self.assertIn("私聊", text)
        self.assertTrue(self.store.has_subscription("200"))
        again = await self.reply(self.commands.subscribe, text="#epic订阅")
        self.assertIn("已经开启", again)
        other = await self.reply(self.commands.subscribe, text="#epic订阅", user_id="201")
        self.assertIn("已开启", other)
        self.assertTrue(self.store.has_subscription("201"))
        self.assertEqual(self.store.subscriptions(), ["200", "201"])

        removed = await self.reply(self.commands.unsubscribe, text="#epic取消订阅")
        self.assertIn("已关闭", removed)
        self.assertFalse(self.store.has_subscription("200"))
        self.assertTrue(self.store.has_subscription("201"))
        missing = await self.reply(self.commands.unsubscribe, text="#epic取消订阅")
        self.assertIn("没有开启", missing)

        status = await self.reply(self.commands.status, text="#epic状态")
        self.assertIn("授权：未绑定", status)
        self.assertIn("推送订阅：未订阅", status)
        self.store.save_account("200", account_record())
        self.store.add_subscription("200")
        self.store.update_meta("200", last_check=format_rfc3339(NOW), last_result="测试游戏：已领取")
        status = await self.reply(self.commands.status, text="#epic状态")
        self.assertIn("已绑定 玩家（***123456）", status)
        self.assertIn("推送订阅：已订阅", status)
        self.assertIn("上次结果：测试游戏：已领取", status)

    async def test_manual_claim_command_uses_claimer(self) -> None:
        fake_client = SimpleNamespace()
        summary = RunSummary("ok", "Epic 周免检查结果：\n✅ 已领取：《测试游戏》")
        with (
            patch.object(epic_commands, "create_client", AsyncMock(return_value=fake_client)),
            patch.object(self.claimer, "run", AsyncMock(return_value=summary)) as run,
        ):
            text = await self.reply(self.commands.claim, text="#epic领取")
        self.assertEqual(text, summary.text)
        run.assert_awaited_once_with(fake_client, "200")

    async def test_gifts_lists_active_and_upcoming(self) -> None:
        upcoming = free_game(
            title="Next Game",
            namespace="ns-2",
            offer_id="offer-2",
            start=NOW + timedelta(days=5),
            end=NOW + timedelta(days=12),
        )
        discovery = Discovery("CN", "zh-CN", NOW, (free_game(title="Free Game"),), (upcoming,))
        client = SimpleNamespace()
        with (
            patch.object(epic_commands, "create_client", AsyncMock(return_value=client)),
            patch.object(epic_commands, "discover_free_games", AsyncMock(return_value=discovery)),
        ):
            text = await self.reply(self.commands.gifts, text="#epic赠送")
        self.assertIn("Epic 当前可领取", text)
        self.assertIn("《Free Game》", text)
        self.assertIn("即将开始", text)
        self.assertIn("《Next Game》", text)

    async def test_gifts_reports_fetch_failure(self) -> None:
        client = SimpleNamespace(fetch_free_games_elements=AsyncMock(side_effect=EpicApiError("接口挂了")))
        with patch.object(epic_commands, "create_client", AsyncMock(return_value=client)):
            text = await self.reply(self.commands.gifts, text="#epic赠送")
        self.assertIn("查询 Epic 免费游戏失败", text)
        self.assertIn("接口挂了", text)

    async def test_authorization_pending_is_isolated_per_user(self) -> None:
        await self.reply(self.commands.authorize, text="#epic授权")
        pending = self.store.load_pending("200")
        self.assertIsNotNone(pending)
        callback = f"{pending['redirect_uri']}?code=code-1&state={pending['state']}"
        fake_client = SimpleNamespace(exchange_authorization_code=AsyncMock())
        with patch.object(epic_commands, "create_client", AsyncMock(return_value=fake_client)):
            text = await self.reply(
                self.commands.authorize, text=callback, groups=(callback,), user_id="201"
            )
        self.assertIn("没有待完成的授权", text)
        fake_client.exchange_authorization_code.assert_not_awaited()
        self.assertIsNotNone(self.store.load_pending("200"))

        other = await self.reply(self.commands.authorize, text="#epic授权", user_id="201")
        self.assertIn("https://www.epicgames.com/id/login?", other)
        self.assertIsNotNone(self.store.load_pending("201"))
        self.assertNotEqual(self.store.load_pending("200")["state"], self.store.load_pending("201")["state"])
        self.assertIsNone(self.store.load_account("201"))

    async def test_unbind_only_removes_own_account(self) -> None:
        self.store.save_account("200", account_record())
        self.store.save_account("201", account_record(account_id="acc-654321", display_name="玩家2"))
        removed = await self.reply(self.commands.unbind, text="#epic解绑")
        self.assertIn("已解绑", removed)
        self.assertIsNone(self.store.load_account("200"))
        self.assertEqual(self.store.load_account("201")["account_id"], "acc-654321")
        status = await self.reply(self.commands.status, text="#epic状态")
        self.assertIn("授权：未绑定", status)
        other_status = await self.reply(self.commands.status, text="#epic状态", user_id="201")
        self.assertIn("已绑定 玩家2（***654321）", other_status)

    async def test_manual_claim_runs_only_for_caller(self) -> None:
        self.store.save_account("200", account_record())
        self.store.save_account("201", account_record(account_id="acc-654321", display_name="玩家2"))
        fake_client = SimpleNamespace()
        summary = RunSummary("ok", "Epic 周免检查结果：无")
        with (
            patch.object(epic_commands, "create_client", AsyncMock(return_value=fake_client)),
            patch.object(self.claimer, "run", AsyncMock(return_value=summary)) as run,
        ):
            text = await self.reply(self.commands.claim, text="#epic领取", user_id="201")
        self.assertEqual(text, summary.text)
        run.assert_awaited_once_with(fake_client, "201")

    async def test_help_and_unbind(self) -> None:
        help_text = await self.reply(self.commands.help, text="#epic")
        self.assertIn("#epic授权", help_text)
        missing = await self.reply(self.commands.unbind, text="#epic解绑")
        self.assertIn("当前没有绑定", missing)
        self.store.save_account("200", account_record())
        removed = await self.reply(self.commands.unbind, text="#epic解绑")
        self.assertIn("已解绑", removed)
        self.assertIsNone(self.store.load_account("200"))


if __name__ == "__main__":
    unittest.main()
