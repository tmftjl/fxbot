"""Bot 监控：掉线与假在线共用判据、阈值提醒、节流与单条提醒。"""

from __future__ import annotations

import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import AsyncMock, patch

import fxbot.plugins.bot_monitor as bot_monitor_plugin
from fxbot.core import Event, Message, SessionTarget, HandlerContext
from fxbot.core.router import _Finished
from fxbot.core.matching import MatchResult
from fxbot.plugins.bot_monitor import monitor, liveness


def bot(platform: str, bot_id: str, *, call=None) -> SimpleNamespace:
    return SimpleNamespace(
        platform=platform,
        bot_id=bot_id,
        send=AsyncMock(),
        call=call or AsyncMock(),
    )


def failing() -> AsyncMock:
    return AsyncMock(side_effect=RuntimeError("平台动作失败"))


def probe_bot(platform: str = "onebot11", bot_id: str = "100", *, status=(), cookies=()) -> SimpleNamespace:
    """按动作名回放探活结果；列表项为异常时抛出，用尽后重复最后一项。"""

    def resolve(results, index):
        if not results:
            return {}
        item = results[index] if index < len(results) else results[-1]
        if isinstance(item, Exception):
            raise item
        return item

    calls = {"get_status": 0, "get_cookies": 0}
    logged: list[tuple[str, dict]] = []

    async def call(action: str, **kwargs):
        logged.append((action, kwargs))
        index = calls.setdefault(action, 0)
        calls[action] = index + 1
        return resolve(status if action == "get_status" else cookies, index)

    result = bot(platform, bot_id, call=call)
    result.calls = logged
    return result


def services(bots, superusers=("200",)) -> SimpleNamespace:
    system = {"superusers": list(superusers)}
    return SimpleNamespace(
        application=SimpleNamespace(bots=tuple(bots)),
        configuration=SimpleNamespace(get_system=lambda: {"system": system}),
    )


class BotMonitorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.restarted: list[str] = []
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.disabled = monitor.DisabledStore(Path(directory.name) / "disabled.json")

        async def fake_run(*args: str) -> tuple[int, str]:
            if args[:2] == ("docker", "ps"):
                return 0, "napcat2\n"
            if args[:2] == ("docker", "inspect"):
                return 0, "PATH=/usr/bin\nACCOUNT=100\n"
            if args[:2] == ("docker", "exec"):
                return 0, "onebot11_100.json\nnapcat.json\n"
            if args[:2] == ("docker", "restart"):
                self.restarted.append(args[2])
                return 0, ""
            return 1, ""

        patcher = patch.object(liveness, "_run", fake_run)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def tick(self, runtime, state, now):
        await monitor.run_tick(runtime, state, now=now, disabled=self.disabled)

    def texts(self, *bots) -> list[str]:
        return [item.args[1].plain_text() for item in [call for b in bots for call in b.send.await_args_list]]

    async def test_first_tick_establishes_baseline(self) -> None:
        state: dict = {}
        runtime = services([bot("onebot11", "100")])
        await self.tick(runtime, state, 0)
        self.assertEqual(self.restarted, [])
        self.assertEqual(state["fails"], {"onebot11:100": 0})
        self.assertEqual(state["known"], {"onebot11:100"})

    async def test_offline_three_ticks_alerts_without_restart(self) -> None:
        state: dict = {}
        online = services([bot("onebot11", "100")])
        await self.tick(online, state, 0)
        missing = services([])
        await self.tick(missing, state, 300)
        await self.tick(missing, state, 600)
        self.assertEqual(state.get("actions", {}).get("onebot11:100", []), [])
        await self.tick(missing, state, 900)
        self.assertEqual(self.restarted, [])
        self.assertEqual(state["actions"]["onebot11:100"], [900])

    async def test_probe_failure_counts_like_offline(self) -> None:
        state: dict = {}
        runtime = services([bot("onebot11", "100", call=failing())])
        await self.tick(runtime, state, 0)
        await self.tick(runtime, state, 300)
        self.assertEqual(runtime.application.bots[0].send.await_count, 0)
        await self.tick(runtime, state, 600)
        self.assertEqual(self.restarted, [])
        self.assertEqual(state["fails"]["onebot11:100"], 0)
        self.assertEqual(runtime.application.bots[0].send.await_count, 1)
        self.assertIn("对应容器 napcat2", self.texts(runtime.application.bots[0])[-1])

    async def test_status_offline_marker_counts_as_failure(self) -> None:
        state: dict = {}
        runtime = services([probe_bot(status=[{"online": False}])])
        for now in (0, 300, 600):
            await self.tick(runtime, state, now)
        self.assertEqual(self.restarted, [])
        self.assertEqual(runtime.application.bots[0].send.await_count, 1)

    async def test_deep_probe_timeout_counts_like_offline(self) -> None:
        state: dict = {}
        runtime = services(
            [probe_bot(status=[{"online": True}], cookies=[TimeoutError("动作请求超时")])]
        )
        await self.tick(runtime, state, 0)
        await self.tick(runtime, state, 300)
        self.assertEqual(runtime.application.bots[0].send.await_count, 0)
        await self.tick(runtime, state, 600)
        self.assertEqual(self.restarted, [])
        self.assertEqual(runtime.application.bots[0].send.await_count, 1)

    async def test_deep_probe_protocol_error_falls_back_to_snapshot(self) -> None:
        state: dict = {}
        runtime = services(
            [
                probe_bot(
                    cookies=[RuntimeError("平台动作失败（retcode=1400）：must have required property 'domain'")]
                )
            ]
        )
        for now in (0, 300, 600):
            await self.tick(runtime, state, now)
        self.assertEqual(self.restarted, [])
        self.assertEqual(state["fails"]["onebot11:100"], 0)

    async def test_deep_probe_passes_domain(self) -> None:
        state: dict = {}
        probe = probe_bot()
        await self.tick(services([probe]), state, 0)
        self.assertEqual([action for action, _ in probe.calls], ["get_status", "get_cookies"])
        self.assertEqual(probe.calls[-1][1].get("domain"), "qun.qq.com")

    async def test_deep_probe_retries_cold_cache_once_per_tick(self) -> None:
        state: dict = {}
        runtime = services([probe_bot(cookies=[TimeoutError("动作请求超时"), ["a=1"]])])
        await self.tick(runtime, state, 0)
        self.assertEqual(state["fails"]["onebot11:100"], 0)
        self.assertEqual(self.restarted, [])

    async def test_recovery_between_ticks_resets_counter(self) -> None:
        state: dict = {}
        online = services([bot("onebot11", "100")])
        missing = services([])
        await self.tick(online, state, 0)
        await self.tick(missing, state, 300)
        self.assertEqual(state["fails"]["onebot11:100"], 1)
        await self.tick(online, state, 600)
        self.assertEqual(state["fails"]["onebot11:100"], 0)
        await self.tick(missing, state, 900)
        self.assertEqual(state["fails"]["onebot11:100"], 1)
        self.assertEqual(self.restarted, [])

    async def test_qq_platform_is_not_probed(self) -> None:
        state: dict = {}
        qq = bot("qq", "102445077", call=failing())
        runtime = services([qq])
        await self.tick(runtime, state, 0)
        qq.call.assert_not_awaited()
        self.assertEqual(state["fails"]["qq:102445077"], 0)

    async def test_unknown_container_alerts_without_restart(self) -> None:
        state: dict = {}
        runtime = services([bot("onebot11", "999", call=failing())])
        await self.tick(runtime, state, 0)
        await self.tick(runtime, state, 300)
        await self.tick(runtime, state, 600)
        self.assertEqual(self.restarted, [])
        self.assertIn("未找到对应容器", self.texts(*runtime.application.bots)[-1])

    async def test_cooldown_blocks_second_alert(self) -> None:
        state: dict = {}
        runtime = services([bot("onebot11", "100", call=failing())])
        sends = runtime.application.bots[0].send
        for now in (0, 300, 600):
            await self.tick(runtime, state, now)
        self.assertEqual(sends.await_count, 1)
        for now in (900, 1200):
            await self.tick(runtime, state, now)
        self.assertEqual(sends.await_count, 1)
        await self.tick(runtime, state, 1500)
        self.assertEqual(sends.await_count, 2)
        self.assertEqual(self.restarted, [])

    async def test_single_notification_per_action(self) -> None:
        state: dict = {}
        first = bot("onebot11", "100", call=failing())
        second = bot("onebot11", "101")
        runtime = services([first, second], superusers=("200", "201"))
        for now in (0, 300, 600):
            await self.tick(runtime, state, now)
        self.assertEqual(first.send.await_count + second.send.await_count, 1)
        self.assertEqual(self.restarted, [])
        self.assertIn("Bot 异常", self.texts(first, second)[0])
        self.assertIn("对应容器 napcat2", self.texts(first, second)[0])

    async def test_recovery_notification_follows_alert(self) -> None:
        state: dict = {}
        broken = services([bot("onebot11", "100", call=failing())])
        for now in (0, 300, 600):
            await self.tick(broken, state, now)
        self.assertIn("Bot 异常", self.texts(*broken.application.bots)[-1])
        healthy = services([bot("onebot11", "100")])
        await self.tick(healthy, state, 900)
        self.assertIn("Bot 恢复", self.texts(*healthy.application.bots)[-1])
        self.assertEqual(state["alerted"], set())

    async def test_discovery_maps_account_to_container(self) -> None:
        state: dict = {}
        mapping = await liveness.discover_containers(state, 0.0)
        self.assertEqual(mapping, {"100": "napcat2"})
        refreshed = await liveness.discover_containers(state, 1.0)
        self.assertEqual(refreshed, mapping)

    async def test_declared_account_ignores_stale_config(self) -> None:
        async def fake_run(*args: str) -> tuple[int, str]:
            if args[:2] == ("docker", "ps"):
                return 0, "napcat1\nnapcat2\n"
            if args[:2] == ("docker", "inspect"):
                return 0, ("ACCOUNT=200\n" if args[2] == "napcat2" else "PATH=/usr/bin\n")
            if args[:2] == ("docker", "exec"):
                files = "onebot11_200.json\nonebot11_201.json\n" if args[2] == "napcat1" else "onebot11_200.json\n"
                return 0, files
            return 1, ""

        with patch.object(liveness, "_run", fake_run):
            mapping = await liveness.discover_containers({}, 0.0)
        self.assertEqual(mapping["200"], "napcat2")
        self.assertEqual(mapping["201"], "napcat1")

    async def test_disabled_bot_stops_alerts_and_clears_when_online(self) -> None:
        state: dict = {}
        broken = services([bot("onebot11", "100", call=failing())])
        for now in (0, 300, 600):
            await self.tick(broken, state, now)
        self.assertEqual(broken.application.bots[0].send.await_count, 1)
        self.assertTrue(self.disabled.add("100"))

        for now in (900, 1200):
            await self.tick(broken, state, now)
        self.assertEqual(broken.application.bots[0].send.await_count, 1)
        self.assertEqual(state["fails"]["onebot11:100"], 0)
        self.assertEqual(self.disabled.load(), ["100"])

        healthy = services([bot("onebot11", "100")])
        await self.tick(healthy, state, 1500)
        self.assertEqual(self.disabled.load(), [])
        self.assertEqual(healthy.application.bots[0].send.await_count, 0)
        self.assertEqual(state["alerted"], set())

        for now in (1800, 2100, 2400):
            await self.tick(broken, state, now)
        self.assertEqual(state["actions"]["onebot11:100"], [2400])

    async def test_disabled_qq_bot_matches_bot_id_suffix_and_restores(self) -> None:
        state: dict = {}
        online = services([bot("qq", "102445077")], superusers=())
        await self.tick(online, state, 0)
        self.assertTrue(self.disabled.add("102445077"))

        missing = services([], superusers=())
        await self.tick(missing, state, 300)
        await self.tick(missing, state, 600)
        await self.tick(missing, state, 900)
        self.assertEqual(state.get("actions", {}).get("qq:102445077", []), [])
        self.assertEqual(state["fails"]["qq:102445077"], 0)
        self.assertEqual(self.disabled.load(), ["102445077"])

        back = services([bot("qq", "102445077")], superusers=())
        await self.tick(back, state, 1200)
        self.assertEqual(self.disabled.load(), [])
        self.assertEqual(state["fails"]["qq:102445077"], 0)

    def test_disabled_store_round_trip_and_corrupt_file(self) -> None:
        store = self.disabled
        self.assertEqual(store.load(), [])
        self.assertTrue(store.add("100"))
        self.assertFalse(store.add("100"))
        self.assertTrue(store.add("qq:102445077"))
        self.assertEqual(store.load(), ["100", "qq:102445077"])
        self.assertEqual(monitor._disabled_match(store.load(), "qq:102445077"), "qq:102445077")
        self.assertEqual(monitor._disabled_match(store.load(), "onebot11:100"), "100")
        self.assertIsNone(monitor._disabled_match(store.load(), "onebot11:101"))
        self.assertTrue(store.discard("100"))
        self.assertFalse(store.discard("100"))
        store.path.write_text("{broken", encoding="utf-8")
        self.assertEqual(store.load(), [])

    def test_duration_uses_seconds_below_a_minute(self) -> None:
        self.assertEqual(monitor._duration(3.2), "3 秒")
        self.assertEqual(monitor._duration(59.9), "59 秒")
        self.assertEqual(monitor._duration(60), "1 分钟")
        self.assertEqual(monitor._duration(3599), "59 分钟")
        self.assertEqual(monitor._duration(3661), "1 小时 1 分钟")


