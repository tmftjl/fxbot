"""消息看板查询：按 gsuid_hub Dashboard 的指标和序列契约提供真实数据。"""

from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import quote, unquote

from .stats_store import StatsStore, day_bounds
from ..utils.tz import today_str


def bot_key(platform: str, bot_id: str) -> str:
    return f"{quote(platform, safe='')}:{quote(bot_id, safe='')}"


def _scope(bot_id: str) -> tuple[str, list[str]]:
    if bot_id == "all":
        return "", []
    parts = bot_id.split(":")
    if len(parts) != 2 or not all(parts):
        raise ValueError("Bot 标识无效")
    return " AND platform=? AND bot_id=?", [unquote(part) for part in parts]


def query_dashboard(store: StatsStore, section: str, bot_id: str = "all", day: str = "", days: int = 60,
                    command_routes: frozenset[str] = frozenset(), end_day: str = ""):
    today = date.fromisoformat(today_str())
    scope, params = _scope(bot_id)
    with store.database.read() as connection:
        if section == "bots":
            rows = connection.execute(
                "SELECT DISTINCT platform,bot_id FROM stats_event WHERE platform!='' AND bot_id!='' ORDER BY platform,bot_id"
            ).fetchall()
            return [{"id": "all", "name": "汇总"}, *[
                {"id": bot_key(row["platform"], row["bot_id"]), "name": f"{row['bot_id']} · {row['platform']}"}
                for row in rows
            ]]
        count = max(1, min(days, 90)) if section == "counts" else 30
        first = today - timedelta(days=count - 1)
        if section in {"daily", "group", "personal"}:
            first = date.fromisoformat(day)
            last = date.fromisoformat(end_day) if end_day else first
            if last < first or (last - first).days > 89:
                raise ValueError("日期范围必须在 90 天以内")
        else:
            last = today
        start, end = day_bounds(first.isoformat(), last.isoformat())
        if section == "metrics":
            def active(start_day: date, end_day: date, groups: bool = False) -> set[tuple[str, str]]:
                lo, hi = day_bounds(start_day.isoformat(), end_day.isoformat())
                identity = "target_id" if groups else "user_id"
                condition = " AND kind='group'" if groups else " AND user_id!=''"
                return {
                    (row["platform"], row["identity"])
                    for row in connection.execute(
                        f"SELECT DISTINCT platform,{identity} AS identity FROM stats_event "
                        "WHERE event_type='message_received' AND ts>=? AND ts<?" + scope + condition,
                        [lo, hi, *params],
                    )
                }
            daily = active(today, today)
            monthly = active(first, today)
            yesterday = active(today - timedelta(days=1), today - timedelta(days=1))
            dag = len(active(today, today, True))
            mag = len(active(first, today, True))
            lo, hi = day_bounds(today.isoformat(), today.isoformat())
            new_users = connection.execute(
                "SELECT COUNT(*) FROM (SELECT platform,user_id,MIN(first_seen) AS first_seen "
                "FROM dashboard_user_first_seen WHERE 1=1" + scope +
                " GROUP BY platform,user_id HAVING MIN(first_seen)>=? AND MIN(first_seen)<?)", [*params, lo, hi],
            ).fetchone()[0]
            return {
                "dau": len(daily), "dag": dag, "mau": len(monthly), "mag": mag,
                "retention": f"{len(daily & yesterday) / len(yesterday) * 100:.1f}%" if yesterday else "0%",
                "newUsers": new_users, "churnedUsers": len(yesterday - daily),
                "dauMauRatio": f"{len(daily) / len(monthly) * 100:.2f}" if monthly else "0",
                "dagMagRatio": f"{dag / mag * 100:.2f}" if mag else "0",
            }
        daily_rows: dict[str, dict] = {}
        for offset in range((last - first).days + 1):
            label = (first + timedelta(days=offset)).isoformat()
            daily_rows[label] = {"date": label, "sentCommands": 0, "receivedCommands": 0,
                                 "commandCalls": 0, "imageGenerated": 0, "users": 0, "groups": 0}
        commands: dict[str, int] = {}
        triggers: dict[str, dict] = {}
        # 日桶在数据库内聚合，避免每个接口把整月原始事件搬进 Python。
        day_sql = "date(ts,'unixepoch','+8 hours')"
        if section in {"commands", "users"}:
            if section == "users":
                fields = (
                    "COUNT(DISTINCT CASE WHEN user_id!='' THEN platform || ':' || user_id END) AS users, "
                    "COUNT(DISTINCT CASE WHEN kind='group' THEN platform || ':' || target_id END) AS groups"
                )
                condition = " AND event_type='message_received'"
            else:
                fields = (
                    "SUM(event_type='message_received') AS receivedCommands, "
                    "SUM(event_type='send' AND success=1) AS sentCommands"
                )
                condition = " AND event_type IN ('message_received','send')"
            totals = connection.execute(
                f"SELECT {day_sql} AS day,{fields} FROM stats_event WHERE ts>=? AND ts<?" + scope
                + condition + " GROUP BY day", [start, end, *params],
            ).fetchall()
            for row in totals:
                bucket = daily_rows[row["day"]]
                for field in ("users", "groups") if section == "users" else ("receivedCommands", "sentCommands"):
                    bucket[field] = row[field]
            if section == "commands":
                images = connection.execute(
                    f"SELECT {day_sql} AS day,media_type,COUNT(*) AS count FROM stats_event "
                    "WHERE ts>=? AND ts<? AND event_type='send' AND success=1" + scope
                    + " GROUP BY day,media_type", [start, end, *params],
                ).fetchall()
                for row in images:
                    daily_rows[row["day"]]["imageGenerated"] += row["count"] * row["media_type"].split(",").count("image")
        if section != "users" and command_routes:
            routes = sorted(command_routes)
            identity = "target_id" if section == "group" else "user_id"
            fields = f"platform,{identity} AS identity," if section in {"group", "personal"} else ""
            grouping = f",platform,{identity}" if fields else ""
            condition = " AND kind='group'" if section == "group" else ""
            hits = connection.execute(
                f"SELECT {day_sql} AS day,{fields}command,COUNT(*) AS count FROM stats_event "
                "WHERE ts>=? AND ts<? AND event_type='route_result' AND command!='' AND error!='denied'"
                + scope + f" AND route IN ({','.join('?' for _ in routes)})" + condition
                + f" GROUP BY day,command{grouping}", [start, end, *params, *routes],
            ).fetchall()
            for row in hits:
                name, value = row["command"], row["count"]
                daily_rows[row["day"]]["commandCalls"] += value
                commands[name] = commands.get(name, 0) + value
                if fields and row["identity"]:
                    id_key = "group" if section == "group" else "user"
                    key = f"{row['platform']}:{row['identity']}"
                    item = triggers.setdefault(key, {id_key: key})
                    item[name] = item.get(name, 0) + value
        if section == "daily":
            return [{"command": key, "count": value} for key, value in sorted(commands.items(), key=lambda item: (-item[1], item[0]))]
        if section in {"group", "personal"}:
            return list(triggers.values())
        if section == "counts":
            return [{"date": item["date"], "count": item["commandCalls"]} for item in daily_rows.values()]
        if section == "users":
            return [{"date": item["date"], "users": item["users"], "groups": item["groups"]} for item in daily_rows.values()]
        return [{key: item[key] for key in ("date", "sentCommands", "receivedCommands", "commandCalls", "imageGenerated")}
                for item in daily_rows.values()]
