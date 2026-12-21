"""原生群日报的配置、身份隔离、命令与定时准入。"""

from __future__ import annotations

import time
import asyncio
import unittest
from copy import deepcopy
from datetime import datetime
from unittest.mock import Mock, AsyncMock, patch

from fastapi.testclient import TestClient

from fxbot.core import SessionTarget, HistoryMessage
from fxbot.config import SYSTEM_DEFAULTS, ConfigManager, get_manager
from fxbot.core.errors import ActionFailed
from fxbot.core.plugins import PluginContext, PluginDefinition, load_plugins
from fxbot.core.scheduler import Scheduler
from fxbot.runtime.server import create_app
from fxbot.core.application import Application
from fxbot.permission.types import perm_entry_default
from fxbot.runtime.settings import Settings
from fxbot.permission.storage import PermissionStorage
from fxbot.platforms.onebot11 import OneBot11Client, parse_event
from tests.runtime.test_server import HEADERS
from fxbot.runtime.notifications import NotificationService
from fxbot.plugins.group_analysis import config, report
from fxbot.utils.tz import SHANGHAI_TZ
from fxbot.plugins.group_analysis.history import HistoryWindow, build_stats
from tests.migration.test_onebot11 import payload
from fxbot.permission.authorization import Authorizer
from fxbot.platforms.onebot11.extensions import OneBot11ExtendedClient
from fxbot.plugins.group_analysis.commands import COMMAND_NAME
from fxbot.plugins.group_analysis.scheduler import JOB_NAME, ReportSchedule
from fxbot.plugins.group_analysis.analyzers.runner import empty_analysis

FIRST = SessionTarget("onebot11", "100", "group", "300")
SECOND = SessionTarget("onebot11", "101", "group", "300")


class LocalHistory:
    """本地历史查询替身，按时间窗口返回消息。"""

    def __init__(self, items):
        self.items = items
        self.calls = []

    def messages_between(self, platform, bot_id, target_id, *, kind="group", start, end, limit):
        self.calls.append(
            {
                "platform": platform,
                "bot_id": bot_id,
                "target_id": target_id,
                "kind": kind,
                "start": start,
                "end": end,
                "limit": limit,
            }
        )
        selected = [
            item for item in sorted(self.items, key=lambda row: row["created_at"])
            if start <= item["created_at"] < end
        ]
        return selected[-limit:]


class ReportConfigTests(unittest.TestCase):
    """配置不能猜测平台归属，也不能把错误值强制转换成有效计划。"""

    def test_bare_group_ids_are_required(self) -> None:
        for group, key in (("basic", "groups"), ("auto", "auto_groups")):
            for value in ("300", ["onebot11:100:group:300"], [True], [""]):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    config.validate_config({group: {key: value}})
            config.validate_config({group: {key: ["300"]}})

    def test_invalid_schedule_and_limits_are_rejected(self) -> None:
        for item in (
            {"auto": {"auto_hour": 24}},
            {"auto": {"auto_minute": True}},
            {"basic": {"max_messages": 5001}},
            {"basic": {"days": "3"}},
            {"analysis_features": {"max_topics": 0}},
        ):
            with self.subTest(item=item), self.assertRaises(ValueError):
                config.validate_config(item)


