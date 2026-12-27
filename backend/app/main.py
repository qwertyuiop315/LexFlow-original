"""应用入口：创建 FastAPI 应用，执行启动检查，挂上跨域与访问口令中间件，注册全部路由。"""

from __future__ import annotations

import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api import (
    admin,
    ai_legal_workbench,
    analyses,
    case_comparison,
    case_evidence,
    case_history,
    case_management,
    case_retrieval,
    case_stage,
    cases,
    content_matters,
    decision_traces,
    documents,
    evidence,
    facts,
    flagship,
    issues,
    legacy_labor_templates,
    legal_research,
    local_forensics,
    local_ocr,
    local_vision,
    memory_candidates,
    memory_library,
    pocket,
    reasoning,
    redactions,
    system,
    video_comparison,
    work_units,
)
from .services.access_control import access_token_matches, configured_access_token
from .services.demo_data import seed_demo_data
from .services.forensic_runs import recover_interrupted_runs
from .services.startup_checks import verify_database_revision, verify_runtime_configuration
from .services.video_comparison import recover_interrupted

# 不带访问口令也能打开的路径：部署平台的健康检查，以及输入口令之前的两步。
PUBLIC_PATHS = {"/health", "/access/status", "/access/verify"}
# 手机没有口令，靠会话号和令牌。电脑建移交的 /pocket/handoffs 不在里面，要口令。
PHONE_PATHS = ("/pocket/handoffs/", "/pocket/knowledge", "/pocket/assist/")

# 顺序就是匹配优先级，也决定接口文档里的排列；调整前先确认没有互相遮挡的路径。
ROUTE_MODULES = (
    case_retrieval,
    case_comparison,
    flagship,
    local_vision,
    local_ocr,
    local_forensics,
    ai_legal_workbench,
    video_comparison,
    evidence,
    content_matters,
    admin,
    reasoning,
    system,
    cases,
    work_units,
    facts,
    issues,
    analyses,
    memory_candidates,
    case_management,
    documents,
    redactions,
    case_evidence,
    case_stage,
    legacy_labor_templates,
    decision_traces,
    memory_library,
    legal_research,
    case_history,
    pocket,
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    verify_runtime_configuration()
    verify_database_revision()
    if os.getenv("LEXFLOW_LOCAL_VISION", "false").lower() == "true":
        # 上次退出时还在跑的本地任务不会再有结果，先标成失败，免得界面一直显示运行中。
        recover_interrupted_runs()
        recover_interrupted()
    # Demo fixtures are opt-in so a freshly migrated database remains empty.
    if os.getenv("LEXFLOW_SEED_DEMO", "false").strip().lower() in {"1", "true", "yes", "on"}:
        seed_demo_data()
    yield


app = FastAPI(title="LexFlow API", version="0.1.0", lifespan=lifespan)
for module in ROUTE_MODULES:
    app.include_router(module.router)

cors_origins = [
    item
    for item in re.split(
        r"[,\s]+",
        os.getenv(
            "CORS_ORIGINS",
            "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001",
        ).strip(),
    )
    if item
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_origin_regex=os.getenv("CORS_ORIGIN_REGEX") or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def opens_without_token(request: Request) -> bool:
    # 不能用 request.url：它是拿请求里的 Host 拼的，写个怪的 Host 就能冒充公开的路径。
    # 整个应用挂在 /api 下运行时，路径前面多一段，去掉再比。
    path = request.scope["path"].removeprefix(request.scope.get("root_path", ""))
    return path in PUBLIC_PATHS or path.startswith(PHONE_PATHS)


@app.middleware("http")
async def enforce_workspace_access(request: Request, call_next):
    if not configured_access_token() or request.method == "OPTIONS" or opens_without_token(request):
        return await call_next(request)
    if not access_token_matches(request.headers.get("X-LexFlow-Access")):
        return JSONResponse(
            status_code=401,
            content={
                "detail": {
                    "code": "WORKSPACE_ACCESS_REQUIRED",
                    "message": "需要有效的 LexFlow 访问口令。",
                }
            },
        )
    return await call_next(request)
