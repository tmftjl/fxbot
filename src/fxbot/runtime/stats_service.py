"""统计采集服务：有界队列、批量落库、幂等聚合、日重算与旧数据导入。

所有采集入口只做内存入队，不在 Router、发送或模型调用主链路执行 SQL。
队列满或落库失败时累计丢弃/失败数并持久化采集缺口，统计接口据此标记
``coverage.complete=false``，不把缺口伪装成正常的 0。
"""

from __future__ import annotations

import json
import time
import base64
import asyncio
import hashlib
import binascii
import threading
from typing import Any
from pathlib import Path
from datetime import date

from loguru import logger

from .stats_store import (
    MAX_RANGE_DAYS,
    LEGACY_DIMENSION,
    StatsStore,
    day_bounds,
)
from ..utils.paths import data_dir, database_path

DEFAULT_QUEUE_CAPACITY = 4000
DEFAULT_BATCH_SIZE = 200
DEFAULT_FLUSH_INTERVAL = 0.5
MAINTENANCE_INTERVAL_SECONDS = 300
SHUTDOWN_TIMEOUT_SECONDS = 5.0
_MAX_PENDING_GAPS = 200


class StatsQueryError(ValueError):
    """请求的日期范围或过滤条件无效。"""


class StatsCursorError(RuntimeError):
    """分页游标与当前查询不匹配或已失效。"""


def parse_query(
    from_day: str,
    to_day: str,
    *,
    platform: str = "",
    bot_id: str = "",
    kind: str = "",
    target_id: str = "",
) -> dict[str, str]:
    """校验并归一化统计查询；日期为北京时间自然日。"""
    try:
        start = date.fromisoformat(from_day)
        end = date.fromisoformat(to_day)
    except (TypeError, ValueError) as error:
        raise StatsQueryError("from/to 必须是 YYYY-MM-DD") from error
    if end < start:
        raise StatsQueryError("to 不能早于 from")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise StatsQueryError(f"统计范围最多 {MAX_RANGE_DAYS} 天")
    normalized_kind = str(kind or "")
    if normalized_kind not in {"", "group", "private"}:
        raise StatsQueryError("kind 只能是 group 或 private")
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "platform": str(platform or ""),
        "bot_id": str(bot_id or ""),
        "kind": normalized_kind,
        "target_id": str(target_id or ""),
    }


def _fingerprint(query: dict[str, str]) -> str:
    raw = json.dumps(query, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def encode_cursor(after: tuple[str, str, str, str, str], query: dict[str, str]) -> str:
    """生成绑定完整筛选条件的稳定游标。"""
    payload = {"v": 1, "q": _fingerprint(query), "a": list(after)}
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str, query: dict[str, str]) -> tuple[str, str, str, str, str]:
    """解析游标；查询条件变化或内容损坏时要求从第一页重载。"""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
        if payload.get("v") != 1 or payload.get("q") != _fingerprint(query):
            raise ValueError("游标与查询不匹配")
        after = tuple(str(value) for value in payload["a"])
        if len(after) != 5:
            raise ValueError("游标字段不完整")
        return after  # type: ignore[return-value]
    except (ValueError, KeyError, TypeError, UnicodeDecodeError, binascii.Error) as error:
        raise StatsCursorError("分页游标已失效，请从第一页重载") from error


