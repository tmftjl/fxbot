"""Poke'Catch 图鉴数据访问、名称匹配与属性计算。"""

from __future__ import annotations

import re
import json
import difflib
from typing import Any
from pathlib import Path
from functools import lru_cache
from dataclasses import field, dataclass

from pypinyin import lazy_pinyin

DATA_DIR = Path(__file__).resolve().parent / "resources" / "data"

TYPE_NAMES: dict[str, str] = {
    "normal": "一般",
    "fire": "火",
    "water": "水",
    "electric": "电",
    "grass": "草",
    "ice": "冰",
    "fighting": "格斗",
    "poison": "毒",
    "ground": "地面",
    "flying": "飞行",
    "psychic": "超能力",
    "bug": "虫",
    "rock": "岩石",
    "ghost": "幽灵",
    "dragon": "龙",
    "dark": "恶",
    "steel": "钢",
    "fairy": "妖精",
}

TYPE_COLORS: dict[str, tuple[int, int, int]] = {
    "normal": (168, 167, 122),
    "fire": (238, 129, 48),
    "water": (99, 144, 240),
    "electric": (247, 208, 44),
    "grass": (122, 199, 76),
    "ice": (150, 217, 214),
    "fighting": (194, 46, 40),
    "poison": (163, 62, 161),
    "ground": (226, 191, 101),
    "flying": (169, 143, 243),
    "psychic": (249, 85, 135),
    "bug": (166, 185, 26),
    "rock": (182, 161, 54),
    "ghost": (115, 87, 151),
    "dragon": (111, 53, 252),
    "dark": (112, 87, 70),
    "steel": (183, 183, 206),
    "fairy": (214, 133, 173),
}

STAT_LABELS = ("HP", "攻击", "防御", "特攻", "特防", "速度")
STAT_KEYS = ("hp", "atk", "def", "spa", "spd", "spe")
STAT_COLORS: tuple[tuple[int, int, int], ...] = (
    (227, 53, 59),
    (238, 129, 48),
    (247, 208, 44),
    (99, 144, 240),
    (76, 201, 106),
    (249, 85, 135),
)

CONDITION_NAMES: dict[str, str] = {
    "base": "常态",
    "day": "白天",
    "night": "夜晚",
    "rain": "雨天",
    "storm": "雷雨",
    "sun": "晴天",
    "snow": "雪天",
    "fog": "雾天",
    "sand": "沙暴",
    "ash": "火山灰",
    "blizzard": "暴风雪",
    "breeze": "微风",
    "gale": "强风",
    "spring": "春天",
    "summer": "夏天",
    "autumn": "秋天",
    "winter": "冬天",
    "lv": "等级",
}

CONDITION_ORDER = (
    "常态",
    "白天",
    "夜晚",
    "雷雨",
    "雨天",
    "晴天",
    "雪天",
    "雾天",
    "沙暴",
    "火山灰",
    "暴风雪",
    "微风",
    "强风",
    "春天",
    "夏天",
    "秋天",
    "冬天",
    "等级",
    "任务",
)

METHOD_NAMES: dict[str, str] = {
    "walk": "走路",
    "surf": "冲浪",
    "old-rod": "旧钓竿",
    "good-rod": "好钓竿",
    "super-rod": "超级钓竿",
    "static": "定点",
    "gift": "赠送",
    "npc-trade": "交换",
    "pokeflute": "宝可梦笛",
    "cave-spots": "洞窟点",
    "surf-spots": "冲浪点",
    "super-rod-spots": "超级钓竿点",
}

REGION_ORDER = ("关都", "城都", "丰缘", "神奥", "合众", "卡洛斯", "特殊")

REGION_DEX_RANGES = (
    ("关都", 1, 151),
    ("城都", 152, 251),
    ("丰缘", 252, 386),
    ("神奥", 387, 493),
    ("合众", 494, 649),
    ("卡洛斯", 650, 721),
)

SPECIAL_PLACE_REGIONS = {
    "Route 22": "关都",
    "Route 28": "城都",
    "Mont Argenté": "城都",
    "Sommet": "城都",
}


def evolution_region(species_id: int) -> str:
    """进化目标所属地区；地区未开放时游戏会锁住这次进化。"""
    base = species_id // 100 if species_id > 721 else species_id
    for name, start, end in REGION_DEX_RANGES:
        if start <= base <= end:
            return name
    return ""


@lru_cache(maxsize=1)
def _region_entry_places() -> dict[str, str]:
    """每个地区第一次可达的地点，用于把“到达某地区”精确到具体城镇。"""
    translations = _translations()
    regions = {name for name, _, _ in REGION_DEX_RANGES}
    result: dict[str, str] = {}
    for chapter in _chapters():
        description = str(chapter.get("region") or "")
        start = description.split("→")[0].strip() if "→" in description else ""
        for step in chapter.get("steps") or []:
            if str(step.get("kind")) != "route":
                continue
            for area in step.get("areas") or []:
                region = _region_of_area(str(area))
                if region in regions and region not in result:
                    fallback = str(step.get("name") or "")
                    name = start or fallback
                    result[region] = translations.get(name, name)
    return result


def region_entry_place(region: str) -> str:
    """地区首次可达的具体路线。"""
    return _region_entry_places().get(region, "")


@lru_cache(maxsize=16)
def _special_chapter(place_key: str) -> str:
    """k2 特殊地点没有区域 ID，按步骤名找到对应章节的徽章。"""
    translations = _translations()
    chapter_index = -1
    for index, chapter in enumerate(_chapters()):
        if any(str(step.get("name") or "") == place_key for step in chapter.get("steps") or []):
            chapter_index = index
    if chapter_index < 0:
        return ""
    chapter = _chapters()[chapter_index]
    name = translations.get(str(chapter.get("name") or ""), str(chapter.get("name") or ""))
    for step in chapter.get("steps") or []:
        if str(step.get("kind")) == "gym" and step.get("badge"):
            badge = translations.get(str(step["badge"]), str(step["badge"]))
            return badge if "徽章" in badge else f"{badge}徽章"
    return name


@dataclass(slots=True)
class EvolutionNode:
    """进化链上的一个节点。"""

    species_id: int
    name: str
    condition: str = ""
    current: bool = False
    branch: bool = False
    region: str = ""
    item: str = ""


@dataclass(slots=True)
class EvolutionChain:
    """一条进化路径和当前形态的分支进化。"""

    path: list[EvolutionNode]
    branches: list[EvolutionNode]


@dataclass(slots=True)
class Lookup:
    """名称查询结果；未命中时附带候选。"""

    species_id: int | None
    suggestions: list[tuple[int, str]] = field(default_factory=list)


@lru_cache(maxsize=1)
def _load() -> tuple[dict[str, Any], dict[str, Any]]:
    raw = json.loads((DATA_DIR / "pokecatch.json").read_text(encoding="utf-8"))
    names = json.loads((DATA_DIR / "names.json").read_text(encoding="utf-8"))
    return raw, names


def _species() -> dict[str, Any]:
    return _load()[0]["species"]


def _evolutions() -> dict[str, list[dict[str, Any]]]:
    return _load()[0].get("evolutions") or {}


def _type_chart() -> dict[str, dict[str, float]]:
    return _load()[0]["typeChart"]


def _names() -> dict[str, Any]:
    return _load()[1]


def _name_map() -> dict[str, str]:
    return _names().get("species") or {}


def _item_names() -> dict[str, str]:
    return _names().get("items") or {}


def _translations() -> dict[str, str]:
    return _names().get("translations") or {}


def _chapters() -> list[dict[str, Any]]:
    return _load()[0].get("chapters") or []


def _casinos() -> list[dict[str, Any]]:
    return _load()[0].get("casinos") or []


def _forms() -> dict[str, dict[str, Any]]:
    return _load()[0].get("forms") or {}


def _special_zones() -> list[dict[str, Any]]:
    return _load()[0].get("special_zones") or []


def _roaming_groups() -> list[dict[str, Any]]:
    return _load()[0].get("roaming_groups") or []


def _shop_items() -> dict[str, dict[str, Any]]:
    return {str(item.get("id")): item for item in _load()[0].get("shop") or []}


def _mega_gems() -> list[dict[str, Any]]:
    return _load()[0].get("mega_gems") or []


def _mega_drops() -> list[dict[str, Any]]:
    return _load()[0].get("mega_drops") or []


REGION_KEY_NAMES = {
    "kanto": "关都",
    "johto": "城都",
    "hoenn": "丰缘",
    "sinnoh": "神奥",
    "unova": "合众",
    "kalos": "卡洛斯",
}

REGION_ALIASES = {
    "关都": "kanto",
    "关东": "kanto",
    "kanto": "kanto",
    "城都": "johto",
    "成都": "johto",
    "johto": "johto",
    "丰缘": "hoenn",
    "芳缘": "hoenn",
    "hoenn": "hoenn",
    "神奥": "sinnoh",
    "sinnoh": "sinnoh",
    "合众": "unova",
    "unova": "unova",
    "卡洛斯": "kalos",
    "kalos": "kalos",
}


