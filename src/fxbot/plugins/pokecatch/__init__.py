"""Poke'Catch 宝可梦图鉴查询。"""

from __future__ import annotations

import re

from loguru import logger

from .data import (
    full_pinyin,
    find_species,
    species_info,
    resolve_region,
    gyms_for_region,
    stat_leaderboard,
    region_display_name,
    challenges_for_region,
)
from ...core import Message, HandlerContext, MessageSegment
from .renderer import render_gym_image, render_stat_ranking, render_pokedex_image
from ...core.plugin import PluginMetadata, on_regex

__plugin_meta__ = PluginMetadata(
    name="宝可梦图鉴",
    description="Poke'Catch 宝可梦资料查询：属性、种族值、进化条件、属性克制与地区道馆。",
    usage="pk图鉴名字或首字母"
    + chr(10)
    + "例如：pk图鉴喷火龙、pk图鉴phl、pk图鉴172"
    + chr(10)
    + "pk道馆关都 / pk道馆gd"
    + chr(10)
    + "pk能力排行 / pk能力排行2",
)

pokedex_query = on_regex(
    r"^[#＃/]?\s*pk图鉴\s*(?P<inner>.*?)\s*$",
    flags=re.IGNORECASE,
    name="pokecatch_pokedex",
    display_name="宝可梦图鉴",
    level="all",
    priority=5,
    block=True,
)

stat_query = on_regex(
    r"^[#＃/]?\s*pk(?:能力|种族值)排行\s*(?P<page>\d{0,3})\s*$",
    flags=re.IGNORECASE,
    name="pokecatch_stat_ranking",
    display_name="宝可梦能力排行",
    level="all",
    priority=5,
    block=True,
)

gym_query = on_regex(
    r"^[#＃/]?\s*pk道馆\s*(?P<region>.*?)\s*$",
    flags=re.IGNORECASE,
    name="pokecatch_gyms",
    display_name="宝可梦道馆",
    level="all",
    priority=5,
    block=True,
)

USAGE = "用法：pk图鉴名字或首字母" + chr(10) + "例如：pk图鉴喷火龙、pk图鉴phl、pk图鉴172"
GYM_USAGE = (
    "用法：pk道馆地区或首字母"
    + chr(10)
    + "可用：关都 / 城都 / 丰缘 / 神奥 / 合众 / 卡洛斯"
    + chr(10)
    + "首字母：gd / cd / fy / sa / hz / kls"
)


def _format_text(info: dict) -> str:
    """图片渲染失败时的文字兜底。"""
    dex_label = info.get("dex_label") or f"{info['dex_id']:04d}"
    lines = [
        f"{info.get('display_name') or info['name']}（No.{dex_label}）",
        f"属性：{' / '.join(info['type_names'])}",
        "种族值：" + "  ".join(f"{label}{value}" for label, value in info["stats"]) + f"  合计{info['total']}",
    ]
    chain = info["evolution"]
    if len(chain.path) > 1 or chain.branches:
        parts = []
        for node in chain.path:
            text = node.name
            if node.condition:
                text += f"（{node.condition}）"
            parts.append(text)
        for node in chain.branches:
            parts.append(f"{node.name}（{node.condition}）")
        lines.append("进化：" + " -> ".join(parts))
    for group in info["defense"]:
        lines.append(f"防御 {group['label']}：{'、'.join(group['names'])}")
    for entry in info["offense"]:
        detail = []
        if entry["strong_names"]:
            detail.append(f"克制{'、'.join(entry['strong_names'])}")
        if entry["resisted_names"]:
            detail.append(f"被抵抗{'、'.join(entry['resisted_names'])}")
        if entry["immune_names"]:
            detail.append(f"无效{'、'.join(entry['immune_names'])}")
        if detail:
            lines.append(f"{entry['name']}系攻击：" + "，".join(detail))
    return "\n".join(lines)


