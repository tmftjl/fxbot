"""控制台 AI 人格管理与按人格隔离的知识库接口。"""

from __future__ import annotations

from typing import Any

from loguru import logger
from fastapi import Depends, APIRouter, HTTPException
from sqlalchemy.exc import SQLAlchemyError

from ..auth import bearer_auth
from ...chat import persona_knowledge
from ...chat.personas import (
    DEFAULT_PERSONA,
    list_personas,
    delete_persona,
    reload_personas,
    save_persona_text,
)

router = APIRouter(prefix="/ai_chat", tags=["fxbot-ai-personas"], dependencies=[Depends(bearer_auth)])


def _require_persona(persona: str) -> str:
    """校验人格存在；知识库只允许操作真实人格。"""
    key = str(persona or "").strip()
    if not key or key not in list_personas():
        raise HTTPException(status_code=404, detail="人格不存在")
    return key


def _parse_text(payload: dict[str, Any]) -> tuple[str, str]:
    """校验导入文本和来源，长度按字符计算。"""
    raw_text = payload.get("text")
    text = raw_text if isinstance(raw_text, str) else ""
    if not text.strip():
        raise HTTPException(status_code=400, detail="知识文本不能为空")
    if len(text) > persona_knowledge.MAX_TEXT_CHARS:
        raise HTTPException(
            status_code=400,
            detail=f"知识文本不能超过 {persona_knowledge.MAX_TEXT_CHARS} 字符",
        )
    raw_source = payload.get("source")
    source = str(raw_source).strip() if isinstance(raw_source, str) else ""
    if len(source) > persona_knowledge.MAX_SOURCE_CHARS:
        raise HTTPException(status_code=400, detail="知识来源过长")
    return text, source or persona_knowledge.DEFAULT_SOURCE


def _storage_unavailable(error: BaseException) -> HTTPException:
    """把存储层故障统一转换为 503，不向调用方暴露内部异常。"""
    logger.opt(exception=(type(error), error, error.__traceback__)).warning("[Console] 人格知识库存储不可用")
    return HTTPException(status_code=503, detail="知识库存储不可用")


@router.get("/personas")
async def get_personas(refresh: bool = False) -> dict[str, Any]:
    """返回人格名称到内容的映射，可选强制重新扫描磁盘。"""
    items = reload_personas() if refresh else list_personas()
    return {"default": DEFAULT_PERSONA, "items": items}


@router.post("/persona")
async def create_persona(payload: dict[str, Any]) -> dict[str, Any]:
    """创建新人格；同名已存在时拒绝覆盖。"""
    key = str(payload.get("key") or "").strip()
    desc = str(payload.get("desc") or "").strip()
    try:
        save_persona_text(key, desc, overwrite=False)
    except FileExistsError:
        raise HTTPException(status_code=400, detail="已存在同名人格") from None
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    return {"success": True, "message": "人格已创建"}


@router.put("/persona/{key}")
async def update_persona(key: str, payload: dict[str, Any]) -> dict[str, Any]:
    """覆盖已有或新建指定名称的人格。"""
    desc = str(payload.get("desc") or "").strip()
    try:
        save_persona_text(key, desc, overwrite=True)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    return {"success": True, "message": "人格已保存"}


@router.delete("/persona/{key}")
async def remove_persona(key: str) -> dict[str, Any]:
    """删除人格；默认人格拒绝删除。"""
    try:
        removed = delete_persona(key)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    if not removed:
        raise HTTPException(status_code=404, detail="人格不存在")
    return {"success": True, "message": "人格已删除"}


@router.get("/knowledge/{persona}/stats")
async def knowledge_stats(persona: str) -> dict[str, Any]:
    """返回人格知识片段数量。"""
    key = _require_persona(persona)
    try:
        total = await persona_knowledge.count(key)
    except (RuntimeError, OSError, SQLAlchemyError) as error:
        raise _storage_unavailable(error) from None
    return {"persona_name": key, "count": total}


@router.post("/knowledge/{persona}/text")
async def import_knowledge_text(persona: str, payload: dict[str, Any]) -> dict[str, Any]:
    """导入文本知识，按人格隔离存储并返回当前片段总数。"""
    key = _require_persona(persona)
    text, source = _parse_text(payload)
    try:
        total = await persona_knowledge.add_text(key, text, source)
    except (RuntimeError, OSError, SQLAlchemyError) as error:
        raise _storage_unavailable(error) from None
    return {"success": True, "message": f"知识已导入，当前共 {total} 条", "count": total}


@router.delete("/knowledge/{persona}")
async def clear_knowledge(persona: str) -> dict[str, Any]:
    """只清空人格知识，不删除人格文件或聊天记忆。"""
    key = _require_persona(persona)
    try:
        removed = await persona_knowledge.clear(key)
    except (RuntimeError, OSError, SQLAlchemyError) as error:
        raise _storage_unavailable(error) from None
    return {"success": True, "message": f"已清空 {removed} 条知识"}