def _region_key_name(key: str) -> str:
    return REGION_KEY_NAMES.get(str(key), str(key))


def region_display_name(key: str) -> str:
    return _region_key_name(key)


def resolve_region(value: str) -> str:
    """把地区中文名、别名或英文键转换成内部键。"""
    text = str(value or "").strip()
    if not text:
        return ""
    lowered = text.lower()
    if lowered in _region_pinyin_index():
        return _region_pinyin_index()[lowered]
    for alias, key in REGION_ALIASES.items():
        if lowered == alias.lower():
            return key
    for alias, key in REGION_ALIASES.items():
        if alias in text:
            return key
    return ""


def _team_members(step: dict[str, Any]) -> list[dict[str, Any]]:
    team: list[dict[str, Any]] = []
    for member in step.get("team") or []:
        if not isinstance(member, list) or len(member) < 2:
            continue
        try:
            species_id = int(member[0])
            level = int(member[1])
        except (TypeError, ValueError):
            continue
        team.append({"id": species_id, "name": species_name(species_id), "level": level})
    return team


def _regions() -> dict[str, dict[str, Any]]:
    return _load()[0].get("regions") or {}


@lru_cache(maxsize=1)
def _chapter_aces() -> dict[int, int | None]:
    """复现游戏内的章节王牌等级（aceOf）：显式 ace 优先，否则按地区公式推算。"""
    chapters = _chapters()
    regions = _regions()
    result: dict[int, int | None] = {}
    for index, chapter in enumerate(chapters):
        if chapter.get("ace") is not None:
            try:
                result[index] = int(chapter["ace"])
            except (TypeError, ValueError):
                result[index] = None
            continue
        region_key = str(chapter.get("reg") or "kanto")
        meta = regions.get(region_key) or {}
        ace = meta.get("ace")
        if not ace:
            result[index] = None
            continue
        prior = sum(
            1
            for previous in range(index)
            if str(chapters[previous].get("reg") or "kanto") == region_key and chapters[previous].get("ace") is None
        )
        try:
            result[index] = int(ace[0]) + int(ace[1]) * prior + int(chapter.get("aceUp") or 0)
        except (TypeError, ValueError, IndexError):
            result[index] = None
    return result


@lru_cache(maxsize=1)
def _chapter_caps() -> dict[int, int]:
    """复现游戏章节等级上限：aceOf + capMargin（联盟默认 3）。"""
    chapters = _chapters()
    aces = _chapter_aces()
    result: dict[int, int] = {}
    for index, chapter in enumerate(chapters):
        ace = aces.get(index)
        if ace is None:
            continue
        league = bool(chapter.get("league"))
        margin = chapter.get("capMargin")
        if margin is None:
            margin = 3 if league else 0
        cap = int(ace) + int(margin)
        has_champion = any(
            str(step.get("kind")) == "gym" and step.get("champion") for step in chapter.get("steps") or []
        )
        if league and chapter.get("capMargin") is None and not has_champion:
            region_key = str(chapter.get("reg") or "kanto")
            league_aces = [
                aces.get(other_index)
                for other_index, other in enumerate(chapters)
                if other.get("league")
                and str(other.get("reg") or "kanto") == region_key
                and aces.get(other_index) is not None
            ]
            if league_aces:
                cap = min(cap, max(league_aces))
        result[index] = min(100, cap)
    return result


def region_level_cap(region_key: str) -> int:
    chapters = _chapters()
    caps = _chapter_caps()
    values = [
        caps.get(index, 0) for index, chapter in enumerate(chapters) if str(chapter.get("reg") or "kanto") == region_key
    ]
    return max(values, default=0)


def _scaled_team(chapter: dict[str, Any], step: dict[str, Any]) -> list[dict[str, Any]]:
    """按游戏规则把队伍等级缩放到该章节的王牌等级。"""
    raw: list[tuple[int, int]] = []
    for member in step.get("team") or []:
        if not isinstance(member, (list, tuple)) or len(member) < 2:
            continue
        try:
            raw.append((int(member[0]), int(member[1])))
        except (TypeError, ValueError):
            continue
    if not raw:
        return []

    max_level = max(level for _species_id, level in raw)
    ace = step.get("ace")
    if ace is None:
        chapter_ace = _chapter_aces().get(int(chapter.get("index") or 0))
        if chapter_ace is not None:
            ace = chapter_ace + int(step.get("aceOffset") or 0)

    if ace is not None:
        levels = [min(100, int(level * int(ace) / max_level + 0.5)) for _species_id, level in raw]
    else:
        region_key = str(chapter.get("reg") or "kanto")
        offset = int((_regions().get(region_key) or {}).get("offset") or 0)
        fixed = bool(step.get("fixed"))
        levels = [min(100, level if fixed else level + offset) for _species_id, level in raw]

    return [
        {"id": species_id, "name": species_name(species_id), "level": level}
        for (species_id, _level), level in zip(raw, levels, strict=True)
    ]


def gyms_for_region(region_key: str) -> list[dict[str, Any]]:
    """返回地区内按章节顺序排列的八个道馆。"""
    translations = _translations()
    result: list[dict[str, Any]] = []
    for chapter in _chapters():
        if str(chapter.get("reg") or "") != region_key or chapter.get("league"):
            continue
        chapter_name = str(chapter.get("name") or "")
        if not chapter_name.lower().startswith("badge"):
            continue
        for step in chapter.get("steps") or []:
            if str(step.get("kind")) != "gym" or not step.get("badge"):
                continue
            result.append(
                {
                    "index": int(chapter.get("index") or 0),
                    "badge": translations.get(chapter_name, chapter_name),
                    "gym": translations.get(str(step.get("name") or ""), str(step.get("name") or "")),
                    "leader": translations.get(str(step.get("leader") or ""), str(step.get("leader") or "")),
                    "sprite": str(step.get("sprite") or ""),
                    "type": str(step.get("type") or ""),
                    "type_name": type_name(str(step.get("type") or "")),
                    "team": _scaled_team(chapter, step),
                    "ace": step.get("ace"),
                    "cap": _chapter_caps().get(int(chapter.get("index") or 0), 0),
                    "reward": step.get("reward"),
                }
            )
    result.sort(key=lambda item: item["index"])
    return result


def challenges_for_region(region_key: str) -> list[dict[str, Any]]:
    """返回冠军之路、四天王、联盟冠军等非道馆挑战。"""
    translations = _translations()
    result: list[dict[str, Any]] = []
    for chapter in _chapters():
        if str(chapter.get("reg") or "") != region_key:
            continue
        chapter_name = str(chapter.get("name") or "")
        if chapter_name.lower().startswith("badge") and not chapter.get("league"):
            continue
        boss = None
        for step in chapter.get("steps") or []:
            if str(step.get("kind")) == "gym" and step.get("leader") and step.get("team"):
                boss = step
        if boss is None:
            continue
        result.append(
            {
                "index": int(chapter.get("index") or 0),
                "title": translations.get(chapter_name, chapter_name),
                "leader": translations.get(str(boss.get("leader") or ""), str(boss.get("leader") or "")),
                "sprite": str(boss.get("sprite") or ""),
                "type": str(boss.get("type") or ""),
                "type_name": type_name(str(boss.get("type") or "")),
                "team": _scaled_team(chapter, boss),
                "cap": _chapter_caps().get(int(chapter.get("index") or 0), 0),
                "badge": _badge_label(boss.get("badge")),
                "league": bool(chapter.get("league")),
                "champion": bool(boss.get("champion")),
            }
        )
    result.sort(key=lambda item: item["index"])
    return result


def data_build() -> str:
    """返回数据快照对应的游戏构建号。"""
    return str(_load()[0].get("appBuild") or "")


@lru_cache(maxsize=1)
def _name_index() -> dict[str, int]:
    index: dict[str, int] = {}
    for species_id in _species():
        entry = _name_map().get(str(species_id))
        if isinstance(entry, list) and entry:
            name = str(entry[0]).strip()
            if name and name not in index:
                index[name] = int(species_id)
    return index


def full_pinyin(text: str) -> str:
    """返回中文名的全拼，例如 酋雷姆 -> qiuleimu。"""
    return _pinyin_tokens(text)[1]


def _pinyin_tokens(text: str) -> tuple[str, str]:
    """返回（首字母串, 全拼串），忽略括号等标点。"""
    cleaned = str(text or "").replace("（", " ").replace("）", " ").replace("(", " ").replace(")", " ")
    syllables = [str(item).lower() for item in lazy_pinyin(cleaned)]
    syllables = [item for item in syllables if item and item.isalnum()]
    if not syllables:
        return "", ""
    return "".join(item[0] for item in syllables), "".join(syllables)