@pokedex_query.handle()
async def handle_pokedex(context: HandlerContext) -> None:
    """查询宝可梦图鉴并返回图片。"""
    query = (context.match.group("inner") or "").strip()
    if not query:
        await context.finish(USAGE)
        return
    if any(char in query for char in "【】[]"):
        await context.finish("直接写名字即可，例如：pk图鉴喷火龙")
        return

    lookup = find_species(query)
    if lookup.species_id is None:
        if lookup.suggestions:
            choices = lookup.suggestions[:8]
            lines = [f"- {name}：{full_pinyin(name)}" for _species_id, name in choices]
            await context.finish(
                "「"
                + query
                + "」匹配到多个，请用全拼再发一次："
                + chr(10)
                + chr(10).join(lines)
                + chr(10)
                + "例如：pk图鉴"
                + full_pinyin(choices[0][1])
            )
        else:
            await context.finish(f"没有找到「{query}」。")
        return

    info = species_info(lookup.species_id)
    if info.get("form_mega"):
        info = species_info(int(info["dex_id"]))
    try:
        image = render_pokedex_image(info)
    except Exception:
        logger.opt(exception=True).error("[pokecatch] 图鉴渲染失败: {}", info.get("name"))
        await context.finish(_format_text(info))
        return
    await context.finish(Message([MessageSegment.image(image)]))


def _format_gyms(gyms: list[dict], challenges: list[dict]) -> str:
    lines: list[str] = []
    for order, gym in enumerate(gyms, start=1):
        lines.append(f"{order}. {gym['badge']} {gym['gym']}  馆主 {gym['leader']}（{gym['type_name']}）")
        if gym["team"]:
            lines.append("   " + "、".join(f"{mon['name']} Lv.{mon['level']}" for mon in gym["team"]))
    if challenges:
        lines.append("其他挑战：")
        for challenge in challenges:
            lines.append(f"- {challenge['title']}  {challenge['leader']}")
            if challenge["team"]:
                lines.append("   " + "、".join(f"{mon['name']} Lv.{mon['level']}" for mon in challenge["team"]))
    return "\n".join(lines)


@stat_query.handle()
async def handle_stat_ranking(context: HandlerContext) -> None:
    """返回种族值总分排行榜图片。"""
    entries = list(stat_leaderboard())
    try:
        page = max(1, int(context.match.group("page") or 1))
    except ValueError:
        page = 1
    page_size = 30
    total_pages = max(1, (len(entries) + page_size - 1) // page_size)
    if page > total_pages:
        await context.finish(f"能力排行共 {total_pages} 页，请用 pk能力排行1 ~ {total_pages}")
        return
    try:
        image = render_stat_ranking(entries, page, page_size)
    except Exception:
        logger.opt(exception=True).error("[pokecatch] 能力排行渲染失败")
        lines = [f"{index}. {entry['name']} {entry['total']}" for index, entry in enumerate(entries[:20], start=1)]
        await context.finish("能力排行前20：" + chr(10) + chr(10).join(lines))
        return
    await context.finish(Message([MessageSegment.image(image)]))


@gym_query.handle()
async def handle_gyms(context: HandlerContext) -> None:
    """查询一个地区的全部道馆。"""
    region = (context.match.group("region") or "").strip()
    if not region:
        await context.finish(GYM_USAGE)
        return
    if any(char in region for char in "【】[]"):
        await context.finish("直接写地区即可，例如：pk道馆关都")
        return
    key = resolve_region(region)
    if not key:
        await context.finish(f"没有找到地区「{region}」。可用：关都 / 城都 / 丰缘 / 神奥 / 合众 / 卡洛斯")
        return
    gyms = gyms_for_region(key)
    challenges = challenges_for_region(key)
    if not gyms and not challenges:
        await context.finish(f"{region_display_name(key)}暂时没有道馆数据")
        return
    try:
        image = render_gym_image(key, region_display_name(key), gyms, challenges)
    except Exception:
        logger.opt(exception=True).error("[pokecatch] 道馆图渲染失败: {}", key)
        await context.finish(_format_gyms(gyms, challenges))
        return
    await context.finish(Message([MessageSegment.image(image)]))
