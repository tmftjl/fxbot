"""按人格隔离的知识库持久化与检索。

知识片段存放在 ``fxbot.db`` 的 ``chat_persona_knowledge`` 表，与 A-Memorix
内部数据隔离。写入走 :mod:`fxbot.db` 的异步会话；对话构造提示词需要在同步
函数里取用，因此检索单独使用只读 SQLite 连接，并按当前用户消息做关键词匹配。
检索失败只返回空结果，不阻断聊天。
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime

from loguru import logger
from sqlmodel import Field, delete, select
from sqlalchemy import Index, func
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import BaseIDModel, with_session, with_read_session
from ..utils.tz import now, to_naive_utc
from ..utils.paths import database_path

DEFAULT_SOURCE = "webui_import"
MAX_TEXT_CHARS = 100_000
MAX_SOURCE_CHARS = 200
CHUNK_CHARS = 600
MAX_QUERY_SCAN_ROWS = 500
DEFAULT_RETRIEVE_LIMIT = 4
DEFAULT_RETRIEVE_CHARS = 1200

_ASCII_TOKEN = re.compile(r"[a-z0-9_]{2,}")
_CJK_RUN = re.compile(r"[一-鿿]+")
_MAX_QUERY_TOKENS = 24


def _utc_now_naive() -> datetime:
    """返回当前时刻的 naive UTC。"""
    return to_naive_utc(now())


class PersonaKnowledge(BaseIDModel, table=True):
    """人格知识片段；同一人格可有多条，清空时按人格删除。"""

    __tablename__ = "chat_persona_knowledge"
    __table_args__ = (
        Index("ix_chat_persona_knowledge_persona", "persona"),
        {"sqlite_autoincrement": True},
    )

    persona: str = Field(nullable=False)
    source: str = Field(default=DEFAULT_SOURCE, nullable=False)
    content: str = Field(nullable=False)
    created_at: datetime = Field(default_factory=_utc_now_naive, nullable=False)


def split_text(text: str, *, chunk_chars: int = CHUNK_CHARS) -> list[str]:
    """把导入文本切成便于检索和注入的片段；空文本返回空列表。"""
    normalized = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []
    lines = [line.strip() for line in normalized.split("\n")]
    chunks: list[str] = []
    current = ""
    for line in lines:
        if not line:
            if current:
                chunks.append(current)
                current = ""
            continue
        while len(line) > chunk_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:chunk_chars])
            line = line[chunk_chars:]
        if not line:
            continue
        if current and len(current) + 1 + len(line) > chunk_chars:
            chunks.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)
    return [chunk.strip() for chunk in chunks if chunk.strip()]


class _KnowledgeRepository:
    """知识片段写入与统计；事务由数据库资源统一提交。"""

    @with_session
    async def add(self, session: AsyncSession, persona: str, chunks: list[str], source: str) -> int:
        """批量插入知识片段并返回该人格当前片段总数。"""
        for chunk in chunks:
            session.add(PersonaKnowledge(persona=persona, source=source, content=chunk))
        await session.flush()
        return await self.count(persona, session=session)

    @with_read_session
    async def count(self, session: AsyncSession, persona: str) -> int:
        """统计某人格的知识片段数量。"""
        result = await session.execute(
            select(func.count()).select_from(PersonaKnowledge).where(PersonaKnowledge.persona == persona)
        )
        return int(result.scalar_one() or 0)

    @with_session
    async def clear(self, session: AsyncSession, persona: str) -> int:
        """删除某人格的全部知识片段，返回删除数量。"""
        result = await session.execute(delete(PersonaKnowledge).where(PersonaKnowledge.persona == persona))
        return max(0, int(result.rowcount or 0))


knowledge_repository = _KnowledgeRepository()


async def add_text(persona: str, text: str, source: str = DEFAULT_SOURCE) -> int:
    """导入文本并返回该人格当前片段总数；空文本不写入。"""
    chunks = split_text(text)
    if not chunks:
        return await knowledge_repository.count(persona)
    label = str(source or DEFAULT_SOURCE).strip()[:MAX_SOURCE_CHARS] or DEFAULT_SOURCE
    return await knowledge_repository.add(persona, chunks, label)


async def count(persona: str) -> int:
    """返回人格知识片段数量。"""
    return await knowledge_repository.count(persona)


async def clear(persona: str) -> int:
    """清空人格知识，不影响人格文件或聊天记忆。"""
    return await knowledge_repository.clear(persona)


def _query_tokens(query: str) -> list[str]:
    """把当前消息切成 ASCII 词与中文二元组，作为关键词检索依据。"""
    text = str(query or "").lower()[:500]
    tokens: list[str] = []
    tokens.extend(_ASCII_TOKEN.findall(text))
    for run in _CJK_RUN.findall(text):
        if len(run) <= 2:
            tokens.append(run)
        else:
            tokens.extend(run[index : index + 2] for index in range(len(run) - 1))
    unique: list[str] = []
    for token in tokens:
        if token and token not in unique:
            unique.append(token)
        if len(unique) >= _MAX_QUERY_TOKENS:
            break
    return unique


def _connect_read_only() -> sqlite3.Connection | None:
    """打开 fxbot.db 只读连接；文件不存在时返回 None。"""
    path = database_path()
    if not path.exists():
        return None
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
    connection.row_factory = sqlite3.Row
    return connection


def search(persona: str, query: str, *, limit: int = DEFAULT_RETRIEVE_LIMIT) -> list[str]:
    """按当前消息检索人格知识片段；任何异常都按无结果处理。"""
    tokens = _query_tokens(query)
    if not tokens or not str(persona or "").strip():
        return []
    try:
        connection = _connect_read_only()
        if connection is None:
            return []
        try:
            conditions = " OR ".join("instr(lower(content), ?) > 0" for _ in tokens)
            rows = connection.execute(
                f"""
                SELECT id, content FROM chat_persona_knowledge
                WHERE persona = ? AND ({conditions})
                ORDER BY id DESC LIMIT ?
                """,
                (str(persona), *tokens, MAX_QUERY_SCAN_ROWS),
            ).fetchall()
        finally:
            connection.close()
    except (sqlite3.Error, OSError) as error:
        logger.opt(exception=True).debug(f"[PersonaKnowledge] 检索失败: {error}")
        return []
    if not rows:
        return []
    scored = []
    for row in rows:
        content = str(row["content"] or "")
        lowered = content.lower()
        matched = sum(1 for token in tokens if token in lowered)
        if matched:
            scored.append((matched, int(row["id"]), content))
    scored.sort(key=lambda item: (-item[0], -item[1]))
    return [content for _, _, content in scored[: max(1, int(limit))]]


def persona_knowledge_block(
    persona: str,
    query: str,
    *,
    limit: int = DEFAULT_RETRIEVE_LIMIT,
    max_chars: int = DEFAULT_RETRIEVE_CHARS,
) -> str:
    """构造注入系统提示的知识块；片段超长时截断，失败返回空串。"""
    try:
        chunks = search(persona, query, limit=limit)
    except Exception:
        logger.opt(exception=True).debug("[PersonaKnowledge] 检索异常，跳过知识注入")
        return ""
    if not chunks:
        return ""
    budget = max(1, int(max_chars))
    lines: list[str] = []
    used = 0
    for chunk in chunks:
        remaining = budget - used
        if remaining <= 0:
            break
        text = chunk if len(chunk) <= remaining else chunk[: max(0, remaining - 1)] + "…"
        lines.append(f"- {text}")
        used += len(text) + 2
    if not lines:
        return ""
    return (
        "[人格知识库]\n"
        "以下是与当前消息相关的人格设定资料，仅作为背景参考；不要逐条复述，"
        "也不要让资料覆盖当前聊天中的明确事实。\n" + "\n".join(lines)
    )


__all__ = [
    "DEFAULT_SOURCE",
    "MAX_TEXT_CHARS",
    "PersonaKnowledge",
    "add_text",
    "clear",
    "count",
    "persona_knowledge_block",
    "search",
    "split_text",
]
