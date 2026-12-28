"""消息看板查询：按 gsuid_hub Dashboard 的指标和序列契约提供真实数据。"""

from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import quote, unquote

from .stats_store import LEGACY_DIMENSION, StatsStore, day_bounds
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
    yesterday = today - timedelta(days=1)
    scope, params = _scope(bot_id)
    with store.database.read() as connection:
        if section == "bots":
            # 日聚合表覆盖所有有消息/路由活动的 Bot，避免扫原始事件表。
            rows = connection.execute(
                "SELECT DISTINCT platform,bot_id FROM stats_daily "
                "WHERE platform!='' AND bot_id!='' AND platform!=? ORDER BY platform,bot_id",
                (LEGACY_DIMENSION,),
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
            today_text, yesterday_text = today.isoformat(), yesterday.isoformat()
            first_text = first.isoformat()
            user_rows = connection.execute(
                "SELECT platform,user_id,"
                "MAX(CASE WHEN day=? THEN 1 ELSE 0 END) AS active_today,"
                "MAX(CASE WHEN day=? THEN 1 ELSE 0 END) AS active_yesterday "
                "FROM stats_daily_user WHERE day>=? AND day<=? AND user_id!=''" + scope +
                " GROUP BY platform,user_id",
                [today_text, yesterday_text, first_text, today_text, *params],
            ).fetchall()
            dau = sum(int(row["active_today"]) for row in user_rows)
            yesterday_users = sum(int(row["active_yesterday"]) for row in user_rows)
            overlap = sum(
                1 for row in user_rows if row["active_today"] and row["active_yesterday"]
            )
            mau = len(user_rows)
            group_rows = connection.execute(
                "SELECT platform,target_id,MAX(CASE WHEN day=? THEN 1 ELSE 0 END) AS active_today "
                "FROM stats_daily WHERE day>=? AND day<=? AND kind='group' AND direction='in' "
                "AND count>0 AND platform<>?" + scope + " GROUP BY platform,target_id",
                [today_text, first_text, today_text, LEGACY_DIMENSION, *params],
            ).fetchall()
            dag = sum(int(row["active_today"]) for row in group_rows)
            mag = len(group_rows)
            lo, hi = day_bounds(today_text, today_text)
            new_users = connection.execute(
                "SELECT COUNT(*) FROM (SELECT platform,user_id,MIN(first_seen) AS first_seen "
                "FROM dashboard_user_first_seen WHERE 1=1" + scope +
                " GROUP BY platform,user_id HAVING MIN(first_seen)>=? AND MIN(first_seen)<?)", [*params, lo, hi],
            ).fetchone()[0]
            return {
                "dau": dau, "dag": dag, "mau": mau, "mag": mag,
                "retention": f"{overlap / yesterday_users * 100:.1f}%" if yesterday_users else "0%",
                "newUsers": new_users, "churnedUsers": yesterday_users - overlap,
                "dauMauRatio": f"{dau / mau * 100:.2f}" if mau else "0",
                "dagMagRatio": f"{dag / mag * 100:.2f}" if mag else "0",
            }
        daily_rows: dict[str, dict] = {}
        for offset in range((last - first).days + 1):
            label = (first + timedelta(days=offset)).isoformat()
            daily_rows[label] = {"date": label, "sentCommands": 0, "receivedCommands": 0,
                                 "commandCalls": 0, "imageGenerated": 0, "users": 0, "groups": 0}
        commands: dict[str, int] = {}
        triggers: dict[str, dict] = {}
        # 日桶直接读取聚合表；原始事件只用于需要命令维度的路由统计。
        if section == "commands":
            rows = connection.execute(
                "SELECT day,"
                "COALESCE(SUM(CASE WHEN direction='in' THEN count ELSE 0 END),0) AS receivedCommands,"
                "COALESCE(SUM(CASE WHEN direction='out' THEN success ELSE 0 END),0) AS sentCommands,"
                "COALESCE(SUM(CASE WHEN direction='out' THEN image_count ELSE 0 END),0) AS imageGenerated "
                "FROM stats_daily WHERE day>=? AND day<=? AND platform<>?" + scope + " GROUP BY day",
                [first.isoformat(), last.isoformat(), LEGACY_DIMENSION, *params],
            ).fetchall()
            for row in rows:
                bucket = daily_rows[row["day"]]
                for field in ("receivedCommands", "sentCommands", "imageGenerated"):
                    bucket[field] = int(row[field])
        elif section == "users":
            user_days = connection.execute(
                "SELECT day,COUNT(DISTINCT platform || ':' || user_id) AS users "
                "FROM stats_daily_user WHERE day>=? AND day<=? AND user_id!=''" + scope + " GROUP BY day",
                [first.isoformat(), last.isoformat(), *params],
            ).fetchall()
            for row in user_days:
                daily_rows[row["day"]]["users"] = int(row["users"])
            group_days = connection.execute(
                "SELECT day,COUNT(DISTINCT platform || ':' || target_id) AS groups "
                "FROM stats_daily WHERE day>=? AND day<=? AND platform<>? AND kind='group' "
                "AND direction='in' AND count>0" + scope + " GROUP BY day",
                [first.isoformat(), last.isoformat(), LEGACY_DIMENSION, *params],
            ).fetchall()
            for row in group_days:
                daily_rows[row["day"]]["groups"] = int(row["groups"])
        if section != "users" and command_routes:
            routes = sorted(command_routes)
            day_sql = "date(ts,'unixepoch','+8 hours')"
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
