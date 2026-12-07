"""按数据库文件管理连接：同步线程与异步业务使用明确的独立入口。"""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from time import perf_counter
from typing import Any, Iterator, AsyncIterator
from pathlib import Path
from contextlib import contextmanager, asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from loguru import logger
from sqlalchemy import text, event
from sqlalchemy.pool import NullPool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


def configure_sqlite(connection: Any) -> None:
    cursor = connection.cursor()
    try:
        for statement in (
            "PRAGMA busy_timeout=5000",
            "PRAGMA synchronous=NORMAL",
            "PRAGMA cache_size=-8192",
            "PRAGMA temp_store=MEMORY",
        ):
            cursor.execute(statement)
    finally:
        cursor.close()


class SQLiteDatabase:
    """写入按文件串行；每次读取独立连接，不获取写入锁。调用方在线程池执行。"""

    def __init__(self, path: Path, *, log_slow: bool = True) -> None:
        self.path = path
        self._log_slow = log_slow
        self._writes = threading.RLock()

    def connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        source = self.path.resolve().as_uri() + "?mode=ro" if read_only else str(self.path)
        connection = sqlite3.connect(source, uri=read_only, timeout=5)
        try:
            configure_sqlite(connection)
            connection.row_factory = sqlite3.Row
            if read_only:
                connection.execute("PRAGMA query_only=ON")
            return connection
        except BaseException:
            connection.close()
            raise

    def initialize(self, schema: str = "", *, incremental_vacuum: bool = False) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._writes:
            connection = self.connect()
            try:
                if incremental_vacuum:
                    connection.execute("PRAGMA auto_vacuum=INCREMENTAL")
                connection.execute("PRAGMA journal_mode=WAL")
                connection.execute("PRAGMA journal_size_limit=8388608")
                if schema:
                    connection.executescript(schema)
                connection.commit()
            finally:
                connection.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect(read_only=True)
        try:
            connection.execute("BEGIN")
            yield connection
        finally:
            connection.close()

    @contextmanager
    def write(self, existing: sqlite3.Connection | None = None) -> Iterator[sqlite3.Connection]:
        started = perf_counter()
        with self._writes:
            waited = perf_counter() - started
            connection = existing if existing is not None else self.connect()
            try:
                with connection:
                    yield connection
            finally:
                if existing is None:
                    connection.close()
                elapsed = perf_counter() - started
                if self._log_slow and elapsed >= 0.5:
                    logger.debug(
                        "[DB] {} 写入 wait={:.1f}ms total={:.1f}ms", self.path.name, waited * 1000, elapsed * 1000
                    )

    def maintain(self, *, vacuum_pages: int = 256) -> None:
        with self._writes:
            connection = self.connect()
            try:
                connection.execute("PRAGMA wal_checkpoint(PASSIVE)")
                connection.execute(f"PRAGMA incremental_vacuum({int(vacuum_pages)})")
            finally:
                connection.close()


@dataclass(slots=True)
class _WriteScope:
    owner: asyncio.Task[Any] | None
    session: AsyncSession
    active: bool = True


class AsyncDatabase:
    """每个异步操作独占会话；写槽与读槽按数据库实例隔离。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.engine = create_async_engine(
            f"sqlite+aiosqlite:///{path}",
            poolclass=NullPool,
            connect_args={"check_same_thread": False, "timeout": 5},
        )
        event.listen(self.engine.sync_engine, "connect", lambda connection, _: configure_sqlite(connection))
        self.maker = async_sessionmaker(self.engine, expire_on_commit=False, class_=AsyncSession)
        self._writes = asyncio.Lock()
        self._reads = asyncio.Semaphore(24)
        self._active: ContextVar[_WriteScope | None] = ContextVar(
            f"database_session_{id(self)}",
            default=None,
        )

    @asynccontextmanager
    async def session(self, *, read_only: bool = False) -> AsyncIterator[AsyncSession]:
        active = self._active.get()
        if active is not None and not active.active:
            active = None
        if active is not None and active.owner is not asyncio.current_task() and not read_only:
            raise RuntimeError("写事务内不能启动子任务写入同一数据库；请在事务结束后再并发写入")
        if active is not None and active.owner is asyncio.current_task():
            if read_only:
                yield active.session
            else:
                async with active.session.begin_nested():
                    yield active.session
            return
        gate = self._reads if read_only else self._writes
        async with gate:
            async with self.maker() as session:
                if read_only:
                    await session.execute(text("PRAGMA query_only=ON"))
                scope = None if read_only else _WriteScope(asyncio.current_task(), session)
                binding = None if scope is None else self._active.set(scope)
                try:
                    yield session
                    if not read_only:
                        await session.commit()
                finally:
                    if scope is not None:
                        scope.active = False
                    if binding is not None:
                        self._active.reset(binding)

    async def close(self) -> None:
        await self.engine.dispose()
