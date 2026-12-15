"""宝可梦图鉴：名称匹配、种族值、进化与属性克制。"""

from __future__ import annotations

import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

from PIL import Image

from fxbot.core.router import HandlerContext, _Finished
from fxbot.core.matching import MatchResult
from fxbot.plugins.pokecatch import data, handle_pokedex, handle_stat_ranking
from fxbot.plugins.pokecatch.renderer import render_gym_image, render_stat_ranking, render_pokedex_image


class LookupTests(unittest.TestCase):
    """中文名、编号、括号和近似名称都能落到同一只宝可梦。"""

    def test_exact_name(self) -> None:
        self.assertEqual(data.find_species("皮卡丘").species_id, 25)
        self.assertEqual(data.find_species("快龙").species_id, 149)

    def test_dex_number(self) -> None:
        self.assertEqual(data.find_species("25").species_id, 25)
        self.assertEqual(data.find_species("172").species_id, 172)
        self.assertEqual(data.find_species("025").species_id, 25)
        self.assertEqual(data.find_species("172a").species_id, 17201)
        self.assertEqual(data.find_species("172-A").species_id, 17201)
        self.assertEqual(data.find_species("006-MX").species_id, 70061)
        self.assertEqual(data.find_species("6my").species_id, 70062)
        self.assertEqual(data.species_info(17201)["dex_label"], "0172-A")
        self.assertEqual(data.find_species("479e").species_id, 47905)
        self.assertEqual(data.find_species("666s").species_id, 66619)
        self.assertEqual(data.find_species("493p").species_id, 49316)
        self.assertEqual(data.find_species("382p").species_id, 73821)
        self.assertIsNone(data.find_species("172b").species_id)

    def test_spaces_and_brackets(self) -> None:
        self.assertEqual(data.find_species(" 快龙 ").species_id, 149)
        self.assertIsNone(data.find_species("【皮卡丘】").species_id)

    def test_pinyin_initials(self) -> None:
        self.assertEqual(data.find_species("phl").species_id, 6)
        self.assertEqual(data.find_species("ahqlm").species_id, 64601)
        self.assertEqual(data.find_species("penhuolong").species_id, 6)
        ambiguous = data.find_species("qlm")
        self.assertIsNone(ambiguous.species_id)
        self.assertEqual({species_id for species_id, _name in ambiguous.suggestions}, {308, 646})
        self.assertEqual(data.find_species("cjqlm").species_id, 73081)
        self.assertEqual(data.find_species("qialeimu").species_id, 308)
        self.assertEqual(data.find_species("qiuleimu").species_id, 646)

    def test_region_initials(self) -> None:
        self.assertEqual(data.resolve_region("gd"), "kanto")
        self.assertEqual(data.resolve_region("cd"), "johto")
        self.assertEqual(data.resolve_region("fy"), "hoenn")
        self.assertEqual(data.resolve_region("sa"), "sinnoh")
        self.assertEqual(data.resolve_region("hz"), "unova")
        self.assertEqual(data.resolve_region("kls"), "kalos")

    def test_unknown_has_no_id(self) -> None:
        lookup = data.find_species("不存在的宝可梦名字")
        self.assertIsNone(lookup.species_id)

    def test_ambiguous_returns_suggestions(self) -> None:
        lookup = data.find_species("龙")
        self.assertIsNone(lookup.species_id)
        self.assertTrue(lookup.suggestions)


