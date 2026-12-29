"""Bot 监控：掉线与假在线共用一套判据，连续失败后只提醒。"""

from __future__ import annotations

import time
import asyncio
from typing import Any
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from loguru import logger

from ...core import Message, SessionTarget
from .liveness import discover_containers
from ...core.errors import BotOffline, ActionFailed
from ...utils.paths import data_dir
from ...utils.json_file import read_json, write_json

INTERVAL_SECONDS = 300.0
"""掉线快照与假在线探活共用的检测间隔。"""

FAIL_THRESHOLD = 3
"""连续失败达到该次数才处置，中间任意一次成功即清零。"""

PROBE_TIMEOUT = 10.0
"""在线快照 get_status 的响应超时。"""

DEEP_PROBE_TIMEOUT = 20.0
"""深探活 get_cookies 的单次超时；首次冷缓存实测十余秒。"""

DEEP_PROBE_ACTION = "get_cookies"
"""需要 QQ 会话真实往返的只读动作，用于识别“连接还在但收不到消息”的假在线。"""

DEEP_PROBE_PARAMS = {"domain": "qun.qq.com"}
"""get_cookies 必填参数；缺省会收到 retcode=1400 的 schema 校验失败。"""

_DEEP_PROBE_FATAL = (asyncio.TimeoutError, BotOffline, ConnectionError, OSError)
"""只有拿不到响应（超时/断连）才判会话卡死；协议端明确报错说明连接是活的。"""

ACTION_COOLDOWN_SECONDS = 900.0
"""同一 Bot 两次处置之间的最小间隔。"""

SHANGHAI = ZoneInfo("Asia/Shanghai")
_HEX = set("0123456789abcdefABCDEF")
_DELIVERY_ERRORS = (ActionFailed, ConnectionError, TimeoutError, OSError, ValueError)


def _key(bot: Any) -> str:
    return f"{bot.platform}:{bot.bot_id}"


class DisabledStore:
    """持久化被临时关闭掉线检测的目标；匹配完整 key 或 bot_id 后缀。"""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        if self._path is not None:
            return self._path
        return data_dir("bot_monitor") / "disabled.json"

    def load(self) -> list[str]:
        try:
            value = read_json(self.path, list)
        except (OSError, ValueError):
            logger.opt(exception=True).warning("[BotMonitor] 关闭检测状态读取失败")
            return []
        if not isinstance(value, list):
            return []
        result: list[str] = []
        for item in value:
            text = item.strip() if isinstance(item, str) else ""
            if text and text not in result:
                result.append(text)
        return result

    def _save(self, targets: list[str]) -> None:
        write_json(self.path, targets)

    def add(self, target: str) -> bool:
        targets = self.load()
        if target in targets:
            return False
        targets.append(target)
        self._save(targets)
        return True

    def discard(self, target: str) -> bool:
        targets = self.load()
        remaining = [item for item in targets if item != target]
        if len(remaining) == len(targets):
            return False
        self._save(remaining)
        return True


def _disabled_match(targets: list[str], key: str) -> str | None:
    for target in targets:
        if key == target or key.endswith(":" + target):
            return target
    return None


disabled_store = DisabledStore()


def _duration(seconds: float) -> str:
    total = max(1, int(seconds))
    if total < 60:
        return f"{total} 秒"
    minutes = total // 60
    if minutes < 60:
        return f"{minutes} 分钟"
    hours, rest = divmod(minutes, 60)
    return f"{hours} 小时 {rest} 分钟" if rest else f"{hours} 小时"


def _clock(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, SHANGHAI).strftime("%m-%d %H:%M")


def _candidates(bots: tuple[Any, ...], entry: str) -> list[Any]:
    """按身份形态选平台：纯数字走 OneBot，32 位十六进制走 QQ 官方。"""
    if entry.isdigit() and len(entry) <= 12:
        return [bot for bot in bots if bot.platform.startswith("onebot")]
    if len(entry) == 32 and set(entry) <= _HEX:
        return [bot for bot in bots if bot.platform == "qq"]
    return []


async def _notify(services: Any, bots: tuple[Any, ...], text: str) -> bool:
    """只用一个 Bot 发一条提醒，首个投递成功即停。"""
    system = services.configuration.get_system().get("system") or {}
    entries = [str(item).strip() for item in system.get("superusers") or [] if str(item).strip()]
    for entry in entries:
        for bot in _candidates(bots, entry):
            target = SessionTarget(bot.platform, bot.bot_id, "private", entry)
            try:
                await bot.send(target, Message.text(text))
            except _DELIVERY_ERRORS:
                continue
            return True
    logger.warning("[BotMonitor] 提醒未能投递，下一轮重试: {}", text.splitlines()[-1])
    return False


