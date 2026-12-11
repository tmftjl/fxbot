"""Poke'Catch 图鉴图片渲染，采用窄版布局和游戏自己的深色配色。"""

from __future__ import annotations

from io import BytesIO
from typing import Any
from pathlib import Path

from PIL import Image, ImageDraw
from loguru import logger

from .data import (
    STAT_COLORS,
    item_name,
    mega_info,
    type_name,
    data_build,
    type_color,
    item_sources,
    region_entry_place,
)
from ...utils.fonts import load_font, get_shared_font_path, get_jp_fallback_font_path

WIDTH = 680
MARGIN = 0
PAD = 26
VERTICAL_MARGIN = 22
CARD_LEFT = MARGIN
CARD_RIGHT = WIDTH - MARGIN
CARD_TOP = MARGIN
CONTENT_LEFT = CARD_LEFT + PAD
CONTENT_WIDTH = CARD_RIGHT - CONTENT_LEFT - PAD

BG = (18, 20, 28)
PANEL_TOP = (31, 36, 54)
PANEL_BOTTOM = (24, 28, 42)
PANEL_2 = (38, 44, 64)
LINE = (54, 62, 88)
TEXT = (238, 241, 248)
MUTED = (150, 160, 184)
RED = (227, 53, 59)
YELLOW = (255, 203, 5)
GOLD = (245, 197, 24)
SUNKEN = (20, 24, 36)
WHITE = (255, 255, 255)

REGION_COLORS = {
    "关都": (227, 53, 59),
    "城都": (201, 162, 39),
    "丰缘": (47, 158, 110),
    "神奥": (59, 111, 224),
    "合众": (112, 87, 70),
    "卡洛斯": (214, 133, 173),
    "特殊": (110, 116, 138),
}

STAT_BAR_MAX = 160
TOTAL_BAR_MAX = STAT_BAR_MAX * 6

SHINY_WILD_RATE = "1/2048"
SHINY_EGG_RATE = "1/512"
SHINY_PARENT_RATE = "1/16"
SHINY_DEX_MAX = "+20%"
SHINY_STAT_BONUS = "+10%"

SPRITE_CACHE_LIMIT = 256
SPRITE_DIR: Path = Path(__file__).resolve().parent / "resources" / "sprites"

_FONT_PATH = get_shared_font_path("FZB.ttf")
F_NAME = load_font(_FONT_PATH, 54)
F_NO = load_font(_FONT_PATH, 19)
F_GENUS = load_font(_FONT_PATH, 23)
F_H2 = load_font(_FONT_PATH, 27)
F_BODY = load_font(_FONT_PATH, 21)
F_SMALL = load_font(_FONT_PATH, 17)
F_TINY = load_font(_FONT_PATH, 14)
F_MICRO = load_font(_FONT_PATH, 12)
F_CHIP = load_font(_FONT_PATH, 15)
F_STAT = load_font(_FONT_PATH, 18)

_FALLBACK_PATH = get_jp_fallback_font_path()
_FALLBACK_FONTS: dict[int, Any] = {}
_SPRITES: dict[tuple[int, bool], Image.Image] = {}
_FULLWIDTH = str.maketrans(
    {
        **{chr(0xFF10 + index): str(index) for index in range(10)},
        **{chr(0xFF21 + index): chr(65 + index) for index in range(26)},
        **{chr(0xFF41 + index): chr(97 + index) for index in range(26)},
    }
)
_NO_LINE_START = set("。，、；：！？）》】”’…·")


def _clean(text: Any) -> str:
    """字体缺少全角数字和字母，渲染前转成半角。"""
    return str(text or "").translate(_FULLWIDTH)


def _fallback_font(font: Any) -> Any:
    size = int(getattr(font, "size", 16))
    fallback = _FALLBACK_FONTS.get(size)
    if fallback is None:
        fallback = load_font(_FALLBACK_PATH, size)
        _FALLBACK_FONTS[size] = fallback
    return fallback


def _has_glyph(font: Any, char: str) -> bool:
    try:
        mask = font.getmask(char)
        bbox = mask.getbbox() if mask else None
        return bool(bbox) and bbox[2] > bbox[0] and bbox[3] > bbox[1]
    except Exception:
        return False


def _segments(text: str, font: Any) -> list[tuple[str, Any]]:
    """按主字体覆盖范围切段，缺字交给日文回退字体。"""
    fallback = _fallback_font(font)
    segments: list[tuple[str, Any]] = []
    buffer = ""
    current: Any = None
    for char in text:
        target = font if char.isspace() or _has_glyph(font, char) else fallback
        if current is not None and target is not current:
            segments.append((buffer, current))
            buffer = ""
        buffer += char
        current = target
    if buffer and current is not None:
        segments.append((buffer, current))
    return segments


def _text_width(text: str, font: Any) -> float:
    cleaned = _clean(text)
    return float(sum(segment_font.getlength(segment) for segment, segment_font in _segments(cleaned, font)))


def _draw_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: Any,
    fill: Any,
    *,
    anchor: str = "la",
    stroke_width: int = 0,
    stroke_fill: Any = None,
) -> None:
    """主字体缺字时自动使用日文回退字体，并保持原有锚点。"""
    value = _clean(text)
    if not value:
        return
    segments = _segments(value, font)
    total = sum(segment_font.getlength(segment) for segment, segment_font in segments)
    x, y = xy
    horizontal = anchor[0] if anchor else "l"
    vertical = anchor[1] if len(anchor) > 1 else "a"
    if horizontal == "m":
        x -= total / 2
    elif horizontal == "r":
        x -= total
    ascent, descent = font.getmetrics()
    if vertical == "m":
        baseline = y + (ascent - descent) / 2
    elif vertical == "s":
        baseline = y
    elif vertical == "d":
        baseline = y - descent
    else:
        baseline = y + ascent
    cursor = x
    for segment, segment_font in segments:
        draw.text(
            (cursor, baseline),
            segment,
            font=segment_font,
            fill=fill,
            anchor="ls",
            stroke_width=stroke_width,
            stroke_fill=stroke_fill,
        )
        cursor += segment_font.getlength(segment)


def _truncate(text: str, font: Any, max_width: float) -> str:
    value = _clean(text)
    if _text_width(value, font) <= max_width:
        return value
    while value and _text_width(f"{value}...", font) > max_width:
        value = value[:-1]
    return f"{value}..." if value else "..."


