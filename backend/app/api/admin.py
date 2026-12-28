"""管理员接口：模型供应商与密钥设置、模型调用审计、外部服务连通性检查。"""

from __future__ import annotations

import os
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..presenters import serialize_llm_api_key, serialize_llm_settings
from ..services import integration_status
from ..services.llm.config import LLM_PROVIDERS, save_active_provider
from ..services.llm.execution_log import list_recent_executions
from ..services.secret_store import (
    SecretStoreError,
    delete_provider_secret,
    resolve_provider_secret,
    save_provider_secret,
)
from .deps import require_admin_token

router = APIRouter(dependencies=[Depends(require_admin_token)])


@router.get("/admin/llm-settings", response_model=schemas.LLMSettingsOut)
def read_llm_settings(db: Session = Depends(get_db)):
    return serialize_llm_settings(db)


@router.put("/admin/llm-settings", response_model=schemas.LLMSettingsOut)
def update_llm_settings(payload: schemas.LLMSettingsUpdate, db: Session = Depends(get_db)):
    try:
        save_active_provider(db, provider=payload.provider, model=payload.model)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return serialize_llm_settings(db)


@router.put("/admin/llm-api-keys/{provider}", response_model=schemas.LLMApiKeyStatus)
def update_llm_api_key(
    provider: Literal["openai", "claude", "glm", "deepseek", "kimi", "qwen", "doubao", "gemini"],
    payload: schemas.LLMApiKeyUpdate,
    db: Session = Depends(get_db),
):
    try:
        secret = save_provider_secret(
            db,
            provider=provider,
            api_key=payload.api_key.get_secret_value(),
            environment=os.environ,
        )
    except SecretStoreError as exc:
        status_code = 503 if exc.code.startswith("secret_store_") else 422
        raise HTTPException(
            status_code=status_code,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    return serialize_llm_api_key(provider, secret)


@router.delete("/admin/llm-api-keys/{provider}", response_model=schemas.LLMApiKeyStatus)
def remove_llm_api_key(
    provider: Literal["openai", "claude", "glm", "deepseek", "kimi", "qwen", "doubao", "gemini"],
    db: Session = Depends(get_db),
):
    delete_provider_secret(db, provider=provider)
    # 删掉库里的密钥后，环境变量里可能仍有一份在生效，要如实告诉管理员。
    secret = resolve_provider_secret(
        db,
        provider=provider,
        environment=os.environ,
        environment_key=LLM_PROVIDERS[provider].key_env,
    )
    return serialize_llm_api_key(provider, secret)


@router.get("/admin/ai-executions", response_model=list[schemas.AIExecutionLogOut])
def list_ai_executions(limit: int = Query(default=50, ge=1, le=200), db: Session = Depends(get_db)):
    return list_recent_executions(db, limit=limit)


@router.get("/admin/integrations", response_model=list[schemas.IntegrationStatusOut])
def list_integrations(db: Session = Depends(get_db)):
    return integration_status.integration_statuses(db)


@router.post("/admin/integrations/{code}/test", response_model=schemas.IntegrationTestOut)
def test_integration(
    code: Literal["llm", "legal_research", "case_retrieval"], db: Session = Depends(get_db)
):
    result = integration_status.test_integration_connection(code, db)
    db.commit()
    return result
