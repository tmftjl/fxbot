"""统计服务：幂等、聚合、去重、清理、旧数据导入与新查询接口测试。"""

from __future__ import annotations

import json
import time
import asyncio
import unittest
from types import SimpleNamespace
from pathlib import Path
from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from fxbot.core import Event, Message, SessionTarget, MessageSegment
from fxbot.console import auth
from fxbot.core.router import DispatchResult
from fxbot.console.routes import stats as stats_routes
from fxbot.runtime.stats_store import StatsStore, day_of
from fxbot.runtime.stats_collect import (
    record_send,
    record_received,
    record_ws_event,
    record_group_event,
    record_route_result,
)
from fxbot.runtime.stats_service import (
    StatsService,
    StatsCursorError,
    parse_query,
    set_stats_service,
    reset_stats_service,
)


def _event(
    *,
    event_type: str = "message",
    message_id: str = "m-1",
    user_id: str = "42",
    target_id: str = "300",
    kind: str = "group",
    segments: list[MessageSegment] | None = None,
    occurred_at: datetime | None = None,
) -> Event:
    return Event(
        event_id=f"e-{message_id}-{event_type}",
        message_id=message_id,
        event_type=event_type,
        platform="onebot11",
        bot_id="100",
        user_id=user_id,
        user_name="用户",
        target=SessionTarget("onebot11", "100", kind, target_id),
        message=Message(segments or [MessageSegment.text("hello")]),
        occurred_at=occurred_at or datetime.now(timezone.utc),
    )