class InfoTests(unittest.TestCase):
    """图鉴卡片所需的种族值、进化与克制关系。"""

    def test_pikachu_info(self) -> None:
        info = data.species_info(25)
        self.assertEqual(info["name"], "皮卡丘")
        self.assertEqual(info["types"], ["electric"])
        self.assertEqual(info["stat_values"], [35, 55, 40, 50, 50, 90])
        self.assertEqual(info["total"], 320)
        self.assertTrue(info["build"])

    def test_pikachu_evolution(self) -> None:
        chain = data.evolution_chain(25)
        self.assertEqual([node.name for node in chain.path], ["皮丘", "皮卡丘", "雷丘"])
        self.assertEqual(chain.path[1].condition, "使用安抚之铃")
        self.assertEqual(chain.path[2].condition, "使用雷之石")
        self.assertFalse(chain.branches)

    def test_dratini_full_line(self) -> None:
        chain = data.evolution_chain(147)
        self.assertEqual([node.name for node in chain.path], ["迷你龙", "哈克龙", "快龙"])
        self.assertEqual(chain.path[1].condition, "Lv.30")
        self.assertEqual(chain.path[2].condition, "Lv.55")

    def test_eevee_branches(self) -> None:
        chain = data.evolution_chain(133)
        self.assertEqual(chain.path[0].name, "伊布")
        self.assertGreaterEqual(len(chain.branches), 8)
        conditions = {node.condition for node in chain.branches}
        self.assertIn("使用火之石", conditions)
        self.assertIn("使用雷之石", conditions)
        regions = {node.name: node.region for node in chain.branches}
        self.assertEqual(regions["太阳伊布"], "城都")
        self.assertEqual(regions["叶伊布"], "神奥")
        self.assertEqual(regions["仙子伊布"], "卡洛斯")

    def test_cross_region_evolution(self) -> None:
        onix = data.evolution_chain(95)
        self.assertEqual(onix.path[-1].name, "大钢蛇")
        self.assertEqual(onix.path[-1].region, "城都")
        pikachu = data.evolution_chain(25)
        self.assertEqual([node.region for node in pikachu.path], ["城都", "关都", "关都"])
        self.assertEqual(data.region_entry_place("城都"), "若叶镇")
        self.assertEqual(data.region_entry_place("神奥"), "双叶镇")
        self.assertEqual(data.region_entry_place("卡洛斯"), "朝香镇")

    def test_pikachu_defense(self) -> None:
        groups = {group["multiplier"]: group["names"] for group in data.defensive_matchups(["electric"])}
        self.assertIn("地面", groups[2.0])
        self.assertIn("电", groups[0.5])
        self.assertIn("飞行", groups[0.5])
        self.assertIn("钢", groups[0.5])

    def test_pikachu_offense(self) -> None:
        entry = data.offensive_matchups(["electric"])[0]
        self.assertIn("water", entry["strong"])
        self.assertIn("flying", entry["strong"])
        self.assertIn("ground", entry["immune"])
        self.assertIn("grass", entry["resisted"])

    def test_dragonite_defense(self) -> None:
        groups = {group["multiplier"]: group["names"] for group in data.defensive_matchups(["dragon", "flying"])}
        self.assertIn("冰", groups[4.0])
        self.assertIn("妖精", groups[2.0])
        self.assertIn("地面", groups[0.0])
        self.assertIn("草", groups[0.25])

    def test_dratini_capture(self) -> None:
        rows = data.capture_locations(147)
        self.assertTrue(rows)
        safari = rows[0]
        self.assertEqual(safari["place"], "狩猎地带")
        self.assertEqual(safari["region"], "关都")
        self.assertEqual(safari["chapter"], "粉红徽章")
        self.assertEqual(safari["badge"], "粉红徽章")
        self.assertEqual((safari["min_level"], safari["max_level"]), (15, 15))
        self.assertIn("超级钓竿", safari["methods"])
        self.assertIn("常态", safari["conditions"])

    def test_capture_grouping(self) -> None:
        grouped = data.species_info(147)["capture"]
        first = grouped[0]
        self.assertEqual(first["region"], "关都")
        self.assertEqual(first["chapter"], "粉红徽章")
        self.assertIn("狩猎地带", first["place"])
        self.assertIn("1号房间", first["place"])
        self.assertIn("3号房间", first["place"])

    def test_pikachu_capture_levels(self) -> None:
        rows = data.capture_locations(25)
        forest = next(row for row in rows if row["place"] == "常青森林")
        self.assertEqual(forest["region"], "关都")
        self.assertEqual((forest["min_level"], forest["max_level"]), (3, 5))
        self.assertIn("走路", forest["methods"])
        route32 = next(row for row in rows if row["place"] == "32号道路")
        self.assertEqual(route32["region"], "城都")
        self.assertEqual(route32["chapter"], "昆虫徽章")
        self.assertEqual(route32["badge"], "昆虫徽章")
        route6 = next(row for row in rows if row["place"] == "6号道路")
        self.assertEqual(route6["region"], "卡洛斯")
        self.assertEqual(route6["badge"], "岩壁徽章")

    def test_catch_probability(self) -> None:
        self.assertEqual(data.species_info(25)["catch_probability_text"], "44.7%")
        self.assertEqual(data.species_info(150)["catch_probability_text"], "1.2%")
        self.assertEqual(data.species_info(151)["catch_probability_text"], "1.2%")

    def test_spawn_probability_day_night(self) -> None:
        red = next(row for row in data.capture_locations(550) if row["place"] == "1号道路")
        blue = next(row for row in data.capture_locations(550, 55001) if row["place"] == "1号道路")
        self.assertIn("夜晚", red["conditions"])
        self.assertNotIn("白天", red["conditions"])
        self.assertIn("白天", blue["conditions"])
        self.assertNotIn("夜晚", blue["conditions"])
        self.assertEqual(red["chances"]["夜晚"], 37.5)
        self.assertEqual(blue["chances"]["白天"], 37.5)

    def test_special_acquisition_sources(self) -> None:
        snorlax = data.capture_locations(143)
        self.assertTrue(any(row["place"] == "12号道路" and "固定遭遇" in row["conditions"][0] for row in snorlax))
        aerodactyl = data.capture_locations(142)
        self.assertTrue(any("秘密琥珀" in row["conditions"][0] for row in aerodactyl))
        phione = data.capture_locations(489)
        self.assertTrue(any("霏欧纳" in row["conditions"][0] for row in phione))
        arceus = data.capture_locations(493)
        self.assertTrue(any("世界Boss" in row["chapter"] for row in arceus))
        feebas = data.capture_locations(349)
        self.assertTrue(any("特殊钓点" in row["conditions"][0] for row in feebas))
        klefki = data.capture_locations(707)
        self.assertTrue(any("游戏城" in row["conditions"][0] for row in klefki))
        self.assertIn("妙蛙草", data.species_info(3)["evolution_source"])
        self.assertIn("Lv.32", data.species_info(3)["evolution_source"])

    def test_legendary_special_zone(self) -> None:
        rows = data.capture_locations(150)
        self.assertTrue(any(row["place"] == "华蓝洞窟" for row in rows))

    def test_roaming_legendary(self) -> None:
        rows = data.capture_locations(243)
        self.assertTrue(any(row["place"] == "漫游" for row in rows))

    def test_form_lookup(self) -> None:
        lookup = data.find_species("超级喷火龙X")
        self.assertEqual(lookup.species_id, 70061)
        info = data.species_info(70061)
        self.assertEqual(info["name"], "超级喷火龙X")
        self.assertEqual(info["dex_id"], 6)
        self.assertTrue(info["is_form"])
        self.assertTrue(info["form_mega"])
        self.assertEqual(info["types"], ["fire", "dragon"])

    def test_extra_species_info(self) -> None:
        info = data.species_info(149)
        self.assertEqual(info["height"], 2.2)
        self.assertEqual(info["weight"], 210)
        self.assertEqual(info["capture_rate"], 45)
        self.assertEqual(info["rarity"], "稀有")
        self.assertIsInstance(info["stat_rank"], int)
        self.assertGreater(info["stat_rank"], 0)
        self.assertGreater(info["stat_total_count"], 700)

    def test_evolution_item_sources(self) -> None:
        self.assertEqual(data.evolution_chain(95).path[-1].item, "metal-coat")
        source = data.item_sources("metal-coat")
        self.assertIn("商店", source)
        self.assertIn("50万", source)

    def test_form_stats_fallback(self) -> None:
        base = data.species_info(649)
        form = data.species_info(64901)
        self.assertEqual(form["total"], base["total"])
        self.assertEqual(form["stat_values"], base["stat_values"])
        self.assertGreater(form["total"], 0)

    def test_form_variants(self) -> None:
        info = data.species_info(646)
        names = [item["name"] for item in info["variants"]]
        self.assertEqual(names, ["酋雷姆", "酋雷姆·暗黑酋雷姆", "酋雷姆·焰白酋雷姆"])
        self.assertTrue(info["variants"][0]["current"])
        dark = next(item for item in info["variants"] if "暗黑" in item["name"])
        self.assertIn("在精英I中打败捷克罗姆", dark["condition"])
        self.assertEqual(dark["total"], 700)

    def test_form_capture_attribution(self) -> None:
        base_rows = data.capture_locations(646)
        base_conditions = [condition for row in base_rows for condition in row["conditions"]]
        self.assertIn("拥有莱希拉姆和捷克罗姆", base_conditions)
        self.assertNotIn("拥有酋雷姆，在精英I中打败捷克罗姆", base_conditions)
        form_rows = data.capture_locations(646, 64601)
        form_conditions = [condition for row in form_rows for condition in row["conditions"]]
        self.assertIn("拥有酋雷姆，在精英I中打败捷克罗姆", form_conditions)
        self.assertNotIn("拥有莱希拉姆和捷克罗姆", form_conditions)

    def test_stat_leaderboard(self) -> None:
        rows = data.stat_leaderboard()
        self.assertGreater(len(rows), 700)
        self.assertEqual(rows[0]["name"], "超级超梦X")
        self.assertEqual(rows[0]["total"], 780)
        totals = [row["total"] for row in rows]
        self.assertEqual(totals, sorted(totals, reverse=True))
        names = {row["name"] for row in rows}
        self.assertIn("酋雷姆·暗黑酋雷姆", names)
        self.assertFalse(any(name.startswith("彩粉蝶·") for name in names))

    def test_mega_info(self) -> None:
        megas = data.mega_info(6)
        self.assertEqual(len(megas), 2)
        self.assertTrue(all(item["gem"] for item in megas))
        self.assertTrue(all("喷火龙进化石" in item["gem_name"] for item in megas))
        self.assertTrue(megas[0]["locations"])
        self.assertEqual(megas[0]["total"], 634)
        self.assertEqual(megas[0]["stat_values"][1], 130)
        self.assertEqual(megas[1]["total"], 634)

    def test_region_aliases(self) -> None:
        self.assertEqual(data.resolve_region("关都"), "kanto")
        self.assertEqual(data.resolve_region("成都"), "johto")
        self.assertEqual(data.resolve_region("卡洛斯"), "kalos")

    def test_kanto_gyms(self) -> None:
        gyms = data.gyms_for_region("kanto")
        self.assertEqual(len(gyms), 8)
        first = gyms[0]
        self.assertEqual(first["badge"], "灰色徽章")
        self.assertEqual(first["gym"], "深灰道馆")
        self.assertEqual(first["leader"], "小刚")
        self.assertEqual(first["team"][0]["name"], "小拳石")
        self.assertEqual(first["sprite"], "brock")

    def test_gym_level_scaling(self) -> None:
        johto = data.gyms_for_region("johto")
        self.assertEqual([member["level"] for member in johto[0]["team"]], [12, 16])
        kanto = data.gyms_for_region("kanto")
        self.assertEqual([member["level"] for member in kanto[1]["team"]], [21, 22, 24])
        elite = next(item for item in data.challenges_for_region("johto") if item["title"].startswith("四天王：一树"))
        self.assertEqual([member["level"] for member in elite["team"]][:2], [76, 78])

    def test_chapter_level_caps_and_order(self) -> None:
        kanto = data.gyms_for_region("kanto")
        self.assertEqual(kanto[0]["cap"], 20)
        self.assertEqual(kanto[-1]["cap"], 70)
        johto = data.gyms_for_region("johto")
        self.assertEqual(johto[0]["cap"], 18)
        self.assertEqual(johto[-1]["cap"], 70)
        self.assertEqual(data.region_level_cap("johto"), 100)
        challenges = data.challenges_for_region("johto")
        elite = next(item for item in challenges if item["title"].startswith("四天王：一树"))
        self.assertEqual(elite["cap"], 83)
        champion = next(item for item in challenges if item["title"] == "联盟冠军")
        self.assertEqual(champion["cap"], 100)
        combined = sorted([*johto, *challenges], key=lambda item: item["index"])
        names = [item.get("gym") or item.get("title") for item in combined]
        self.assertLess(names.index("卡吉道馆"), names.index("广播塔"))
        self.assertLess(names.index("广播塔"), names.index("烟墨道馆"))

    def test_kanto_challenges(self) -> None:
        challenges = data.challenges_for_region("kanto")
        titles = [item["title"] for item in challenges]
        self.assertIn("冠军之路", titles)
        self.assertIn("联盟冠军", titles)
        self.assertTrue(all(item["sprite"] for item in challenges))