class StatsService:
    """采集队列与统计查询入口；进程内单例由 :func:`get_stats_service` 提供。"""

    def __init__(
        self,
        path: Path | None = None,
        *,
        queue_capacity: int = DEFAULT_QUEUE_CAPACITY,
        batch_size: int = DEFAULT_BATCH_SIZE,
        flush_interval: float = DEFAULT_FLUSH_INTERVAL,
        maintenance_interval: float = MAINTENANCE_INTERVAL_SECONDS,
        shutdown_timeout: float = SHUTDOWN_TIMEOUT_SECONDS,
    ) -> None:
        """创建队列并确保统计表存在；此时尚未启动后台写入任务。"""
        self.path = path or database_path()
        self.store = StatsStore(self.path)
        self.queue_capacity = max(1, int(queue_capacity))
        self.batch_size = max(1, int(batch_size))
        self.flush_interval = max(0.05, float(flush_interval))
        self.maintenance_interval = max(1.0, float(maintenance_interval))
        self.shutdown_timeout = max(0.1, float(shutdown_timeout))
        self._queue: asyncio.Queue[dict[str, Any] | None] | None = None
        self._writer: asyncio.Task[Any] | None = None
        self._maintenance: asyncio.Task[Any] | None = None
        self._owned_tasks = False
        self._closing = False
        self._dropped = 0
        self._write_failures = 0
        self._last_flushed_at: int | None = None
        self._degraded_since: int | None = None
        self._pending_gaps: list[dict[str, Any]] = []
        self._pending_lock = threading.Lock()

    # ---------- 生命周期 ----------

    def _ensure_queue(self) -> asyncio.Queue[dict[str, Any] | None]:
        if self._queue is None:
            self._queue = asyncio.Queue(maxsize=self.queue_capacity)
        return self._queue

    async def start(self, application: Any) -> None:
        """挂到 Application 生命周期，由资源栈负责退出时排空。"""
        self._ensure_queue()
        self._closing = False
        if self._writer is None or self._writer.done():
            self._writer = application.spawn(self._run(), name="stats-writer")
        if self._maintenance is None or self._maintenance.done():
            self._maintenance = application.spawn(self._maintenance_loop(), name="stats-maintenance")
        self._owned_tasks = False

    async def start_standalone(self) -> None:
        """测试或未装配 Application 时启动独立后台任务。"""
        self._ensure_queue()
        self._closing = False
        if self._writer is None or self._writer.done():
            self._writer = asyncio.create_task(self._run(), name="stats-writer")
        if self._maintenance is None or self._maintenance.done():
            self._maintenance = asyncio.create_task(self._maintenance_loop(), name="stats-maintenance")
        self._owned_tasks = True

    async def stop(self) -> None:
        """停止后台任务并同步排空剩余队列，落完缺口。"""
        self._closing = True
        tasks = [task for task in (self._writer, self._maintenance) if task is not None]
        self._writer = None
        self._maintenance = None
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

        queue = self._queue
        pending: list[dict[str, Any]] = []
        if queue is not None:
            while not queue.empty():
                try:
                    pending.append(queue.get_nowait())
                except asyncio.QueueEmpty:
                    break
        if pending:
            try:
                await asyncio.wait_for(
                    asyncio.to_thread(self._write_batch, pending),
                    timeout=self.shutdown_timeout,
                )
            except (asyncio.TimeoutError, TimeoutError):
                self._dropped += len(pending)
                self._degrade("shutdown_timeout", len(pending), "退出时统计队列未排空")
            except Exception:
                self._write_failures += len(pending)
                self._degrade("write_failure", len(pending), "退出时统计批量写入失败")
            finally:
                for _ in pending:
                    queue.task_done()
        try:
            await asyncio.to_thread(self._flush_pending_gaps_sync)
            await asyncio.to_thread(self.store.aggregate)
        except Exception:
            logger.opt(exception=True).warning("[Stats] 退出时写入统计缺口失败")

    async def _run(self) -> None:
        queue = self._ensure_queue()
        while True:
            item = await queue.get()
            batch: list[dict[str, Any]] = []
            try:
                if item is not None:
                    batch.append(item)
                    while len(batch) < self.batch_size:
                        try:
                            extra = queue.get_nowait()
                        except asyncio.QueueEmpty:
                            break
                        if extra is None:
                            queue.task_done()
                            break
                        batch.append(extra)
                if batch:
                    await asyncio.to_thread(self._write_batch, batch)
            except asyncio.CancelledError:
                raise
            except Exception:
                self._write_failures += max(1, len(batch))
                logger.opt(exception=True).warning("[Stats] 批量写入统计失败 {} 条", len(batch))
                self._degrade("write_failure", max(1, len(batch)), "统计批量写入失败")
            finally:
                for _ in batch:
                    queue.task_done()
                # 只有哨兵不在 batch 中；普通队列项已在上面统一 task_done。
                if item is None:
                    queue.task_done()

    def _write_batch(self, items: list[dict[str, Any]]) -> None:
        events = [item for item in items if item.get("_kind") == "event"]
        models = [item for item in items if item.get("_kind") == "model"]
        gaps = [item for item in items if item.get("_kind") == "gap"]
        gaps.extend(self._take_pending_gaps())
        self.store.write_batch(events, models, gaps)
        if gaps:
            self.store.set_meta("degraded_since", str(min(int(gap["ts"]) for gap in gaps)))
        self.store.aggregate()
        self._last_flushed_at = int(time.time())

    async def _maintenance_loop(self) -> None:
        while True:
            await asyncio.sleep(self.maintenance_interval)
            try:
                await asyncio.to_thread(self.store.aggregate)
                await asyncio.to_thread(self.store.import_legacy_model_usage)
                await asyncio.to_thread(self.store.cleanup)
                await asyncio.to_thread(self._flush_pending_gaps_sync)
            except asyncio.CancelledError:
                raise
            except Exception:
                self._write_failures += 1
                logger.opt(exception=True).warning("[Stats] 统计维护任务失败")
                self._degrade("maintenance_failure", 1, "统计维护失败")

    async def flush(self) -> None:
        """等待当前队列落库并推进聚合，供测试和退出前显式调用。"""
        queue = self._ensure_queue()
        await asyncio.wait_for(queue.join(), timeout=self.shutdown_timeout)
        await asyncio.to_thread(self.store.aggregate)
        await asyncio.to_thread(self._flush_pending_gaps_sync)

    # ---------- 采集入口（只入队，不执行 SQL） ----------

    def record_event(
        self,
        *,
        event_key: str,
        event_type: str,
        ts: int | None = None,
        platform: str = "",
        bot_id: str = "",
        kind: str = "",
        target_id: str = "",
        direction: str = "",
        route: str = "",
        plugin: str = "",
        command: str = "",
        user_id: str = "",
        message_id: str = "",
        media_type: str = "",
        text_len: int = 0,
        success: bool = True,
        error: str = "",
        latency_ms: int | None = None,
        correlation_id: str = "",
    ) -> bool:
        """入队一条原始事件；返回 False 表示队列已满并被丢弃。"""
        if not event_key:
            return False
        item = {
            "_kind": "event",
            "event_key": str(event_key),
            "event_type": str(event_type),
            "ts": int(ts if ts is not None else time.time()),
            "platform": str(platform),
            "bot_id": str(bot_id),
            "kind": str(kind),
            "target_id": str(target_id),
            "direction": str(direction),
            "route": str(route),
            "plugin": str(plugin),
            "command": str(command),
            "user_id": str(user_id),
            "message_id": str(message_id),
            "media_type": str(media_type),
            "text_len": max(0, int(text_len)),
            "success": bool(success),
            "error": str(error),
            "latency_ms": latency_ms,
            "correlation_id": str(correlation_id),
        }
        return self._enqueue(item, "event")

    def record_model_call(
        self,
        *,
        call_id: str,
        task_name: str,
        ts: int | None = None,
        tenant: str = "",
        provider: str = "",
        model: str = "",
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cache_read_tokens: int | None = None,
        cache_write_tokens: int | None = None,
        latency_ms: int | None = None,
        success: bool = True,
        error: str = "",
    ) -> bool:
        """入队一次模型上游尝试；token 未知保持 None，不填 0。"""
        if not call_id:
            return False
        item = {
            "_kind": "model",
            "call_id": str(call_id),
            "task_name": str(task_name),
            "ts": int(ts if ts is not None else time.time()),
            "tenant": str(tenant),
            "provider": str(provider),
            "model": str(model),
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cache_read_tokens": cache_read_tokens,
            "cache_write_tokens": cache_write_tokens,
            "latency_ms": latency_ms,
            "success": bool(success),
            "error": str(error),
            "source": "live",
            "request_count": 1,
            "failure_count": 0 if success else 1,
            "success_duration": 0.0,
        }
        return self._enqueue(item, "model")

    def record_gap(self, kind: str, count: int = 1, detail: str = "") -> None:
        """记录一次采集缺口；只写内存，由后台任务持久化。"""
        self._degrade(kind, count, detail)

    def _enqueue(self, item: dict[str, Any], kind: str) -> bool:
        queue = self._ensure_queue()
        try:
            queue.put_nowait(item)
            return True
        except asyncio.QueueFull:
            self._dropped += 1
            self._degrade("queue_full", 1, f"{kind} 队列已满")
            return False

    def _degrade(self, kind: str, count: int, detail: str = "") -> None:
        now = int(time.time())
        if self._degraded_since is None:
            self._degraded_since = now
        with self._pending_lock:
            self._pending_gaps.append({"ts": now, "kind": kind, "count": max(1, count), "detail": detail})
            if len(self._pending_gaps) > _MAX_PENDING_GAPS:
                del self._pending_gaps[: len(self._pending_gaps) - _MAX_PENDING_GAPS]

    def _take_pending_gaps(self) -> list[dict[str, Any]]:
        with self._pending_lock:
            gaps = list(self._pending_gaps)
            self._pending_gaps.clear()
            return gaps

    def _flush_pending_gaps_sync(self) -> None:
        gaps = self._take_pending_gaps()
        if not gaps:
            return
        try:
            self.store.write_batch([], [], gaps)
            if self._degraded_since is None:
                self._degraded_since = min(int(gap["ts"]) for gap in gaps)
            self.store.set_meta("degraded_since", str(self._degraded_since))
        except Exception:
            with self._pending_lock:
                self._pending_gaps[:0] = gaps[-_MAX_PENDING_GAPS:]
            raise

    # ---------- 查询 ----------

    async def overview(self, query: dict[str, str]) -> dict[str, Any]:
        """返回范围内收发、活跃对象、错误和模型调用汇总。"""
        metrics = await asyncio.to_thread(self.store.overview, query)
        coverage = await asyncio.to_thread(self.store.coverage, query)
        return {"from": query["from"], "to": query["to"], "metrics": metrics, "coverage": coverage}

    async def dashboard(
        self, day: str, *, platform: str = "", bot_id: str = ""
    ) -> dict[str, Any]:
        """返回数据看板首页的 DAU/MAU 与活跃群组指标。"""
        return await asyncio.to_thread(
            self.store.dashboard, day, platform=platform, bot_id=bot_id
        )

    async def model_usage(self, hours: int = 24) -> dict[str, Any]:
        """返回按任务汇总的模型调用明细。"""
        return await asyncio.to_thread(self.store.model_usage, hours)

    async def daily(self, query: dict[str, str], *, limit: int = 100, cursor: str = "") -> dict[str, Any]:
        """返回日聚合明细页；游标绑定完整查询条件。"""
        bound = max(1, min(int(limit), 500))
        after = decode_cursor(cursor, query) if cursor else None
        items, next_after, has_more = await asyncio.to_thread(
            self.store.daily_page, query, limit=bound, after=after
        )
        coverage = await asyncio.to_thread(self.store.coverage, query)
        return {
            "items": [
                {
                    "day": item["day"],
                    "platform": item["platform"],
                    "bot_id": item["bot_id"],
                    "kind": item["kind"],
                    "target_id": item["target_id"],
                    "metrics": {
                        "received": item["received"],
                        "sent": item["sent"],
                        "failed": item["failed"],
                        "denied": item["denied"],
                        "active_users": item["active_users"],
                        "active_groups": item["active_groups"],
                        "model_calls": item["model_calls"],
                        "model_failures": item["model_failures"],
                        "input_tokens": item["input_tokens"],
                        "output_tokens": item["output_tokens"],
                    },
                }
                for item in items
            ],
            "next_cursor": encode_cursor(next_after, query) if next_after else None,
            "has_more": has_more,
            "coverage": coverage,
        }

    async def ranking(self, dimension: str, query: dict[str, str], *, limit: int = 20) -> dict[str, Any]:
        """返回入站消息排行；历史汇总缺失维度时 coverage 标记不完整。"""
        if dimension not in {"group", "user", "route"}:
            raise StatsQueryError("dimension 只能是 group、user 或 route")
        bound = max(1, min(int(limit), 100))
        items = await asyncio.to_thread(self.store.ranking, dimension, query, bound)
        coverage = await asyncio.to_thread(self.store.coverage, query)
        return {
            "dimension": dimension,
            "metric": "received",
            "items": items,
            "coverage": coverage,
        }

    async def health(self) -> dict[str, Any]:
        """返回采集队列、丢弃、失败和水位。"""
        queue = self._ensure_queue()
        watermark = await asyncio.to_thread(self.store.aggregation_watermark)
        persisted = await asyncio.to_thread(self.store.meta, "degraded_since")
        degraded = self._degraded_since
        if degraded is None and persisted and str(persisted).isdigit():
            degraded = int(persisted)
        return {
            "queue_size": queue.qsize(),
            "queue_capacity": self.queue_capacity,
            "dropped": self._dropped,
            "write_failures": self._write_failures,
            "last_flushed_at": self._last_flushed_at,
            "aggregation_watermark": watermark,
            "degraded_since": degraded,
        }

    async def recompute_day(self, day: str) -> int:
        """先推进水位，再按原始事件重算指定日桶。"""
        try:
            date.fromisoformat(day)
        except (TypeError, ValueError) as error:
            raise StatsQueryError("day 必须是 YYYY-MM-DD") from error
        await asyncio.to_thread(self.store.aggregate)
        return int(await asyncio.to_thread(self.store.recompute_day, day))

    # ---------- 旧数据导入 ----------

    async def import_legacy_sends(self, path: Path | None = None) -> dict[str, Any]:
        """导入旧发送缓存；源文件缺失时返回 skipped，不伪装成功。"""
        source = path or data_dir("system") / "status_message_cache.json"
        if not source.is_file():
            return {"days": 0, "imported": 0, "skipped": 0, "reason": "旧发送统计缓存不存在"}
        try:
            return await asyncio.to_thread(self.store.import_legacy_sends, source)
        except (OSError, ValueError, json.JSONDecodeError):
            logger.opt(exception=True).warning("[Stats] 导入旧发送统计失败")
            raise

    async def import_legacy_model_usage(self) -> dict[str, Any]:
        """导入 model_task_usage 旧聚合行；重复执行依靠唯一 call_id 幂等。"""
        return await asyncio.to_thread(self.store.import_legacy_model_usage)

    async def import_legacy(self, path: Path | None = None) -> dict[str, Any]:
        """执行两类旧数据导入并返回来源摘要。"""
        sends = await self.import_legacy_sends(path)
        models = await self.import_legacy_model_usage()
        return {"sends": sends, "models": models}

    async def import_legacy_once(self, path: Path | None = None) -> dict[str, Any]:
        """只在首次切换时导入旧发送统计，避免旧缓存继续累加后重复计数。

        旧发送文件包含“当天”的累计值；如果每次启动都按最新快照替换，
        当天的新统计会和旧桶重叠。``cutover_at`` 由第一次成功导入写入，
        之后启动只导入幂等的旧模型分钟聚合。
        """
        cutover = await asyncio.to_thread(self.store.meta, "cutover_at")
        if cutover:
            models = await self.import_legacy_model_usage()
            return {
                "sends": {"skipped": True, "reason": "旧发送统计已导入", "cutover_at": int(cutover)},
                "models": models,
            }
        return await self.import_legacy(path)