def _supports_probe(bot: Any) -> bool:
    """只有 OneBot 连接能主动探活；其它平台只看在线快照。"""
    return str(getattr(bot, "platform", "")).startswith("onebot")


async def _probe(bot: Any) -> bool:
    """在线快照 + 真探活：get_status 看 online/good，再用 get_cookies 走一次服务端往返。

    get_login_info/get_status 都由协议端本地缓存应答，QQ 收包通道卡死时照样成功，
    所以深探活必须用真正需要会话往返的只读动作；首次调用可能冷缓存超时，同轮重试一次。
    协议端明确回错（retcode、参数校验、不支持该动作）说明连接本身是活的，只退回快照判定，
    只有拿不到响应才算卡死，避免把配置问题误判成掉线去提醒。
    """
    try:
        status = await bot.call("get_status", timeout=PROBE_TIMEOUT)
    except Exception as error:
        logger.debug("[BotMonitor] {} 在线快照失败: {}", _key(bot), error)
        return False
    if isinstance(status, dict) and (status.get("online") is False or status.get("good") is False):
        logger.debug("[BotMonitor] {} 自报离线: {}", _key(bot), status)
        return False
    for _ in range(2):
        try:
            await bot.call(DEEP_PROBE_ACTION, timeout=DEEP_PROBE_TIMEOUT, **DEEP_PROBE_PARAMS)
        except _DEEP_PROBE_FATAL as error:
            logger.debug("[BotMonitor] {} 深探活无响应: {}", _key(bot), error)
            continue
        except Exception as error:
            logger.debug("[BotMonitor] {} 深探活未取得结论，退回快照判定: {}", _key(bot), error)
            return True
        return True
    return False


def _allows_action(state: dict[str, Any], key: str, moment: float) -> bool:
    """提醒受冷却约束，避免网络抖动时反复打扰。"""
    history = [item for item in state.setdefault("actions", {}).get(key, []) if moment - item < ACTION_COOLDOWN_SECONDS]
    state["actions"][key] = history
    return not history


async def _act(services: Any, state: dict[str, Any], key: str, bot: Any, moment: float) -> None:
    """连续失败后只提醒，不自动重启；能定位到容器时在提醒里给出容器名，方便人工处理。"""
    bots = tuple(services.application.bots)
    bot_id = str(bot.bot_id) if bot is not None else key.split(":", 1)[-1]
    containers = await discover_containers(state, moment)
    name = containers.get(bot_id)
    text = "\n".join(
        [
            "【Bot 异常】",
            key,
            f"连续 {FAIL_THRESHOLD} 次检测失败",
            f"对应容器 {name}，请人工检查或重启" if name is not None else "未找到对应容器，请人工检查",
        ]
    )
    state["actions"][key].append(moment)
    if await _notify(services, bots, text):
        state.setdefault("alerted", set()).add(key)


async def run_tick(
    services: Any,
    state: dict[str, Any],
    *,
    now: float | None = None,
    disabled: DisabledStore | None = None,
) -> None:
    """一轮同时判定掉线与假在线：连续失败达到阈值后按节流处置。"""
    moment = time.monotonic() if now is None else now
    store = disabled if disabled is not None else disabled_store
    disabled_targets = store.load()
    current = {_key(bot): bot for bot in services.application.bots}
    known: set[str] = state.setdefault("known", set())
    known.update(current)
    fails: dict[str, int] = state.setdefault("fails", {})
    alerted: set[str] = state.setdefault("alerted", set())

    for key in sorted(known):
        bot = current.get(key)
        healthy = bot is not None and (not _supports_probe(bot) or await _probe(bot))
        matched = _disabled_match(disabled_targets, key)
        if healthy:
            fails[key] = 0
            if matched is not None and store.discard(matched):
                disabled_targets = [item for item in disabled_targets if item != matched]
                alerted.discard(key)
                logger.info("[BotMonitor] {} 已重新上线，清除关闭检测状态", key)
            continue
        if matched is not None:
            fails[key] = 0
            continue
        fails[key] = fails.get(key, 0) + 1

    for key in sorted(alerted & {item for item, count in fails.items() if count == 0} & set(current)):
        if _disabled_match(disabled_targets, key) is not None:
            continue
        alerted.discard(key)
        logger.info("[BotMonitor] {} 已恢复", key)
        await _notify(services, tuple(services.application.bots), f"【Bot 恢复】{key} 已恢复响应")

    for key in sorted(known):
        if fails.get(key, 0) < FAIL_THRESHOLD:
            continue
        if not _allows_action(state, key, moment):
            logger.warning("[BotMonitor] {} 连续失败，但处于冷却期", key)
            continue
        await _act(services, state, key, current.get(key), moment)
        fails[key] = 0