class RenderTests(unittest.TestCase):
    """使用插件内置精灵图验证渲染流程，不访问网络。"""

    def test_render_png(self) -> None:
        info = data.species_info(149)
        payload = render_pokedex_image(info)
        self.assertTrue(payload.startswith(b"\x89PNG"))
        image = Image.open(BytesIO(payload))
        self.assertGreaterEqual(image.width, 680)
        self.assertGreater(image.height, 800)

    def test_sprites_are_bundled(self) -> None:
        from fxbot.plugins.pokecatch import renderer

        self.assertTrue((renderer.SPRITE_DIR / "1.png").is_file())
        self.assertTrue((renderer.SPRITE_DIR / "721.png").is_file())

    def test_render_form_png(self) -> None:
        payload = render_pokedex_image(data.species_info(64601))
        self.assertTrue(payload.startswith(b"\x89PNG"))
        image = Image.open(BytesIO(payload))
        self.assertGreaterEqual(image.width, 680)
        self.assertGreater(image.height, 800)

    def test_render_stat_ranking_png(self) -> None:
        payload = render_stat_ranking(list(data.stat_leaderboard()), 1, 30)
        self.assertTrue(payload.startswith(b"\x89PNG"))
        image = Image.open(BytesIO(payload))
        self.assertGreaterEqual(image.width, 680)
        self.assertGreater(image.height, 1500)

    def test_render_gym_png(self) -> None:
        gyms = data.gyms_for_region("kanto")
        challenges = data.challenges_for_region("kanto")
        payload = render_gym_image("kanto", "关都", gyms, challenges)
        self.assertTrue(payload.startswith(b"\x89PNG"))
        image = Image.open(BytesIO(payload))
        self.assertGreaterEqual(image.width, 680)


