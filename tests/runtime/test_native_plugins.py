"""群管理、验证、娱乐与视频解析的原生协议回归；不访问外部服务。"""

from __future__ import annotations

import json
import time
import asyncio
import tempfile
import unittest
from copy import deepcopy
from types import SimpleNamespace
from pathlib import Path
from dataclasses import replace
from unittest.mock import Mock, AsyncMock, patch

from fxbot.core import (
    Event,
    Router,
    Message,
    ReplyTarget,
    QuotedMessage,
    SessionTarget,
    HandlerContext,
    MessageSegment,
    UnsupportedCapability,
)
from fxbot.core.errors import ActionFailed
from tests.log_capture import capture_loguru
from fxbot.core.matching import MatchResult
from fxbot.utils.json_file import write_json
from fxbot.core.application import Application
from fxbot.platforms.onebot11 import OneBot11Client, parse_event
from fxbot.plugins.video_parser import matcher as video
from tests.migration.test_onebot11 import payload
from fxbot.permission.authorization import Authorizer
from fxbot.plugins.entertain.config import validate_config as validate_entertain
from fxbot.plugins.entertain.napcat import Likes
from fxbot.plugins.entertain.welcome import Welcome
from fxbot.plugins.video_parser.types import VideoResult
from fxbot.plugins.group_admin.service import GroupAdminService
from fxbot.plugins.video_parser.config import validate_config as validate_video
from fxbot.plugins.video_parser.sender import _summary, send_image_result, send_video_result
from fxbot.plugins.entertain.musicshare import Song, Music
from fxbot.plugins.group_admin.banwords import Banwords
from fxbot.plugins.group_admin.commands import GroupCommands, parse_duration
from fxbot.platforms.onebot11.extensions import OneBot11ExtendedClient
from fxbot.plugins.entertain.image_display import ImageDisplay
from fxbot.plugins.group_admin.join_verify import Pending, JoinVerification
from fxbot.plugins.video_parser.parsers.base import ParseError, find_url, can_parse_url

GROUP = SessionTarget("onebot11", "100", "group", "300")


