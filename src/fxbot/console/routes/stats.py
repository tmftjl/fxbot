"""控制台统计：旧发送趋势、模型用量与新的统计查询接口。"""

from __future__ import annotations

import asyncio
from fastapi import Query, Depends, Request, APIRouter, HTTPException

from ..auth import bearer_auth
from ...utils.tz import today_str
from ..dependencies import runtime_for
from ...runtime.stats_service import (
    StatsQueryError,
    StatsCursorError,
    parse_query,
    service_from_app,
)

router = APIRouter(prefix="/stats", tags=["fxbot-stats"], dependencies=[Depends(bearer_auth)])


@router.get("/dashboard/{section:path}")
async def dashboard_data(request: Request, section: str, bot_id: str = "all", date: str = "", days: int = 60,
                         end_date: str = ""):
    """gsuid 消息看板专用数据；不读取旧控制台缓存，也不返回演示数据。"""
    from ...runtime.dashboard import query_dashboard, bot_key

    sections = {"metrics": "metrics", "commands": "commands", "users-groups": "users",
                "daily/commands": "daily", "daily/group-triggers": "group",
                "daily/personal-triggers": "personal", "daily/command-counts": "counts", "bots": "bots"}
    if section not in sections:
        raise HTTPException(404, "看板接口不存在")
    store = service_from_app(request.app).store
    try:
        result = await asyncio.to_thread(query_dashboard, store, sections[section], bot_id, date, days,
                                        runtime_for(request).application.router.command_routes(), end_date)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    if section == "bots":
        known = {item["id"] for item in result}
        for bot in runtime_for(request).application.bots:
            key = bot_key(bot.platform, bot.bot_id)
            if key not in known:
                result.append({"id": key, "name": f"{bot.bot_id} · {bot.platform}"})
        return result
    if section.startswith("daily/") and section != "daily/command-counts":
        metadata = runtime_for(request).application.command_metadata
        labels = {f"{plugin}:{command}": name for plugin, commands in metadata.items() for command, name in commands.items()}
        # 路由稳定 ID 保持统计身份，展示名作为额外信息由页面简化。
        if section == "daily/commands":
            merged: dict[str, int] = {}
            for item in result:
                name = labels.get(item["command"], item["command"])
                merged[name] = merged.get(name, 0) + item["count"]
            result = [{"command": name, "count": count} for name, count in merged.items()]
        else:
            for index, item in enumerate(result):
                translated = {}
                for key, value in item.items():
                    if key in {"group", "user"}:
                        translated[key] = value
                    else:
                        label = labels.get(key, key)
                        translated[label] = translated.get(label, 0) + value
                result[index] = translated
    return result


def _query(
    from_day: str,
    to_day: str,
    *,
    platform: str = "",
    bot_id: str = "",
    kind: str = "",
    target_id: str = "",
) -> dict[str, str]:
    """把路由参数转换成经过校验的统计查询。"""
    try:
        return parse_query(
            from_day,
            to_day,
            platform=platform,
            bot_id=bot_id,
            kind=kind,
            target_id=target_id,
        )
    except StatsQueryError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/today")
async def get_today_stats(request: Request) -> dict[str, object]:
    """返回北京时间今天的发送统计，按 Bot 分组。"""
    return await runtime_for(request).message_stats.today()


@router.get("/history")
async def get_history_stats(request: Request, days: int = 14) -> dict[str, object]:
    """返回最近 N 天的发送趋势，日期按北京时间。"""
    return await runtime_for(request).message_stats.history(days)


@router.get("/model_usage")
async def get_model_usage(request: Request, hours: int = 24) -> dict[str, object]:
    """返回最近 N 小时的模型调用汇总（新 model_usage 明细口径）。"""
    return await service_from_app(request.app).model_usage(int(hours))


@router.get("/overview")
async def get_stats_overview(
    request: Request,
    from_day: str = Query(alias="from"),
    to_day: str = Query(alias="to"),
    platform: str = "",
    bot_id: str = "",
    kind: str = "",
    target_id: str = "",
) -> dict[str, object]:
    """返回范围内收发、活跃群/用户、错误和 AI 调用汇总。"""
    query = _query(from_day, to_day, platform=platform, bot_id=bot_id, kind=kind, target_id=target_id)
    return await service_from_app(request.app).overview(query)


@router.get("/dashboard")
async def get_stats_dashboard(
    request: Request,
    day: str = Query("", alias="date"),
    platform: str = "",
    bot_id: str = "",
) -> dict[str, object]:
    """返回数据看板首页的 DAU/MAU 与活跃群组指标。"""
    target = day or today_str()
    try:
        return await service_from_app(request.app).dashboard(
            target, platform=platform, bot_id=bot_id
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/daily")
async def get_stats_daily(
    request: Request,
    from_day: str = Query(alias="from"),
    to_day: str = Query(alias="to"),
    platform: str = "",
    bot_id: str = "",
    kind: str = "",
    target_id: str = "",
    limit: int = 100,
    cursor: str = "",
) -> dict[str, object]:
    """返回日聚合明细，游标绑定完整筛选条件。"""
    query = _query(from_day, to_day, platform=platform, bot_id=bot_id, kind=kind, target_id=target_id)
    try:
        return await service_from_app(request.app).daily(query, limit=limit, cursor=cursor)
    except StatsCursorError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/ranking")
async def get_stats_ranking(
    request: Request,
    dimension: str,
    from_day: str = Query(alias="from"),
    to_day: str = Query(alias="to"),
    platform: str = "",
    bot_id: str = "",
    kind: str = "",
    target_id: str = "",
    limit: int = 20,
) -> dict[str, object]:
    """按入站消息量返回群、用户或路由排行。"""
    query = _query(from_day, to_day, platform=platform, bot_id=bot_id, kind=kind, target_id=target_id)
    try:
        return await service_from_app(request.app).ranking(dimension, query, limit=limit)
    except StatsQueryError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/health")
async def get_stats_health(request: Request) -> dict[str, object]:
    """返回采集队列、丢弃、失败和水位，供统计页显示采集缺口。"""
    return await service_from_app(request.app).health()
