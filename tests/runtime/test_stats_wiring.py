"""Router 统计采集与旧发送统计一次性导入的接线测试。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone

from fxbot.core import Event, Message, SessionTarget, MessageSegment
from fxbot.utils.tz import today_str
from fxbot.core.router import Router
from fxbot.runtime.stats_service import (
    StatsService,
    parse_query,
    set_stats_service,
    reset_stats_service,
)


def _event() -> Event:
    target = SessionTarget("onebot11", "100", "group", "300")
    return Event(
        "event-stats",
        "message-stats",
        "message",
        "onebot11",
        "100",
        "200",
        "测试用户",
        target,
        Message([MessageSegment.text("统计接线")]),
        occurred_at=datetime.now(timezone.utc),
    )


class StatsWiringTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.service = StatsService(Path(self.directory.name) / "fxbot.db")
        set_stats_service(self.service)
        await self.service.start_standalone()

    async def asyncTearDown(self) -> None:
        await self.service.stop()
        reset_stats_service()

    async def test_router_records_received_and_route_result(self) -> None:
        router = Router()

        async def handler(context) -> None:
            return None

        router.message("stats-test", handler)
        bot = type("Bot", (), {"platform": "onebot11", "bot_id": "100"})()
        result = await router.dispatch(bot, _event())
        self.assertEqual(result.handled, ("stats-test",))
        await self.service.flush()
        today = today_str()
        overview = await self.service.overview(parse_query(today, today))
        self.assertEqual(overview["metrics"]["received"], 1)
        self.assertEqual(overview["metrics"]["active_groups"], 1)

    async def test_legacy_sends_are_imported_only_once(self) -> None:
        source = Path(self.directory.name) / "status_message_cache.json"
        source.write_text(
            json.dumps(
                {"history": {"2026-12-13": {"sent": 5, "group": 3, "private": 2}}},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        first = await self.service.import_legacy_once(source)
        self.assertFalse(first["sends"].get("skipped"))
        self.assertEqual(first["sends"]["imported"], 1)
        second = await self.service.import_legacy_once(source)
        self.assertTrue(second["sends"]["skipped"])

    async def test_blocked_event_is_not_counted(self) -> None:
        router = Router()

        async def pause_gate(_event) -> bool:
            return False

        async def handler(context) -> None:
            return None

        router.add_preprocessor(pause_gate)
        router.message("stats-test", handler)
        bot = type("Bot", (), {"platform": "onebot11", "bot_id": "100"})()
        result = await router.dispatch(bot, _event())
        self.assertTrue(result.rejected)
        await self.service.flush()
        today = today_str()
        overview = await self.service.overview(parse_query(today, today))
        self.assertEqual(overview["metrics"]["received"], 0)
        self.assertEqual(overview["metrics"]["active_groups"], 0)


if __name__ == "__main__":
    unittest.main()