_service: StatsService | None = None
_service_lock = threading.Lock()


def configure_stats_service(path: Path | None = None, **options: Any) -> StatsService:
    """创建或返回进程内统计服务；装配阶段由 Coordinator 调用。"""
    global _service
    with _service_lock:
        if _service is None:
            _service = StatsService(path, **options)
        return _service


def get_stats_service() -> StatsService:
    """取得进程内统计服务；未显式装配时按默认数据库懒创建。"""
    return configure_stats_service()


def set_stats_service(service: StatsService | None) -> None:
    """替换进程内统计服务，供测试隔离使用。"""
    global _service
    with _service_lock:
        _service = service


def reset_stats_service() -> None:
    """清除进程内单例；测试必须同时停止旧服务。"""
    set_stats_service(None)


def install(application: Any, path: Path | None = None, **options: Any) -> StatsService:
    """把统计服务挂到 Application 生命周期，并暴露给控制台路由。

    每个 Application 使用独立的队列和服务实例；测试或进程内重建运行时
    不会复用上一个事件循环里的队列（那会导致 ``task_done`` 计数错乱）。
    """
    existing = getattr(application, "stats_service", None)
    if getattr(application, "_stats_service_installed", False) and existing is not None:
        return existing
    service = StatsService(path, **options)
    set_stats_service(service)
    application.resource(lambda: service.start(application), service.stop)
    setattr(application, "_stats_service_installed", True)
    setattr(application, "stats_service", service)
    return service


def service_from_app(app: Any) -> StatsService:
    """路由取得已装配的服务；未装配时回落到进程内单例。"""
    runtime = getattr(app.state, "runtime", None)
    service = getattr(runtime, "stats_service", None) if runtime is not None else None
    return service if service is not None else get_stats_service()


def legacy_dimension() -> str:
    """返回历史未区分桶的固定标记，供测试和调用方比对。"""
    return LEGACY_DIMENSION


__all__ = [
    "StatsCursorError",
    "StatsQueryError",
    "StatsService",
    "configure_stats_service",
    "decode_cursor",
    "encode_cursor",
    "get_stats_service",
    "install",
    "legacy_dimension",
    "parse_query",
    "reset_stats_service",
    "service_from_app",
    "set_stats_service",
    "day_bounds",
]