class HourlyLayoutTests(unittest.TestCase):
    """滚动 24 小时要按真实时间排序，首尾同小时不能合并成一根柱子。"""

    @staticmethod
    def stamp(day: int, hour: int, minute: int) -> int:
        return int(datetime(2026, 11, day, hour, minute, tzinfo=SHANGHAI_TZ).timestamp())

    def test_rolling_window_keeps_first_and_last_hour_separate(self) -> None:
        end = self.stamp(25, 16, 25)
        window = HistoryWindow(start=end - 86400, end=end, label="最近 24 小时", days=1)
        stats = build_stats(
            [
                HistoryMessage("a", self.stamp(24, 16, 40), "1", "甲"),
                HistoryMessage("b", self.stamp(24, 16, 45), "1", "甲"),
                HistoryMessage("c", self.stamp(25, 16, 5), "2", "乙"),
            ],
            window,
        )
        self.assertEqual(len(stats["hours"]), 25)
        self.assertEqual(stats["hour_labels"][0], "16")
        self.assertEqual(stats["hour_labels"][-1], "16")
        self.assertEqual(stats["hours"][0], 2)
        self.assertEqual(stats["hours"][-1], 1)
        self.assertEqual(stats["peak_label"], "昨天 16:00-17:00")
        self.assertEqual(stats["range_label"], "11-24 16:25 – 11-25 16:25")

    def test_multi_day_window_keeps_hour_of_day_histogram(self) -> None:
        end = self.stamp(25, 16, 25)
        window = HistoryWindow(start=end - 3 * 86400, end=end, label="最近 3 天", days=3)
        stats = build_stats([HistoryMessage("a", self.stamp(24, 9, 0), "1", "甲")], window)
        self.assertEqual(len(stats["hours"]), 24)
        self.assertEqual(stats["hour_labels"][9], "09")
        self.assertEqual(stats["peak_label"], "09:00-10:00")
        self.assertEqual(stats["range_label"], "最近 3 天（截至 11-25 16:25）")


DEFAULT_HISTORY = object()


class ReportGenerationTests(unittest.IsolatedAsyncioTestCase):
    """按完整会话去重并持久化，只读取本地历史，不接受跨连接数据。"""

    async def asyncSetUp(self) -> None:
        self.settings = deepcopy(config.DEFAULTS)
        self.settings["basic"]["min_messages"] = 1
        self.enterContext(patch.object(config, "get_config", side_effect=lambda: deepcopy(self.settings)))
        self.enterContext(patch.object(report, "get_config", side_effect=lambda: deepcopy(self.settings)))
        self.enterContext(patch.object(report, "resolve_persona", return_value=""))
        self.analyze = self.enterContext(
            patch.object(report, "analyze", AsyncMock(side_effect=lambda *a, **k: empty_analysis()))
        )
        self.render = self.enterContext(patch.object(report, "render_report", AsyncMock(return_value=b"PNG")))
        self.bot = OneBot11ExtendedClient("100", AsyncMock())
        self.local = LocalHistory([self.local_item()])

    @staticmethod
    def local_item(message_id: str = "1", text: str = "正文", **overrides):
        item = {
            "message_id": message_id,
            "created_at": 100000,
            "user_id": "200",
            "user_name": "成员",
            "text": text,
            "images": 0,
            "segments": [{"type": "text", "text": text}],
        }
        item.update(overrides)
        return item

    async def generate(self, bot=None, target=FIRST, history=DEFAULT_HISTORY, **kwargs):
        if history is DEFAULT_HISTORY:
            history = self.local
        return await report.generate(
            bot or self.bot,
            target,
            days=1,
            end=110000,
            label="测试",
            report_date="2026-11-13",
            history=history,
            **kwargs,
        )

    async def test_result_uses_scoped_target_and_default_persona_session(self) -> None:
        result = await self.generate()
        self.assertTrue(result.ok)
        self.assertEqual(result.image, b"PNG")
        self.assertEqual(
            self.local.calls[0],
            {
                "platform": "onebot11",
                "bot_id": "100",
                "target_id": "300",
                "kind": "group",
                "start": 23600,
                "end": 110000,
                "limit": 1000,
            },
        )
        report.resolve_persona.assert_called_once_with(FIRST.key())
        self.bot._sender.assert_not_awaited()

    async def test_same_group_id_different_bots_do_not_share_running_lock(self) -> None:
        await self.generate()
        other = OneBot11ExtendedClient("101", AsyncMock())
        self.assertTrue((await self.generate(other, SECOND)).ok)
        self.assertEqual(self.local.calls[1]["bot_id"], "101")
        other._sender.assert_not_awaited()

    async def test_missing_history_store_returns_unsupported_without_model(self) -> None:
        self.assertEqual((await self.generate(history=None)).reason, "unsupported")
        self.analyze.assert_not_awaited()
        self.bot._sender.assert_not_awaited()

    async def test_local_history_maps_archive_and_skips_recalled(self) -> None:
        local = LocalHistory(
            [
                self.local_item(
                    "L1",
                    "",
                    images=1,
                    reply={"message_id": "L0"},
                    segments=[{"type": "image", "expired": True, "src": ""}],
                ),
                self.local_item("L2", "已撤回", recalled=1),
            ]
        )
        result = await self.generate(history=local)
        self.assertTrue(result.ok)
        self.assertEqual(self.render.await_args.args[0]["stats"]["total"], 1)
        self.assertEqual(self.analyze.await_args.args[1][0]["content"], "[回复:L0] [图片]")
        self.bot._sender.assert_not_awaited()

    async def test_local_history_works_without_platform_history_capability(self) -> None:
        sender = AsyncMock()
        result = await self.generate(OneBot11Client("100", sender))
        self.assertTrue(result.ok)
        sender.assert_not_awaited()

    async def test_empty_local_history_is_too_few_without_platform_query(self) -> None:
        result = await self.generate(history=LocalHistory([]))
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "too_few")
        self.analyze.assert_not_awaited()
        self.bot._sender.assert_not_awaited()

    async def test_internal_error_propagates_and_releases_running_marker(self) -> None:
        self.enterContext(
            patch.object(self.local, "messages_between", side_effect=RuntimeError("implementation bug"))
        )
        with self.assertRaisesRegex(RuntimeError, "implementation bug"):
            await self.generate()
        self.assertFalse(report.is_running(FIRST.key()))

    async def test_cancelled_generation_releases_running_marker(self) -> None:
        entered = asyncio.Event()

        async def waiting(*args, **kwargs):
            entered.set()
            await asyncio.Event().wait()

        with patch.object(report, "collect_local_messages", side_effect=waiting):
            task = asyncio.create_task(self.generate())
            await asyncio.wait_for(entered.wait(), 1)
            self.assertTrue(report.is_running(FIRST.key()))
            self.assertEqual((await self.generate()).reason, "busy")
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertFalse(report.is_running(FIRST.key()))

    async def test_wrong_connection_rejected_before_history_or_model(self) -> None:
        with self.assertRaises(ValueError):
            await self.generate(target=SECOND)
        self.assertEqual(self.local.calls, [])
        self.bot._sender.assert_not_awaited()

    def test_group_allowlist_uses_bare_group_id(self) -> None:
        self.settings["basic"]["groups"] = ["300"]
        self.assertTrue(config.group_allowed(FIRST.key()))
        self.assertTrue(config.group_allowed(SECOND.key()))
        self.settings["basic"]["groups"] = ["301"]
        self.assertFalse(config.group_allowed(FIRST.key()))


