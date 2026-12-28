"""路由共用的依赖：幂等键请求头、管理员校验、操作编号核对、法律研究错误转换。

按编号取案件、事实、争点等对象的函数在 services/lookup.py，不在这里：
服务提交事务后也要重新读取对象，而服务层不能反过来依赖接口层。
"""

from __future__ import annotations

import os
from typing import Annotated

from fastapi import Header, HTTPException

from ..services.access_control import header_token_matches
from ..services.legal_research import LegalResearchError

IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key")]


def require_admin_token(x_admin_token: Annotated[str | None, Header()] = None) -> None:
    """开发环境可以不设管理口令；生产环境没设就整体关闭管理入口，而不是放行。"""
    expected = os.getenv("ADMIN_SETTINGS_TOKEN", "").strip()
    runtime = os.getenv("LEXFLOW_ENV", "development").strip().lower()
    if not expected:
        if runtime in {"production", "prod"}:
            raise HTTPException(status_code=503, detail="管理员入口尚未初始化")
        return
    if not header_token_matches(x_admin_token, expected):
        raise HTTPException(status_code=403, detail="管理员凭证无效")


def require_same_operation(operation_id: str, idempotency_key: str | None) -> None:
    """请求头和正文的编号不一致时，无法判断这是重试还是新操作，只能拒绝。"""
    if idempotency_key is not None and idempotency_key.strip() != operation_id:
        raise HTTPException(status_code=409, detail="Idempotency-Key 与 operation_id 不一致")


def require_operation(
    operation_id: str, reason: str, idempotency_key: str | None
) -> tuple[str, str]:
    """采用、发布类操作必须带编号和理由；返回去掉首尾空白后的值。"""
    operation_id = operation_id.strip()
    reason = reason.strip()
    if not operation_id or not reason:
        raise HTTPException(status_code=422, detail="operation_id 和 reason 不能为空")
    require_same_operation(operation_id, idempotency_key)
    return operation_id, reason


def legal_research_http_error(error: LegalResearchError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=error.as_detail())