class HandlerTests(unittest.IsolatedAsyncioTestCase):
    """命令命中后发送图片，而不是文字。"""

    async def test_handler_sends_png(self) -> None:
        bot = SimpleNamespace(send=AsyncMock())
        event = SimpleNamespace(target="target")
        context = HandlerContext(
            bot=bot,
            event=event,
            match=MatchResult("", named_groups=(("inner", "皮卡丘"),)),
        )
        with self.assertRaises(_Finished):
            await handle_pokedex(context)
        sent = bot.send.await_args.args[1]
        self.assertEqual(sent.segments[-1].type, "image")
        self.assertTrue(bytes(sent.segments[-1].data["file"]).startswith(b"\x89PNG"))

    async def test_stat_handler_sends_png(self) -> None:
        bot = SimpleNamespace(send=AsyncMock())
        event = SimpleNamespace(target="target")
        context = HandlerContext(
            bot=bot,
            event=event,
            match=MatchResult("", named_groups=()),
        )
        with self.assertRaises(_Finished):
            await handle_stat_ranking(context)
        sent = bot.send.await_args.args[1]
        self.assertEqual(sent.segments[-1].type, "image")
        self.assertTrue(bytes(sent.segments[-1].data["file"]).startswith(b"\x89PNG"))

    async def test_ambiguous_suggests_full_pinyin(self) -> None:
        bot = SimpleNamespace(send=AsyncMock())
        event = SimpleNamespace(target="target")
        context = HandlerContext(
            bot=bot,
            event=event,
            match=MatchResult("", named_groups=(("inner", "qlm"),)),
        )
        with self.assertRaises(_Finished):
            await handle_pokedex(context)
        text = bot.send.await_args.args[1].plain_text()
        self.assertIn("全拼", text)
        self.assertIn("qialeimu", text)
        self.assertIn("qiuleimu", text)

    async def test_bracket_query_is_rejected(self) -> None:
        bot = SimpleNamespace(send=AsyncMock())
        event = SimpleNamespace(target="target")
        context = HandlerContext(
            bot=bot,
            event=event,
            match=MatchResult("", named_groups=(("inner", "【皮卡丘】"),)),
        )
        with self.assertRaises(_Finished):
            await handle_pokedex(context)
        sent = bot.send.await_args.args[1]
        self.assertIn("直接写名字", sent.plain_text())


if __name__ == "__main__":
    unittest.main()
