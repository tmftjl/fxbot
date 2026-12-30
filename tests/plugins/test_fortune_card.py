"""今日运势卡的抽签、宜忌与 HTML 构建边界。"""

from __future__ import annotations

import io
import random
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from datetime import date
from dataclasses import replace
from unittest.mock import AsyncMock, patch

from PIL import Image

from fxbot.core import Event, Message, Capability, SessionTarget, HandlerContext
from fxbot.utils import no_mention
from fxbot.core.errors import ActionFailed
from fxbot.core.router import _Finished
from fxbot.core.matching import MatchResult
from fxbot.core.capabilities import Capabilities
from fxbot.plugins.entertain import fortune

RECORD = {
    "time": "2026-11-20",
    "fortune": {
        "fortuneSummary": "大吉",
        "luckyStar": "★★★★★★☆",
        "signText": "草木逢春，枯叶沾露",
        "unsignText": "今天适合把想了很久的事情动手做起来。",
    },
}


class FortuneCardTests(unittest.TestCase):
    def test_weighted_pick_keeps_extreme_stars_rare(self) -> None:
        entries = []
        for tier in range(8):
            entries.extend(
                {"fortuneSummary": f"tier{tier}", "luckyStar": "★" * tier + "☆" * (7 - tier)}
                for _ in range(80)
            )
        rng = random.Random(7)
        counts = {tier: 0 for tier in range(8)}
        for _ in range(5000):
            item = fortune._pick_fortune(entries, rng)
            counts[fortune._star_count(item)] += 1
        self.assertLess(counts[0] / 5000, 0.10)
        self.assertGreater((counts[3] + counts[4] + counts[5]) / 5000, 0.45)
        self.assertLess((counts[6] + counts[7]) / 5000, 0.30)

    def test_seed_follows_user_date_and_recast(self) -> None:
        base = fortune._fortune_seed("200", {"time": "2026-11-20"})
        self.assertEqual(base, "200:2026-11-20:0")
        self.assertNotEqual(base, fortune._fortune_seed("201", {"time": "2026-11-20"}))
        self.assertNotEqual(base, fortune._fortune_seed("200", {"time": "2026-11-21"}))
        self.assertNotEqual(base, fortune._fortune_seed("200", {"time": "2026-11-20", "recast": 1}))

    def test_recast_rerolls_once_per_day(self) -> None:
        entries = [
            {"fortuneSummary": "超好运", "luckyStar": "★★★★★★★", "signText": "甲"},
            {"fortuneSummary": "极背", "luckyStar": "☆☆☆☆☆☆☆", "signText": "乙"},
        ]
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(fortune, "USER_DATA_FILE", Path(tmp) / "user_fortunes.json"),
            patch.object(fortune, "_USER_FORTUNES", {}),
            patch.object(fortune, "_JRYS_DATA", entries),
        ):
            record, _ = fortune._get_or_create_today_fortune("200")
            first = record["fortune"]
            record, changed = fortune._recast_today_fortune("200")
            self.assertTrue(changed)
            self.assertNotEqual(record["fortune"], first)
            self.assertEqual(record["recast"], 1)
            _, changed_again = fortune._recast_today_fortune("200")
            self.assertFalse(changed_again)

    def test_pool_open_dates_ignore_broken_entries(self) -> None:
        payload = {
            "code": 200,
            "data": [
                {"start_time": "2026-11-12 04:00:00"},
                {"start_time": "2026-12-03 10:00:00"},
                {"start_time": ""},
                {"start_time": "2026/12/03"},
                "junk",
                {"end_time": "2026-12-03 09:59:59"},
            ],
        }
        self.assertEqual(
            fortune._pool_open_dates(payload),
            {date(2026, 11, 12), date(2026, 12, 3)},
        )
        self.assertEqual(fortune._pool_open_dates(["junk"]), set())
        self.assertEqual(fortune._pool_open_dates(None), set())

    def test_lucky_day_covers_open_day_and_next_day(self) -> None:
        open_dates = {date(2026, 11, 12)}
        self.assertTrue(fortune._is_gacha_lucky_date(date(2026, 11, 12), open_dates))
        self.assertTrue(fortune._is_gacha_lucky_date(date(2026, 11, 13), open_dates))
        self.assertFalse(fortune._is_gacha_lucky_date(date(2026, 11, 14), open_dates))
        self.assertFalse(fortune._is_gacha_lucky_date(date(2026, 11, 11), open_dates))

    def test_gacha_lucky_day_falls_back_to_normal_on_error(self) -> None:
        fortune._POOL_LUCK_CACHE.clear()
        with patch.object(fortune, "_fetch_pool_open_dates", AsyncMock(side_effect=ValueError("bad json"))):
            self.assertFalse(__import__("asyncio").run(fortune.gacha_lucky_day(date(2026, 11, 12))))
        fortune._POOL_LUCK_CACHE.clear()

    def test_gacha_lucky_day_caches_per_date(self) -> None:
        fortune._POOL_LUCK_CACHE.clear()
        fetch = AsyncMock(return_value={date(2026, 11, 12)})
        with patch.object(fortune, "_fetch_pool_open_dates", fetch):
            self.assertTrue(__import__("asyncio").run(fortune.gacha_lucky_day(date(2026, 11, 13))))
            self.assertTrue(__import__("asyncio").run(fortune.gacha_lucky_day(date(2026, 11, 13))))
        self.assertEqual(fetch.await_count, 1)
        fortune._POOL_LUCK_CACHE.clear()

    def test_lucky_day_forces_top_fortune_and_upgrades_existing(self) -> None:
        entries = [{"fortuneSummary": "超好运", "luckyStar": "★★★★★★★", "signText": "甲"}]
        entries += [
            {"fortuneSummary": "极背", "luckyStar": "☆☆☆☆☆☆☆", "signText": f"乙{i}"} for i in range(3)
        ]
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(fortune, "USER_DATA_FILE", Path(tmp) / "user_fortunes.json"),
            patch.object(fortune, "_USER_FORTUNES", {}),
            patch.object(fortune, "_JRYS_DATA", entries),
        ):
            profile, created = fortune._get_or_create_today_fortune("200")
            self.assertTrue(created)
            self.assertNotIn("gacha_lucky", profile)

            record, _ = fortune._get_or_create_today_fortune("200", gacha_lucky=True)
            self.assertEqual(record["fortune"]["fortuneSummary"], "超好运")
            self.assertTrue(record["gacha_lucky"])

            fresh, created = fortune._get_or_create_today_fortune("201", gacha_lucky=True)
            self.assertTrue(created)
            self.assertEqual(fresh["fortune"]["fortuneSummary"], "超好运")

    def test_lucky_day_recast_stays_top_tier(self) -> None:
        entries = [
            {"fortuneSummary": "超好运", "luckyStar": "★★★★★★★", "signText": "甲"},
            {"fortuneSummary": "超好运", "luckyStar": "★★★★★★★", "signText": "乙"},
            {"fortuneSummary": "极背", "luckyStar": "☆☆☆☆☆☆☆", "signText": "丙"},
        ]
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(fortune, "USER_DATA_FILE", Path(tmp) / "user_fortunes.json"),
            patch.object(fortune, "_USER_FORTUNES", {}),
            patch.object(fortune, "_JRYS_DATA", entries),
        ):
            record, _ = fortune._get_or_create_today_fortune("200", gacha_lucky=True)
            first = record["fortune"]
            record, changed = fortune._recast_today_fortune("200")
            self.assertTrue(changed)
            self.assertNotEqual(record["fortune"], first)
            self.assertEqual(record["fortune"]["fortuneSummary"], "超好运")

    def test_pool_day_card_keeps_original_layout(self) -> None:
        sticker = f"FORTUNE {fortune.today_str('%y')}'"
        lucky = fortune.build_card_html("200", {**RECORD, "gacha_lucky": True}, "群友")
        normal = fortune.build_card_html("200", RECORD, "群友")
        self.assertIn(sticker, lucky)
        self.assertIn(sticker, normal)

    def test_sticker_year_follows_current_date(self) -> None:
        def fake_today(fmt: str = "%Y-%m-%d") -> str:
            return {"%y": "27", "%Y.%m.%d": "2027.01.01"}.get(fmt, "2027-01-01")

        with patch.object(fortune, "today_str", fake_today):
            markup = fortune.build_card_html("200", RECORD, "群友")
        self.assertIn("FORTUNE 27'", markup)
        self.assertNotIn("FORTUNE 26", markup)

    def test_good_and_bad_activities_never_share_a_group(self) -> None:
        groups = {name: group for name, group in fortune._GOOD + fortune._BAD}
        counts = {2: 0, 3: 0}
        for index in range(300):
            good, bad = fortune._activities(f"user-{index}")
            self.assertIn(len(good), (2, 3))
            self.assertIn(len(bad), (2, 3))
            self.assertEqual(len(set(good)), len(good))
            self.assertEqual(len(set(bad)), len(bad))
            self.assertFalse({groups[name] for name in good} & {groups[name] for name in bad})
            counts[len(good)] += 1
            counts[len(bad)] += 1
        self.assertTrue(all(counts.values()), counts)

    def test_card_html_fills_tokens_and_escapes_user_text(self) -> None:
        record = {
            "time": "2026-11-20",
            "fortune": {**RECORD["fortune"], "signText": "<script>alert(1)</script>"},
        }
        markup = fortune.build_card_html("200", record, "<群友>")
        self.assertNotIn("{{", markup)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", markup)
        self.assertIn("&lt;群友&gt;", markup)
        self.assertIn("大吉", markup)
        self.assertIn("data:image/png;base64,", markup)
        self.assertIn("<svg", markup)

    def test_bundled_fonts_are_embedded(self) -> None:
        markup = fortune.build_card_html("200", RECORD, "群友")
        self.assertIn("@font-face", markup)
        self.assertEqual(markup.count("data:font/woff2;base64,"), 2)
        self.assertIn("'FortuneSans'", markup)
        self.assertIn("'FortuneKai'", markup)

    def test_real_avatar_bytes_override_initial_avatar(self) -> None:
        buffer = io.BytesIO()
        Image.new("RGB", (16, 16), (10, 20, 30)).save(buffer, format="JPEG")
        markup = fortune.build_card_html("200", RECORD, "群友", avatar=buffer.getvalue())
        self.assertIn("data:image/jpeg;base64,", markup)

    def test_default_background_is_embedded_when_api_returns_nothing(self) -> None:
        captured: dict[str, object] = {}

        def fake_html(user_id, record, nickname, background=None, avatar=None):
            captured["background"] = background
            return "<html></html>"

        with (
            patch.object(fortune, "_fetch_background_bytes", AsyncMock(return_value=None)),
            patch.object(fortune, "build_card_html", fake_html),
            patch("fxbot.runtime.browser.render_html", AsyncMock(return_value=b"\x89PNG")),
        ):
            __import__("asyncio").run(fortune.render_card_bytes("200", RECORD, "群友"))
        background = captured["background"]
        self.assertIsInstance(background, bytes)
        with Image.open(io.BytesIO(background)) as probe:
            self.assertEqual(probe.format, "JPEG")

    def test_render_falls_back_to_pil_when_browser_fails(self) -> None:
        with (
            patch.object(fortune, "_fetch_background_bytes", AsyncMock(return_value=None)),
            patch("fxbot.runtime.browser.render_html", AsyncMock(side_effect=RuntimeError("offline"))),
        ):
            image = __import__("asyncio").run(
                fortune.render_card_bytes("200", RECORD, "群友")
            )
        self.assertTrue(image.startswith(b"\x89PNG"))


