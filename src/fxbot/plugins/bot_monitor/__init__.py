"""Bot 监控：掉线与假在线共用一套判据，连续失败后提醒超级用户。"""

from __future__ import annotations

import re

from . import monitor
from ...core import HandlerContext
from .monitor import INTERVAL_SECONDS, run_tick
from ...core.plugin import PluginMetadata, on_regex, scheduled

__plugin_meta__ = PluginMetadata(
    name="Bot 监控",
    description=(
        "每 5 分钟同时判定掉线与假在线，连续 3 次失败后私聊提醒超级用户，并给出账号对应的容器名。"
        "可用 #关闭检测<Bot号> 临时关闭某个 Bot 的掉线提醒，重新上线后自动恢复检测。"
    ),
    usage=(
        "无需配置；检测间隔、失败阈值与提醒节流均为固定值。\n"
        "#关闭检测<Bot号>：关闭该 Bot 的掉线提醒（如 #关闭检测102445077），重新上线后自动恢复"
    ),
)


@scheduled(interval=INTERVAL_SECONDS, run_on_start=True, name="bots")
async def watch_bots(context) -> None:
    await run_tick(context.app_services, context.state)


close_monitor_matcher = on_regex(
    r"^(?:#|＃|/)关闭检测\s*(\S+)$",
    name="disable_monitor",
    display_name="关闭Bot掉线检测",
    level="superuser",
    flags=re.I,
)


@close_monitor_matcher.handle()
async def disable_monitor(context: HandlerContext) -> None:
    target = context.match.group(1).strip()
    if monitor.disabled_store.add(target):
        await context.finish(f"已关闭 {target} 的掉线检测提醒，检测到它重新上线后会自动恢复检测。")
    await context.finish(f"{target} 的掉线检测已经处于关闭状态。")