class ReportPluginTests(unittest.IsolatedAsyncioTestCase):
    """真实路由权限和调度定义，生成/渲染使用可控替身。"""

    async def asyncSetUp(self) -> None:
        self.app = Application()
        self.scheduler = Scheduler(self.app)
        self.configuration = Mock(spec=ConfigManager)
        self.configuration.get_system.return_value = deepcopy(SYSTEM_DEFAULTS)
        self.unsubscribe = Mock()
        self.configuration.subscribe.return_value = self.unsubscribe
        self.storage = Mock(spec=PermissionStorage)
        self.permissions = {"top": perm_entry_default(), "sub_plugins": {}}
        self.storage.load.return_value = self.permissions
        self.authorizer = Authorizer(self.configuration, self.storage)
        self.notifications = Mock(spec=NotificationService)
        self.notifications.allowed = AsyncMock(return_value=True)
        self.notifications.send = AsyncMock(return_value=True)
        self.settings = deepcopy(config.DEFAULTS)
        self.settings["auto"]["auto_groups"] = ["300"]
        self.enterContext(patch.object(config, "get_config", side_effect=lambda: deepcopy(self.settings)))
        self.enterContext(
            patch("fxbot.plugins.group_analysis.scheduler.get_config", side_effect=lambda: deepcopy(self.settings))
        )
        self.feature = ReportSchedule(self.app, self.notifications)
        with patch("fxbot.plugins.group_analysis.scheduler.ReportSchedule", return_value=self.feature):
            load_plugins(
                PluginContext(
                    self.app,
                    self.scheduler,
                    self.authorizer,
                    self.notifications,
                    self.authorizer.configuration,
                    LocalHistory([]),
                ),
                (PluginDefinition("group_analysis", "fxbot.plugins.group_analysis"),),
            )
            await self.app.start()
        self.addAsyncCleanup(self.app.stop)
        self.bot = OneBot11ExtendedClient("100", AsyncMock(return_value={"message_id": 1}))
        self.app.register(self.bot, close=AsyncMock())
        self.name = self.enterContext(patch.object(self.bot, "target_name", AsyncMock(return_value="测试群")))

    async def dispatch(self):
        incoming = payload()
        incoming["message"] = [{"type": "text", "data": {"text": "/群聊分析 3"}}]
        return await self.app.router.dispatch(self.bot, parse_event(incoming, bot_id="100"))

    async def test_manual_command_sends_core_image_to_actual_group(self) -> None:
        with patch(
            "fxbot.plugins.group_analysis.commands.generate", AsyncMock(return_value=report.ReportResult(True, b"PNG"))
        ) as generate:
            result = await self.dispatch()
        self.assertEqual(result.failed, ())
        self.assertTrue(result.blocked)
        self.assertEqual(generate.await_args.args[1], FIRST)
        self.assertEqual(generate.await_args.kwargs["days"], 3)
        self.assertEqual(generate.await_args.kwargs["session_id"], FIRST.key())
        sent = self.bot._sender.await_args.args[1]
        self.assertEqual(sent["group_id"], 300)
        self.assertEqual(sent["message"][0]["type"], "image")

    async def test_permission_revocation_during_generation_prevents_image_delivery(self) -> None:
        async def generate(*args, **kwargs):
            self.permissions["sub_plugins"]["group_analysis"]["commands"][COMMAND_NAME]["enabled"] = False
            return report.ReportResult(True, b"PNG")

        with patch("fxbot.plugins.group_analysis.commands.generate", AsyncMock(side_effect=generate)):
            await self.dispatch()
        self.assertEqual(self.bot._sender.await_count, 1)
        self.assertEqual(self.bot._sender.await_args.args[1]["message"][0]["type"], "text")

    async def test_schedule_save_reconfigures_and_stop_unsubscribes(self) -> None:
        job = next(job for job in self.scheduler.jobs if job.name == JOB_NAME)
        self.assertEqual(job.schedule.hours, (8,))
        self.settings["auto"]["auto_hour"] = 10
        self.configuration.subscribe.call_args.args[0]()
        job = next(job for job in self.scheduler.jobs if job.name == JOB_NAME)
        self.assertEqual(job.schedule.hours, (10,))
        await self.app.stop()
        self.unsubscribe.assert_called_once()
        self.assertNotIn(JOB_NAME, [job.name for job in self.scheduler.jobs])

    async def test_background_denied_target_skips_expensive_generation(self) -> None:
        self.notifications.allowed.return_value = False
        with patch("fxbot.plugins.group_analysis.scheduler.generate", AsyncMock()) as generate:
            await self.feature.run()
        generate.assert_not_awaited()
        self.notifications.send.assert_not_awaited()

    async def test_background_uses_exact_target_and_passes_revalidation(self) -> None:
        with patch(
            "fxbot.plugins.group_analysis.scheduler.generate", AsyncMock(return_value=report.ReportResult(True, b"PNG"))
        ) as generate:
            await self.feature.run()
        self.assertEqual(generate.await_args.args[:2], (self.bot, FIRST))
        send = self.notifications.send.await_args
        self.assertEqual(send.args[1], FIRST)
        self.assertTrue(send.kwargs["valid"]())
        self.settings["auto"]["auto_groups"] = []
        self.assertFalse(send.kwargs["valid"]())

    async def test_background_skips_group_when_no_bot_can_resolve_it(self) -> None:
        self.app.unregister(self.bot)
        other = OneBot11ExtendedClient("101", AsyncMock())
        self.enterContext(patch.object(other, "target_name", AsyncMock(side_effect=ActionFailed("offline"))))
        self.app.register(other, close=AsyncMock())
        with patch("fxbot.plugins.group_analysis.scheduler.generate", AsyncMock()) as generate:
            await self.feature.run()
        generate.assert_not_awaited()
        other._sender.assert_not_awaited()

    async def test_background_falls_back_to_bot_that_can_resolve_group(self) -> None:
        self.app.unregister(self.bot)
        other = OneBot11ExtendedClient("101", AsyncMock())
        self.enterContext(patch.object(other, "target_name", AsyncMock(return_value="测试群")))
        self.app.register(other, close=AsyncMock())
        with patch(
            "fxbot.plugins.group_analysis.scheduler.generate", AsyncMock(return_value=report.ReportResult(True, b"PNG"))
        ) as generate:
            await self.feature.run()
        self.assertEqual(generate.await_args.args[:2], (other, SECOND))
        self.assertEqual(self.notifications.send.await_args.args[1], SECOND)