class NativePluginTests(unittest.IsolatedAsyncioTestCase):
    async def test_mute_list_query_failures_reply_without_executing_unmute(self):
        commands = GroupCommands(self.service)
        for action, text in (("mute_list", "#禁言列表"), ("unmute_all", "#解除全部禁言")):
            for error, response in (
                (UnsupportedCapability("unknown"), "当前实现不支持禁言列表"),
                (ActionFailed("malformed"), "禁言列表查询失败，请稍后重试"),
                (TimeoutError(), "禁言列表查询失败，请稍后重试"),
            ):
                bot = OneBot11ExtendedClient("100", AsyncMock())
                bot.get_muted_members = AsyncMock(side_effect=error)
                bot.send = AsyncMock()
                event = replace(self.event, message=Message.text(text), original_message=None)
                with (
                    self.subTest(action=action, error=error),
                    patch.object(self.service, "execute", AsyncMock()) as execute,
                ):

                    async def handle(ctx):
                        await commands.handle(action, ctx)

                    router = Router()
                    router.message("query", handle)
                    result = await router.dispatch(bot, event)
                    self.assertEqual(result.failed, ())
                    bot.send.assert_awaited_once()
                    self.assertEqual(bot.send.await_args.args[1].plain_text(), response)
                    execute.assert_not_awaited()

    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.app = Application()
        await self.app.start()
        self.addAsyncCleanup(self.app.stop)
        self.roles = {"100": "owner", "200": "owner", "400": "member"}
        self.calls = []

        async def send(action, params, **kwargs):
            self.calls.append((action, params))
            if action == "get_version_info":
                return {"app_name": "napcat"}
            if action == "get_group_member_info":
                user = str(params["user_id"])
                return {"user_id": int(user), "role": self.roles.get(user)}
            return {"message_id": 1}

        self.send_action = send
        self.bot = OneBot11Client("100", send)
        self.app.register(self.bot, close=AsyncMock())
        configuration, storage = Mock(), Mock()
        storage.load.return_value = {}
        self.auth = Authorizer(configuration, storage)
        self.auth.check = AsyncMock(return_value=True)
        self.auth.check_target = AsyncMock(return_value=True)
        self.auth.guard = lambda feature: self.auth.check.__call__
        self.auth.configuration.get_system.return_value = {"system": {"superusers": [], "bot_admins": []}}
        self.event = parse_event(payload(), bot_id="100")
        self.service = GroupAdminService(self.app, self.auth)

    def context(self, text="", **changes):
        event = replace(self.event, message=Message.text(text), original_message=None, **changes)
        return HandlerContext(self.bot, event, MatchResult(text))

    def mutations(self):
        return [(action, args) for action, args in self.calls if action.startswith(("set_", "delete_", "send_like"))]

    def verification(self):
        verifier = JoinVerification(self.service)
        verifier.path = self.root / "verify.json"
        write_json(verifier.path, {"300": {"enabled": True}})
        return verifier

    def pending(self, verifier, *, deadline=None):
        record = Pending(GROUP, self.bot, "200", "2345", 0, deadline or time.monotonic() + 60)
        verifier.pending[(GROUP.key(), "200")] = record
        return record

    def test_join_verify_configs_use_group_ids_and_skip_bad_entries(self):
        verifier = JoinVerification(self.service)
        verifier.path = self.root / "verify.json"
        write_json(
            verifier.path,
            {
                "300": {"enabled": True},
                "onebot11:100:group:301": {"enabled": True},
                "onebot11:100": {"enabled": True},
                "302": {"enabled": "yes"},
            },
        )
        original = verifier.path.read_bytes()
        self.assertEqual(verifier.configs(), {"300": {"enabled": True}})
        self.assertTrue(verifier.enabled(GROUP))
        self.assertEqual(verifier.path.read_bytes(), original)

    async def test_moderation_exact_onebot_binding(self):
        result = await self.service.execute(self.bot, self.event, "mute_member", user_id="400", duration=60)
        self.assertTrue(result.success)
        self.assertEqual(self.mutations(), [("set_group_ban", {"group_id": 300, "user_id": 400, "duration": 60})])

    async def test_action_failure_returns_safe_user_message(self):
        failure = ActionFailed("platform detail 11253")
        failure.user_message = "QQ 应用未开通该群管理接口权限，需要向平台申请白名单"
        with patch.object(self.bot, "ban", AsyncMock(side_effect=failure)):
            result = await self.service.execute(self.bot, self.event, "mute_member", user_id="400", duration=60)
        self.assertFalse(result.success)
        self.assertEqual(result.message, failure.user_message)
        self.assertNotIn("11253", result.message)

    async def test_message_actions_ignore_protected_sender(self):
        app = Application()
        await app.start()
        self.addAsyncCleanup(app.stop)
        bot = OneBot11ExtendedClient("100", self.send_action)
        app.register(bot, close=AsyncMock())
        service = GroupAdminService(app, self.auth)
        self.auth.configuration.get_system.return_value = {
            "system": {"superusers": ["onebot11:100:private:400"], "bot_admins": []}
        }
        for action, expected in (("set_essence", "set_essence_msg"), ("unset_essence", "delete_essence_msg")):
            result = await service.execute(bot, self.event, action, user_id="400", message_id="123")
            self.assertTrue(result.success, result.message)
            self.assertIn(expected, [name for name, _ in self.calls])

    async def test_recall_does_not_lookup_target_member_or_mutate_roles(self):
        result = await self.service.execute(self.bot, self.event, "recall_msg", message_id="999")
        self.assertTrue(result.success)
        lookups = [params["user_id"] for action, params in self.calls if action == "get_group_member_info"]
        self.assertEqual(lookups, [100])
        self.assertEqual(self.mutations(), [("delete_msg", {"message_id": 999})])

    async def test_recall_rejects_protected_sender_without_member_lookup(self):
        self.auth.configuration.get_system.return_value = {
            "system": {"superusers": ["onebot11:100:private:400"], "bot_admins": []}
        }
        result = await self.service.execute(self.bot, self.event, "recall_msg", user_id="400", message_id="999")
        self.assertFalse(result.success)
        self.assertEqual(result.message, "你权限太低了，杂口杂口~~")
        lookups = [params["user_id"] for action, params in self.calls if action == "get_group_member_info"]
        self.assertEqual(lookups, [100])
        self.assertEqual(self.mutations(), [])

    async def test_unknown_target_role_does_not_mutate(self):
        self.roles["400"] = None
        result = await self.service.execute(self.bot, self.event, "kick_member", user_id="400")
        self.assertFalse(result.success)
        self.assertEqual(self.mutations(), [])

    async def test_admin_cannot_kick_admin(self):
        self.roles.update({"100": "admin", "200": "admin", "400": "admin"})
        self.assertFalse((await self.service.execute(self.bot, self.event, "kick_member", user_id="400")).success)
        self.assertEqual(self.mutations(), [])

    async def test_owner_and_protected_target_are_not_kicked(self):
        for role, protected in (("owner", []), ("member", ["onebot11:100:private:400"])):
            self.roles["400"] = role
            self.auth.configuration.get_system.return_value["system"]["superusers"] = protected
            self.assertFalse((await self.service.execute(self.bot, self.event, "kick_member", user_id="400")).success)
        self.assertEqual(self.mutations(), [])

    async def test_stale_bot_not_replaced_with_new_connection(self):
        self.app.unregister(self.bot)
        self.assertFalse((await self.service.execute(self.bot, self.event, "kick_member", user_id="400")).success)
        self.assertEqual(self.calls, [])

    async def test_invalid_duration_no_lookup_or_mutation(self):
        for duration in (True, -1, 2592001):
            self.assertFalse(
                (
                    await self.service.execute(self.bot, self.event, "mute_member", user_id="400", duration=duration)
                ).success
            )
        self.assertEqual(self.calls, [])

    async def test_self_action_cannot_target_another_user(self):
        self.roles["200"] = "member"
        result = await self.service.execute(self.bot, self.event, "self_mute", user_id="400", duration=60)
        self.assertTrue(result.success)
        self.assertEqual(self.mutations()[0][1]["user_id"], 200)

    async def test_automatic_rechecks_permission_after_role_lookup(self):
        self.auth.check_target.side_effect = [True, False]
        self.assertFalse(await self.service.automatic_kick(self.bot, GROUP, "400"))
        self.assertEqual(self.mutations(), [])

    def test_group_admin_targets_ignore_bot_mentions(self) -> None:
        from fxbot.plugins.group_admin import commands

        bot_mention = MessageSegment.mention("100")
        target_mention = MessageSegment.mention("400")
        event = replace(
            self.event,
            message=Message([bot_mention, MessageSegment.text(" #禁言 "), target_mention]),
            original_message=None,
        )
        self.assertEqual(commands.targets(HandlerContext(self.bot, event, MatchResult("")), ""), ["400"])
        only_bot = replace(
            self.event,
            message=Message([bot_mention, MessageSegment.text(" #禁言")]),
            original_message=None,
        )
        self.assertEqual(commands.targets(HandlerContext(self.bot, only_bot, MatchResult("")), ""), [])
        numeric = replace(self.event, message=Message.text("#禁言 123456"), original_message=None)
        self.assertEqual(
            commands.targets(HandlerContext(self.bot, numeric, MatchResult("")), "123456"), ["123456"]
        )

    def test_group_admin_targets_ignore_qq_bot_mention(self) -> None:
        from fxbot.plugins.group_admin import commands

        bot_mention = MessageSegment.mention("BOT_OPENID")
        bot_mention.data["is_bot"] = True
        target_mention = MessageSegment.mention("TARGET_OPENID")
        event = Event(
            None,
            "MSG",
            "message",
            "qq",
            "102445077",
            "USER",
            "群主",
            SessionTarget("qq", "102445077", "group", "GROUP"),
            message=Message([bot_mention, MessageSegment.text(" #禁言 "), target_mention]),
            metadata={
                "qq_data": {
                    "mentions": [
                        {"id": "BOT_OPENID", "is_you": True, "scope": "single"},
                        {"id": "TARGET_OPENID", "is_you": False, "scope": "single"},
                    ]
                }
            },
        )
        bot = SimpleNamespace(platform="qq", bot_id="102445077")
        self.assertEqual(commands.targets(HandlerContext(bot, event, MatchResult("")), ""), ["TARGET_OPENID"])

        only_bot = Event(
            None,
            "MSG",
            "message",
            "qq",
            "102445077",
            "USER",
            "群主",
            SessionTarget("qq", "102445077", "group", "GROUP"),
            message=Message([bot_mention, MessageSegment.text(" #禁言")]),
            metadata={"qq_data": {"mentions": [{"id": "BOT_OPENID", "is_you": True, "scope": "single"}]}},
        )
        self.assertEqual(commands.targets(HandlerContext(bot, only_bot, MatchResult("")), ""), [])

    async def test_native_command_route_uses_real_mentions(self):
        self.auth.guard = lambda feature: AsyncMock(return_value=True)
        from fxbot.core.plugins import LoadedPlugin, PluginContext, PluginRuntime, PluginMetadata, collect_matchers
        from fxbot.core.scheduler import Scheduler
        from fxbot.plugins.group_admin import commands

        await self.app.stop()
        self.app = Application()
        self.addAsyncCleanup(self.app.stop)
        context = PluginContext(self.app, Scheduler(self.app), self.auth, AsyncMock(), self.auth.configuration)
        definition = LoadedPlugin("group_admin", PluginMetadata("群管理"), collect_matchers((commands,)), (), ())
        PluginRuntime(context, definition).install()
        await self.app.start()
        self.app.register(self.bot, close=AsyncMock())
        event = replace(
            self.event,
            message=Message(
                [MessageSegment.text("#禁言 "), MessageSegment.mention("400"), MessageSegment.text(" 10分钟")]
            ),
            original_message=None,
        )
        result = await self.app.router.dispatch(self.bot, event)
        self.assertIn("group_admin:mute_member", result.handled)
        self.assertEqual(self.mutations()[0][1]["duration"], 600)
        sent = [params for action, params in self.calls if action == "send_group_msg"]
        self.assertEqual(sent[-1]["message"][0]["data"]["text"], "禁言成功")

    async def test_recall_success_deletes_command_without_reply(self):
        self.auth.guard = lambda feature: AsyncMock(return_value=True)
        from fxbot.core.plugins import LoadedPlugin, PluginContext, PluginRuntime, PluginMetadata, collect_matchers
        from fxbot.core.scheduler import Scheduler
        from fxbot.plugins.group_admin import commands

        await self.app.stop()
        self.app = Application()
        self.addAsyncCleanup(self.app.stop)
        context = PluginContext(self.app, Scheduler(self.app), self.auth, AsyncMock(), self.auth.configuration)
        definition = LoadedPlugin("group_admin", PluginMetadata("群管理"), collect_matchers((commands,)), (), ())
        PluginRuntime(context, definition).install()
        await self.app.start()
        self.app.register(self.bot, close=AsyncMock())
        self.bot.get_reply = AsyncMock(
            return_value=QuotedMessage(
                message_id="12345",
                sender_id="400",
                sender_name="目标",
                message=Message.text("原消息"),
            )
        )
        event = replace(
            self.event,
            message=Message.text("#撤回"),
            original_message=None,
            reply=ReplyTarget("12345", "400", "目标"),
        )
        result = await self.app.router.dispatch(self.bot, event)
        self.assertIn("group_admin:recall_msg", result.handled)
        deletes = [params["message_id"] for action, params in self.calls if action == "delete_msg"]
        self.assertEqual(deletes, [12345, -42])
        self.assertFalse(any(action == "send_group_msg" for action, _ in self.calls))

    async def test_verification_fullwidth_success(self):
        verifier = self.verification()
        self.pending(verifier)
        await verifier.answer(self.context("２３４５"))
        self.assertEqual(verifier.pending, {})
        self.assertEqual(self.mutations(), [])

    async def test_verification_two_failures_kicks_once(self):
        self.roles["200"] = "member"
        verifier = self.verification()
        self.pending(verifier)
        await verifier.answer(self.context("1111"))
        self.assertEqual(self.mutations(), [])
        await verifier.answer(self.context("1111"))
        await verifier.answer(self.context("1111"))
        self.assertEqual([action for action, _ in self.mutations()], ["set_group_kick"])

    async def test_verification_timeout_protected_admin_not_kicked(self):
        verifier = self.verification()
        self.pending(verifier, deadline=time.monotonic() - 1)
        await verifier.sweep()
        self.assertEqual(verifier.pending, {})
        self.assertEqual(self.mutations(), [])

    async def test_verification_other_bot_same_group_not_pending(self):
        verifier = self.verification()
        self.pending(verifier)
        target = SessionTarget("onebot11", "101", "group", "300")
        other = replace(self.event, bot_id="101", target=target)
        self.assertFalse(verifier.has_pending(other))
        self.assertTrue(verifier.has_pending(self.event))

    async def test_verification_failed_send_rolls_back(self):
        self.roles["200"] = "member"
        verifier = self.verification()
        with (
            patch.object(self.bot, "send", side_effect=OSError("fake send")),
            patch("fxbot.plugins.group_admin.join_verify._render_captcha", return_value=b"png"),
        ):
            with self.assertRaises(OSError):
                await verifier.joined(self.context())
        self.assertEqual(verifier.pending, {})

    async def test_verification_leave_clears_pending(self):
        verifier = self.verification()
        self.pending(verifier)
        await verifier.left(self.context())
        await verifier.sweep()
        self.assertEqual(verifier.pending, {})

    async def test_banwords_use_group_id_and_tolerate_corruption(self):
        words = Banwords(self.service)
        words.directory = self.root
        data = words.load(GROUP)
        data["banned_words"]["危险"] = {"match_type": "fuzzy", "penalty_type": "mute"}
        write_json(words.path(GROUP), data)
        self.assertEqual(words.path(GROUP).name, "300.json")
        self.assertIn("危险", words.load(GROUP)["banned_words"])
        other = SessionTarget("onebot11", "101", "group", "301")
        with patch("fxbot.plugins.group_admin.banwords.logger.warning") as warning:
            self.assertEqual(words.load(other)["banned_words"], {})
        warning.assert_not_called()
        words.path(GROUP).write_text("{bad", encoding="utf-8")
        self.assertEqual(words.load(GROUP), words._default())
        self.assertEqual(words.path(GROUP).read_text(encoding="utf-8"), "{bad")

    async def test_banword_mute_time_accepts_short_units(self):
        from fxbot.core.router import _Finished

        words = Banwords(self.service)
        words.directory = self.root
        for text, expected in (("30s", 30), ("10m", 600), ("2h", 7200), ("1d", 86400)):
            with self.subTest(text=text):
                event = replace(
                    self.event,
                    message=Message.text(f"#设置违禁词禁言时间 {text}"),
                    original_message=None,
                )
                context = HandlerContext(
                    self.bot,
                    event,
                    MatchResult(f"#设置违禁词禁言时间 {text}", groups=(text,)),
                )
                with self.assertRaises(_Finished):
                    await words.handle("banword_mute_time", context)
                self.assertEqual(words.load(GROUP)["config"]["mute_seconds"], expected)

    async def test_like_is_one_bounded_request_per_actor_day(self):
        likes = Likes()
        likes.path = self.root / "likes.json"
        await likes.send(self.bot, "200")
        await likes.send(self.bot, "200")
        self.assertEqual(self.mutations(), [("send_like", {"user_id": 200, "times": 10})])

    async def test_existing_like_bot_user_structure_loads_without_rewriting(self):
        from fxbot.utils.tz import today_str

        likes = Likes()
        likes.path = self.root / "likes.json"
        data = {"100": {"200": {"date": today_str(), "count": 50}}}
        write_json(likes.path, data)
        previous = likes.path.read_bytes()
        self.assertEqual(likes.records(), data)
        self.assertIn("50", await likes.send(self.bot, "200"))
        self.assertEqual(self.mutations(), [])
        self.assertEqual(likes.path.read_bytes(), previous)

    async def test_concurrent_join_notices_create_one_challenge(self):
        verifier = self.verification()
        entered, release = asyncio.Event(), asyncio.Event()
        self.addCleanup(release.set)

        async def member_role(group, user):
            if user == "100":
                entered.set()
                await release.wait()
                return "owner"
            return "member"

        self.bot.member_role = AsyncMock(side_effect=member_role)
        context = self.context()
        with patch("fxbot.plugins.group_admin.join_verify._render_captcha", return_value=b"image"):
            first = asyncio.create_task(verifier.joined(context))
            await asyncio.wait_for(entered.wait(), 1)
            await asyncio.wait_for(verifier.joined(context), 1)
            release.set()
            await asyncio.wait_for(first, 1)
        self.assertEqual(len(verifier.pending), 1)
        self.assertEqual(len([action for action, _ in self.calls if action == "send_group_msg"]), 1)

    async def test_member_leaving_during_identity_lookup_cancels_pending_challenge(self):
        verifier = self.verification()
        entered, release = asyncio.Event(), asyncio.Event()
        self.addCleanup(release.set)

        async def member_role(group, user):
            entered.set()
            await release.wait()
            return "owner" if user == "100" else "member"

        self.bot.member_role = AsyncMock(side_effect=member_role)
        context = self.context()
        first = asyncio.create_task(verifier.joined(context))
        await asyncio.wait_for(entered.wait(), 1)
        await verifier.left(context)
        release.set()
        await asyncio.wait_for(first, 1)
        self.assertEqual(verifier.pending, {})
        self.assertEqual(self.calls, [])

    async def test_like_persists_bot_then_user_and_preserves_other_bots(self):
        likes = Likes()
        likes.path = self.root / "likes.json"
        previous = {"101": {"200": {"date": "2020-01-01", "count": 20}}}
        write_json(likes.path, previous)
        await likes.send(self.bot, "200")
        records = likes.records()
        self.assertEqual(records["101"], previous["101"])
        self.assertEqual(records["100"]["200"]["count"], 10)
        self.assertEqual(set(records), {"100", "101"})

    async def test_invalid_like_file_is_not_overwritten(self):
        likes = Likes()
        likes.path = self.root / "likes.json"
        write_json(likes.path, {"100": {"200": {"date": "2020-01-01", "count": True}}})
        previous = likes.path.read_bytes()
        with self.assertRaises(ValueError):
            await likes.send(self.bot, "200")
        self.assertEqual(self.calls, [])
        self.assertEqual(likes.path.read_bytes(), previous)

    async def test_existing_fortune_user_ids_load_without_rewriting(self):
        from fxbot.utils.tz import today_str
        from fxbot.plugins.entertain import fortune

        path = self.root / "fortunes.json"
        data = {"12EC7127C305E48A43D664129E856A8B": {"fortune": {"fortuneSummary": "吉"}, "time": today_str()}}
        write_json(path, data)
        previous = path.read_bytes()
        with patch.object(fortune, "USER_DATA_FILE", path), patch.object(fortune, "_USER_FORTUNES", {}):
            fortune._load_fortune_defs()
            fortune._load_user_fortunes()
            record, created = fortune._get_or_create_today_fortune(next(iter(data)))
            self.assertEqual(record, next(iter(data.values())))
            self.assertFalse(created)
        self.assertEqual(path.read_bytes(), previous)

    async def test_fortune_command_shares_user_record_between_bots(self):
        from fxbot.plugins.entertain import fortune

        path = self.root / "fortunes.json"
        other = replace(self.event, bot_id="101", target=SessionTarget("onebot11", "101", "group", "301"))
        with (
            patch.object(fortune, "USER_DATA_FILE", path),
            patch.object(fortune, "_USER_FORTUNES", {}),
            patch.object(fortune, "_JRYS_DATA", [{"fortuneSummary": "吉"}]),
            patch.object(fortune, "_fetch_background_bytes", AsyncMock(return_value=None)),
            patch.object(fortune, "gacha_lucky_day", AsyncMock(return_value=False)),
            patch.object(fortune, "render_card_bytes", AsyncMock(return_value=b"png")) as render,
        ):
            await fortune.handle(self.context())
            await fortune.handle(HandlerContext(OneBot11Client("101", AsyncMock()), other, MatchResult("")))
            self.assertEqual(set(fortune._USER_FORTUNES), {"200"})
            self.assertEqual(render.call_args_list[0].args[1], render.call_args_list[1].args[1])

    async def test_fortune_tool_uses_user_id_not_music_owner(self):
        from fxbot.plugins.entertain import tools

        with (
            patch.object(tools, "authorized", return_value=(self.event, self.bot)),
            patch.object(tools.fortune, "gacha_lucky_day", AsyncMock(return_value=False)),
            patch.object(
                tools.fortune, "_get_or_create_today_fortune", return_value=({"fortune": {}}, False)
            ) as get_record,
            patch.object(tools.fortune, "render_card_bytes", AsyncMock(return_value=b"png")),
        ):
            await tools.get_fortune_tool(Mock(), Mock())
        get_record.assert_called_once_with("200", gacha_lucky=False)

    async def test_like_concurrent_requests_do_not_duplicate(self):
        likes = Likes()
        likes.path = self.root / "likes.json"
        await asyncio.gather(likes.send(self.bot, "200"), likes.send(self.bot, "200"))
        self.assertEqual(len(self.mutations()), 1)

    async def test_like_failed_action_does_not_mark_success(self):
        likes = Likes()
        likes.path = self.root / "likes.json"
        with patch.object(self.bot, "like", side_effect=OSError("fake")):
            with self.assertRaises(OSError):
                await likes.send(self.bot, "200")
        self.assertFalse(likes.path.exists())

    async def test_image_transform_preserves_input(self):
        display = ImageDisplay()
        message = Message([MessageSegment.image(b"png")])
        cfg = {"enabled": True, "type": 1, "text": "测试"}
        with patch("fxbot.plugins.entertain.image_display.cfg_image_display", return_value=cfg):
            result = display.transform(self.bot, GROUP, message)
        self.assertEqual(result.segments[0].data["summary"], "测试")
        self.assertNotIn("summary", message.segments[0].data)

    async def test_forward_node_fields_match_downloaded_adapter(self):
        await self.bot.send_forward(GROUP, [Message.text("测试"), Message([MessageSegment.image(b"png")])])
        action, args = self.calls[-1]
        self.assertEqual(action, "send_group_forward_msg")
        self.assertEqual(set(args["messages"][0]["data"]), {"user_id", "nickname", "content"})
        self.assertTrue(args["messages"][1]["data"]["content"][0]["data"]["file"].startswith("base64://"))

    async def test_core_logs_original_user_message(self):
        router = Router()
        event = replace(
            self.event,
            message=Message.text("#测试"),
            original_message=Message([MessageSegment.text("#测试"), MessageSegment("image", {"file": b"png"})]),
        )
        with capture_loguru("INFO") as captured:
            await router.dispatch(self.bot, event)
        text = "\n".join(captured)
        self.assertIn("onebot11:100 [message.group.normal]: Message -42", text)
        self.assertIn("from 200(群名片)@[group:300]", text)
        self.assertIn("#测试", text)
        self.assertIn("<3 bytes>", text)

    async def test_core_moves_non_text_segments_behind(self):
        router = Router()
        seen = []

        async def capture(context):
            seen.append(context.event.message)
            await context.finish()

        router.message("capture", capture)
        original = Message([MessageSegment.mention("999"), MessageSegment.text("#测试")])
        event = replace(
            self.event,
            message=Message(
                [
                    MessageSegment.mention("999"),
                    MessageSegment.image(b"png"),
                    MessageSegment.text("  #测试  "),
                    MessageSegment.text("  "),
                ]
            ),
            original_message=original,
        )
        await router.dispatch(self.bot, event)
        segments = seen[0].segments
        self.assertEqual([segment.type for segment in segments], ["text", "mention", "image"])
        self.assertEqual(segments[0].text_value(), "#测试")
        # 日志和引用用的原始消息保持原顺序
        self.assertEqual([segment.type for segment in original.segments], ["mention", "text"])

    async def test_route_failure_log_includes_user_message(self):
        router = Router()

        async def boom(context):
            raise RuntimeError("boom")

        router.message("boom", boom)
        event = replace(self.event, message=Message.text("原始消息"), original_message=None)
        with capture_loguru("INFO") as captured:
            await router.dispatch(self.bot, event)
        text = "\n".join(captured)
        self.assertIn("路由执行失败: boom", text)
        self.assertIn("原始消息", text)
        self.assertIn("from 200", text)

    async def test_music_selection_scopes_actor_and_target(self):
        music = Music(self.app, self.auth)
        music.selections[music.selection_key(self.event)] = (
            time.monotonic() + 60,
            "qq",
            [Song("1", "歌", "人", "")],
            "歌",
        )
        self.assertEqual(music.match_select(self.context("#1").event), "0")
        other = replace(self.context("#1").event, target=SessionTarget("onebot11", "100", "group", "301"))
        self.assertIsNone(music.match_select(other))
        self.assertIsNone(music.match_select(replace(self.context("#1").event, user_id="201")))

    async def test_music_expired_selection_falls_through(self):
        music = Music(self.app, self.auth)
        music.selections[music.selection_key(self.event)] = (0, "qq", [], "歌")
        self.assertIsNone(music.match_select(self.context("#1").event))

    def test_music_quality_is_downgraded_for_qq_official(self):
        from fxbot.plugins.entertain import musicshare

        config = {"qq_quality": 4, "netease_quality": 8}
        with patch.object(musicshare, "cfg_music", return_value=config):
            self.assertEqual(musicshare._quality_for_api("qq"), "flac")
            self.assertEqual(musicshare._quality_for_api("qq", qqbot=True), "m4a")
            self.assertEqual(musicshare._quality_for_api("netease"), "jymaster")
            self.assertEqual(musicshare._quality_for_api("netease", qqbot=True), "higher")

    async def test_music_play_detects_qq_official_bot(self):
        from fxbot.plugins.entertain import musicshare

        song = Song("1", "歌", "人", "", auth="auth")
        seen = []

        async def fake_url_api(platform, song, auth=None, *, qqbot=False):
            seen.append(qqbot)
            return "https://example.test/a.mp3"

        with patch.object(musicshare, "_get_song_url_api", fake_url_api):
            await musicshare._get_song_url_with_pool("200", "netease", song, bot=SimpleNamespace(platform="qq"))
            await musicshare._get_song_url_with_pool("200", "netease", song, bot=SimpleNamespace(platform="onebot11"))
        self.assertEqual(seen, [True, False])

    def test_music_login_sessions_use_bare_owner(self):
        from fxbot.plugins.entertain import musicshare

        path = self.root / "music.json"
        write_json(
            path,
            {
                "qq:200": {
                    "provider": "qq",
                    "owner": "200",
                    "accounts": [{"auth": "a", "owner": "200", "provider": "qq"}],
                },
                "netease:onebot11:100:private:201": {
                    "provider": "netease",
                    "owner": "onebot11:100:private:201",
                    "accounts": [{"auth": "b", "owner": "onebot11:100:private:201", "provider": "netease"}],
                },
            },
        )
        original = path.read_bytes()
        with patch.object(musicshare, "_LOGIN_SESSION_FILE", path):
            sessions = musicshare._load_login_sessions()
        self.assertEqual(set(sessions), {"qq:200"})
        self.assertEqual(sessions["qq:200"]["owner"], "200")
        self.assertEqual(path.read_bytes(), original)

    async def test_music_group_login_is_allowed_and_scoped_to_user(self):
        from fxbot.plugins.entertain import musicshare

        music = Music(self.app, self.auth)
        private = SessionTarget("onebot11", "100", "private", "200")
        with (
            patch.object(musicshare, "_LOGIN_SESSION_FILE", self.root / "music.json"),
            patch.object(
                musicshare,
                "_music_api_get",
                return_value={"loginToken": "fake-token", "image": "data:image/png;base64,cG5n"},
            ),
        ):
            await music.login(self.context("#音乐登录"))
            await music.poll(self.context("#音乐登录状态"))
            await music.close()
        self.assertEqual(music.owner(self.event), music.owner(replace(self.event, target=private)))
        self.assertTrue(any(action == "send_group_msg" for action, _ in self.calls))

    async def test_music_login_api_failure_replies_instead_of_raising(self):
        import httpx

        from fxbot.core.router import _Finished
        from fxbot.plugins.entertain import musicshare

        request = httpx.Request("GET", "http://127.0.0.1:3000/api/login/qr")
        failure = httpx.HTTPStatusError("502", request=request, response=httpx.Response(502, request=request))
        music = Music(self.app, self.auth)
        with (
            patch.object(musicshare, "_LOGIN_SESSION_FILE", self.root / "music.json"),
            patch.object(musicshare, "_music_api_get", AsyncMock(side_effect=failure)),
        ):
            with self.assertRaises(_Finished):
                await music.login(self.context("#音乐登录"))
        action, params = self.calls[-1]
        self.assertEqual(action, "send_group_msg")
        self.assertIn("创建登录二维码失败", params["message"][0]["data"]["text"])

    async def test_music_close_cleans_pending_without_background_tasks(self):
        music = Music(self.app, self.auth)
        ctx = self.context("#音乐登录", target=SessionTarget("onebot11", "100", "private", "200"))
        module = "fxbot.plugins.entertain.musicshare"
        with (
            patch(module + "._LOGIN_SESSION_FILE", self.root / "music.json"),
            patch(
                module + "._music_api_get",
                return_value={"loginToken": "fake-token", "image": "data:image/png;base64,cG5n"},
            ),
        ):
            await music.login(ctx)
            self.assertTrue(music.pending)
            await music.close()
            self.assertEqual(music.pending, {})
            from fxbot.plugins.entertain.musicshare import _get_login_session_data

            bucket = await _get_login_session_data(music.owner(ctx.event), "qq")
            self.assertEqual(bucket["pending"], [])

    async def test_music_pending_poll_is_single_execution(self):
        music = Music(self.app, self.auth)
        module = "fxbot.plugins.entertain.musicshare"
        owner = music.owner(self.event)
        from fxbot.plugins.entertain.musicshare import _add_pending_login, _remove_pending_login

        with patch(module + "._LOGIN_SESSION_FILE", self.root / "music.json"):
            pending = await _add_pending_login(owner, "qq", "fake")

            async def complete(context, selected_owner, platform, record):
                await _remove_pending_login(selected_owner, platform, record["id"])
                return True

            with patch.object(music, "_poll_one", side_effect=complete) as poll:
                await asyncio.gather(
                    music.poll_one(self.context(), owner, "qq", pending),
                    music.poll_one(self.context(), owner, "qq", pending),
                )
            self.assertEqual(poll.await_count, 1)

    async def test_music_offline_login_is_removed_without_polling_remote_api(self):
        from fxbot.plugins.entertain import musicshare

        ctx = self.context("#音乐登录", target=SessionTarget("onebot11", "100", "private", "200"))
        with patch.object(musicshare, "_LOGIN_SESSION_FILE", self.root / "music.json"):
            music = Music(self.app, self.auth)
            owner = music.owner(ctx.event)
            pending = await musicshare._add_pending_login(owner, "qq", "fake")
            music.pending[(owner, "qq", pending["id"])] = (ctx, time.monotonic() + 60)
            self.app.unregister(self.bot)
            with patch.object(musicshare, "_music_api_get", new_callable=AsyncMock) as api:
                await music.check_pending()
            api.assert_not_awaited()
            self.assertFalse(music.pending)
            self.assertFalse((await musicshare._get_login_session_data(owner, "qq"))["pending"])

    async def test_music_scheduled_poll_confirms_account_then_removes_pending(self):
        from fxbot.plugins.entertain import musicshare

        ctx = self.context("#音乐登录", target=SessionTarget("onebot11", "100", "private", "200"))
        with patch.object(musicshare, "_LOGIN_SESSION_FILE", self.root / "music.json"):
            music = Music(self.app, self.auth)
            owner = music.owner(ctx.event)
            pending = await musicshare._add_pending_login(owner, "qq", "fake")
            music.pending[(owner, "qq", pending["id"])] = (ctx, time.monotonic() + 60)
            with patch.object(musicshare, "_music_api_get", return_value={"loggedIn": True, "auth": "fake-auth"}):
                await music.check_pending()
            self.assertFalse(music.pending)
            bucket = await musicshare._get_login_session_data(owner, "qq")
            self.assertFalse(bucket["pending"])
            self.assertTrue(any(account["auth"] == "fake-auth" for account in bucket["accounts"]))
            await music.close()

    async def test_music_revoked_during_poll_does_not_save_auth_or_leave_pending(self):
        from fxbot.plugins.entertain import musicshare

        ctx = self.context("#音乐登录", target=SessionTarget("onebot11", "100", "private", "200"))
        with patch.object(musicshare, "_LOGIN_SESSION_FILE", self.root / "music.json"):
            music = Music(self.app, self.auth)
            owner = music.owner(ctx.event)
            pending = await musicshare._add_pending_login(owner, "qq", "fake")
            music.pending[(owner, "qq", pending["id"])] = (ctx, time.monotonic() + 60)
            self.auth.check.side_effect = [True, False]
            with patch.object(musicshare, "_music_api_get", return_value={"loggedIn": True, "auth": "revoked-auth"}):
                await music.check_pending()
            self.assertFalse(music.pending)
            bucket = await musicshare._get_login_session_data(owner, "qq")
            self.assertFalse(bucket["pending"])
            self.assertFalse(any(account["auth"] == "revoked-auth" for account in bucket["accounts"]))

    async def test_music_shared_pool_uses_accounts_across_bots(self):
        from fxbot.plugins.entertain import musicshare

        owner = "200"
        other = "201"
        bucket = {"accounts": [{"auth": "fake-auth"}]}

        async def get_bucket(name, platform):
            return bucket if name == other else {"accounts": []}

        with (
            patch.object(musicshare, "_LOGIN_SESSIONS", {"qq:" + other: bucket}),
            patch.object(musicshare, "_get_login_session_data", side_effect=get_bucket),
            patch.object(musicshare, "_login_mode", return_value="shared"),
        ):
            candidates = await musicshare._auth_candidates(owner, "qq")
        self.assertEqual([item[0] for item in candidates], [other])

    async def test_welcome_uses_group_ids_and_rejects_bad_images(self):
        welcome = Welcome(self.app, Mock())
        welcome.path = self.root / "welcome.json"
        welcome.images = self.root / "welcome_images"
        write_json(
            welcome.path,
            {
                "300": {"enabled": True, "content": "欢迎"},
                GROUP.key(): {"enabled": True, "content": "不应加载"},
            },
        )
        before = welcome.path.read_bytes()
        self.assertEqual(welcome.records(), {"300": {"enabled": True, "content": "欢迎"}})
        self.assertEqual(welcome.path.read_bytes(), before)
        write_json(welcome.path, {"300": {"enabled": True, "content": "[[WELCOME_IMG:../secret.png]]"}})
        self.assertEqual(welcome.records(), {})

    async def test_video_parse_error_cleans_owned_directory(self):
        plugin = video.VideoParser(self.app, self.auth)
        directory = self.root / "download"
        directory.mkdir()
        with (
            patch.object(video, "create_download_dir", return_value=directory),
            patch.object(video, "parse_url", side_effect=ParseError("fake")),
            patch.object(video, "cleanup_download_dir") as cleanup,
        ):
            await plugin.parse(self.context("https://b23.tv/test"))
        cleanup.assert_called_once_with(directory)
        self.assertEqual(plugin.downloads, set())

    async def test_video_cancellation_cleans_owned_directory(self):
        plugin = video.VideoParser(self.app, self.auth)
        directory = self.root / "download"
        with (
            patch.object(video, "create_download_dir", return_value=directory),
            patch.object(video, "parse_url", side_effect=asyncio.CancelledError),
            patch.object(video, "cleanup_download_dir") as cleanup,
        ):
            with self.assertRaises(asyncio.CancelledError):
                await plugin.parse(self.context("https://b23.tv/test"))
        cleanup.assert_called_once_with(directory)
        self.assertEqual(plugin.downloads, set())

    async def test_video_revoked_permission_never_downloads(self):
        plugin = video.VideoParser(self.app, self.auth)
        self.auth.check.return_value = False
        with (
            patch.object(video, "create_download_dir", return_value=self.root / "download"),
            patch.object(
                video, "parse_url", return_value=VideoResult("bilibili", "测试", video_url="https://example.com/fake")
            ),
            patch.object(video, "cleanup_download_dir"),
            patch.object(video, "download_video", new_callable=AsyncMock) as download,
        ):
            await plugin.parse(self.context("https://b23.tv/test"))
        download.assert_not_awaited()

    def test_video_summary_includes_author_and_publish_time(self):
        from datetime import datetime, timezone

        result = VideoResult(
            "抖音",
            "标题",
            duration=12,
            author_name="作者",
            published_at=datetime(2026, 11, 19, 10, 20, tzinfo=timezone.utc),
        )
        self.assertEqual(
            _summary(result),
            "抖音 | 标题\n作者：作者\n发布时间：2026-11-19 18:20\n时长：12 秒",
        )

    async def test_video_sender_uses_explicit_transport_setting(self):
        path = self.root / "video.mp4"
        path.write_bytes(b"fake-video")
        result = VideoResult("bilibili", "测试")
        for inline in (True, False):
            with patch(
                "fxbot.plugins.video_parser.sender.cfg_general",
                return_value={"send_cover": False, "use_base64": inline},
            ):
                await send_video_result(self.context(), result, path)
            source = self.calls[-1][1]["messages"][-1]["data"]["content"][0]["data"]["file"]
            self.assertTrue(source.startswith("base64://" if inline else "file:///"))

    async def test_video_sender_degrades_to_separate_messages_without_forward(self):
        from fxbot.core.capabilities import Capabilities

        path = self.root / "video.mp4"
        path.write_bytes(b"fake-video")
        bot = SimpleNamespace(platform="qq", capabilities=Capabilities(), send=AsyncMock())
        context = HandlerContext(bot, self.event, MatchResult(""))
        result = VideoResult("bilibili", "测试", cover_url="https://example.com/cover.jpg")
        with patch(
            "fxbot.plugins.video_parser.sender.cfg_general",
            return_value={"send_cover": True, "use_base64": False},
        ):
            await send_video_result(context, result, path)
        self.assertEqual(bot.send.await_count, 3)
        summary = bot.send.await_args_list[0].args[1]
        self.assertEqual([segment.type for segment in summary.segments], ["qq:markdown", "qq:keyboard"])
        self.assertEqual(summary.segments[0].data["content"], "bilibili | 测试")
        buttons = summary.segments[1].data["content"]["rows"][0]["buttons"]
        self.assertEqual([button["render_data"]["label"] for button in buttons], ["关闭解析"])
        self.assertEqual([button["action"]["data"] for button in buttons], ["#关闭解析"])
        self.assertEqual([button["action"]["type"] for button in buttons], [2])
        self.assertTrue(buttons[0]["action"]["enter"])
        self.assertEqual(bot.send.await_args_list[1].args[1].segments[0].type, "image")
        video_data = bot.send.await_args_list[2].args[1].segments[0].data
        self.assertEqual(video_data["file"], path)
        self.assertNotIn("name", video_data)

        bot.send.reset_mock()
        with patch(
            "fxbot.plugins.video_parser.sender.cfg_general",
            return_value={"send_cover": False, "use_base64": True},
        ):
            await send_video_result(context, VideoResult("bilibili", "测试"), path)
        video_data = bot.send.await_args_list[-1].args[1].segments[0].data
        self.assertEqual(video_data["file"], b"fake-video")
        self.assertEqual(video_data["name"], "video.mp4")

        bot.send.reset_mock()
        await send_image_result(context, VideoResult("bilibili", "图集"), [path, path])
        self.assertEqual(bot.send.await_count, 3)
        self.assertEqual(bot.send.await_args_list[-1].args[1].segments[0].type, "image")

    async def test_video_buttons_only_on_qq_group(self):
        from fxbot.core.capabilities import Capabilities

        path = self.root / "video.mp4"
        path.write_bytes(b"fake-video")
        bot = SimpleNamespace(platform="qq", capabilities=Capabilities(), send=AsyncMock())
        private = replace(
            self.event,
            target=SessionTarget("onebot11", "100", "private", "200"),
            original_message=None,
        )
        with patch(
            "fxbot.plugins.video_parser.sender.cfg_general",
            return_value={"send_cover": False, "use_base64": False},
        ):
            await send_video_result(
                HandlerContext(bot, private, MatchResult("")), VideoResult("bilibili", "测试"), path
            )
        summary = bot.send.await_args_list[0].args[1]
        self.assertEqual([segment.type for segment in summary.segments], ["text"])

    def test_video_state_records_parse_and_upload_flags(self):
        with patch.object(video.state, "STATE_PATH", self.root / "groups.json"):
            video.state.set_group_enabled(self.event.target, False)
            video.state.set_upload_enabled(self.event.target, False)
            self.assertFalse(video.state.is_group_enabled(self.event.target))
            self.assertFalse(video.state.is_upload_enabled(self.event.target))
            self.assertEqual(
                json.loads((self.root / "groups.json").read_text(encoding="utf-8")),
                {"groups": {"300": {"parse_enabled": False, "upload_enabled": False}}},
            )
            video.state.set_group_enabled(self.event.target, True)
            self.assertTrue(video.state.is_group_enabled(self.event.target))
            self.assertFalse(video.state.is_upload_enabled(self.event.target))

    def _qq_interaction(self, button_data: str) -> Event:
        return Event(
            None,
            None,
            "interaction",
            "qq",
            "100",
            "900",
            "",
            SessionTarget("qq", "100", "group", "GROUP"),
            metadata={
                "qq_event_type": "INTERACTION_CREATE",
                "interaction_id": "INT",
                "qq_data": {"data": {"resolved": {"button_data": button_data}}},
            },
        )

    async def test_video_upload_command_toggles_state(self):
        from fxbot.core.router import _Finished
        from fxbot.core.capabilities import Capabilities

        plugin = video.VideoParser(self.app, self.auth)
        self.auth.check.return_value = False
        bot = SimpleNamespace(platform="onebot11", bot_id="100", capabilities=Capabilities(), send=AsyncMock())
        group = SessionTarget("onebot11", "100", "group", "300")
        path = self.root / "groups.json"
        with patch.object(video.state, "STATE_PATH", path):
            disabled_event = replace(self.event, message=Message.text("#禁止上传群文件"))
            self.assertIsNotNone(video.upload_toggle_matcher.match(disabled_event))
            context = HandlerContext(bot, disabled_event, MatchResult("", groups=("禁止",)))
            with self.assertRaises(_Finished):
                await plugin.upload_toggle(context)
            self.assertFalse(video.state.is_upload_enabled(group))
            self.assertIn("已禁止上传群文件", bot.send.await_args.args[1].plain_text())

            enabled_event = replace(self.event, message=Message.text("#开启上传群文件"))
            self.assertIsNotNone(video.upload_toggle_matcher.match(enabled_event))
            context = HandlerContext(bot, enabled_event, MatchResult("", groups=("开启",)))
            with self.assertRaises(_Finished):
                await plugin.upload_toggle(context)
            self.assertTrue(video.state.is_upload_enabled(group))
            self.assertIn("已恢复上传群文件", bot.send.await_args.args[1].plain_text())

    async def test_video_button_callback_allows_any_member(self):
        from fxbot.core.router import _Finished
        from fxbot.core.capabilities import Capabilities

        plugin = video.VideoParser(self.app, self.auth)
        self.auth.check.return_value = False
        bot = SimpleNamespace(
            platform="qq",
            bot_id="100",
            capabilities=Capabilities(),
            send=AsyncMock(),
        )
        context = HandlerContext(bot, self._qq_interaction("video_parser:no_upload"), MatchResult(""))
        path = self.root / "groups.json"
        with patch.object(video.state, "STATE_PATH", path), self.assertRaises(_Finished):
            await plugin.interaction(context)
        self.assertEqual(
            json.loads(path.read_text(encoding="utf-8")),
            {"groups": {"GROUP": {"parse_enabled": True, "upload_enabled": False}}},
        )
        self.assertEqual(
            bot.send.await_args.args[1].plain_text(),
            "本群已禁止上传群文件，超过 30MB 的视频只发送摘要",
        )

    async def test_video_summary_button_reflects_upload_state(self):
        from fxbot.core.capabilities import Capabilities

        path = self.root / "video.mp4"
        with path.open("wb") as output:
            output.truncate(video.GROUP_FILE_SOFT_LIMIT + 1)
        bot = SimpleNamespace(platform="qq", capabilities=Capabilities(), send=AsyncMock())
        context = HandlerContext(bot, self.event, MatchResult(""))
        group = SessionTarget("onebot11", "100", "group", "300")
        with (
            patch.object(video.state, "STATE_PATH", self.root / "groups.json"),
            patch(
                "fxbot.plugins.video_parser.sender.cfg_general",
                return_value={"send_cover": False, "use_base64": False},
            ),
        ):
            video.state.set_upload_enabled(group, False)
            await send_video_result(context, VideoResult("bilibili", "测试"), path)
        summary = bot.send.await_args_list[0].args[1]
        content = summary.segments[0].data["content"]
        self.assertIn("已禁止上传群文件", content)
        self.assertIn("超过 30MB", content)
        buttons = summary.segments[1].data["content"]["rows"][0]["buttons"]
        self.assertEqual(buttons[1]["render_data"]["label"], "开启上传群文件")
        self.assertEqual(buttons[1]["action"]["data"], "#开启上传群文件")
        self.assertEqual(buttons[1]["action"]["type"], 2)

    async def test_video_large_summary_shows_upload_button(self):
        from fxbot.core.capabilities import Capabilities

        path = self.root / "video.mp4"
        with path.open("wb") as output:
            output.truncate(video.GROUP_FILE_SOFT_LIMIT + 1)
        bot = SimpleNamespace(platform="qq", capabilities=Capabilities(), send=AsyncMock())
        context = HandlerContext(bot, self.event, MatchResult(""))
        with (
            patch.object(video.state, "STATE_PATH", self.root / "groups.json"),
            patch(
                "fxbot.plugins.video_parser.sender.cfg_general",
                return_value={"send_cover": False, "use_base64": False},
            ),
        ):
            await send_video_result(context, VideoResult("bilibili", "测试"), path)
        summary = bot.send.await_args_list[0].args[1]
        self.assertIn("禁止上传群文件", summary.segments[0].data["content"])
        self.assertIn("30MB", summary.segments[0].data["content"])
        buttons = summary.segments[1].data["content"]["rows"][0]["buttons"]
        self.assertEqual([button["render_data"]["label"] for button in buttons], ["关闭解析", "禁止上传群文件"])
        self.assertEqual([button["action"]["data"] for button in buttons], ["#关闭解析", "#禁止上传群文件"])
        self.assertEqual([button["action"]["type"] for button in buttons], [2, 2])

    async def test_video_button_reenables_upload(self):
        from fxbot.core.router import _Finished
        from fxbot.core.capabilities import Capabilities

        plugin = video.VideoParser(self.app, self.auth)
        bot = SimpleNamespace(
            platform="qq",
            bot_id="100",
            capabilities=Capabilities(),
            send=AsyncMock(),
        )
        group = SessionTarget("qq", "100", "group", "GROUP")
        with patch.object(video.state, "STATE_PATH", self.root / "groups.json"):
            video.state.set_upload_enabled(group, False)
            context = HandlerContext(bot, self._qq_interaction("video_parser:upload"), MatchResult(""))
            with self.assertRaises(_Finished):
                await plugin.interaction(context)
            self.assertTrue(video.state.is_upload_enabled(group))
        self.assertIn("已恢复", bot.send.await_args.args[1].plain_text())

    async def test_video_upload_disabled_still_sends_small_video(self):
        plugin = video.VideoParser(self.app, self.auth)
        path = self.root / "small.mp4"
        path.write_bytes(b"fake-video")
        with (
            patch.object(video.state, "STATE_PATH", self.root / "groups.json"),
            patch.object(video, "create_download_dir", return_value=self.root / "download"),
            patch.object(
                video, "parse_url", return_value=VideoResult("bilibili", "测试", video_url="https://example.com/fake")
            ),
            patch.object(video, "cleanup_download_dir"),
            patch.object(video, "download_video", new_callable=AsyncMock, return_value=path) as download,
        ):
            video.state.set_upload_enabled(self.event.target, False)
            await plugin.parse(self.context("https://b23.tv/test"))
        download.assert_awaited_once()
        self.assertTrue(any("video" in str(params) for _, params in self.calls))
        self.assertTrue(any("bilibili | 测试" in str(params) for _, params in self.calls))

    async def test_video_upload_disabled_skips_video_above_soft_limit(self):
        plugin = video.VideoParser(self.app, self.auth)
        path = self.root / "large.mp4"
        with path.open("wb") as output:
            output.truncate(video.GROUP_FILE_SOFT_LIMIT + 1)
        with (
            patch.object(video.state, "STATE_PATH", self.root / "groups.json"),
            patch.object(video, "create_download_dir", return_value=self.root / "download"),
            patch.object(
                video, "parse_url", return_value=VideoResult("bilibili", "测试", video_url="https://example.com/fake")
            ),
            patch.object(video, "cleanup_download_dir"),
            patch.object(video, "download_video", new_callable=AsyncMock, return_value=path) as download,
        ):
            video.state.set_upload_enabled(self.event.target, False)
            await plugin.parse(self.context("https://b23.tv/test"))
        download.assert_awaited_once()
        self.assertFalse(any("video" in str(params) for _, params in self.calls))
        self.assertTrue(any("bilibili | 测试" in str(params) for _, params in self.calls))

    async def test_video_live_clip_is_sent_from_local_file(self):
        plugin = video.VideoParser(self.app, self.auth)
        path = self.root / "live.mp4"
        path.write_bytes(b"fake-video")
        with (
            patch.object(video.state, "STATE_PATH", self.root / "groups.json"),
            patch.object(video, "create_download_dir", return_value=self.root / "download"),
            patch.object(
                video,
                "parse_url",
                return_value=VideoResult(
                    "B站直播", "测试直播", local_video_path=path, extra_lines=["状态：直播中"]
                ),
            ),
            patch.object(video, "cleanup_download_dir"),
            patch.object(video, "download_video", new_callable=AsyncMock) as download,
        ):
            await plugin.parse(self.context("https://live.bilibili.com/1993748518"))
        download.assert_not_awaited()
        self.assertTrue(any("video" in str(params) for _, params in self.calls))
        self.assertTrue(any("状态：直播中" in str(params) for _, params in self.calls))

    async def test_video_sender_reports_quota_failure_with_source_link(self):
        from fxbot.core.errors import ActionFailed
        from fxbot.core.capabilities import Capabilities

        class QuotaError(ActionFailed):
            def __init__(self) -> None:
                self.code = 40093003
                super().__init__("群文件超过上限")

        path = self.root / "video.mp4"
        path.write_bytes(b"fake-video")
        bot = SimpleNamespace(
            platform="qq",
            capabilities=Capabilities(),
            send=AsyncMock(side_effect=[None, QuotaError(), None]),
        )
        context = HandlerContext(bot, self.event, MatchResult(""))
        result = VideoResult("bilibili", "测试", source_url="https://www.bilibili.com/video/BV1xx")
        with patch(
            "fxbot.plugins.video_parser.sender.cfg_general",
            return_value={"send_cover": False, "use_base64": False},
        ):
            await send_video_result(context, result, path)
        self.assertEqual(bot.send.await_count, 3)
        fallback = bot.send.await_args.args[1].plain_text()
        self.assertIn("群文件已满", fallback)
        self.assertIn("https://www.bilibili.com/video/BV1xx", fallback)

    async def test_video_sender_keeps_non_quota_failures(self):
        from fxbot.core.errors import ActionFailed
        from fxbot.core.capabilities import Capabilities

        path = self.root / "video.mp4"
        path.write_bytes(b"fake-video")
        bot = SimpleNamespace(
            platform="qq",
            capabilities=Capabilities(),
            send=AsyncMock(side_effect=[None, ActionFailed("发送被拒绝")]),
        )
        context = HandlerContext(bot, self.event, MatchResult(""))
        with (
            patch(
                "fxbot.plugins.video_parser.sender.cfg_general",
                return_value={"send_cover": False, "use_base64": False},
            ),
            self.assertRaises(ActionFailed),
        ):
            await send_video_result(context, VideoResult("bilibili", "测试"), path)
        self.assertEqual(bot.send.await_count, 2)

    def test_douyin_image_note_prefers_images_over_music_play_url(self):
        from fxbot.plugins.video_parser.parsers import douyin

        result = douyin._build_result(
            {
                "desc": "图文正文",
                "create_time": 1795000000,
                "author": {
                    "nickname": "作者",
                    "avatar_thumb": {"url_list": ["https://avatar/old", "https://avatar/new"]},
                },
                "images": [{"url_list": ["https://image/low", "https://image/high"]}],
                "video": {
                    "play_addr": {
                        "uri": "https://sf6-cdn-tos.douyinstatic.com/obj/ies-music/a.mp3",
                        "url_list": ["https://aweme.snssdk.com/aweme/v1/play/music"],
                    }
                },
                "music": {"is_original_sound": True},
            },
            source_url="https://v.douyin.com/test/",
        )
        self.assertEqual(result.image_urls, ["https://image/high"])
        self.assertIsNone(result.video_url)
        self.assertEqual(result.author_name, "作者")
        self.assertEqual(result.author_avatar, "https://avatar/new")
        self.assertEqual(result.text, "图文正文")
        self.assertIsNotNone(result.published_at)

    def test_weibo_text_only_and_retweet_media_are_preserved(self):
        from fxbot.plugins.video_parser.parsers import weibo

        text_only = weibo._collect_status(
            {"text": "只是一段文字", "user": {"screen_name": "作者", "profile_image_url": "//avatar"}},
            source="https://weibo.com/1/a",
        )
        self.assertIsNone(text_only.video_url)
        self.assertEqual(text_only.image_urls, [])
        self.assertEqual(text_only.text, "只是一段文字")
        self.assertEqual(text_only.author_name, "作者")

        reposted = weibo._collect_status(
            {
                "text": "转发语",
                "user": {"screen_name": "转发者"},
                "retweeted_status": {
                    "text": "原微博",
                    "user": {"screen_name": "原作者"},
                    "pics": [{"large": {"url": "//img.example/one.jpg"}}],
                },
            },
            source="https://weibo.com/1/b",
        )
        self.assertEqual(reposted.image_urls, ["https://img.example/one.jpg"])
        self.assertIn("转发自 @原作者：原微博", reposted.text)

    def test_xhs_note_keeps_author_text_and_timestamp(self):
        from fxbot.plugins.video_parser.parsers import xiaohongshu

        result = xiaohongshu._result_from_note(
            {
                "type": "normal",
                "title": "标题",
                "desc": "正文",
                "time": 1795000000000,
                "user": {"nickname": "作者", "avatar": "https://avatar"},
                "imageList": [{"urlSizeLarge": "https://image"}],
            },
            source_url="https://www.xiaohongshu.com/explore/1",
            discovery=True,
        )
        self.assertEqual(result.image_urls, ["https://image"])
        self.assertEqual(result.text, "正文")
        self.assertEqual(result.author_name, "作者")
        self.assertIsNotNone(result.published_at)

    def test_bilibili_codec_rank_reads_enum_tuple(self):
        from types import SimpleNamespace

        from bilibili_api.video import VideoCodecs

        from fxbot.plugins.video_parser.parsers import bilibili

        stream = SimpleNamespace(video_quality=80, video_codecs=VideoCodecs.AVC)
        self.assertEqual(bilibili._video_stream_rank(stream), (80, 3))

    def test_bilibili_live_stream_url_prefers_http_flv(self):
        from fxbot.plugins.video_parser.parsers import bilibili

        data = {
            "playurl_info": {
                "playurl": {
                    "stream": [
                        {
                            "protocol_name": "http_hls",
                            "format": [
                                {
                                    "format_name": "ts",
                                    "codec": [
                                        {
                                            "codec_name": "avc",
                                            "base_url": "/live.m3u8?",
                                            "url_info": [{"host": "https://hls.example", "extra": "a=1"}],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "protocol_name": "http_stream",
                            "format": [
                                {
                                    "format_name": "flv",
                                    "codec": [
                                        {
                                            "codec_name": "avc",
                                            "base_url": "/live.flv?",
                                            "url_info": [{"host": "https://flv.example", "extra": "expires=1"}],
                                        }
                                    ],
                                }
                            ],
                        },
                    ]
                }
            }
        }
        self.assertEqual(bilibili._stream_url_from_play_info(data), "https://flv.example/live.flv?expires=1")
        self.assertEqual(bilibili._join_stream_url("https://x", "/a.flv", "k=v"), "https://x/a.flv?k=v")
        self.assertEqual(bilibili._join_stream_url("https://x", "/a.flv?k=1", "k=v"), "https://x/a.flv?k=1&k=v")

    async def test_bilibili_live_records_clip_and_builds_summary(self):
        from fxbot.plugins.video_parser.parsers import bilibili

        room = {
            "room_id": 1993748518,
            "uid": 2819233,
            "live_status": 1,
            "title": "测试直播",
            "area_name": "战舰世界",
            "keyframe": "https://cover.example/keyframe.jpg",
            "live_time": "2026-12-10 13:40:45",
        }
        anchor = {"info": {"uname": "主播"}}

        async def fake_api(url, params):
            return room if "get_info" in url else anchor

        clip = self.root / "live.mp4"
        clip.write_bytes(b"fake-video")
        with (
            patch.object(bilibili, "_live_api", side_effect=fake_api),
            patch.object(bilibili, "_record_live", new=AsyncMock(return_value=clip)) as record,
            patch.object(bilibili, "cfg_general", return_value={"live_clip_seconds": 30}),
        ):
            result = await bilibili._parse_live(1993748518, source="https://live.bilibili.com/1993748518")

        record.assert_awaited_once_with(1993748518, seconds=30, directory=None)
        self.assertEqual(result.platform, "B站直播")
        self.assertEqual(result.title, "测试直播")
        self.assertEqual(result.local_video_path, clip)
        self.assertEqual(result.source_url, "https://live.bilibili.com/1993748518")
        summary = _summary(result)
        self.assertIn("B站直播 | 测试直播", summary)
        self.assertIn("主播：主播", summary)
        self.assertIn("状态：直播中", summary)
        self.assertIn("分区：战舰世界", summary)
        self.assertIn("开播时间：2026-12-10 13:40", summary)
        self.assertNotIn("13:40:45", summary)
        self.assertNotIn("直播间：", summary)
        self.assertNotIn("https://live.bilibili.com", summary)
        self.assertNotIn("录制失败", summary)

    async def test_bilibili_live_offline_skips_recording(self):
        from fxbot.plugins.video_parser.parsers import bilibili

        room = {
            "room_id": 1,
            "uid": 2,
            "live_status": 0,
            "title": "",
            "area_name": "",
            "keyframe": "",
            "live_time": "0000-00-00 00:00:00",
        }
        anchor = {"info": {"uname": ""}}

        async def fake_api(url, params):
            return room if "get_info" in url else anchor

        with (
            patch.object(bilibili, "_live_api", side_effect=fake_api),
            patch.object(bilibili, "_record_live", new=AsyncMock()) as record,
            patch.object(bilibili, "cfg_general", return_value={"live_clip_seconds": 30}),
        ):
            result = await bilibili._parse_live(1, source="https://live.bilibili.com/1")

        record.assert_not_awaited()
        self.assertIsNone(result.local_video_path)
        self.assertIn("状态：未开播", result.extra_lines)
        self.assertIn("主播：UID 2", result.extra_lines)

    def test_douyin_video_uses_uri_instead_of_signed_url_list(self):
        from fxbot.plugins.video_parser.parsers import douyin

        self.assertEqual(
            douyin._video_url({"uri": "video-id", "url_list": ["https://expired"]}),
            "https://aweme.snssdk.com/aweme/v1/play/?video_id=video-id&ratio=1080p&line=0",
        )
        self.assertIsNone(douyin._video_url({"uri": "https://music/a.mp3", "url_list": []}))

    async def test_download_failure_without_backup_does_not_keep_partial_file(self):
        import httpx

        from fxbot.plugins.video_parser import downloader

        attempts = 0

        async def failed(url, *, file_path, headers):
            nonlocal attempts
            attempts += 1
            file_path.write_bytes(b"partial")
            raise httpx.ConnectError("fake transport")

        with (
            patch.object(downloader, "_download_file_httpx", side_effect=failed),
            patch.object(downloader, "_download_file_with_curl", side_effect=RuntimeError("fake curl")),
        ):
            with self.assertRaises(downloader.DownloadError):
                await downloader.download_file("https://example.com/a.mp4", directory=self.root)
        self.assertEqual(attempts, 1)
        self.assertEqual(list(self.root.iterdir()), [])

    async def test_download_file_uses_curl_after_httpx_failure(self):
        import httpx

        from fxbot.plugins.video_parser import downloader

        async def failed(url, *, file_path, headers):
            file_path.write_bytes(b"partial")
            raise httpx.RemoteProtocolError("peer closed connection")

        async def curl(url, *, file_path, headers):
            file_path.write_bytes(b"complete")
            return file_path

        with (
            patch.object(downloader, "_download_file_httpx", side_effect=failed) as http,
            patch.object(downloader, "_download_file_with_curl", side_effect=curl) as fallback,
        ):
            path = await downloader.download_file("https://example.com/a.mp4", directory=self.root)
        http.assert_awaited_once()
        fallback.assert_awaited_once()
        self.assertEqual(path.read_bytes(), b"complete")

    async def test_download_file_uses_backup_after_primary_failure(self):
        import httpx

        from fxbot.plugins.video_parser import downloader

        attempts = []

        async def download(url, *, file_path, headers):
            attempts.append(url)
            if len(attempts) == 1:
                file_path.write_bytes(b"partial")
                raise httpx.RemoteProtocolError("peer closed connection")
            file_path.write_bytes(b"complete")
            return file_path

        with (
            patch.object(downloader, "_download_file_httpx", side_effect=download),
            patch.object(downloader, "_download_file_with_curl", side_effect=RuntimeError("fake curl")),
        ):
            path = await downloader.download_file(
                "https://example.com/primary.mp4",
                backup_urls=["https://example.com/backup.mp4"],
                directory=self.root,
            )
        self.assertEqual(
            attempts,
            ["https://example.com/primary.mp4", "https://example.com/backup.mp4"],
        )
        self.assertEqual(path.read_bytes(), b"complete")

    def test_bilibili_stream_collects_backup_urls_without_duplicates(self):
        from types import SimpleNamespace

        from fxbot.plugins.video_parser.parsers import bilibili

        stream = SimpleNamespace(
            url="https://example.com/primary",
            backup_url=["https://example.com/backup", "https://example.com/primary"],
        )
        self.assertEqual(
            bilibili._stream_urls(stream),
            ["https://example.com/primary", "https://example.com/backup"],
        )
        self.assertEqual(
            bilibili._preferred_urls(stream),
            ["https://example.com/primary", "https://example.com/backup"],
        )

    async def test_image_batch_skips_failed_items_and_keeps_the_rest(self):
        from fxbot.plugins.video_parser import downloader

        completed = []

        async def download(url, **kwargs):
            if url.endswith("1"):
                raise downloader.DownloadError("fake")
            await asyncio.sleep(0)
            completed.append(url)
            return self.root / "two.jpg"

        with patch.object(downloader, "download_file", side_effect=download):
            paths = await downloader.download_images(
                VideoResult("test", "test", image_urls=["https://example.com/1", "https://example.com/2"]),
                directory=self.root,
            )
        self.assertEqual(completed, ["https://example.com/2"])
        self.assertEqual(paths, [self.root / "two.jpg"])

    async def test_image_batch_raises_only_when_all_items_fail(self):
        from fxbot.plugins.video_parser import downloader

        with patch.object(downloader, "download_file", side_effect=downloader.DownloadError("fake")):
            with self.assertRaises(downloader.DownloadError):
                await downloader.download_images(
                    VideoResult("test", "test", image_urls=["https://example.com/1"]),
                    directory=self.root,
                )

    async def test_ffmpeg_cancel_kills_and_joins_process(self):
        from fxbot.plugins.video_parser import downloader

        process = Mock(returncode=None)
        process.wait = AsyncMock(side_effect=[asyncio.CancelledError, 0])
        with (
            patch.object(downloader.shutil, "which", return_value="fake-ffmpeg"),
            patch.object(downloader.asyncio, "create_subprocess_exec", return_value=process),
        ):
            with self.assertRaises(asyncio.CancelledError):
                await downloader._merge_av(self.root / "v", self.root / "a", self.root / "out")
        process.kill.assert_called_once()
        self.assertEqual(process.wait.await_count, 2)

    async def test_cleanup_refuses_cache_root(self):
        from fxbot.plugins.video_parser import downloader

        with self.assertRaises(ValueError):
            downloader.cleanup_download_dir(downloader.CACHE_DIR)


class NativeValidationTests(unittest.TestCase):
    def test_duration_requires_unambiguous_input(self):
        self.assertEqual(parse_duration("10分钟"), 600)
        self.assertEqual(parse_duration("30s"), 30)
        self.assertEqual(parse_duration("10m"), 600)
        self.assertEqual(parse_duration("2h"), 7200)
        self.assertEqual(parse_duration("1d"), 86400)
        self.assertEqual(parse_duration("1h30m"), 5400)
        for text in ("差不多一会儿", "1h later", "-3"):
            with self.assertRaises(ValueError):
                parse_duration(text)

    def test_video_group_state_uses_bare_group_id(self):
        from fxbot.plugins.video_parser import state

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "groups.json"
            write_json(path, {"groups": {"300": {"parse_enabled": False, "upload_enabled": True}}})
            before = path.read_bytes()
            with patch.object(state, "STATE_PATH", path):
                self.assertEqual(state.load_state(), {"300": {"parse_enabled": False, "upload_enabled": True}})
                self.assertEqual(path.read_bytes(), before)
                target = SessionTarget("onebot11", "100", "group", "300")
                self.assertFalse(state.is_group_enabled(target))
                self.assertTrue(state.is_upload_enabled(target))
                state.set_group_enabled(target, True)
                self.assertTrue(state.is_group_enabled(target))
                self.assertEqual(
                    json.loads(path.read_text(encoding="utf-8")),
                    {"groups": {"300": {"parse_enabled": True, "upload_enabled": True}}},
                )

    def test_video_url_host_not_substring(self):
        for url in (
            "https://evil.example/?bilibili.com",
            "https://bilibili.com.evil.example/v",
            "https://bilibili.com@evil.example/v",
        ):
            self.assertFalse(can_parse_url(url))
        for url in ("https://www.bilibili.com/video/BV1xx411c7mD", "https://b23.tv/test", "av123456"):
            self.assertTrue(can_parse_url(url))
        self.assertEqual(find_url("观看 av123456"), "av123456")
        self.assertEqual(
            find_url("BV1xx411c7mD 2"),
            "https://www.bilibili.com/video/BV1xx411c7mD?p=2",
        )
        self.assertEqual(find_url("看 weibo.com/123/abc"), "https://weibo.com/123/abc")
        self.assertEqual(
            find_url("看 www.xiaohongshu.com/explore/abc?xsec_token=x"),
            "https://www.xiaohongshu.com/explore/abc?xsec_token=x",
        )
        self.assertEqual(find_url("xhslink.cn/abc"), "https://xhslink.cn/abc")

    def test_configuration_does_not_coerce_bool_or_full_session_keys(self):
        for cfg in (
            {"box": {"only_admin": "false"}},
            {"box": {"auto_box_groups": ["onebot11:100:group:300"]}},
            {"music": {"login_mode": "own"}},
        ):
            with self.assertRaises(ValueError):
                validate_entertain(cfg)
        validate_entertain({"box": {"auto_box_groups": ["300"], "box_blacklist": ["200"]}})
        for cfg in (
            {"general": {"global_enabled": "false"}},
            {"platforms": {"bilibili": 1}},
            {"general": {"max_file_mb": float("inf")}},
        ):
            with self.assertRaises(ValueError):
                validate_video(cfg)


class NativePluginWebSocketTests(unittest.TestCase):
    def test_real_entry_routes_group_like_and_video_actions(self):
        from fastapi.testclient import TestClient

        from fxbot.config import SYSTEM_DEFAULTS, get_manager
        from fxbot.runtime.server import create_app
        from fxbot.runtime.settings import Settings
        from tests.runtime.test_server import HEADERS

        system = deepcopy(SYSTEM_DEFAULTS)
        system["chat"]["enabled"] = False
        result = VideoResult("bilibili", "离线测试", video_url="https://example.com/fake")

        async def download(result, *, directory):
            path = directory / "test.mp4"
            path.write_bytes(b"fake-video")
            return path

        with (
            patch.object(get_manager(), "get_system", side_effect=lambda: deepcopy(system)),
            patch.object(video, "parse_url", return_value=result),
            patch.object(video, "download_video", side_effect=download),
            patch(
                "fxbot.plugins.video_parser.sender.cfg_general", return_value={"send_cover": False, "use_base64": True}
            ),
        ):
            app = create_app(Settings("test-only"))
            with TestClient(app) as client:
                with client.websocket_connect("/onebot/v11/ws", headers=dict(HEADERS)) as websocket:
                    cases = (
                        (
                            [
                                {"type": "text", "data": {"text": "#禁言 "}},
                                {"type": "at", "data": {"qq": "400"}},
                                {"type": "text", "data": {"text": " 60秒"}},
                            ],
                            [
                                # 操作者角色取事件里的 sender.role，只查 Bot 和目标成员。
                                *(["get_group_member_info"] * 2),
                                "set_group_ban",
                                "send_group_msg",
                            ],
                        ),
                        ([{"type": "text", "data": {"text": "#赞我"}}], ["send_like", "send_group_msg"]),
                        (
                            [{"type": "text", "data": {"text": "https://b23.tv/fake"}}],
                            ["send_group_msg", "send_group_forward_msg", "delete_msg"],
                        ),
                    )
                    for message, expected in cases:
                        incoming = payload()
                        incoming["message"] = message
                        websocket.send_json(incoming)
                        for name in expected:
                            action = websocket.receive_json()
                            self.assertEqual(action["action"], name)
                            data = {"message_id": 99}
                            if name == "get_group_member_info":
                                uid = action["params"]["user_id"]
                                data = {
                                    "user_id": uid,
                                    "role": "owner" if uid == 100 else "admin" if uid == 200 else "member",
                                }
                            elif name == "set_group_ban":
                                self.assertEqual(action["params"], {"group_id": 300, "user_id": 400, "duration": 60})
                            elif name == "send_like":
                                self.assertEqual(action["params"], {"user_id": 200, "times": 10})
                            elif name == "send_group_forward_msg":
                                self.assertEqual(action["params"]["group_id"], 300)
                                self.assertEqual(
                                    set(action["params"]["messages"][0]["data"]), {"user_id", "nickname", "content"}
                                )
                            websocket.send_json({"echo": action["echo"], "status": "ok", "retcode": 0, "data": data})