def _wrap_text(text: str, font: Any, max_width: float) -> list[str]:
    """按像素宽度给中英文混排文本换行。"""
    lines: list[str] = []
    for paragraph in _clean(text).splitlines():
        if not paragraph:
            lines.append("")
            continue
        line = ""
        for char in paragraph:
            candidate = line + char
            if line and _text_width(candidate, font) > max_width:
                if char in _NO_LINE_START:
                    line = candidate
                    continue
                lines.append(line.rstrip())
                line = char.lstrip()
            else:
                line = candidate
        if line:
            lines.append(line.rstrip())
    return lines


def _wrap_delimited(text: str, font: Any, max_width: float, separator: str = "、") -> list[str]:
    """按分隔符断行，避免把一个地点名拆开。"""
    parts = [part for part in str(text or "").split(separator) if part]
    if len(parts) <= 1:
        return _wrap_text(text, font, max_width)
    lines: list[str] = []
    line = ""
    for part in parts:
        candidate = part if not line else f"{line}{separator}{part}"
        if line and _text_width(candidate, font) > max_width:
            lines.append(line)
            line = part
        else:
            line = candidate
    if line:
        lines.append(line)
    return lines


def _wrap_condition(text: str, font: Any, max_width: float) -> list[str]:
    """按 / 分隔条件优先断行，避免把词语拆开。"""
    cleaned = _clean(text)
    parts = [part.strip() for part in cleaned.split("/") if part.strip()]
    if len(parts) <= 1:
        return _wrap_text(cleaned, font, max_width)
    lines: list[str] = []
    line = ""
    for part in parts:
        candidate = part if not line else f"{line} / {part}"
        if line and _text_width(candidate, font) > max_width:
            lines.append(line)
            line = part
        else:
            line = candidate
    if line:
        lines.append(line)
    return lines


def _lerp(start: tuple[int, int, int], end: tuple[int, int, int], ratio: float) -> tuple[int, int, int]:
    return tuple(round(a + (b - a) * ratio) for a, b in zip(start, end, strict=True))


def _vertical_gradient(width: int, height: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    column = Image.new("RGB", (1, max(1, height)))
    pixels = column.load()
    for y in range(max(1, height)):
        pixels[0, y] = _lerp(top, bottom, y / max(1, height - 1))
    return column.resize((width, max(1, height)))


def _fit_sprite(sprite: Image.Image, max_width: int, max_height: int) -> Image.Image:
    width, height = sprite.size
    if width <= 0 or height <= 0:
        return sprite
    scale = min(max_width / width, max_height / height)
    return sprite.resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.Resampling.NEAREST)


