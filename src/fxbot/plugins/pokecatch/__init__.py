"""Poke'Catch 宝可梦图鉴查询。"""

from __future__ import annotations

import re

from loguru import logger

from .data import find_species, species_info
from ...core import Message, HandlerContext, MessageSegment
from .renderer import render_pokedex_image
from ...core.plugin import PluginMetadata, on_regex

__plugin_meta__ = PluginMetadata(
    name="宝可梦图鉴",
    description="Poke'Catch 宝可梦资料查询：属性、种族值、进化条件与属性克制。",
    usage="#pk图鉴名字\n例如：#pk图鉴喷火龙",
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

USAGE = "用法：#pk图鉴名字\n例如：#pk图鉴喷火龙"


def _format_text(info: dict) -> str:
    """图片渲染失败时的文字兜底。"""
    lines = [
        f"{info['name']}（No.{info['id']:04d}）",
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
            lines.append(f"{entry['name']}系攻击：" + "；".join(detail))
    return "\n".join(lines)


@pokedex_query.handle()
async def handle_pokedex(context: HandlerContext) -> None:
    """查询宝可梦图鉴并返回图片。"""
    query = (context.match.group("inner") or "").strip()
    if not query:
        await context.finish(USAGE)
        return
    if any(char in query for char in "【】[]"):
        await context.finish("直接写名字即可，例如：#pk图鉴喷火龙")
        return

    lookup = find_species(query)
    if lookup.species_id is None:
        if lookup.suggestions:
            names = "、".join(name for _, name in lookup.suggestions[:8])
            await context.finish(f"没有找到「{query}」。你是不是想找：{names}？")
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
