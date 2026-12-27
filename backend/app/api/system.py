"""系统接口：健康检查与工作区访问口令校验，不带口令也能访问。"""

from __future__ import annotations

import os
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException

from ..services.access_control import access_token_matches, configured_access_token
from ..services.startup_checks import EXPECTED_ALEMBIC_REVISION

router = APIRouter()


@router.get("/health")
def health() -> dict:
    release = os.getenv("RENDER_GIT_COMMIT") or os.getenv("GIT_COMMIT") or "local"
    return {
        "status": "ok",
        "service": "LexFlow MVP",
        "release": release[:12],
        "database_revision_required": EXPECTED_ALEMBIC_REVISION,
    }


@router.get("/access/status")
def access_status() -> dict[str, bool]:
    return {"required": bool(configured_access_token())}


@router.post("/access/verify")
def verify_access(x_lexflow_access: Annotated[str | None, Header()] = None) -> dict[str, bool]:
    if not access_token_matches(x_lexflow_access):
        raise HTTPException(
            status_code=401, detail={"code": "WORKSPACE_ACCESS_DENIED", "message": "访问口令无效。"}
        )
    return {"verified": True}