def _placeholder(size: tuple[int, int], label: str) -> Image.Image:
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((2, 2, size[0] - 3, size[1] - 3), radius=8, fill=(55, 60, 82, 255))
    _draw_text(draw, (size[0] // 2, size[1] // 2), label[:1] or "?", font=F_BODY, fill=MUTED, anchor="mm")
    return image


def _load_sprite(species_id: int, label: str, shiny: bool = False) -> Image.Image:
    key = (species_id, shiny)
    cached = _SPRITES.get(key)
    if cached is not None:
        return cached
    path = SPRITE_DIR / ("shiny" if shiny else "") / f"{species_id}.png"
    if not path.is_file() and shiny:
        path = SPRITE_DIR / f"{species_id}.png"
    if not path.is_file():
        logger.warning("[pokecatch] 缺少 {} 的精灵图", species_id)
        return _placeholder((68, 56), label)
    try:
        sprite = Image.open(path).convert("RGBA")
        bbox = sprite.getbbox()
        if bbox:
            sprite = sprite.crop(bbox)
    except Exception:
        return _placeholder((68, 56), label)
    if len(_SPRITES) >= SPRITE_CACHE_LIMIT:
        _SPRITES.pop(next(iter(_SPRITES)))
    _SPRITES[key] = sprite
    return sprite


TRAINER_DIR: Path = Path(__file__).resolve().parent / "resources" / "trainers"
_TRAINERS: dict[str, Image.Image] = {}


def _load_trainer(sprite: str, label: str) -> Image.Image:
    key = str(sprite or "")
    if not key:
        return _placeholder((56, 56), label)
    cached = _TRAINERS.get(key)
    if cached is not None:
        return cached
    path = TRAINER_DIR / f"{key}.png"
    if not path.is_file():
        return _placeholder((56, 56), label)
    try:
        image = Image.open(path).convert("RGBA")
        bbox = image.getbbox()
        if bbox:
            image = image.crop(bbox)
    except Exception:
        return _placeholder((56, 56), label)
    if len(_TRAINERS) >= SPRITE_CACHE_LIMIT:
        _TRAINERS.pop(next(iter(_TRAINERS)))
    _TRAINERS[key] = image
    return image


def _chip_width(name: str) -> int:
    return max(50, int(_text_width(name, F_CHIP)) + 16)


def _pack_chips(keys: list[str], max_width: float) -> list[list[str]]:
    rows: list[list[str]] = []
    row: list[str] = []
    width = 0.0
    for key in keys:
        chip = _chip_width(type_name(key))
        extra = chip if not row else chip + 4
        if row and width + extra > max_width:
            rows.append(row)
            row = [key]
            width = chip
        else:
            row.append(key)
            width += extra
    if row:
        rows.append(row)
    return rows


def _draw_chip(draw: ImageDraw.ImageDraw, x: float, y: float, key: str, height: int = 22) -> int:
    name = type_name(key)
    width = _chip_width(name)
    draw.rounded_rectangle((x, y, x + width, y + height), radius=6, fill=type_color(key))
    _draw_text(
        draw,
        (x + width / 2, y + height / 2),
        name,
        font=F_CHIP,
        fill=WHITE,
        anchor="mm",
        stroke_width=1,
        stroke_fill=(0, 0, 0),
    )
    return width


def _draw_chips(draw: ImageDraw.ImageDraw, x: float, y: float, keys: list[str], max_width: float) -> float:
    for row in _pack_chips(keys, max_width):
        cursor = x
        for key in row:
            cursor += _draw_chip(draw, cursor, y, key) + 4
        y += 30
    return y


def _section_title(draw: ImageDraw.ImageDraw, y: float, title: str) -> float:
    draw.rectangle((CONTENT_LEFT, y + 3, CONTENT_LEFT + 3, y + 23), fill=RED)
    _draw_text(
        draw,
        (CONTENT_LEFT + 11, y + 13),
        title,
        font=F_H2,
        fill=TEXT,
        anchor="lm",
        stroke_width=1,
        stroke_fill=(0, 0, 0),
    )
    draw.line((CONTENT_LEFT, y + 34, CONTENT_LEFT + CONTENT_WIDTH, y + 34), fill=LINE, width=1)
    return y + 44


def _draw_header(draw: ImageDraw.ImageDraw, info: dict[str, Any], y: float) -> float:
    _draw_text(draw, (CONTENT_LEFT, y + 8), "POKEDEX", font=F_TINY, fill=MUTED, anchor="lm")
    _draw_text(
        draw,
        (CONTENT_LEFT + CONTENT_WIDTH, y + 8),
        f"No.{info['dex_id']:04d}",
        font=F_NO,
        fill=MUTED,
        anchor="rm",
    )

    name_y = y + 24
    name = _clean(info["name"])
    _draw_text(
        draw,
        (CONTENT_LEFT, name_y),
        name,
        font=F_NAME,
        fill=TEXT,
        anchor="la",
        stroke_width=1,
        stroke_fill=(0, 0, 0),
    )
    tags: list[tuple[str, tuple[int, int, int], tuple[int, int, int]]] = []
    if info.get("legendary"):
        tags.append(("传说", GOLD, (58, 42, 0)))
    if info.get("mythical"):
        tags.append(("幻兽", GOLD, (58, 42, 0)))
    if info.get("is_form"):
        tags.append(("MEGA" if info.get("form_mega") else "形态", (111, 53, 252), WHITE))
    if info.get("shiny"):
        tags.append(("闪光", GOLD, (58, 42, 0)))
    tag_x = CONTENT_LEFT + _text_width(name, F_NAME) + 12
    for label, color, text_color in tags:
        width = 62 if len(label) > 2 else 56
        draw.rounded_rectangle((tag_x, name_y + 10, tag_x + width, name_y + 38), radius=6, fill=color)
        _draw_text(
            draw,
            (tag_x + width / 2, name_y + 24),
            label,
            font=F_CHIP,
            fill=text_color,
            anchor="mm",
        )
        tag_x += width + 6

    _draw_text(
        draw,
        (CONTENT_LEFT, y + 88),
        _clean(info.get("genus") or "未知宝可梦"),
        font=F_GENUS,
        fill=MUTED,
        anchor="la",
    )

    types = info["types"]
    chips = [(key, type_name(key), _chip_width(type_name(key))) for key in types]
    total = sum(item[2] for item in chips) + max(0, len(chips) - 1) * 5
    cursor = CONTENT_LEFT + CONTENT_WIDTH - total
    for key, _name, _width in chips:
        cursor += _draw_chip(draw, cursor, y + 82, key, height=24) + 5

    facts: list[str] = []
    height = info.get("height")
    weight = info.get("weight")
    if height is not None:
        facts.append(f"身高 {float(height):g}m")
    if weight is not None:
        facts.append(f"体重 {float(weight):g}kg")
    if info.get("capture_rate") is not None:
        facts.append(f"捕获率 {info['capture_rate']}")
    if info.get("rarity"):
        facts.append(f"稀有度 {info['rarity']}")
    if info.get("stat_rank"):
        facts.append(f"种族值排名 {info['stat_rank']}/{info['stat_total_count']}")
    facts_lines: list[str] = []
    if facts:
        facts_lines = _wrap_text("  ".join(facts), F_TINY, CONTENT_WIDTH)
        for index, line in enumerate(facts_lines):
            _draw_text(
                draw,
                (CONTENT_LEFT, y + 116 + index * 18),
                line,
                font=F_TINY,
                fill=MUTED,
                anchor="la",
            )
    return y + 140 + max(0, len(facts_lines) - 1) * 18


def _draw_stats(
    draw: ImageDraw.ImageDraw, info: dict[str, Any], x: float, y: float, width: float, height: float
) -> None:
    draw.rounded_rectangle((x, y, x + width, y + height), radius=12, fill=PANEL_2, outline=LINE, width=1)
    inner_x = x + 12
    inner_width = width - 24
    bar_left = inner_x + 86
    bar_width = inner_width - 86
    row_y = y + 10
    values = info["stat_values"]
    for index, ((label, value), color) in enumerate(zip(info["stats"], STAT_COLORS, strict=True)):
        _draw_text(draw, (inner_x, row_y + 13), label, font=F_STAT, fill=MUTED, anchor="lm")
        _draw_text(draw, (inner_x + 76, row_y + 13), str(value), font=F_STAT, fill=TEXT, anchor="rm")
        draw.rounded_rectangle((bar_left, row_y + 8, bar_left + bar_width, row_y + 16), radius=4, fill=LINE)
        fill_width = max(3.0, bar_width * min(values[index] / STAT_BAR_MAX, 1.0))
        draw.rounded_rectangle((bar_left, row_y + 8, bar_left + fill_width, row_y + 16), radius=4, fill=color)
        for ratio in (0.25, 0.5, 0.75):
            tick_x = bar_left + bar_width * ratio
            draw.line((tick_x, row_y + 8, tick_x, row_y + 16), fill=BG, width=1)
        row_y += 25

    row_y += 2
    draw.line((inner_x, row_y, inner_x + inner_width, row_y), fill=LINE, width=1)
    row_y += 4
    _draw_text(draw, (inner_x, row_y + 9), "合计", font=F_STAT, fill=MUTED, anchor="lm")
    _draw_text(draw, (inner_x + 76, row_y + 9), str(info["total"]), font=F_STAT, fill=YELLOW, anchor="rm")
    total_width = max(3.0, bar_width * min(info["total"] / TOTAL_BAR_MAX, 1.0))
    draw.rounded_rectangle((bar_left, row_y + 3, bar_left + bar_width, row_y + 11), radius=4, fill=LINE)
    draw.rounded_rectangle((bar_left, row_y + 3, bar_left + total_width, row_y + 11), radius=4, fill=YELLOW)
    for ratio in (0.25, 0.5, 0.75):
        tick_x = bar_left + bar_width * ratio
        draw.line((tick_x, row_y + 3, tick_x, row_y + 11), fill=BG, width=1)


def _draw_flavor(draw: ImageDraw.ImageDraw, y: float, flavor: str) -> float:
    if not flavor:
        return y
    lines = _wrap_text(flavor, F_BODY, CONTENT_WIDTH - 40)
    height = 28 + len(lines) * 28
    draw.rounded_rectangle(
        (CONTENT_LEFT, y, CONTENT_LEFT + CONTENT_WIDTH, y + height),
        radius=10,
        fill=SUNKEN,
        outline=LINE,
        width=1,
    )
    draw.rectangle((CONTENT_LEFT + 1, y + 1, CONTENT_LEFT + 3, y + height - 1), fill=RED)
    line_y = y + 14
    for line in lines:
        _draw_text(draw, (CONTENT_LEFT + 18, line_y), line, font=F_BODY, fill=TEXT, anchor="la")
        line_y += 28
    return y + height


def _draw_evolution(
    image: Image.Image,
    draw: ImageDraw.ImageDraw,
    chain: Any,
    sprites: dict[int, Image.Image],
    y: float,
) -> float:
    path = chain.path
    branches = chain.branches
    if len(path) <= 1 and not branches:
        return y

    y = _section_title(draw, y, "进化链")
    node_height = 118
    gap = 40.0
    node_width = max(100, min(120, int((CONTENT_WIDTH - max(0, len(path) - 1) * gap) / len(path))))
    total = len(path) * node_width + max(0, len(path) - 1) * gap
    cursor = CONTENT_LEFT + (CONTENT_WIDTH - total) / 2
    for index, node in enumerate(path):
        fill = (52, 49, 36) if node.current else PANEL_2
        outline = YELLOW if node.current else LINE
        draw.rounded_rectangle(
            (cursor, y, cursor + node_width, y + node_height),
            radius=12,
            fill=fill,
            outline=outline,
            width=2 if node.current else 1,
        )
        sprite = sprites.get(node.species_id) or _placeholder((68, 56), node.name)
        fitted = _fit_sprite(sprite, node_width - 28, 72)
        image.alpha_composite(
            fitted,
            (round(cursor + (node_width - fitted.width) / 2), round(y + 8 + (72 - fitted.height) / 2)),
        )
        _draw_text(
            draw,
            (cursor + node_width / 2, y + 88),
            node.name,
            font=F_SMALL,
            fill=TEXT if node.current else MUTED,
            anchor="ma",
        )
        if index < len(path) - 1:
            line_y = y + 56
            draw.line((cursor + node_width + 6, line_y, cursor + node_width + gap - 10, line_y), fill=MUTED, width=1)
            arrow_x = cursor + node_width + gap - 10
            draw.polygon(
                ((arrow_x, line_y), (arrow_x - 7, line_y - 4), (arrow_x - 7, line_y + 4)),
                fill=MUTED,
            )
        cursor += node_width + gap
    y += node_height

    current_index = next((index for index, node in enumerate(path) if node.current), len(path) - 1)
    current_region = path[current_index].region
    transitions: list[str] = []
    for index in range(1, len(path)):
        node = path[index]
        parts: list[str] = []
        if node.condition:
            parts.append(node.condition)
        if index > current_index and node.region and node.region != current_region and node.region != "关都":
            place = region_entry_place(node.region)
            parts.append(f"需到达{node.region}" + (f"（{place}）" if place else ""))
        if parts:
            transitions.append(f"{path[index - 1].name} -> {node.name}：{' / '.join(parts)}")
    if transitions:
        y += 8
        lines = _wrap_text("；".join(transitions), F_TINY, CONTENT_WIDTH - 4)
        for line in lines[:3]:
            _draw_text(draw, (CONTENT_LEFT, y), line, font=F_TINY, fill=MUTED, anchor="la")
            y += 16
        y += 2

    if branches:
        y += 12
        _draw_text(draw, (CONTENT_LEFT, y), "分支进化", font=F_TINY, fill=MUTED, anchor="la")
        y += 18
        cell_width = 88
        cell_gap = 8
        cell_height = 112
        per_row = min(4, max(1, int((CONTENT_WIDTH + cell_gap) // (cell_width + cell_gap))))
        for start in range(0, len(branches), per_row):
            row = branches[start : start + per_row]
            total = len(row) * cell_width + max(0, len(row) - 1) * cell_gap
            cursor = CONTENT_LEFT + (CONTENT_WIDTH - total) / 2
            for node in row:
                draw.rounded_rectangle(
                    (cursor, y, cursor + cell_width, y + cell_height),
                    radius=9,
                    fill=PANEL_2,
                    outline=LINE,
                    width=1,
                )
                sprite = sprites.get(node.species_id) or _placeholder((68, 56), node.name)
                fitted = _fit_sprite(sprite, 40, 34)
                image.alpha_composite(
                    fitted,
                    (round(cursor + (cell_width - fitted.width) / 2), round(y + 6 + (34 - fitted.height) / 2)),
                )
                _draw_text(
                    draw,
                    (cursor + cell_width / 2, y + 46),
                    node.name,
                    font=F_SMALL,
                    fill=TEXT,
                    anchor="ma",
                )
                display_condition = node.condition
                if node.region and node.region != current_region and node.region != "关都":
                    display_condition = (
                        f"{display_condition} / 需{node.region}" if display_condition else f"需{node.region}"
                    )
                lines = _wrap_condition(display_condition, F_MICRO, cell_width - 8)
                for line_index, line in enumerate(lines[:2]):
                    _draw_text(
                        draw,
                        (cursor + cell_width / 2, y + 66 + line_index * 14),
                        line,
                        font=F_MICRO,
                        fill=MUTED,
                        anchor="ma",
                    )
                cursor += cell_width + cell_gap
            y += cell_height + 8

    branch_regions: list[str] = []
    for node in branches:
        if (
            node.region
            and node.region != current_region
            and node.region != "关都"
            and node.region not in branch_regions
        ):
            branch_regions.append(node.region)
    if branch_regions:
        y += 2
        pieces = []
        for region in branch_regions:
            place = region_entry_place(region)
            pieces.append(f"{region}（{place}）" if place else region)
        lines = _wrap_text("地区：" + "  ".join(pieces), F_MICRO, CONTENT_WIDTH - 4)
        for line in lines[:2]:
            _draw_text(draw, (CONTENT_LEFT, y), line, font=F_MICRO, fill=MUTED, anchor="la")
            y += 15

    items: list[str] = []
    for index, node in enumerate(path):
        if index > current_index and node.item and node.item not in items:
            items.append(node.item)
    for node in branches:
        if node.item and node.item not in items:
            items.append(node.item)
    item_lines: list[str] = []
    for key in items:
        source = item_sources(key)
        if source:
            item_lines.append(f"{item_name(key)}：{source}")
    if item_lines:
        y += 2
        _draw_text(draw, (CONTENT_LEFT, y), "道具来源：", font=F_TINY, fill=MUTED, anchor="la")
        y += 18
        for line in item_lines:
            for wrapped in _wrap_text(f"- {line}", F_MICRO, CONTENT_WIDTH - 16):
                _draw_text(draw, (CONTENT_LEFT + 10, y), wrapped, font=F_MICRO, fill=MUTED, anchor="la")
                y += 15

    return y + 6


def _draw_capture(draw: ImageDraw.ImageDraw, info: dict[str, Any], y: float) -> float:
    locations = info.get("capture") or []
    y = _section_title(draw, y, "捕捉地")

    prepared: list[tuple[dict[str, Any], list[str], list[str], int]] = []
    total_height = 34
    for item in locations:
        place_lines = _wrap_delimited(str(item.get("place") or ""), F_TINY, 224)
        detail = "/".join(item.get("conditions") or []) or "—"
        detail_lines = _wrap_text(detail, F_TINY, 210)
        row_height = max(25, max(len(place_lines) * 17, len(detail_lines) * 16) + 8)
        prepared.append((item, place_lines, detail_lines, row_height))
        total_height += row_height
    if not locations:
        total_height = 59

    draw.rounded_rectangle(
        (CONTENT_LEFT, y, CONTENT_LEFT + CONTENT_WIDTH, y + total_height),
        radius=10,
        fill=PANEL_2,
        outline=LINE,
        width=1,
    )
    for label, x in (("地区", 10), ("章节/徽章", 64), ("地点", 166), ("条件", 404)):
        _draw_text(
            draw,
            (CONTENT_LEFT + x, y + 16),
            label,
            font=F_MICRO,
            fill=MUTED,
            anchor="lm",
        )

    cursor = y + 22
    if not locations:
        _draw_text(
            draw,
            (CONTENT_LEFT + 12, cursor + 12),
            "暂未收录野生捕捉地（可能是固定地点或特殊条件）",
            font=F_TINY,
            fill=MUTED,
            anchor="lm",
        )
        return y + total_height + 10

    for item, place_lines, detail_lines, row_height in prepared:
        region = item.get("region") or "特殊"
        chip_y = cursor + (row_height - 16) / 2
        draw.rounded_rectangle(
            (CONTENT_LEFT + 10, chip_y, CONTENT_LEFT + 56, chip_y + 16),
            radius=5,
            fill=REGION_COLORS.get(region, REGION_COLORS["特殊"]),
        )
        _draw_text(
            draw,
            (CONTENT_LEFT + 33, chip_y + 8),
            region,
            font=F_MICRO,
            fill=WHITE,
            anchor="mm",
            stroke_width=1,
            stroke_fill=(0, 0, 0),
        )
        chapter = item.get("badge") or item.get("chapter") or "—"
        chapter_fill = GOLD if "徽章" in chapter else MUTED
        _draw_text(
            draw,
            (CONTENT_LEFT + 64, cursor + row_height / 2),
            _truncate(chapter, F_TINY, 92),
            font=F_TINY,
            fill=chapter_fill,
            anchor="lm",
        )
        for index, line in enumerate(place_lines):
            _draw_text(
                draw,
                (CONTENT_LEFT + 166, cursor + 4 + index * 17),
                line,
                font=F_TINY,
                fill=TEXT,
                anchor="la",
            )
        for index, line in enumerate(detail_lines):
            _draw_text(
                draw,
                (CONTENT_LEFT + 404, cursor + 4 + index * 16),
                line,
                font=F_TINY,
                fill=MUTED,
                anchor="la",
            )
        cursor += row_height

    return y + total_height + 10


def _draw_special_forms(
    image: Image.Image,
    draw: ImageDraw.ImageDraw,
    info: dict[str, Any],
    y: float,
) -> float:
    mega = mega_info(int(info["dex_id"]))
    mega_notes: list[str] = []
    if mega:
        if any(item.get("gem") for item in mega):
            mega_notes.append(f"Mega形态不能直接捕捉；拿到石头后对{info['base_name']}使用即可。")
            mega_notes.append("闪光宝可梦需要闪光石头；每队限1只Mega，Mega不能交换。")
        if any(not item.get("gem") for item in mega):
            mega_notes.append("无石头的传说Mega只能在Mega团体战中获得。")

    mega_lines: list[str] = []
    for note in mega_notes:
        mega_lines.extend(_wrap_text(note, F_MICRO, CONTENT_WIDTH - 40))

    shiny_text = [
        (
            f"野生 {SHINY_WILD_RATE}；孵蛋 {SHINY_EGG_RATE}"
            f"（闪光亲本 {SHINY_PARENT_RATE}）；图鉴加成最高 {SHINY_DEX_MAX}"
        ),
        f"能力 {SHINY_STAT_BONUS}；捕捉地同普通形态。",
        "闪光不影响进化，进化条件同普通形态。",
    ]
    shiny_lines: list[str] = []
    for line in shiny_text:
        shiny_lines.extend(_wrap_text(line, F_MICRO, CONTENT_WIDTH - 120))
    shiny_row_height = max(42, len(shiny_lines) * 16)
    shiny_header_height = 22

    mega_rows = (len(mega) + 1) // 2
    mega_height = (22 + mega_rows * 46 + len(mega_lines) * 16 + 6) if mega else 0
    panel_height = 12 + mega_height + shiny_header_height + shiny_row_height + 12
    y = _section_title(draw, y, "特殊形态")
    draw.rounded_rectangle(
        (CONTENT_LEFT, y, CONTENT_LEFT + CONTENT_WIDTH, y + panel_height),
        radius=10,
        fill=PANEL_2,
        outline=LINE,
        width=1,
    )
    cursor = y + 12

    if mega:
        _draw_text(
            draw,
            (CONTENT_LEFT + 12, cursor),
            "Mega进化",
            font=F_SMALL,
            fill=(167, 120, 255),
            anchor="la",
        )
        cursor += 22
        cell_gap = 12
        cell_width = (CONTENT_WIDTH - 24 - cell_gap) / 2
        for start in range(0, len(mega), 2):
            for column, item in enumerate(mega[start : start + 2]):
                cell_x = CONTENT_LEFT + 12 + column * (cell_width + cell_gap)
                sprite = _load_sprite(int(item["id"]), str(item["name"]), False)
                fitted = _fit_sprite(sprite, 48, 40)
                image.alpha_composite(
                    fitted,
                    (round(cell_x), round(cursor + (46 - fitted.height) / 2)),
                )
                label = str(item["name"])
                if info.get("is_form") and int(item["id"]) == int(info["id"]):
                    label += "（当前）"
                _draw_text(draw, (cell_x + 56, cursor + 6), label, font=F_SMALL, fill=TEXT, anchor="la")
                stone = str(item.get("gem_name") or "无石头（Mega团体战捕获）")
                _draw_text(draw, (cell_x + 56, cursor + 26), stone, font=F_MICRO, fill=MUTED, anchor="la")
            cursor += 46
        for line in mega_lines:
            _draw_text(draw, (CONTENT_LEFT + 12, cursor), line, font=F_MICRO, fill=MUTED, anchor="la")
            cursor += 16
        cursor += 6

    _draw_text(draw, (CONTENT_LEFT + 12, cursor), "闪光", font=F_SMALL, fill=GOLD, anchor="la")
    cursor += shiny_header_height
    shiny_sprite = _load_sprite(int(info["sprite_id"]), str(info["name"]), True)
    fitted = _fit_sprite(shiny_sprite, 48, 40)
    image.alpha_composite(
        fitted,
        (
            round(CONTENT_LEFT + 12 + (48 - fitted.width) / 2),
            round(cursor + (shiny_row_height - fitted.height) / 2),
        ),
    )
    text_y = cursor + max(0, (shiny_row_height - len(shiny_lines) * 16) // 2) + 2
    for line in shiny_lines:
        _draw_text(draw, (CONTENT_LEFT + 70, text_y), line, font=F_MICRO, fill=MUTED, anchor="la")
        text_y += 16
    return y + panel_height + 10


def _draw_type_matchups(draw: ImageDraw.ImageDraw, info: dict[str, Any], y: float) -> float:
    y = _section_title(draw, y, "属性克制")
    panel_gap = 10
    panel_width = (CONTENT_WIDTH - panel_gap) / 2
    inner_width = panel_width - 20
    defense = info["defense"]
    offense = info["offense"]

    def defense_height() -> float:
        height = 28.0
        for group in defense:
            height += 20 + len(_pack_chips(group["types"], inner_width)) * 30
        return height

    def offense_height() -> float:
        height = 28.0
        for entry in offense:
            height += 28
            for key in ("strong", "resisted", "immune"):
                if entry[key]:
                    height += len(_pack_chips(entry[key], inner_width - 38)) * 30 + 2
        return height

    panel_height = max(defense_height(), offense_height()) + 24
    left_x = CONTENT_LEFT
    right_x = CONTENT_LEFT + panel_width + panel_gap
    for x in (left_x, right_x):
        draw.rounded_rectangle(
            (x, y, x + panel_width, y + panel_height),
            radius=10,
            fill=PANEL_2,
            outline=LINE,
            width=1,
        )

    cursor_x = left_x + 10
    _draw_text(draw, (cursor_x, y + 12), "防御（受到伤害）", font=F_TINY, fill=MUTED, anchor="la")
    cursor_y = y + 36
    for group in defense:
        multiplier = group["multiplier"]
        if multiplier > 1:
            color, label = RED, f"弱点 {group['label']}"
        elif multiplier == 0:
            color, label = MUTED, f"免疫 {group['label']}"
        else:
            color, label = (76, 201, 106), f"抵抗 {group['label']}"
        _draw_text(draw, (cursor_x, cursor_y), label, font=F_TINY, fill=color, anchor="la")
        cursor_y += 20
        cursor_y = _draw_chips(draw, cursor_x, cursor_y, group["types"], inner_width)

    cursor_x = right_x + 10
    _draw_text(draw, (cursor_x, y + 12), "攻击（本系技能）", font=F_TINY, fill=MUTED, anchor="la")
    cursor_y = y + 36
    for entry in offense:
        chip_width = _draw_chip(draw, cursor_x, cursor_y, entry["type"], height=22)
        _draw_text(draw, (cursor_x + chip_width + 6, cursor_y + 11), "本系", font=F_TINY, fill=MUTED, anchor="lm")
        cursor_y += 28
        for key, label, color in (
            ("strong", "克制", (76, 201, 106)),
            ("resisted", "被抵抗", MUTED),
            ("immune", "无效", MUTED),
        ):
            if not entry[key]:
                continue
            _draw_text(draw, (cursor_x, cursor_y + 14), label, font=F_TINY, fill=color, anchor="lm")
            cursor_y = _draw_chips(draw, cursor_x + 38, cursor_y, entry[key], inner_width - 38)
            cursor_y += 2

    return y + panel_height + 12


def _draw_footer(draw: ImageDraw.ImageDraw, y: float, build: str) -> float:
    draw.line((CONTENT_LEFT, y, CONTENT_LEFT + CONTENT_WIDTH, y), fill=LINE, width=1)
    version = f"  |  数据 {build}" if build else ""
    _draw_text(
        draw,
        (CONTENT_LEFT, y + 12),
        f"Poke'Catch 图鉴{version}",
        font=F_TINY,
        fill=MUTED,
        anchor="la",
    )
    return y + 34


def _draw_card(info: dict[str, Any], sprites: dict[int, Image.Image]) -> bytes:
    overlay_height = max(3200, 1600 + len(info.get("capture") or []) * 30)
    overlay = Image.new("RGBA", (WIDTH, overlay_height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    y = CARD_TOP + PAD + VERTICAL_MARGIN

    y = _draw_header(draw, info, y)
    main_y = y + 6

    stage_width = 200
    stage_height = 190
    draw.rounded_rectangle(
        (CONTENT_LEFT, main_y, CONTENT_LEFT + stage_width, main_y + stage_height),
        radius=14,
        fill=SUNKEN,
        outline=LINE,
        width=1,
    )
    glow = Image.new("RGBA", (stage_width, stage_height), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    color = type_color(info["types"][0]) if info["types"] else (120, 120, 120)
    glow_draw.ellipse((14, 14, stage_width - 14, stage_height - 14), fill=(*color, 36))
    glow_draw.ellipse((42, stage_height - 32, stage_width - 42, stage_height - 8), fill=(*PANEL_2, 255))
    overlay.alpha_composite(glow, (CONTENT_LEFT, main_y))

    sprite = sprites.get(info["sprite_id"]) or _placeholder((68, 56), info["name"])
    fitted = _fit_sprite(sprite, stage_width - 40, stage_height - 30)
    overlay.alpha_composite(
        fitted,
        (
            round(CONTENT_LEFT + (stage_width - fitted.width) / 2),
            round(main_y + stage_height - 12 - fitted.height),
        ),
    )

    stats_x = CONTENT_LEFT + stage_width + 12
    stats_width = CONTENT_WIDTH - stage_width - 12
    _draw_stats(draw, info, stats_x, main_y, stats_width, stage_height)
    y = main_y + stage_height

    y = _draw_flavor(draw, y + 12, info.get("flavor") or "")
    y += 12
    y = _draw_evolution(overlay, draw, info["evolution"], sprites, y)
    y += 10
    y = _draw_capture(draw, info, y)
    y += 10
    y = _draw_special_forms(overlay, draw, info, y)
    y += 10
    y = _draw_type_matchups(draw, info, y)
    y += 10
    y = _draw_footer(draw, y, info.get("build") or "")

    card_bottom = int(y + PAD + VERTICAL_MARGIN)
    image_height = max(1, card_bottom)
    image = _vertical_gradient(WIDTH, image_height, PANEL_TOP, PANEL_BOTTOM)
    content = overlay.crop((0, 0, WIDTH, image_height))
    image.paste(content, (0, 0), content)
    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def render_pokedex_image(info: dict[str, Any]) -> bytes:
    """生成图鉴卡片 PNG；精灵图来自插件内置的游戏素材。"""
    shiny = bool(info.get("shiny"))
    ids = [info["sprite_id"], *(node.species_id for node in info["evolution"].path)]
    ids.extend(node.species_id for node in info["evolution"].branches)
    labels = {info["sprite_id"]: info["name"]}
    for node in info["evolution"].path:
        labels[node.species_id] = node.name
    for node in info["evolution"].branches:
        labels[node.species_id] = node.name
    unique_ids = list(dict.fromkeys(ids))
    sprites = {species_id: _load_sprite(species_id, labels.get(species_id, ""), shiny) for species_id in unique_ids}
    return _draw_card(info, sprites)


def _draw_gym_row(image: Image.Image, draw: ImageDraw.ImageDraw, y: float, order: int, gym: dict[str, Any]) -> float:
    panel_height = 124
    type_key = str(gym.get("type") or "")
    color = type_color(type_key) if type_key else MUTED
    draw.rounded_rectangle(
        (CONTENT_LEFT, y, CONTENT_LEFT + CONTENT_WIDTH, y + panel_height),
        radius=14,
        fill=PANEL_2,
        outline=LINE,
        width=1,
    )
    draw.rounded_rectangle((CONTENT_LEFT + 2, y + 14, CONTENT_LEFT + 6, y + panel_height - 14), radius=2, fill=color)

    frame = (CONTENT_LEFT + 14, y + 16, CONTENT_LEFT + 78, y + 80)
    draw.rounded_rectangle(frame, radius=12, fill=(*color, 40), outline=color, width=2)
    trainer = _load_trainer(str(gym.get("sprite") or ""), str(gym.get("leader") or ""))
    fitted = _fit_sprite(trainer, 58, 58)
    image.alpha_composite(
        fitted,
        (round(CONTENT_LEFT + 14 + (64 - fitted.width) / 2), round(y + 16 + (64 - fitted.height) / 2)),
    )

    badge = str(gym.get("badge") or "")
    badge_width = max(64, int(_text_width(badge, F_CHIP)) + 18)
    draw.rounded_rectangle(
        (CONTENT_LEFT + 92, y + 10, CONTENT_LEFT + 92 + badge_width, y + 34),
        radius=6,
        fill=GOLD,
    )
    _draw_text(
        draw,
        (CONTENT_LEFT + 92 + badge_width / 2, y + 22),
        badge,
        font=F_CHIP,
        fill=(58, 42, 0),
        anchor="mm",
    )
    _draw_text(
        draw,
        (CONTENT_LEFT + 92 + badge_width + 10, y + 22),
        f"{order:02d}",
        font=F_SMALL,
        fill=MUTED,
        anchor="lm",
    )
    name_x = CONTENT_LEFT + 92 + badge_width + 46
    _draw_text(draw, (name_x, y + 10), str(gym.get("gym") or ""), font=F_SMALL, fill=TEXT, anchor="la")
    _draw_text(
        draw,
        (CONTENT_LEFT + 92, y + 38),
        f"馆主 {gym.get('leader') or ''}",
        font=F_MICRO,
        fill=MUTED,
        anchor="la",
    )
    if type_key:
        chip_width = _chip_width(str(gym.get("type_name") or type_key))
        _draw_chip(draw, CONTENT_LEFT + CONTENT_WIDTH - 12 - chip_width, y + 10, type_key, height=22)

    team = (gym.get("team") or [])[:6]
    cell_width = 86
    for index, member in enumerate(team):
        cell_x = CONTENT_LEFT + 92 + index * cell_width
        sprite = _load_sprite(int(member["id"]), str(member["name"]), False)
        fitted = _fit_sprite(sprite, 32, 28)
        image.alpha_composite(
            fitted,
            (round(cell_x + (32 - fitted.width) / 2), round(y + 58 + (28 - fitted.height) / 2)),
        )
        _draw_text(draw, (cell_x + 16, y + 88), str(member["name"]), font=F_MICRO, fill=TEXT, anchor="ma")
        _draw_text(
            draw,
            (cell_x + 16, y + 101),
            f"Lv.{member['level']}",
            font=F_MICRO,
            fill=MUTED,
            anchor="ma",
        )
    return y + panel_height + 10


def _draw_challenge_card(
    image: Image.Image,
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    challenge: dict[str, Any],
) -> None:
    card_width = (CONTENT_WIDTH - 12) / 2
    card_height = 118
    type_key = str(challenge.get("type") or "")
    color = type_color(type_key) if type_key else MUTED
    draw.rounded_rectangle(
        (x, y, x + card_width, y + card_height),
        radius=12,
        fill=PANEL_2,
        outline=LINE,
        width=1,
    )
    draw.rounded_rectangle((x + 2, y + 12, x + 5, y + card_height - 12), radius=2, fill=color)

    frame = (x + 10, y + 10, x + 54, y + 54)
    draw.rounded_rectangle(frame, radius=10, fill=(*color, 40), outline=color, width=2)
    trainer = _load_trainer(str(challenge.get("sprite") or ""), str(challenge.get("leader") or ""))
    fitted = _fit_sprite(trainer, 40, 40)
    image.alpha_composite(
        fitted,
        (round(x + 10 + (44 - fitted.width) / 2), round(y + 10 + (44 - fitted.height) / 2)),
    )

    badge = str(challenge.get("badge") or "")
    if badge:
        kind, kind_color = badge, GOLD
    elif challenge.get("champion"):
        kind, kind_color = "冠军", GOLD
    elif challenge.get("league"):
        kind, kind_color = "四天王", (167, 120, 255)
    else:
        kind, kind_color = "挑战", (59, 111, 224)

    title_width = card_width - 62 - 58
    _draw_text(
        draw,
        (x + 62, y + 8),
        _truncate(str(challenge.get("title") or ""), F_TINY, title_width),
        font=F_TINY,
        fill=TEXT,
        anchor="la",
    )
    _draw_text(
        draw,
        (x + 62, y + 26),
        f"馆主/首领 {challenge.get('leader') or ''}",
        font=F_MICRO,
        fill=MUTED,
        anchor="la",
    )
    kind_width = max(44, int(_text_width(kind, F_TINY)) + 16)
    draw.rounded_rectangle(
        (x + card_width - 10 - kind_width, y + 6, x + card_width - 10, y + 26),
        radius=5,
        fill=kind_color,
    )
    _draw_text(
        draw,
        (x + card_width - 10 - kind_width / 2, y + 16),
        kind,
        font=F_TINY,
        fill=(58, 42, 0) if kind_color == GOLD else WHITE,
        anchor="mm",
    )
    if type_key:
        type_width = _chip_width(str(challenge.get("type_name") or type_key))
        _draw_chip(draw, x + card_width - 10 - type_width, y + 28, type_key, height=18)

    team = (challenge.get("team") or [])[:6]
    cell_width = 46
    for index, member in enumerate(team):
        cell_x = x + 10 + index * cell_width
        sprite = _load_sprite(int(member["id"]), str(member["name"]), False)
        fitted = _fit_sprite(sprite, 26, 22)
        image.alpha_composite(
            fitted,
            (round(cell_x + (26 - fitted.width) / 2), round(y + 56 + (22 - fitted.height) / 2)),
        )
        _draw_text(draw, (cell_x + 13, y + 84), str(member["name"]), font=F_MICRO, fill=TEXT, anchor="ma")
        _draw_text(
            draw,
            (cell_x + 13, y + 97),
            f"Lv.{member['level']}",
            font=F_TINY,
            fill=MUTED,
            anchor="ma",
        )


def render_gym_image(
    region_key: str,
    region_name: str,
    gyms: list[dict[str, Any]],
    challenges: list[dict[str, Any]],
) -> bytes:
    """生成地区道馆与其他挑战总览图。"""
    overlay = Image.new("RGBA", (WIDTH, 3000), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    y = CARD_TOP + PAD + VERTICAL_MARGIN

    _draw_text(draw, (CONTENT_LEFT, y + 8), "GYM & CHALLENGE", font=F_TINY, fill=MUTED, anchor="lm")
    _draw_text(
        draw,
        (CONTENT_LEFT + CONTENT_WIDTH, y + 8),
        f"{len(gyms)} 道馆 · {len(challenges)} 挑战",
        font=F_NO,
        fill=MUTED,
        anchor="rm",
    )
    _draw_text(
        draw,
        (CONTENT_LEFT, y + 26),
        f"{region_name}道馆与挑战",
        font=F_NAME,
        fill=TEXT,
        anchor="la",
        stroke_width=1,
        stroke_fill=(0, 0, 0),
    )
    _draw_text(draw, (CONTENT_LEFT, y + 96), "按挑战顺序", font=F_GENUS, fill=MUTED, anchor="la")
    y += 136

    if gyms:
        y = _section_title(draw, y, "道馆")
        for order, gym in enumerate(gyms, start=1):
            y = _draw_gym_row(overlay, draw, y, order, gym)

    if challenges:
        y = _section_title(draw, y, "其他挑战")
        card_width = (CONTENT_WIDTH - 12) / 2
        for start in range(0, len(challenges), 2):
            row = challenges[start : start + 2]
            for column, challenge in enumerate(row):
                _draw_challenge_card(overlay, draw, CONTENT_LEFT + column * (card_width + 12), y, challenge)
            y += 128

    y += 2
    draw.line((CONTENT_LEFT, y, CONTENT_LEFT + CONTENT_WIDTH, y), fill=LINE, width=1)
    _draw_text(
        draw,
        (CONTENT_LEFT, y + 12),
        f"Poke'Catch 道馆  |  数据 {data_build()}",
        font=F_TINY,
        fill=MUTED,
        anchor="la",
    )
    y += 36

    image_height = max(1, int(y + PAD + VERTICAL_MARGIN))
    image = _vertical_gradient(WIDTH, image_height, PANEL_TOP, PANEL_BOTTOM)
    content = overlay.crop((0, 0, WIDTH, image_height))
    image.paste(content, (0, 0), content)
    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()