@lru_cache(maxsize=1)
def _pinyin_index() -> dict[str, list[tuple[int, str]]]:
    """首字母/全拼 -> [(图鉴 id, 显示名)]。"""
    index: dict[str, list[tuple[int, str]]] = {}

    def add(text: str, species_id: int, display: str) -> None:
        for token in _pinyin_tokens(text):
            if len(token) < 2:
                continue
            bucket = index.setdefault(token, [])
            item = (species_id, display)
            if item not in bucket:
                bucket.append(item)

    for name, species_id in _name_index().items():
        add(name, species_id, name)

    for form_id, form in _forms().items():
        try:
            base_id = int(form.get("base") or 0)
        except (TypeError, ValueError):
            continue
        full_name = str(form.get("name") or "")
        base_name = species_name(base_id)
        display = _display_form_name(base_name, full_name)
        candidates = [full_name, *(form.get("aliases") or [])]
        if "（" in full_name and full_name.endswith("）"):
            start = full_name.index("（")
            candidates.append(full_name[start + 1 : -1])
        for candidate in candidates:
            text = str(candidate or "").strip()
            if not text or text == base_name:
                continue
            add(text, int(form_id), display)
    return index


@lru_cache(maxsize=1)
def _region_pinyin_index() -> dict[str, str]:
    index: dict[str, str] = {}
    for alias, key in REGION_ALIASES.items():
        if alias.isascii():
            continue
        for token in _pinyin_tokens(alias):
            if len(token) >= 2 and token not in index:
                index[token] = key
    return index


@lru_cache(maxsize=1)
def _reverse_evolutions() -> dict[int, list[tuple[int, dict[str, Any]]]]:
    reverse: dict[int, list[tuple[int, dict[str, Any]]]] = {}
    for from_id, entries in _evolutions().items():
        for entry in entries:
            try:
                to_id = int(entry.get("to"))
            except (TypeError, ValueError):
                continue
            reverse.setdefault(to_id, []).append((int(from_id), entry))
    return reverse


def type_name(key: str) -> str:
    """英文属性键转中文名。"""
    return TYPE_NAMES.get(key, key)


def type_color(key: str) -> tuple[int, int, int]:
    """英文属性键转显示颜色。"""
    return TYPE_COLORS.get(key, (120, 120, 120))


def species_name(species_id: int) -> str:
    """返回宝可梦中文名。"""
    entry = _name_map().get(str(species_id))
    if isinstance(entry, list) and entry:
        return str(entry[0])
    raw = _species().get(str(species_id)) or {}
    return str(raw.get("n") or species_id)


@lru_cache(maxsize=1)
def _form_index() -> dict[str, int]:
    index: dict[str, int] = {}
    for form_id, form in _forms().items():
        keys = [form.get("name"), form.get("slug"), *(form.get("aliases") or [])]
        for key in keys:
            value = str(key or "").strip()
            if len(value) < 2:
                continue
            if value and value not in index:
                index[value] = int(form_id)
    return index


@lru_cache(maxsize=1)
def _form_suffixes() -> dict[int, str]:
    """复现游戏的形态编号后缀：有 tag 用 tag，否则按顺序排 A/B/C。"""
    counters: dict[int, int] = {}
    result: dict[int, str] = {}
    for form_id, form in _forms().items():
        try:
            base_id = int(form.get("base") or 0)
        except (TypeError, ValueError):
            continue
        tag = str(form.get("tag") or "").strip().upper()
        if tag:
            suffix = tag
        else:
            index = counters.get(base_id, 0)
            suffix = chr(ord("A") + index)
            counters[base_id] = index + 1
        result[int(form_id)] = suffix
    return result


def form_suffix(form_id: int) -> str:
    return _form_suffixes().get(int(form_id), "")


@lru_cache(maxsize=1)
def _form_suffix_lookup() -> dict[tuple[int, str], int]:
    result: dict[tuple[int, str], int] = {}
    forms = _forms()
    for form_id, form in forms.items():
        try:
            base_id = int(form.get("base") or 0)
        except (TypeError, ValueError):
            continue
        suffix = form_suffix(int(form_id))
        if suffix:
            result[(base_id, suffix.lower())] = int(form_id)
    return result


def find_species(query: str) -> Lookup:
    """按中文名、编号、形态名或近似名称查找宝可梦。"""
    text = query.strip()
    if not text:
        return Lookup(None)

    if text.isdigit():
        species_id = int(text)
        if str(species_id) in _species() or str(species_id) in _forms():
            return Lookup(species_id)

    code = re.fullmatch(r"(\d{1,4})\s*-?\s*([A-Za-z]{1,2})", text)
    if code:
        base_id = int(code.group(1))
        form_id = _form_suffix_lookup().get((base_id, code.group(2).lower()))
        if form_id is not None:
            return Lookup(form_id)

    index = _name_index()
    if text in index:
        return Lookup(index[text])

    forms = _form_index()
    if text in forms:
        return Lookup(forms[text])

    compact = text.replace(" ", "").lower()
    exact = [(sid, name) for name, sid in index.items() if name.replace(" ", "").lower() == compact]
    if len(exact) == 1:
        return Lookup(exact[0][0])

    if compact.isascii() and compact.isalpha():
        pinyin_matches = _pinyin_index().get(compact)
        if pinyin_matches:
            if len(pinyin_matches) == 1:
                return Lookup(pinyin_matches[0][0])
            matches = sorted(pinyin_matches, key=lambda item: (len(item[1]), item[1]))
            return Lookup(None, matches[:10])

    form_exact = [(fid, name) for name, fid in forms.items() if name.replace(" ", "").lower() == compact]
    if len(form_exact) == 1:
        return Lookup(form_exact[0][0])
    if form_exact:
        form_exact.sort(key=lambda item: (len(item[1]), item[1]))
        return Lookup(None, form_exact[:10])

    contains = [(sid, name) for name, sid in index.items() if compact in name.lower()]
    if len(contains) == 1:
        return Lookup(contains[0][0])
    if contains:
        contains.sort(key=lambda item: (len(item[1]), item[1]))
        return Lookup(None, contains[:10])

    form_contains = [(fid, name) for name, fid in forms.items() if compact in name.lower()]
    if len(form_contains) == 1:
        return Lookup(form_contains[0][0])
    if form_contains:
        form_contains.sort(key=lambda item: (len(item[1]), item[1]))
        return Lookup(None, form_contains[:10])

    close = difflib.get_close_matches(text, list(index), n=5, cutoff=0.5)
    return Lookup(None, [(index[name], name) for name in close])


WEATHER_NAMES: dict[str, str] = {
    "day": "白天",
    "night": "夜晚",
    "rain": "雨天",
    "storm": "雷雨",
    "fog": "雾天",
    "sun": "晴天",
    "snow": "雪天",
    "sand": "沙暴",
    "ash": "火山灰",
    "blizzard": "暴风雪",
    "breeze": "微风",
    "gale": "强风",
}


def _condition_label(condition: dict[str, Any]) -> str:
    parts: list[str] = []
    party = condition.get("party")
    weather = condition.get("weather")
    if "item" in condition:
        item = str(condition["item"])
        parts.append(f"使用{_item_names().get(item, item)}")
    if "level" in condition:
        level = condition["level"]
        if level and not (level == 1 and (party or weather)):
            parts.append(f"Lv.{level}")
    if party:
        try:
            parts.append(f"队伍中有{species_name(int(party))}")
        except (TypeError, ValueError):
            parts.append(f"队伍中有编号{party}的宝可梦")
    if weather:
        values = weather if isinstance(weather, list) else [weather]
        names = [WEATHER_NAMES.get(str(item), str(item)) for item in values]
        parts.append(" / ".join(names) + "时升级")
    for key, value in condition.items():
        if key in {"to", "level", "item", "party", "weather"}:
            continue
        parts.append(f"{key}:{value}")
    return " / ".join(parts) or "特殊条件"


def evolution_chain(species_id: int) -> EvolutionChain:
    """构建当前形态前后的进化路径与分支。"""
    reverse = _reverse_evolutions()
    steps: list[tuple[int, dict[str, Any], int]] = []
    current = species_id
    seen = {species_id}
    while True:
        predecessor = next(
            ((from_id, condition) for from_id, condition in reverse.get(current, []) if from_id not in seen),
            None,
        )
        if predecessor is None:
            break
        from_id, condition = predecessor
        steps.append((from_id, condition, current))
        seen.add(from_id)
        current = from_id
    steps.reverse()

    path: list[EvolutionNode] = []
    if steps:
        root_id = steps[0][0]
        path.append(
            EvolutionNode(
                root_id,
                species_name(root_id),
                current=root_id == species_id,
                region=evolution_region(root_id),
            )
        )
        for _, condition, to_id in steps:
            path.append(
                EvolutionNode(
                    to_id,
                    species_name(to_id),
                    _condition_label(condition),
                    current=to_id == species_id,
                    region=evolution_region(to_id),
                    item=str(condition.get("item") or ""),
                )
            )
    else:
        path.append(
            EvolutionNode(
                species_id,
                species_name(species_id),
                current=True,
                region=evolution_region(species_id),
            )
        )

    # 从当前形态继续向下补齐线性进化链，直到分支或末端。
    tail_id = species_id
    while len(path) < 6:
        children = _evolutions().get(str(tail_id), [])
        if len(children) != 1:
            break
        condition = children[0]
        try:
            to_id = int(condition.get("to"))
        except (TypeError, ValueError):
            break
        if to_id in {node.species_id for node in path}:
            break
        path.append(
            EvolutionNode(
                to_id,
                species_name(to_id),
                _condition_label(condition),
                region=evolution_region(to_id),
                item=str(condition.get("item") or ""),
            )
        )
        tail_id = to_id

    # 链末端（或当前形态）有多个分支时单独展示。
    branches: list[EvolutionNode] = []
    for condition in _evolutions().get(str(tail_id), []):
        try:
            to_id = int(condition.get("to"))
        except (TypeError, ValueError):
            continue
        if to_id in {node.species_id for node in path}:
            continue
        branches.append(
            EvolutionNode(
                to_id,
                species_name(to_id),
                _condition_label(condition),
                branch=True,
                region=evolution_region(to_id),
                item=str(condition.get("item") or ""),
            )
        )

    if len(branches) == 1:
        path.append(branches.pop())
    if len(path) > 6:
        path = [path[0], *path[-5:]]
    return EvolutionChain(path, branches)