def make_event(text: str) -> Event:
    return Event(
        None,
        "MSG",
        "message",
        "onebot11",
        "100",
        "200",
        "超级用户",
        SessionTarget("onebot11", "100", "private", "200"),
        message=Message.text(text),
    )


class DisableMonitorCommandTests(unittest.IsolatedAsyncioTestCase):
    async def test_matcher_and_disable_store_update(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        store = monitor.DisabledStore(Path(directory.name) / "disabled.json")
        matcher = bot_monitor_plugin.close_monitor_matcher
        self.assertEqual(matcher.options.level, "superuser")

        matched = matcher.match(make_event("#关闭检测102445077"))
        self.assertIsNotNone(matched)
        self.assertEqual(matched.group(1), "102445077")
        spaced = matcher.match(make_event("#关闭检测 qq:102445077"))
        self.assertIsNotNone(spaced)
        self.assertEqual(spaced.group(1), "qq:102445077")
        self.assertIsNone(matcher.match(make_event("#关闭检测")))

        send_bot = SimpleNamespace(platform="onebot11", bot_id="100", send=AsyncMock())
        event = make_event("#关闭检测102445077")
        context = HandlerContext(send_bot, event, MatchResult(groups=("102445077",)))
        with patch.object(monitor, "disabled_store", store):
            with self.assertRaises(_Finished):
                await bot_monitor_plugin.disable_monitor(context)
            first = send_bot.send.await_args.args[1].plain_text()
            with self.assertRaises(_Finished):
                await bot_monitor_plugin.disable_monitor(context)
            second = send_bot.send.await_args.args[1].plain_text()
        self.assertIn("已关闭", first)
        self.assertIn("重新上线后会自动恢复", first)
        self.assertIn("已经处于关闭状态", second)
        self.assertEqual(store.load(), ["102445077"])