class StatsServiceTests(unittest.IsolatedAsyncioTestCase):
    """使用临时数据库验证统计服务的行为。"""

    async def asyncSetUp(self) -> None:
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "fxbot.db"
        self.service = StatsService(
            self.path,
            queue_capacity=128,
            batch_size=32,
            flush_interval=0.05,
            maintenance_interval=3600,
            shutdown_timeout=2,
        )
        set_stats_service(self.service)
        await self.service.start_standalone()
        self.addAsyncCleanup(self._stop)
        self.today = day_of(int(time.time()))

    async def _stop(self) -> None:
        reset_stats_service()
        await self.service.stop()

    def _query(self, start: str | None = None, end: str | None = None, **filters: str):
        return parse_query(start or self.today, end or self.today, **filters)

    @staticmethod
    def _scalar(store: StatsStore, sql: str, params: tuple = ()) -> int:
        with store.database.read() as connection:
            return int(connection.execute(sql, params).fetchone()[0])

    async def test_event_key_is_idempotent_and_aggregation_is_not_double_counted(self) -> None:
        event = {
            "event_key": "same-event",
            "event_type": "message_received",
            "platform": "onebot11",
            "bot_id": "100",
            "kind": "group",
            "target_id": "300",
            "direction": "in",
            "user_id": "42",
            "media_type": "image,image",
            "text_len": 5,
            "success": True,
        }
        self.assertTrue(self.service.record_event(**event))
        self.assertTrue(self.service.record_event(**event))
        await self.service.flush()

        overview = await self.service.overview(self._query())
        self.assertEqual(overview["metrics"]["received"], 1)
        self.assertEqual(overview["metrics"]["active_users"], 1)
        self.assertEqual(self._scalar(self.service.store, "SELECT COUNT(*) FROM stats_event"), 1)
        with self.service.store.database.read() as connection:
            row = connection.execute("SELECT count, image_count, text_count FROM stats_daily").fetchone()
        self.assertEqual((row["count"], row["image_count"], row["text_count"]), (1, 2, 1))

        # 同一批事件再次幂等写入不会重复；水位不应回退。
        self.service.store.write_batch(
            [{**event, "ts": int(time.time())}],
            [],
            [],
        )
        self.service.store.aggregate()
        self.assertEqual((await self.service.overview(self._query()))["metrics"]["received"], 1)

    async def test_send_failure_and_route_denial_are_separate_from_send_count(self) -> None:
        now = int(time.time())
        base = {
            "event_type": "send",
            "ts": now,
            "platform": "onebot11",
            "bot_id": "100",
            "kind": "group",
            "target_id": "300",
            "direction": "out",
            "media_type": "image,video",
            "text_len": 3,
        }
        self.service.record_event(event_key="send-ok", success=True, **base)
        self.service.record_event(event_key="send-fail", success=False, error="boom", **base)
        self.service.record_event(
            event_key="route-ok",
            event_type="route_result",
            ts=now,
            platform="onebot11",
            bot_id="100",
            kind="group",
            target_id="300",
            route="demo",
            success=True,
        )
        self.service.record_event(
            event_key="route-denied",
            event_type="route_result",
            ts=now,
            platform="onebot11",
            bot_id="100",
            kind="group",
            target_id="300",
            route="demo",
            success=False,
            error="denied",
        )
        await self.service.flush()

        metrics = (await self.service.overview(self._query()))["metrics"]
        self.assertEqual(metrics["sent"], 1)
        self.assertEqual(metrics["failed"], 1)
        self.assertEqual(metrics["denied"], 1)
        with self.service.store.database.read() as connection:
            row = connection.execute(
                "SELECT image_count, video_count FROM stats_daily WHERE direction = 'out' AND route = ''"
            ).fetchone()
        self.assertEqual((row["image_count"], row["video_count"]), (1, 1))

    async def test_active_users_are_recounted_across_groups(self) -> None:
        now = int(time.time())
        for index, target in enumerate(("300", "301", "300")):
            self.service.record_event(
                event_key=f"receive-{index}",
                event_type="message_received",
                ts=now,
                platform="onebot11",
                bot_id="100",
                kind="group",
                target_id=target,
                direction="in",
                user_id="42",
                message_id=f"m-{index}",
                success=True,
            )
        await self.service.flush()

        overview = await self.service.overview(self._query())
        self.assertEqual(overview["metrics"]["received"], 3)
        self.assertEqual(overview["metrics"]["active_users"], 1)
        self.assertEqual(overview["metrics"]["active_groups"], 2)
        ranking = await self.service.ranking("group", self._query())
        self.assertEqual(ranking["items"][0], {"key": "300", "name": "300", "count": 2})
        self.assertEqual(ranking["items"][1], {"key": "301", "name": "301", "count": 1})
        user_ranking = await self.service.ranking("user", self._query())
        self.assertEqual(user_ranking["items"][0]["count"], 3)

    async def test_daily_pagination_cursor_binds_query(self) -> None:
        now = int(time.time())
        for offset in range(3):
            self.service.record_event(
                event_key=f"page-{offset}",
                event_type="message_received",
                ts=now - offset * 86400,
                platform="onebot11",
                bot_id="100",
                kind="group",
                target_id=f"30{offset}",
                direction="in",
                user_id="42",
                success=True,
            )
        await self.service.flush()
        query = self._query(day_of(now - 2 * 86400), self.today)
        first = await self.service.daily(query, limit=1)
        self.assertTrue(first["has_more"])
        self.assertIsNotNone(first["next_cursor"])
        second = await self.service.daily(query, limit=1, cursor=first["next_cursor"])
        self.assertNotEqual(first["items"][0]["target_id"], second["items"][0]["target_id"])
        with self.assertRaises(StatsCursorError):
            await self.service.daily(
                self._query(day_of(now - 2 * 86400), self.today, platform="other"),
                limit=1,
                cursor=first["next_cursor"],
            )

    async def test_queue_full_is_observable_and_does_not_raise(self) -> None:
        small = StatsService(Path(self.directory.name) / "small.db", queue_capacity=1, shutdown_timeout=0.2)
        self.assertTrue(small.record_event(event_key="q1", event_type="message_received", success=True))
        self.assertFalse(small.record_event(event_key="q2", event_type="message_received", success=True))
        health = await small.health()
        self.assertEqual(health["queue_capacity"], 1)
        self.assertEqual(health["dropped"], 1)
        self.assertIsNotNone(health["degraded_since"])

    async def test_write_failure_persists_gap_and_marks_coverage_incomplete(self) -> None:
        original = self.service.store.write_batch
        calls = {"failed": False}

        def flaky(events, models, gaps):
            if events and not calls["failed"]:
                calls["failed"] = True
                raise RuntimeError("disk full")
            return original(events, models, gaps)

        with patch.object(self.service.store, "write_batch", side_effect=flaky):
            self.service.record_event(event_key="lost", event_type="message_received", success=True)
            for _ in range(100):
                if self.service._write_failures:
                    break
                await asyncio.sleep(0.01)
            await asyncio.to_thread(self.service._flush_pending_gaps_sync)
            health = await self.service.health()
            self.assertGreaterEqual(health["write_failures"], 1)
            coverage = (await self.service.overview(self._query()))["coverage"]
            self.assertFalse(coverage["complete"])

    async def test_retention_cleans_events_models_and_daily_buckets(self) -> None:
        old = int(time.time()) - 40 * 86400
        very_old = int(time.time()) - 400 * 86400
        self.service.record_event(
            event_key="old-event",
            event_type="message_received",
            ts=old,
            platform="onebot11",
            bot_id="100",
            kind="group",
            target_id="300",
            direction="in",
            user_id="42",
            success=True,
        )
        self.service.record_model_call(call_id="old-model", task_name="reply", ts=old, success=True)
        self.service.record_event(
            event_key="very-old-event",
            event_type="message_received",
            ts=very_old,
            platform="onebot11",
            bot_id="100",
            kind="group",
            target_id="301",
            direction="in",
            user_id="42",
            success=True,
        )
        await self.service.flush()
        removed = await asyncio.to_thread(self.service.store.cleanup, now_ts=int(time.time()))
        # stats_event 保留 90 天：400 天前的删除，40 天前的保留。
        self.assertEqual(removed["events"], 1)
        self.assertEqual(
            self._scalar(
                self.service.store,
                "SELECT COUNT(*) FROM stats_event WHERE event_key=?",
                ("old-event",),
            ),
            1,
        )
        self.assertEqual(self._scalar(self.service.store, "SELECT COUNT(*) FROM stats_event"), 1)
        self.assertEqual(removed["models"], 1)
        # 400 天前的日桶超过日聚合保留期，40 天前的日桶仍保留。
        self.assertEqual(removed["daily"], 1)
        self.assertEqual(removed["users"], 1)
        removed = await asyncio.to_thread(
            self.service.store.cleanup, now_ts=int(time.time()) + 366 * 86400
        )
        self.assertGreaterEqual(removed["daily"], 1)
        self.assertGreaterEqual(removed["users"], 1)

    async def test_recompute_day_matches_original_and_preserves_legacy_rows(self) -> None:
        now = int(time.time())
        self.service.record_event(
            event_key="recompute-1",
            event_type="message_received",
            ts=now,
            platform="onebot11",
            bot_id="100",
            kind="group",
            target_id="300",
            direction="in",
            user_id="42",
            success=True,
        )
        source = Path(self.directory.name) / "status_message_cache.json"
        source.write_text(
            json.dumps(
                {
                    "date": self.today,
                    "bots": {},
                    "history": {self.today: {"sent": 4, "group": 4, "private": 0}},
                }
            ),
            encoding="utf-8",
        )
        await self.service.import_legacy_sends(source)
        await self.service.flush()
        before = await self.service.overview(self._query())
        self.assertEqual(before["metrics"]["received"], 1)
        self.assertEqual(before["metrics"]["sent"], 4)
        self.assertEqual(await self.service.recompute_day(self.today), 1)
        after = await self.service.overview(self._query())
        self.assertEqual(after["metrics"]["received"], 1)
        self.assertEqual(after["metrics"]["sent"], 4)

    async def test_legacy_send_import_is_idempotent_and_unknown_metrics_are_null(self) -> None:
        source = Path(self.directory.name) / "status_message_cache.json"
        source.write_text(
            json.dumps(
                {
                    "date": self.today,
                    "bots": {
                        "bot_100": {
                            "sent": 3,
                            "group": {"count": 2},
                            "private": {"count": 1},
                        }
                    },
                    "history": {"2026-12-01": {"sent": 5, "group": 4, "private": 1}},
                }
            ),
            encoding="utf-8",
        )
        first = await self.service.import_legacy_sends(source)
        second = await self.service.import_legacy_sends(source)
        self.assertEqual(first["imported"], 2)
        self.assertEqual(second["imported"], 0)
        self.assertEqual(second["skipped"], 2)
        self.assertEqual(first["sha256"], second["sha256"])

        overview = await self.service.overview(self._query("2026-12-01", self.today))
        self.assertEqual(overview["metrics"]["sent"], 8)
        self.assertIsNone(overview["metrics"]["received"])
        self.assertIsNone(overview["metrics"]["active_users"])
        self.assertEqual(overview["coverage"]["source"], "legacy")
        self.assertFalse(overview["coverage"]["complete"])
        self.assertIn("route", overview["coverage"]["missing_dimensions"])
        self.assertEqual(self._scalar(self.service.store, "SELECT COUNT(*) FROM stats_daily"), 4)

        # 同一日快照更新时按总量替换，不累加。
        source.write_text(
            json.dumps(
                {
                    "date": self.today,
                    "bots": {"bot_100": {"sent": 6, "group": {"count": 6}, "private": {"count": 0}}},
                    "history": {},
                }
            ),
            encoding="utf-8",
        )
        updated = await self.service.import_legacy_sends(source)
        self.assertEqual(updated["imported"], 1)
        self.assertEqual((await self.service.overview(self._query()))["metrics"]["sent"], 6)

    async def test_legacy_model_import_keeps_aggregates_and_null_tokens(self) -> None:
        with self.service.store.database.write() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS model_task_usage ("
                "bucket_time TEXT PRIMARY KEY, task_name TEXT, model_name TEXT, "
                "model_identifier TEXT, provider_name TEXT, request_count INTEGER, "
                "failure_count INTEGER, success_duration REAL)"
            )
            connection.execute(
                "INSERT INTO model_task_usage VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("2026-12-03 07:33:00.000000", "reply", "fixture", "fixture", "fixture", 4, 1, 1.5),
            )
        first = await self.service.import_legacy_model_usage()
        second = await self.service.import_legacy_model_usage()
        self.assertEqual(first["inserted"], 1)
        self.assertEqual(second["inserted"], 0)
        with self.service.store.database.read() as connection:
            row = connection.execute(
                "SELECT input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, "
                "request_count, failure_count, source FROM model_usage"
            ).fetchone()
        self.assertEqual(
            (row["input_tokens"], row["output_tokens"], row["cache_read_tokens"], row["cache_write_tokens"]),
            (None, None, None, None),
        )
        self.assertEqual((row["request_count"], row["failure_count"], row["source"]), (4, 1, "legacy"))
        overview = await self.service.overview(self._query("2026-12-03", "2026-12-03"))
        self.assertEqual(overview["metrics"]["model_calls"], 4)
        self.assertEqual(overview["metrics"]["model_failures"], 1)
        self.assertIsNone(overview["metrics"]["input_tokens"])

    async def test_collect_functions_generate_events_without_losing_logical_semantics(self) -> None:
        received = _event(
            message_id="in-1",
            segments=[MessageSegment.text("你好"), MessageSegment.image(b"xx")],
        )
        self.assertTrue(record_received(received))
        self.assertEqual(
            record_route_result(
                received,
                DispatchResult(handled=("demo",), denied=("blocked",), failed=()),
                plugin="demo",
            ),
            2,
        )
        bot = SimpleNamespace(platform="onebot11", bot_id="100")
        self.assertTrue(
            record_send(
                bot,
                SessionTarget("onebot11", "100", "group", "300"),
                Message([MessageSegment.text("ok"), MessageSegment.image(b"yy"), MessageSegment.voice(b"zz")]),
                result={"message_id": "out-1"},
            )
        )
        joined = _event(event_type="member_joined", message_id="")
        self.assertTrue(record_group_event(joined))
        self.assertTrue(record_ws_event("onebot11", "100", "connected", correlation_id="ws-1"))
        await self.service.flush()

        with self.service.store.database.read() as connection:
            rows = connection.execute(
                "SELECT event_type, direction, message_id, media_type FROM stats_event ORDER BY id"
            ).fetchall()
        types = [row["event_type"] for row in rows]
        self.assertIn("message_received", types)
        self.assertIn("route_result", types)
        self.assertIn("send", types)
        self.assertIn("group_member_joined", types)
        self.assertIn("ws_connected", types)
        send_row = next(row for row in rows if row["event_type"] == "send")
        self.assertEqual((send_row["direction"], send_row["message_id"]), ("out", "out-1"))
        self.assertEqual(send_row["media_type"], "image,voice")
        metrics = (await self.service.overview(self._query()))["metrics"]
        self.assertEqual((metrics["received"], metrics["sent"]), (1, 1))

    async def test_query_routes_return_contract_shapes_and_reject_bad_input(self) -> None:
        now = int(time.time())
        self.service.record_event(
            event_key="route-shape",
            event_type="message_received",
            ts=now,
            platform="onebot11",
            bot_id="100",
            kind="group",
            target_id="300",
            direction="in",
            user_id="42",
            success=True,
        )
        await self.service.flush()
        app = FastAPI()
        app.include_router(stats_routes.router, prefix="/fxbot")
        with patch.object(auth, "get_console_token", return_value="console-only"):
            with TestClient(app) as client:
                headers = {"authorization": "Bearer console-only"}
                overview = client.get(
                    "/fxbot/stats/overview",
                    headers=headers,
                    params={"from": self.today, "to": self.today},
                )
                self.assertEqual(overview.status_code, 200)
                body = overview.json()
                self.assertEqual(set(body), {"from", "to", "metrics", "coverage"})
                self.assertEqual(
                    set(body["metrics"]),
                    {
                        "received",
                        "sent",
                        "failed",
                        "denied",
                        "active_users",
                        "active_groups",
                        "model_calls",
                        "model_failures",
                        "input_tokens",
                        "output_tokens",
                    },
                )
                daily = client.get(
                    "/fxbot/stats/daily",
                    headers=headers,
                    params={"from": self.today, "to": self.today, "limit": 1},
                ).json()
                self.assertEqual(set(daily), {"items", "next_cursor", "has_more", "coverage"})
                self.assertEqual(set(daily["items"][0]), {"day", "platform", "bot_id", "kind", "target_id", "metrics"})
                ranking = client.get(
                    "/fxbot/stats/ranking",
                    headers=headers,
                    params={"dimension": "group", "from": self.today, "to": self.today},
                ).json()
                self.assertEqual(set(ranking), {"dimension", "metric", "items", "coverage"})
                health = client.get("/fxbot/stats/health", headers=headers).json()
                self.assertEqual(
                    set(health),
                    {
                        "queue_size",
                        "queue_capacity",
                        "dropped",
                        "write_failures",
                        "last_flushed_at",
                        "aggregation_watermark",
                        "degraded_since",
                    },
                )
                bad_range = client.get(
                    "/fxbot/stats/overview",
                    headers=headers,
                    params={"from": "2026-12-10", "to": "2026-12-01"},
                )
                self.assertEqual(bad_range.status_code, 400)
                bad_cursor = client.get(
                    "/fxbot/stats/daily",
                    headers=headers,
                    params={"from": self.today, "to": self.today, "cursor": "not-a-cursor"},
                )
                self.assertEqual(bad_cursor.status_code, 409)
                self.assertEqual(
                    client.get("/fxbot/stats/overview", params={"from": self.today, "to": self.today}).status_code,
                    401,
                )