def _multiplier_bucket(multiplier: float) -> float:
    if multiplier >= 4:
        return 4.0
    if multiplier >= 2:
        return 2.0
    if multiplier == 0:
        return 0.0
    if multiplier >= 0.5:
        return 0.5
    return 0.25


def defensive_matchups(types: list[str]) -> list[dict[str, Any]]:
    """计算受到各属性攻击时的倍率分组。"""
    chart = _type_chart()
    groups: dict[float, list[str]] = {4.0: [], 2.0: [], 0.0: [], 0.5: [], 0.25: []}
    for attacker in chart:
        multiplier = 1.0
        for defender in types:
            multiplier *= float(chart.get(attacker, {}).get(defender, 1))
        if multiplier == 1:
            continue
        groups[_multiplier_bucket(multiplier)].append(attacker)

    labels = {4.0: "4x", 2.0: "2x", 0.0: "0x", 0.5: "0.5x", 0.25: "0.25x"}
    result: list[dict[str, Any]] = []
    for multiplier in (4.0, 2.0, 0.0, 0.5, 0.25):
        keys = groups[multiplier]
        if not keys:
            continue
        result.append(
            {
                "multiplier": multiplier,
                "label": labels[multiplier],
                "types": keys,
                "names": [type_name(key) for key in keys],
            }
        )
    return result


def offensive_matchups(types: list[str]) -> list[dict[str, Any]]:
    """计算本系属性作为攻击方时的克制关系。"""
    chart = _type_chart()
    order = list(chart)
    result: list[dict[str, Any]] = []
    for attacker in types:
        strong: list[str] = []
        resisted: list[str] = []
        immune: list[str] = []
        for defender, multiplier in chart.get(attacker, {}).items():
            if multiplier >= 2:
                strong.append(defender)
            elif multiplier == 0:
                immune.append(defender)
            elif multiplier < 1:
                resisted.append(defender)

        def sort_key(key: str) -> int:
            return order.index(key) if key in order else 99

        result.append(
            {
                "type": attacker,
                "name": type_name(attacker),
                "strong": sorted(strong, key=sort_key),
                "strong_names": [type_name(key) for key in sorted(strong, key=sort_key)],
                "resisted": sorted(resisted, key=sort_key),
                "resisted_names": [type_name(key) for key in sorted(resisted, key=sort_key)],
                "immune": sorted(immune, key=sort_key),
                "immune_names": [type_name(key) for key in sorted(immune, key=sort_key)],
            }
        )
    return result


def _condition_name(key: str) -> str:
    if key.startswith("quest:"):
        return "任务"
    return CONDITION_NAMES.get(key, key)


def _condition_sort(name: str) -> int:
    return CONDITION_ORDER.index(name) if name in CONDITION_ORDER else 99


def _method_name(key: str) -> str:
    return METHOD_NAMES.get(key.strip(), key.strip())


def _strip_area(value: str) -> str:
    return value.split(":", 1)[-1].strip() if ":" in value else value.strip()


def _region_of_area(area: str) -> str:
    """按区域前缀推断栖息地所属地区。"""
    value = area.strip()
    if not value or value == "species":
        return "特殊"
    prefix, _, rest = value.partition(":")
    if prefix == "gsc":
        return "关都" if rest.startswith("kanto") else "城都"
    if prefix == "rse":
        return "丰缘"
    if prefix == "dppt":
        return "神奥"
    if prefix in {"bw", "b2w2"}:
        return "合众"
    if prefix == "xy":
        return "卡洛斯"
    if prefix == "kanto" or value.startswith("kanto"):
        return "关都"
    return "关都"


@lru_cache(maxsize=1)
def _area_chapter() -> dict[str, tuple[int, str, str]]:
    """把遭遇区域映射到最早出现的章节，以及该章节或后续道馆的徽章。"""
    chapters = _chapters()
    translations = _translations()
    names = [translations.get(str(chapter.get("name") or ""), str(chapter.get("name") or "")) for chapter in chapters]
    gyms = [
        any(str(step.get("kind")) == "gym" and step.get("badge") for step in chapter.get("steps") or [])
        for chapter in chapters
    ]
    next_badge = [""] * len(chapters)
    current = ""
    for index in range(len(chapters) - 1, -1, -1):
        if gyms[index]:
            current = names[index]
        next_badge[index] = current

    mapping: dict[str, tuple[int, str, str]] = {}
    for index, chapter in enumerate(chapters):
        for step in chapter.get("steps") or []:
            for area in step.get("areas") or []:
                mapping.setdefault(_strip_area(str(area)), (index, names[index], next_badge[index]))
    return mapping


@lru_cache(maxsize=1)
def _capture_index() -> dict[int, list[dict[str, Any]]]:
    raw = _load()[0]
    habitats = raw.get("habitats") or {}
    encounters = raw.get("encounters") or {}
    translations = _translations()
    species_places: dict[int, dict[str, dict[str, Any]]] = {}
    order = 0
    for key, tables in habitats.items():
        if not isinstance(tables, dict):
            continue
        place_raw, _, area_text = str(key).partition("|")
        place_key = place_raw[3:].strip() if place_raw.startswith("k2:") else place_raw
        place = translations.get(place_key, place_key) or "未知地点"
        special_region = SPECIAL_PLACE_REGIONS.get(place_key, "城都") if place_raw.startswith("k2:") else ""
        raw_areas = [part.strip() for part in area_text.split("+") if part.strip()]
        areas = [_strip_area(part) for part in raw_areas]
        base_table = tables.get("base") if isinstance(tables.get("base"), dict) else {}
        for condition, entries in tables.items():
            if not isinstance(entries, dict) or str(condition) == "lv":
                continue
            effective: dict[str, float] = {}
            if condition != "base":
                for species_text, weight in base_table.items():
                    try:
                        effective[str(species_text)] = float(weight)
                    except (TypeError, ValueError):
                        continue
            for species_text, weight in entries.items():
                try:
                    effective[str(species_text)] = float(weight)
                except (TypeError, ValueError):
                    continue
            total = sum(value for value in effective.values() if value > 0)
            if total <= 0:
                continue
            condition_name = _condition_name(str(condition))
            for species_text, numeric_weight in effective.items():
                if numeric_weight <= 0:
                    continue
                try:
                    species_id = int(species_text)
                except (TypeError, ValueError):
                    continue
                if str(species_id) not in _species() and str(species_id) not in _forms():
                    continue
                bucket = species_places.setdefault(species_id, {})
                info = bucket.get(place)
                if info is None:
                    info = {
                        "place": place,
                        "conditions": set(),
                        "chances": {},
                        "areas": set(),
                        "regions": set(),
                        "special_chapter": _special_chapter(place_key) if special_region else "",
                        "order": order,
                    }
                    bucket[place] = info
                    order += 1
                info["conditions"].add(condition_name)
                percent = round(100 * numeric_weight / total, 1)
                info["chances"][condition_name] = max(info["chances"].get(condition_name, 0.0), percent)
                info["areas"].update(areas)
                info["regions"].update(_region_of_area(area) for area in raw_areas)
                if special_region:
                    info["regions"].add(special_region)

    result: dict[int, list[dict[str, Any]]] = {}
    for species_id, places in species_places.items():
        rows: list[dict[str, Any]] = []
        for info in places.values():
            min_level: int | None = None
            max_level: int | None = None
            methods: set[str] = set()
            for area in info["areas"]:
                for row in encounters.get(area, []):
                    if not isinstance(row, list) or len(row) < 5:
                        continue
                    if str(row[0]) != str(species_id):
                        continue
                    try:
                        low, high = int(row[1]), int(row[2])
                    except (TypeError, ValueError):
                        continue
                    min_level = low if min_level is None else min(min_level, low)
                    max_level = high if max_level is None else max(max_level, high)
                    for method in str(row[4]).split("|"):
                        if method.strip():
                            methods.add(_method_name(method))
            regions = [region for region in REGION_ORDER if region in info["regions"]]
            chapter_index: int | None = None
            chapter_name = str(info.get("special_chapter") or "")
            badge_name = ""
            mapped = [item for item in (_area_chapter().get(area) for area in info["areas"]) if item]
            if mapped:
                chapter_index, chapter_name, badge_name = min(mapped, key=lambda item: item[0])
            rows.append(
                {
                    "place": info["place"],
                    "region": regions[0] if regions else "特殊",
                    "chapter": chapter_name,
                    "chapter_index": chapter_index,
                    "badge": badge_name,
                    "conditions": sorted(info["conditions"], key=_condition_sort),
                    "chances": dict(info["chances"]),
                    "min_level": min_level,
                    "max_level": max_level,
                    "methods": sorted(methods),
                    "order": info["order"],
                }
            )
        rows.sort(key=lambda item: (item["min_level"] is None, item["order"]))
        result[species_id] = rows
    return result