class _SettingProvider:
    def __init__(self, result: str | None = None, error: Exception | None = None) -> None:
        self.result = result
        self.error = error

    async def group_recv_msg_setting(self, group_id: str) -> str | None:
        if self.error is not None:
            raise self.error
        return self.result


class _MaterialProvider:
    def __init__(self, *, error: Exception | None = None, url: str = "qqbot-media://image/v1/token") -> None:
        self.error = error
        self.url = url
        self.uploaded: list[bytes] = []
        self.deleted: list[str] = []

    async def upload_media_image(self, data: bytes) -> tuple[str, str]:
        if self.error is not None:
            raise self.error
        self.uploaded.append(data)
        return "IMG1", self.url

    async def delete_media_image(self, image_id: str) -> None:
        self.deleted.append(image_id)


def _png(width: int = 12, height: int = 20) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (10, 20, 30)).save(buffer, format="PNG")
    return buffer.getvalue()


_SENTINEL = object()


class FortuneNoMentionButtonTests(unittest.IsolatedAsyncioTestCase):
    def _group_event(self, platform: str = "qq") -> Event:
        return Event(
            None,
            "MSG",
            "message",
            platform,
            "100",
            "200",
            "群友",
            SessionTarget(platform, "100", "group", "GROUP"),
            message=Message.text("#今日运势"),
        )

    def _interaction(self, button_data: str) -> Event:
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

    def _bot(
        self,
        platform: str = "qq",
        setting: object = _SENTINEL,
        error: Exception | None = None,
        material: object = None,
    ) -> SimpleNamespace:
        capabilities = Capabilities()
        if setting is not _SENTINEL or error is not None:
            result = None if setting is _SENTINEL else str(setting)
            capabilities = capabilities.provide(Capability.GROUP_MESSAGE_SETTING, _SettingProvider(result, error))
        if material is not None:
            capabilities = capabilities.provide(Capability.MEDIA_MATERIAL, material)
        return SimpleNamespace(platform=platform, bot_id="100", capabilities=capabilities, send=AsyncMock())

    async def test_qq_group_card_adds_no_mention_button(self) -> None:
        bot = self._bot()
        await fortune.send_fortune_card(bot, self._group_event(), b"png")
        self.assertEqual(bot.send.await_count, 2)
        image_message = bot.send.await_args_list[0].args[1]
        self.assertEqual([segment.type for segment in image_message.segments], ["image"])
        menu = bot.send.await_args_list[1].args[1]
        self.assertEqual([segment.type for segment in menu.segments], ["qq:markdown", "qq:keyboard"])
        button = menu.segments[1].data["content"]["rows"][0]["buttons"][0]
        self.assertEqual(button["render_data"]["label"], "开启免@")
        self.assertEqual(button["action"]["type"], 2)
        self.assertEqual(button["action"]["permission"], {"type": 2})
        self.assertEqual(button["action"]["data"], no_mention.COMMAND_HINT)
        self.assertTrue(button["action"]["enter"])

    async def test_card_has_no_button_outside_qq_group(self) -> None:
        for event in (
            self._group_event("onebot11"),
            Event(
                None,
                "MSG",
                "message",
                "qq",
                "100",
                "200",
                "群友",
                SessionTarget("qq", "100", "private", "200"),
                message=Message.text("#今日运势"),
            ),
        ):
            bot = self._bot(event.platform)
            await fortune.send_fortune_card(bot, event, b"png")
            self.assertEqual(bot.send.await_count, 1)

    async def test_button_hidden_when_group_already_receives_all_messages(self) -> None:
        bot = self._bot(setting="all")
        await fortune.send_fortune_card(bot, self._group_event(), b"png")
        self.assertEqual(bot.send.await_count, 1)

    async def test_button_shown_when_not_all_or_query_fails(self) -> None:
        for bot in (
            self._bot(setting="only_mention"),
            self._bot(error=ActionFailed("denied")),
            self._bot(setting="unexpected"),
        ):
            await fortune.send_fortune_card(bot, self._group_event(), b"png")
            self.assertEqual(bot.send.await_count, 2)

    async def test_button_send_failure_keeps_card(self) -> None:
        bot = self._bot()
        bot.send = AsyncMock(side_effect=[None, ActionFailed("no keyboard")])
        await fortune.send_fortune_card(bot, self._group_event(), b"png")
        self.assertEqual(bot.send.await_count, 2)

    async def test_card_combined_into_single_markdown_and_material_deleted(self) -> None:
        provider = _MaterialProvider()
        bot = self._bot(material=provider)
        image = _png(12, 20)
        await fortune.send_fortune_card(bot, self._group_event(), image)
        bot.send.assert_awaited_once()
        sent = bot.send.await_args.args[1]
        self.assertEqual([segment.type for segment in sent.segments], ["qq:markdown", "qq:keyboard"])
        content = sent.segments[0].data["content"]
        self.assertIn("![img #12px #20px](qqbot-media://image/v1/token)", content)
        self.assertEqual(provider.uploaded, [image])
        self.assertEqual(provider.deleted, ["IMG1"])

    async def test_combined_send_failure_falls_back_and_deletes_material(self) -> None:
        provider = _MaterialProvider()
        bot = self._bot(material=provider)
        bot.send = AsyncMock(side_effect=[ActionFailed("markdown rejected"), None, None])
        await fortune.send_fortune_card(bot, self._group_event(), _png())
        self.assertEqual(bot.send.await_count, 3)
        self.assertEqual(bot.send.await_args_list[1].args[1].segments[0].type, "image")
        self.assertEqual(bot.send.await_args_list[2].args[1].segments[0].type, "qq:markdown")
        self.assertEqual(provider.deleted, ["IMG1"])

    async def test_upload_failure_falls_back_to_separate_messages(self) -> None:
        provider = _MaterialProvider(error=ActionFailed("upload denied"))
        bot = self._bot(material=provider)
        await fortune.send_fortune_card(bot, self._group_event(), _png())
        self.assertEqual(bot.send.await_count, 2)
        self.assertEqual(provider.deleted, [])

    async def test_no_mention_click_sends_hint_and_guide(self) -> None:
        bot = self._bot(setting="only_mention")
        event = self._interaction(no_mention.BUTTON_DATA)
        self.assertTrue(await fortune.has_no_mention_button(HandlerContext(bot, event, MatchResult(""))))
        self.assertFalse(
            await fortune.has_no_mention_button(
                HandlerContext(bot, self._interaction("video_parser:disable"), MatchResult(""))
            )
        )
        context = HandlerContext(bot, event, MatchResult(""))
        with self.assertRaises(_Finished):
            await fortune.handle_no_mention(context)
        sent = bot.send.await_args.args[1]
        self.assertEqual([segment.type for segment in sent.segments], ["text", "image"])
        self.assertEqual(sent.segments[0].text_value(), no_mention.HINT)
        self.assertTrue(sent.segments[1].data["file"].startswith(b"\x89PNG"))

    async def test_no_mention_command_sends_hint(self) -> None:
        bot = self._bot(setting="only_mention")
        event = replace(self._group_event(), message=Message.text("#开启免@"))
        self.assertIsNotNone(fortune.no_mention_command_matcher.match(event))
        context = HandlerContext(bot, event, MatchResult(groups=()))
        with self.assertRaises(_Finished):
            await fortune.handle_no_mention_command(context)
        sent = bot.send.await_args.args[1]
        self.assertEqual(sent.segments[0].text_value(), no_mention.HINT)
        self.assertEqual(sent.segments[1].type, "image")

        enabled = self._bot(setting="all")
        context = HandlerContext(enabled, event, MatchResult(groups=()))
        with self.assertRaises(_Finished):
            await fortune.handle_no_mention_command(context)
        enabled.send.assert_not_awaited()

    async def test_no_mention_click_is_silent_when_already_enabled(self) -> None:
        bot = self._bot(setting="all")
        context = HandlerContext(bot, self._interaction(no_mention.BUTTON_DATA), MatchResult(""))
        with self.assertRaises(_Finished):
            await fortune.handle_no_mention(context)
        bot.send.assert_not_awaited()

    async def test_no_mention_click_still_hints_when_query_fails(self) -> None:
        bot = self._bot(error=ActionFailed("denied"))
        context = HandlerContext(bot, self._interaction(no_mention.BUTTON_DATA), MatchResult(""))
        with self.assertRaises(_Finished):
            await fortune.handle_no_mention(context)
        sent = bot.send.await_args.args[1]
        self.assertEqual(sent.plain_text(), no_mention.HINT)


if __name__ == "__main__":
    unittest.main()