class StandaloneReportTests(unittest.TestCase):
    """本地历史读取到图片发送的完整闭环，不连接真实 QQ 或模型。"""

    def test_command_pattern_accepts_days_without_space(self) -> None:
        from fxbot.plugins.group_analysis.commands import PATTERN

        self.assertEqual(PATTERN.match("/群聊分析3").group(1), "3")
        self.assertEqual(PATTERN.match("/群聊分析 3").group(1), "3")

    def test_command_reads_local_history_and_sends_report(self) -> None:
        system = deepcopy(SYSTEM_DEFAULTS)
        system["chat"]["enabled"] = False
        settings = deepcopy(config.DEFAULTS)
        settings["basic"]["min_messages"] = 1
        for key in (
            "topic_analysis_enabled",
            "user_title_analysis_enabled",
            "golden_quote_analysis_enabled",
            "chat_quality_analysis_enabled",
        ):
            settings["analysis_features"][key] = False
        timestamp = int(time.time()) - 100
        local_items = [
            {
                "message_id": "11",
                "created_at": timestamp,
                "user_id": "200",
                "user_name": "成员",
                "text": "真实历史",
                "images": 0,
                "segments": [{"type": "text", "text": "真实历史"}],
            }
        ]
        with (
            patch.object(get_manager(), "get_system", side_effect=lambda: deepcopy(system)),
            patch.object(config.REG, "load", side_effect=lambda: deepcopy(settings)),
            patch.object(report, "render_report", AsyncMock(return_value=b"PNG-report")) as render,
        ):
            app = create_app(Settings("test-only"))
            history_patch = patch.object(
                app.state.services.history, "messages_between", return_value=local_items
            )
            history_patch.start()
            self.addCleanup(history_patch.stop)
            with TestClient(app) as client:
                with client.websocket_connect("/onebot/v11/ws", headers=dict(HEADERS)) as websocket:
                    incoming = payload()
                    incoming["message"] = [{"type": "text", "data": {"text": "/群聊分析"}}]
                    websocket.send_json(incoming)
                    seen = []
                    while True:
                        action = websocket.receive_json()
                        seen.append(action["action"])
                        data = {}
                        if action["action"] == "get_group_info":
                            data = {"group_id": 300, "group_name": "测试群"}
                        elif action["action"] == "send_group_msg":
                            self.assertEqual(action["params"]["group_id"], 300)
                            data = {"message_id": 99}
                        else:
                            self.fail(f"不应调用的协议动作: {action['action']}")
                        websocket.send_json({"echo": action["echo"], "status": "ok", "retcode": 0, "data": data})
                        if action["action"] == "send_group_msg" and action["params"]["message"][0]["type"] == "image":
                            self.assertEqual(
                                action["params"]["message"][0]["data"]["file"], "base64://UE5HLXJlcG9ydA=="
                            )
                            break
                    self.assertEqual(seen, ["send_group_msg", "get_group_info", "send_group_msg"])
                    self.assertEqual(render.await_args.args[0]["stats"]["total"], 1)