def _badge_label(key: Any) -> str:
    if not key:
        return ""
    translations = _translations()
    label = translations.get(f"Badge {key}") or translations.get(str(key), str(key))
    if label and "徽章" not in label and "冠军" not in label and "联盟" not in label:
        label += "徽章"
    return label


_ELITE_NUMERALS = ("", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")


def _elite_label(zone: int, tier: Any) -> str:
    """精英战条件：在精英I中打败捷克罗姆。"""
    try:
        index = int(tier)
    except (TypeError, ValueError):
        index = 0
    roman = _ELITE_NUMERALS[index] if 0 < index < len(_ELITE_NUMERALS) else str(tier or "")
    return f"在精英{roman}中打败{species_name(zone)}"


def _condition_text(condition: Any) -> str:
    """把特殊地点的前置条件翻译成简短中文。"""
    if not isinstance(condition, dict):
        return ""
    kind = str(condition.get("kind") or "")
    if kind == "type":
        return f"需{type_name(str(condition.get('type') or ''))}属性"
    if kind == "types":
        names = [type_name(str(item)) for item in condition.get("types") or []]
        return "需" + "/".join(names) + "属性"
    if kind == "league":
        return f"通关{_region_key_name(str(condition.get('region') or ''))}联盟"
    if kind == "dex":
        return "需完成图鉴条件"
    if kind == "owns":
        text = str(condition.get("text") or "")
        if text:
            return text
        names = [species_name(int(item)) for item in condition.get("ids") or []]
        return "需拥有" + "、".join(names)
    if kind == "door":
        return "需完成前置机关"
    if kind == "count":
        return f"图鉴数量≥{condition.get('need')}"
    if kind == "tally":
        text = str(condition.get("text") or "")
        if text:
            return text.replace("{n}", str(condition.get("need") or ""))
        return f"{condition.get('field')}≥{condition.get('need')}"
    if kind == "all":
        parts = [_condition_text(item) for item in condition.get("list") or []]
        return "，".join(part for part in parts if part)
    if kind == "item":
        text = str(condition.get("text") or "")
        if text:
            if text.startswith("获得") and "：" in text:
                gain, how = text.split("：", 1)
                return f"{how}{gain}"
            return text
        return f"需{_item_names().get(str(condition.get('item') or ''), condition.get('item'))}"
    if kind == "elite":
        return _elite_label(int(condition.get("zone") or 0), condition.get("tier"))
    return kind


def _display_form_name(base_name: str, full_name: str) -> str:
    """把「酋雷姆（暗黑酋雷姆）」压缩成「酋雷姆·暗黑酋雷姆」。"""
    if "（" in full_name and full_name.endswith("）"):
        inner = full_name[full_name.index("（") + 1 : -1]
        if inner.startswith(base_name):
            return inner
        return f"{base_name}·{inner}"
    return full_name


@lru_cache(maxsize=1)
def _form_zone_conditions() -> dict[int, tuple[str, ...]]:
    """按特殊地点记录捕捉条件，例如暗黑酋雷姆的融合条件。"""
    result: dict[int, list[str]] = {}
    for zone in _special_zones():
        try:
            zone_id = int(zone.get("id"))
        except (TypeError, ValueError):
            continue
        text = _condition_text(zone.get("condition"))
        if not text:
            continue
        place = str(zone.get("zone") or "")
        line = f"{place}：{text}" if place else text
        bucket = result.setdefault(zone_id, [])
        if line not in bucket:
            bucket.append(line)
    return {key: tuple(value) for key, value in result.items()}


def _format_capture_lines(rows: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for row in rows:
        place = str(row.get("place") or "")
        if not place:
            continue
        conditions = "，".join(row.get("conditions") or [])
        region = str(row.get("region") or "")
        badge = str(row.get("badge") or "").strip()
        chapter = str(row.get("chapter") or "").strip()
        marker = badge or (chapter if chapter != "—" else "")
        prefix = f"{region} " if region and region != "特殊" else ""
        location = f"{prefix}{place}"
        if marker:
            location += f" · {marker}"
        lines.append(location + (f"（{conditions}）" if conditions else ""))
    return lines


def _capture_hint(form_id: int, base_id: int) -> str:
    rows = group_capture_locations(capture_locations(base_id, form_id))
    return chr(10).join(_format_capture_lines(rows))


def _base_capture_hint(base_id: int) -> str:
    rows = group_capture_locations(capture_locations(base_id))
    return chr(10).join(_format_capture_lines(rows))


def form_hint(form_id: int, base_id: int) -> str:
    """形态的特殊获取方式；普通野外形态的捕捉地放在「捕捉地」里。"""
    form = _forms().get(str(form_id)) or {}
    plate = str(form.get("plate") or "")
    if plate:
        return f"使用{type_name(plate)}石板（地下探险获得）"
    weather = [str(item) for item in form.get("weather") or []]
    if weather:
        names = " / ".join(WEATHER_NAMES.get(item, item) for item in weather)
        return f"{names}天气下出现，或对应天气孵蛋"
    season = str(form.get("season") or "")
    if season:
        names = {"summer": "夏天", "autumn": "秋天", "winter": "冬天"}
        return f"{names.get(season, season)}季节出现"
    if form.get("female"):
        return "雌性个体"

    if base_id == 172:
        return "培育屋：皮卡丘或雷丘生蛋，1% 概率孵化"
    if base_id == 386:
        return "诞生之岛获得（需船票）"
    if base_id in (412, 413):
        return "蓑衣形态由孵化或进化时继承"
    if base_id == 666:
        return "花纹由设备时区的世界地区决定；可由粉蝶蛹进化或野外获得"
    if base_id == 676:
        return "造型由口味（最喜欢/最讨厌的味道）决定"
    if base_id == 720:
        return "拥有胡帕，在精英I打败胡帕获得惩戒之壶"
    if base_id == 678:
        return "雌性个体"
    if base_id in (670, 671):
        return "由对应花色的花蓓蕾进化"
    if base_id == 681:
        return "对战中切换为攻击形态"
    if base_id == 555:
        return "对战中触发达摩模式"
    if base_id in (710, 711):
        return "尺寸随机"
    return ""


@lru_cache(maxsize=1)
def _non_mega_forms_by_base() -> dict[int, tuple[dict[str, Any], ...]]:
    """基础图鉴编号 -> 其他形态（不含 Mega），用于图鉴竖排对比。"""
    species = _species()
    conditions = _form_zone_conditions()
    grouped: dict[int, list[dict[str, Any]]] = {}
    for form_id, form in _forms().items():
        if form.get("mega"):
            continue
        try:
            base_id = int(form.get("base") or 0)
            form_key = int(form_id)
        except (TypeError, ValueError):
            continue
        raw = species.get(str(base_id)) or {}
        stats = [int(value) for value in (form.get("stats") or raw.get("s") or [0] * 6)]
        while len(stats) < 6:
            stats.append(0)
        types = [str(item) for item in form.get("types") or raw.get("t") or []]
        grouped.setdefault(base_id, []).append(
            {
                "id": form_key,
                "name": _display_form_name(species_name(base_id), str(form.get("name") or "")),
                "types": types,
                "type_names": [type_name(item) for item in types],
                "stat_values": stats[:6],
                "total": sum(stats[:6]),
                "condition": "，".join(conditions.get(form_key, ())) or form_hint(form_key, base_id),
            }
        )
    return {base: tuple(sorted(rows, key=lambda item: item["id"])) for base, rows in grouped.items()}


def _money_label(price: Any) -> str:
    try:
        value = float(price)
    except (TypeError, ValueError):
        return ""
    if value >= 10000:
        man = value / 10000
        text = str(int(man)) if man.is_integer() else f"{man:g}"
        return f"{text}万金币"
    return f"{int(value)}金币"


def item_name(key: str) -> str:
    return _item_names().get(str(key), str(key))


@lru_cache(maxsize=1)
def _once_item_places() -> dict[str, str]:
    translations = _translations()
    result: dict[str, str] = {}
    for chapter in _chapters():
        for step in chapter.get("steps") or []:
            if str(step.get("kind")) != "find" or not step.get("item"):
                continue
            place = str(step.get("name") or "")
            result.setdefault(str(step["item"]), translations.get(place, place))
    return result


def item_sources(item_key: str) -> str:
    """返回进化道具的商店/路边/精英来源。"""
    if not item_key:
        return ""
    sources: list[str] = []
    shop = _shop_items().get(item_key)
    if shop:
        parts = ["商店"]
        money = _money_label(shop.get("price"))
        if money:
            parts.append(money)
        notes: list[str] = []
        region = shop.get("region")
        if region:
            notes.append(f"需到达{_region_key_name(str(region))}")
        once = shop.get("once")
        if once:
            place = _once_item_places().get(str(once)) or _once_item_places().get(item_key)
            if place:
                notes.append(f"需先在{place}找到")
            else:
                notes.append("需先获得一次")
        text = " ".join(parts)
        if notes:
            text += "（" + "，".join(notes) + "）"
        sources.append(text)

    translations = _translations()
    chapters = _chapters()
    for entry in _load()[0].get("road_item_sources") or []:
        if str(entry.get("key")) != item_key:
            continue
        chapter_index = entry.get("chapter")
        label = "路边"
        if isinstance(chapter_index, int):
            label = f"路边 第{chapter_index + 1}章"
            if 0 <= chapter_index < len(chapters):
                chapter_name = str(chapters[chapter_index].get("name") or "")
                chapter_name = translations.get(chapter_name, chapter_name)
                if chapter_name:
                    label += f"（{chapter_name}）"
        sources.append(label)

    for entry in _load()[0].get("elite_item_sources") or []:
        if str(entry.get("key")) != item_key:
            continue
        zone = int(entry.get("zone") or 0)
        sources.append(_elite_label(zone, entry.get("tier")))

    seen: set[str] = set()
    unique = [source for source in sources if not (source in seen or seen.add(source))]
    return "，".join(unique)


def _drop_locations(drop: dict[str, Any]) -> list[str]:
    translations = _translations()
    locations: list[str] = []
    for item in drop.get("at") or []:
        text = str(item)
        if ":" in text:
            region, place = text.split(":", 1)
            locations.append(f"{_region_key_name(region)} {translations.get(place, place)}")
        else:
            locations.append(translations.get(text, text))
    return locations


def mega_info(base_id: int) -> list[dict[str, Any]]:
    """返回基础形态可用的 Mega 形态、所需石头和野外掉落条件。"""
    forms = _forms()
    gems = _mega_gems()
    drops = _mega_drops()
    result: list[dict[str, Any]] = []
    for form_id, form in forms.items():
        if int(form.get("base") or 0) != base_id or not form.get("mega"):
            continue
        gem = next((str(item.get("key")) for item in gems if int(item.get("mega") or 0) == int(form_id)), "")
        drop = None
        if gem:
            for entry in drops:
                values = entry.get("gem")
                if isinstance(values, list):
                    matched = gem in [str(value) for value in values]
                else:
                    matched = str(values) == gem
                if matched:
                    drop = entry
                    break
        raw = _species().get(str(base_id)) or {}
        stats = [int(value) for value in (form.get("stats") or raw.get("s") or [0] * 6)][:6]
        while len(stats) < 6:
            stats.append(0)
        types = [str(item) for item in form.get("types") or raw.get("t") or []]
        gem_name = item_name(gem) if gem else ""
        info: dict[str, Any] = {
            "id": int(form_id),
            "name": str(form["name"]),
            "gem": gem,
            "gem_name": gem_name,
            "types": types,
            "type_names": [type_name(item) for item in types],
            "stat_values": stats,
            "total": sum(stats),
            "condition": f"Mega石：{gem_name}" if gem_name else "Mega团体战获取",
        }
        if drop:
            family_ids = drop.get("fam") or []
            family = f"{species_name(int(family_ids[0]))}家族" if family_ids else ""
            try:
                rate = f"{float(drop.get('rate')) * 100:g}%"
            except (TypeError, ValueError):
                rate = ""
            info.update(
                {
                    "family": family,
                    "locations": _drop_locations(drop),
                    "when": WEATHER_NAMES.get(str(drop.get("when")), "") if drop.get("when") else "",
                    "rate": rate,
                }
            )
        result.append(info)
    result.sort(key=lambda item: item["id"])
    return result


def group_capture_locations(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把同一地区、同一章节的捕捉地合并成一行。"""
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    order: list[tuple[str, str]] = []
    for row in rows:
        region = str(row.get("region") or "特殊")
        chapter = str(row.get("chapter") or "—")
        key = (region, chapter)
        if key not in groups:
            groups[key] = {
                **row,
                "places": [str(row.get("place") or "")],
                "conditions": list(row.get("conditions") or []),
                "chances": dict(row.get("chances") or {}),
                "methods": list(row.get("methods") or []),
            }
            order.append(key)
            continue
        group = groups[key]
        place = str(row.get("place") or "")
        if place and place not in group["places"]:
            group["places"].append(place)
        for condition in row.get("conditions") or []:
            if condition not in group["conditions"]:
                group["conditions"].append(condition)
        for condition, percent in (row.get("chances") or {}).items():
            group["chances"][condition] = max(group["chances"].get(condition, 0.0), percent)
        for method in row.get("methods") or []:
            if method not in group["methods"]:
                group["methods"].append(method)
        if row.get("min_level") is not None:
            if group.get("min_level") is None or row["min_level"] < group["min_level"]:
                group["min_level"] = row["min_level"]
            if group.get("max_level") is None or row["max_level"] > group["max_level"]:
                group["max_level"] = row["max_level"]
        group["order"] = min(int(group.get("order") or 0), int(row.get("order") or 0))

    result: list[dict[str, Any]] = []
    for key in order:
        group = groups[key]
        group["place"] = "、".join(group["places"])
        group["conditions"] = sorted(group["conditions"], key=_condition_sort)
        result.append(group)
    result.sort(key=lambda item: (item.get("min_level") is None, item.get("order", 0)))
    return result


_FOSSIL_NAMES = {
    "helix-fossil": "螺旋化石",
    "dome-fossil": "贝壳化石",
    "old-amber": "秘密琥珀",
    "root-fossil": "根状化石",
    "claw-fossil": "爪子化石",
    "skull-fossil": "头盖化石",
    "armor-fossil": "盾甲化石",
    "cover-fossil": "背盖化石",
    "plume-fossil": "羽毛化石",
    "soul": "灵魂",
    "axew-fang": "牙牙之牙",
}
_SPECIAL_ITEM_NAMES = {"silph-scope": "西尔佛检视镜"}


def _special_item_name(key: str) -> str:
    key = str(key or "")
    return _FOSSIL_NAMES.get(key) or _SPECIAL_ITEM_NAMES.get(key) or item_name(key)


def _special_row(
    chapter: dict[str, Any],
    chapter_name: str,
    step: dict[str, Any],
    condition: str,
    method: str,
    level: Any,
    order: int,
) -> dict[str, Any] | None:
    translations = _translations()
    raw_place = str(step.get("name") or "")
    place = translations.get(raw_place, raw_place)
    if not place:
        return None
    badge = ""
    for other in chapter.get("steps") or []:
        if str(other.get("kind")) == "gym" and other.get("badge"):
            badge = _badge_label(other.get("badge"))
            break
    try:
        numeric_level = int(level) if level is not None else None
    except (TypeError, ValueError):
        numeric_level = None
    return {
        "place": place,
        "region": _region_key_name(str(chapter.get("reg") or "kanto")),
        "chapter": chapter_name,
        "chapter_index": int(chapter.get("index") or 0),
        "badge": badge,
        "conditions": [condition],
        "chances": {},
        "min_level": numeric_level,
        "max_level": numeric_level,
        "methods": [method],
        "order": order,
    }


@lru_cache(maxsize=1)
def _special_sources() -> dict[int, list[dict[str, Any]]]:
    """剧情赠送、固定遭遇、交换复活、蛋等非野外获得方式。"""
    translations = _translations()
    result: dict[int, list[dict[str, Any]]] = {}

    def add(species_id: Any, row: dict[str, Any] | None) -> None:
        if row is None:
            return
        try:
            key = int(species_id)
        except (TypeError, ValueError):
            return
        if str(key) not in _species() and str(key) not in _forms():
            return
        result.setdefault(key, []).append(row)

    for chapter in _chapters():
        chapter_name = translations.get(str(chapter.get("name") or ""), str(chapter.get("name") or ""))
        base_order = int(chapter.get("index") or 0) * 100
        for step_index, step in enumerate(chapter.get("steps") or []):
            kind = str(step.get("kind") or "")
            order = base_order + step_index
            if kind == "gift":
                gift = step.get("gift") or {}
                choices = gift.get("choices") or []
                level = gift.get("level")
                if choices:
                    text = "剧情赠送"
                    if len(choices) > 1:
                        text += "（多选一）"
                    if level is not None:
                        text += f"，Lv.{level}"
                    for sid in choices:
                        add(sid, _special_row(chapter, chapter_name, step, text, "赠送", level, order))
                for starter, value in (step.get("byStarter") or {}).items():
                    if not isinstance(value, dict):
                        continue
                    sub = value.get("gift") or {}
                    sub_level = sub.get("level")
                    text = "根据初始宝可梦赠送"
                    if sub_level is not None:
                        text += f"，Lv.{sub_level}"
                    for sid in sub.get("choices") or []:
                        add(sid, _special_row(chapter, chapter_name, step, text, "赠送", sub_level, order))
            elif kind == "static":
                level = step.get("level")
                extras: list[str] = []
                if level is not None:
                    extras.append(f"Lv.{level}")
                if step.get("weather"):
                    extras.append(WEATHER_NAMES.get(str(step["weather"]), str(step["weather"])))
                for key_name, label in (("night", "夜晚"), ("day", "白天")):
                    if step.get(key_name):
                        extras.append(label)
                skies = step.get("skies") or []
                if skies:
                    extras.append("/".join(WEATHER_NAMES.get(str(item), str(item)) for item in skies))
                if step.get("needN") and step.get("needs"):
                    extras.append(f"需先收集{step['needN']}个{_special_item_name(str(step['needs']))}")
                condition = "固定遭遇" + ("，" + "，".join(extras) if extras else "")
                species_id = step.get("id")
                if isinstance(species_id, (int, float)):
                    add(species_id, _special_row(chapter, chapter_name, step, condition, "固定", level, order))
                reward = step.get("reward") or {}
                for sid in reward.get("choices") or []:
                    text = "剧情赠送"
                    if reward.get("level") is not None:
                        text += f"，Lv.{reward['level']}"
                    add(sid, _special_row(chapter, chapter_name, step, text, "赠送", reward.get("level"), order))
            elif kind == "trade":
                level = step.get("level")
                for pair in step.get("offers") or []:
                    if not isinstance(pair, list) or len(pair) < 2:
                        continue
                    item, species_id = pair[0], pair[1]
                    text = f"用{_special_item_name(str(item))}交换/复活"
                    if level is not None:
                        text += f"，Lv.{level}"
                    add(species_id, _special_row(chapter, chapter_name, step, text, "交换", level, order))
            elif kind == "egg":
                ids = step.get("id")
                if not isinstance(ids, list):
                    ids = [ids]
                for species_id in ids:
                    add(species_id, _special_row(chapter, chapter_name, step, "获得蛋后孵化", "蛋", None, order))
            elif kind == "route":
                for key in step.get("loot") or {}:
                    key_text = str(key)
                    if key_text.startswith("egg:"):
                        species_id = key_text.split(":", 1)[1]
                        add(
                            species_id,
                            _special_row(chapter, chapter_name, step, "在区域中找到蛋后孵化", "蛋", None, order),
                        )

    def add_manual(
        species_id: int,
        region: str,
        chapter: str,
        place: str,
        condition: str,
        level: int | None = None,
        badge: str = "",
        order: int = 90000,
        method: str = "特殊",
    ) -> None:
        add(
            species_id,
            {
                "place": place,
                "region": region,
                "chapter": chapter,
                "chapter_index": 0,
                "badge": badge,
                "conditions": [condition],
                "chances": {},
                "min_level": level,
                "max_level": level,
                "methods": [method],
                "order": order,
            },
        )

    # 游戏城代币兑换
    chapters = _chapters()
    for casino in _casinos():
        region_key = str((casino.get("regions") or ["kanto"])[0])
        region_name = _region_key_name(region_key)
        city_raw = str(casino.get("city") or "")
        city = translations.get(city_raw, city_raw)
        matched_chapter = None
        for chapter in chapters:
            if str(chapter.get("reg") or "kanto") != region_key:
                continue
            if any(
                str(step.get("kind")) == "heal" and str(step.get("name")) == city_raw
                for step in chapter.get("steps") or []
            ):
                matched_chapter = chapter
                break
        if matched_chapter is None:
            after = str(casino.get("after") or "")
            for chapter in chapters:
                if str(chapter.get("reg") or "kanto") != region_key:
                    continue
                if any(
                    str(step.get("kind")) == "gym" and str(step.get("badge")) == after
                    for step in chapter.get("steps") or []
                ):
                    matched_chapter = chapter
                    break
        chapter_name = city
        badge_name = ""
        base_order = 80000
        if matched_chapter is not None:
            chapter_name = translations.get(
                str(matched_chapter.get("name") or ""), str(matched_chapter.get("name") or "")
            )
            base_order = int(matched_chapter.get("index") or 0) * 100 + 95
            for step in matched_chapter.get("steps") or []:
                if str(step.get("kind")) == "gym" and step.get("badge"):
                    badge_name = _badge_label(step.get("badge"))
                    break
        for prize_index, prize in enumerate(casino.get("prizes") or []):
            try:
                species_id = int(prize.get("id"))
            except (TypeError, ValueError):
                continue
            level = prize.get("level")
            price = prize.get("price")
            condition = "游戏城代币兑换"
            if level is not None:
                condition += f"，Lv.{level}"
            if price is not None:
                condition += f"（{price} 代币）"
            add_manual(
                species_id,
                region_name,
                chapter_name,
                city,
                condition,
                int(level) if level is not None else None,
                badge_name,
                base_order + prize_index,
                "兑换",
            )

    # 培育屋生蛋：宝宝宝可梦与霏欧纳
    baby_ids = (172, 173, 174, 175, 236, 238, 239, 240, 298, 360, 406, 433, 438, 439, 440, 446)
    evolutions = _evolutions()
    for species_id in baby_ids:
        entries = evolutions.get(str(species_id)) or []
        if not entries:
            continue
        target = entries[0].get("to")
        target_name = species_name(int(target)) if isinstance(target, (int, float)) else ""
        if not target_name:
            continue
        region_name = ""
        for name, start, end in REGION_DEX_RANGES:
            if start <= species_id <= end:
                region_name = name
                break
        add_manual(
            species_id,
            region_name or "特殊",
            "培育屋",
            "培育屋",
            f"由{target_name}家族生蛋孵化",
            None,
            "",
            70000 + species_id,
            "蛋",
        )
    add_manual(489, "神奥", "培育屋", "培育屋", "由玛纳霏或霏欧纳生蛋孵化", None, "", 71000, "蛋")

    # 神奥蜂蜜树
    for species_id in (412, 415, 420, 265, 190, 214, 446):
        add_manual(
            species_id,
            "神奥",
            "蜂蜜树",
            "神奥蜂蜜树",
            "涂蜂蜜后每天随机区域出现（约15%）",
            None,
            "",
            72000 + species_id,
            "树果",
        )

    # 丑丑鱼特殊钓点
    add_manual(
        349,
        "丰缘",
        "羽毛徽章",
        "119号道路等水域",
        "特殊钓点钓鱼（低概率）",
        20,
        _badge_label("Plume"),
        73000,
        "钓鱼",
    )

    # 阿尔宙斯世界 Boss
    add_manual(
        493,
        "神奥",
        "世界Boss",
        "世界Boss战",
        "通关后每周五开放，击败后可捕获（每期1只）",
        100,
        "",
        74000,
        "Boss",
    )

    # 卡洛斯传说宝可梦
    add_manual(716, "卡洛斯", "闪焰队", "闪焰队基地", "通关卡洛斯联盟，孵化50个蛋，白天", 100, "卡洛斯冠军", 75001)
    add_manual(
        717,
        "卡洛斯",
        "闪焰队",
        "闪焰队基地",
        "通关卡洛斯联盟，累计击倒30000只宝可梦，夜晚",
        100,
        "卡洛斯冠军",
        75002,
    )
    add_manual(
        718,
        "卡洛斯",
        "打败联盟后",
        "终结洞窟",
        "拥有哲尔尼亚斯和伊裴尔塔尔，收集100个基格尔德细胞",
        100,
        "卡洛斯冠军",
        75003,
    )
    add_manual(719, "卡洛斯", "战斗徽章", "镜穴", "拥有小碎钻", 100, _badge_label("Lutte"), 75004)
    add_manual(720, "卡洛斯", "打败联盟后", "奇楠市", "完成图鉴条件", 100, "卡洛斯冠军", 75005)
    add_manual(
        721, "卡洛斯", "超能徽章", "17号道路", "队伍需带火/水属性，下雪天", 100, _badge_label("Psychisme"), 75006
    )
    return result


def _form_wild_fallback(form_id: int, base_id: int) -> bool:
    """普通野外形态可以沿用基础形态的捕捉地；道具/生蛋/特殊地点形态不行。"""
    form = _forms().get(str(form_id)) or {}
    if form.get("plate") or base_id in (172, 720):
        return False
    return not bool(_form_zone_conditions().get(form_id))


def capture_locations(species_id: int, form_id: int | None = None) -> list[dict[str, Any]]:
    """返回野生捕捉地、固定神兽地点、漫游信息和天气/时间条件。

    form_id 用于形态查询：优先展示该形态自己的野外/特殊地点数据。
    """
    rows = [dict(item) for item in _capture_index().get(form_id if form_id is not None else species_id, [])]
    if form_id is not None and not rows and _form_wild_fallback(form_id, species_id):
        rows = [dict(item) for item in _capture_index().get(species_id, [])]
    if not rows:
        rows = [dict(item) for item in _special_sources().get(species_id, [])]
    forms = _forms()

    for zone in _special_zones():
        try:
            zone_id = int(zone.get("id"))
        except (TypeError, ValueError):
            continue
        form = forms.get(str(zone_id))
        if form:
            if form_id is None or zone_id != form_id:
                continue
            base_id = int(form["base"])
        else:
            if form_id is not None:
                continue
            base_id = zone_id
        if base_id != species_id:
            continue
        level = zone.get("level")
        conditions: list[str] = [f"定点 Lv{level}" if level else "定点"]
        condition_text = _condition_text(zone.get("condition"))
        if condition_text:
            conditions.append(condition_text)
        rows.append(
            {
                "place": str(zone.get("zone") or "特殊地点"),
                "region": _region_key_name(str(zone.get("region") or "")),
                "chapter": _badge_label(zone.get("badge")) or "特殊",
                "chapter_index": None,
                "badge": "",
                "conditions": conditions,
                "min_level": level,
                "max_level": level,
                "methods": ["定点"],
                "order": -1000,
            }
        )

    translations = _translations()
    for group in _roaming_groups():
        ids = [int(item) for item in group.get("ids") or []]
        if species_id not in ids:
            continue
        regions = group.get("regions") or []
        unlock = str(group.get("unlock") or "")
        rows.append(
            {
                "place": "漫游",
                "region": _region_key_name(str(regions[0])) if regions else "特殊",
                "chapter": translations.get(unlock, unlock) or "特殊",
                "chapter_index": None,
                "badge": "",
                "conditions": ["漫游神兽"],
                "min_level": None,
                "max_level": None,
                "methods": [],
                "order": -999,
            }
        )

    rows.sort(key=lambda item: (item.get("min_level") is None, item.get("order", 0)))
    return rows


@lru_cache(maxsize=1)
def _stat_rankings() -> tuple[dict[tuple[str, int], int], int]:
    entries: list[tuple[int, tuple[str, int]]] = []
    for species_id, raw in _species().items():
        values = [int(value) for value in raw.get("s") or []]
        entries.append((sum(values), ("base", int(species_id))))
    for form_id, form in _forms().items():
        values = form.get("stats")
        if not values:
            base = _species().get(str(form.get("base"))) or {}
            values = base.get("s") or []
        entries.append((sum(int(value) for value in values), ("form", int(form_id))))
    entries.sort(key=lambda item: (-item[0], item[1]))
    return {key: index + 1 for index, (_total, key) in enumerate(entries)}, len(entries)


def _rarity(raw: dict[str, Any]) -> str:
    if raw.get("g"):
        return "传说"
    if raw.get("m"):
        return "幻兽"
    capture_rate = raw.get("cr")
    if isinstance(capture_rate, (int, float)):
        if capture_rate <= 45:
            return "稀有"
        if capture_rate <= 120:
            return "少见"
    return "常见"


@lru_cache(maxsize=1)
def stat_leaderboard() -> tuple[dict[str, Any], ...]:
    """按种族值总和排序；包含 Mega 和有独立种族值的形态，跳过纯外观形态。"""
    species = _species()
    rows: list[dict[str, Any]] = []
    for species_id, raw in species.items():
        stats = [int(value) for value in (raw.get("s") or [0] * 6)][:6]
        while len(stats) < 6:
            stats.append(0)
        types = [str(item) for item in raw.get("t") or []]
        rows.append(
            {
                "id": int(species_id),
                "name": species_name(int(species_id)),
                "types": types,
                "type_names": [type_name(item) for item in types],
                "stat_values": stats,
                "total": sum(stats),
                "is_form": False,
                "mega": False,
            }
        )
    for form_id, form in _forms().items():
        try:
            base_id = int(form.get("base") or 0)
            form_key = int(form_id)
        except (TypeError, ValueError):
            continue
        raw = species.get(str(base_id)) or {}
        base_stats = [int(value) for value in (raw.get("s") or [0] * 6)][:6]
        while len(base_stats) < 6:
            base_stats.append(0)
        form_stats = form.get("stats")
        stats = [int(value) for value in form_stats][:6] if form_stats else list(base_stats)
        while len(stats) < 6:
            stats.append(0)
        if not form.get("mega") and stats == base_stats:
            continue
        types = [str(item) for item in form.get("types") or raw.get("t") or []]
        rows.append(
            {
                "id": form_key,
                "name": _display_form_name(species_name(base_id), str(form.get("name") or "")),
                "types": types,
                "type_names": [type_name(item) for item in types],
                "stat_values": stats,
                "total": sum(stats),
                "is_form": True,
                "mega": bool(form.get("mega")),
            }
        )
    rows.sort(key=lambda item: (-item["total"], item["id"]))
    return tuple(rows)


def _catch_probability(raw: dict[str, Any]) -> float:
    """无加成基础捕捉概率：传说/幻兽 3/255，其余 捕获率*0.6/255，上限 60%。"""
    if raw.get("g") or raw.get("m"):
        rate = 3.0
    else:
        try:
            rate = float(raw.get("cr") or 0) * 0.6
        except (TypeError, ValueError):
            rate = 0.0
    return min(0.6, rate / 255)


def _evolution_source(species_id: int) -> str:
    reverse = _reverse_evolutions().get(species_id) or []
    parts: list[str] = []
    for from_id, entry in reverse:
        pre_name = species_name(int(from_id))
        condition = _condition_label(entry)
        text = f"由{pre_name}进化" + (f"（{condition}）" if condition else "")
        if text not in parts:
            parts.append(text)
    return "，".join(parts[:2])


def _variants_for(base_id: int, species_id: int) -> list[dict[str, Any]]:
    """基础形态 + 其他形态的竖排对比数据；没有其他形态时返回空列表。"""
    form_rows = _non_mega_forms_by_base().get(base_id, ())
    if not form_rows:
        return []
    raw = _species().get(str(base_id)) or {}
    stats = [int(value) for value in raw.get("s") or [0] * 6][:6]
    while len(stats) < 6:
        stats.append(0)
    types = [str(item) for item in raw.get("t") or []]
    base_name = species_name(base_id)
    variants: list[dict[str, Any]] = [
        {
            "id": base_id,
            "name": base_name,
            "types": types,
            "type_names": [type_name(item) for item in types],
            "stat_values": stats,
            "total": sum(stats),
            "condition": "，".join(_form_zone_conditions().get(base_id, ())),
            "current": species_id == base_id,
        }
    ]
    for row in form_rows:
        item = dict(row)
        item["current"] = int(row["id"]) == species_id
        variants.append(item)
    return variants


def species_info(species_id: int, shiny: bool = False) -> dict[str, Any]:
    """组装图鉴卡片需要的全部信息；形态使用基础种族的图鉴/进化/捕捉数据。"""
    form = _forms().get(str(species_id))
    base_id = int(form["base"]) if form else species_id
    raw = _species()[str(base_id)]
    entry = _name_map().get(str(base_id)) or []
    base_name = str(entry[0]) if entry else species_name(base_id)
    name = str(form["name"]) if form else base_name
    genus = str(entry[1]) if len(entry) > 1 else ""
    flavor = str(entry[2]) if len(entry) > 2 else ""
    types = [str(item) for item in (form.get("types") if form else raw.get("t")) or []]
    stats = form.get("stats") if form else raw.get("s")
    if not stats:
        stats = raw.get("s")
    stats = [int(value) for value in (stats or [0] * 6)][:6]
    while len(stats) < 6:
        stats.append(0)
    height = form.get("h") if form and form.get("h") is not None else raw.get("h")
    weight = form.get("w") if form and form.get("w") is not None else raw.get("w")
    rank_key = ("form", species_id) if form else ("base", species_id)
    ranks, rank_count = _stat_rankings()
    return {
        "id": species_id,
        "dex_id": base_id,
        "dex_suffix": form_suffix(species_id) if form else "",
        "dex_label": (
            f"{base_id:04d}-{form_suffix(species_id)}" if form and form_suffix(species_id) else f"{base_id:04d}"
        ),
        "sprite_id": species_id,
        "name": name,
        "display_name": _display_form_name(base_name, name) if form else name,
        "base_name": base_name,
        "genus": genus,
        "flavor": flavor,
        "types": types,
        "type_names": [type_name(item) for item in types],
        "stats": list(zip(STAT_LABELS, stats, strict=True)),
        "stat_values": stats,
        "total": sum(stats),
        "height": height,
        "weight": weight,
        "capture_rate": raw.get("cr"),
        "catch_probability": _catch_probability(raw),
        "catch_probability_text": f"{_catch_probability(raw) * 100:.1f}%",
        "rarity": _rarity(raw),
        "stat_rank": ranks.get(rank_key),
        "stat_total_count": rank_count,
        "legendary": bool(raw.get("g")),
        "mythical": bool(raw.get("m")),
        "is_form": bool(form),
        "form_mega": bool(form and form.get("mega")),
        "shiny": shiny,
        "evolution": evolution_chain(base_id),
        "defense": defensive_matchups(types),
        "offense": offensive_matchups(types),
        "capture": group_capture_locations(capture_locations(base_id, species_id if form else None)),
        "form_hint": form_hint(species_id, base_id) if form else "",
        "evolution_source": _evolution_source(species_id) if not form else "",
        "variants": _variants_for(base_id, species_id),
        "build": data_build(),
    }
