"""直接使用 Provider 的模型任务统计，统一记录到 model_usage。"""

from __future__ import annotations

from typing import Any
from time import perf_counter
from uuid import uuid4
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
from loguru import logger


@asynccontextmanager
async def track_model_task_usage(task: str, provider: Any) -> AsyncIterator[None]:
    """记录真实上游调用，包含异常/取消；无用量回执时 token 保持未知。"""
    started = perf_counter()
    error = ""
    try:
        yield
    except BaseException as exc:
        error = type(exc).__name__
        raise
    finally:
        try:
            from ...runtime.stats_collect import record_model_usage
            from ..trace_context import current_turn

            turn = current_turn()
            record_model_usage(
                call_id=uuid4().hex, task_name=task,
                provider=str(provider.provider_id), model=str(provider.get_model() or ""),
                tenant=turn.session_id if turn else "",
                latency_ms=int((perf_counter() - started) * 1000), success=not error, error=error,
            )
        except Exception:
            logger.opt(exception=True).warning("[ModelUsage] 模型任务统计采集失败")
