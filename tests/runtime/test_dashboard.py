"""消息看板聚合查询：指标、Bot 列表与日序列使用预聚合表后口径保持不变。"""

from __future__ import annotations

import unittest
from datetime import date, timedelta
from tempfile import TemporaryDirectory
from pathlib import Path

from fxbot.runtime.dashboard import query_dashboard
from fxbot.runtime.stats_store import LEGACY_DIMENSION, StatsStore, day_bounds
from fxbot.utils.tz import today_str


class DashboardQueryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = StatsStore(Path(self.directory.name) / "fxbot.db")
        self.today = date.fromisoformat(today_str())
        self._sequence = 0

    def record(
        self,
        event_type: str,
        *,
        day: date | None = None,
        platform: str = "onebot11",
        bot_id: str = "100",
        kind: str = "group",
        target_id: str = "300",
        user_id: str = "42",
        media_type: str = "",
        success: bool = True,
        route: str = "",
        command: str = "",
        error: str = "",
    ) -> None:
        self._sequence += 1
        target_day = day or self.today
        start, _ = day_bounds(target_day.isoformat(), target_day.isoformat())
        event = {
            "event_key": f"dashboard-{self._sequence}",
            "event_type": event_type,
            "ts": start + 3600 + self._sequence,
            "platform": platform,
            "bot_id": bot_id,
            "kind": kind,
            "target_id": target_id,
            "direction": "in" if event_type == "message_received" else "out" if event_type == "send" else "",
            "user_id": user_id,
            "media_type": media_type,
            "success": success,
            "route": route,
            "command": command,
            "error": error,
        }
        self.store.write_batch([event], [], [])
        self.store.aggregate()

    def test_bots_use_preaggregated_activity(self) -> None:
        self.record("message_received", platform="onebot11", bot_id="100")
        self.record("message_received", platform="qq", bot_id="OPENID")
        bots = query_dashboard(self.store, "bots")
        self.assertEqual(
            bots,
            [
                {"id": "all", "name": "汇总"},
                {"id": "onebot11:100", "name": "100 · onebot11"},
                {"id": "qq:OPENID", "name": "OPENID · qq"},
            ],
        )

    def test_metrics_counts_day_overlap_and_bot_scope(self) -> None:
        yesterday = self.today - timedelta(days=1)
        month_day = self.today - timedelta(days=10)
        self.record("message_received", user_id="u1", target_id="g1")
        self.record("message_received", user_id="u2", target_id="g2")
        self.record("message_received", day=yesterday, user_id="u1", target_id="g1")
        self.record("message_received", day=yesterday, user_id="u3", target_id="g1")
        self.record("message_received", day=month_day, user_id="u4", target_id="g3")
        self.record("message_received", platform="onebot11", bot_id="200", user_id="u1", target_id="g1")

        metrics = query_dashboard(self.store, "metrics")
        self.assertEqual(
            metrics,
            {
                "dau": 2,
                "dag": 2,
                "mau": 4,
                "mag": 3,
                "retention": "50.0%",
                "newUsers": 1,
                "churnedUsers": 1,
                "dauMauRatio": "50.00",
                "dagMagRatio": "66.67",
            },
        )
        scoped = query_dashboard(self.store, "metrics", "onebot11:200")
        self.assertEqual((scoped["dau"], scoped["dag"], scoped["mau"], scoped["mag"]), (1, 1, 1, 1))

    def test_commands_and_users_match_daily_event_semantics(self) -> None:
        self.record("message_received", user_id="u1", target_id="g1", media_type="image")
        self.record("message_received", user_id="u2", target_id="g1")
        self.record("message_received", user_id="u2", target_id="g2")
        self.record("send", media_type="image,image", success=True)
        self.record("send", media_type="image", success=False)
        self.record("route_result", route="demo:cmd", command="demo:cmd", success=True)

        commands = query_dashboard(
            self.store, "commands", command_routes=frozenset({"demo:cmd"})
        )
        today_row = next(item for item in commands if item["date"] == self.today.isoformat())
        self.assertEqual(
            today_row,
            {
                "date": self.today.isoformat(),
                "sentCommands": 1,
                "receivedCommands": 3,
                "commandCalls": 1,
                "imageGenerated": 2,
            },
        )
        users = query_dashboard(self.store, "users")
        today_users = next(item for item in users if item["date"] == self.today.isoformat())
        self.assertEqual(today_users, {"date": self.today.isoformat(), "users": 2, "groups": 2})

    def test_legacy_sends_stay_out_of_live_commands(self) -> None:
        self.record("message_received", user_id="u1", target_id="g1")
        self.record("send", media_type="image", success=True)
        with self.store.database.write() as connection:
            connection.execute(
                "INSERT INTO stats_daily "
                "(day,platform,bot_id,kind,target_id,direction,route,plugin,count,success) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    self.today.isoformat(),
                    LEGACY_DIMENSION,
                    LEGACY_DIMENSION,
                    "group",
                    LEGACY_DIMENSION,
                    "out",
                    LEGACY_DIMENSION,
                    LEGACY_DIMENSION,
                    5,
                    5,
                ),
            )
        commands = query_dashboard(self.store, "commands")
        today_row = next(item for item in commands if item["date"] == self.today.isoformat())
        self.assertEqual(today_row["sentCommands"], 1)
        self.assertEqual(today_row["receivedCommands"], 1)


if __name__ == "__main__":
    unittest.main()
