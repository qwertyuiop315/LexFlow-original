from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import (
    Body,
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from . import models, schemas
from .agents.decision_trace import create_trace
from .agents.document_parser import parse_document
from .agents.draft_agent import generate_draft
from .agents.evidence_agent import generate_evidences_with_llm
from .agents.legal_memory import memory_from_trace
from .agents.llm_provider import StructuredOutputError
from .agents.p0_workflow import (
    STANDARD_WORKFLOW,
    analysis_content,
    mock_facts,
    mock_issues,
    structured_analysis,
)
from .agents.p1_workflow import (
    P1_INITIAL_WORKFLOW,
    fact_extraction,
    issue_identification,
    legal_analysis,
    render_analysis,
)
from .agents.research_agent import generate_analysis
from .agents.risk_agent import generate_risk
from .agents.similarity_search import recommend_memories
from .api import case_comparison_router, case_retrieval_router, evidence_router, flagship_router
from .api.ai_legal_workbench import router as ai_legal_workbench_router
from .api.content_matters import router as content_matters_router
from .api.local_forensics import router as local_forensics_router
from .api.local_ocr import router as local_ocr_router
from .api.local_vision import router as local_vision_router
from .api.video_comparison import router as video_comparison_router
from .clock import utc_now
from .database import SessionLocal, engine, get_db
from .services.case_overview import build_case_overviews
from .services.case_retrieval import CaseRetrievalService
from .services.case_retrieval.errors import CaseRetrievalError
from .services.document_files import PreparedUpload, prepare_upload
from .services.legal_opinion import build_formal_legal_opinion, inspect_legal_opinion
from .services.legal_reasoning.context_builder import (
    LegalReasoningContextBuilder,
    analysis_reasoning_is_stale,
    reasoning_context_for_external,
)
from .services.legal_reasoning.errors import LegalReasoningRuntimeError
from .services.legal_research import LegalResearchError, LegalResearchService
from .services.legal_research.service import analysis_research_is_stale
from .services.material_scope import is_derived_document, source_documents
from .services.redaction import RedactionCandidate, RedactionService, entity_policy
from .services.redaction_gateway import (
    RedactionInputRequiredError,
    confirmed_redacted_material,
    redact_derived_text_for_external_llm,
    redacted_facts_for_external_llm,
    redacted_issue_for_external_llm,
)
from .services.report_docx import render_legal_opinion_docx
from .services.storage import (
    StorageError,
    StorageService,
    build_object_key,
    get_storage_service,
)
from .services.version_history import get_reasoning_trace, get_version_history
from .services.versioning import (
    CaseNotFoundError,
    ConcurrentVersionUpdateError,
    advance_material_version,
    compute_analysis_digest,
    publish_analysis_version,
    publish_fact_version,
    publish_issue_version,
    publish_report_version,
)
from .services.versioning.common import lock_case
from .services.workflow import (
    compare_and_log_workflow_states,
    compute_legacy_workflow_state,
    compute_workflow_state,
)
from .services.workflow.stale import current_analysis_lineage
from .utils import from_json, join_tags, log_event, split_tags, to_json

APP_DIR = Path(__file__).resolve().parent
MOCK_DIR = APP_DIR / "mock"
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    verify_runtime_configuration()
    verify_database_revision()
    if os.getenv("LEXFLOW_LOCAL_VISION", "false").lower() == "true":
        from .services.forensic_runs import recover_interrupted_runs

        recover_interrupted_runs()
        from .services.video_comparison import recover_interrupted

        recover_interrupted()
    # Demo fixtures are opt-in so a freshly migrated database remains empty.
    if os.getenv("LEXFLOW_SEED_DEMO", "false").strip().lower() in {"1", "true", "yes", "on"}:
        seed_demo_data()
    yield


app = FastAPI(title="LexFlow API", version="0.1.0", lifespan=lifespan)
app.include_router(case_retrieval_router)
app.include_router(case_comparison_router)
app.include_router(flagship_router)
app.include_router(local_vision_router)
app.include_router(local_ocr_router)
app.include_router(local_forensics_router)
app.include_router(ai_legal_workbench_router)
app.include_router(video_comparison_router)
app.include_router(evidence_router)
app.include_router(content_matters_router)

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


def verify_runtime_configuration(environment: dict[str, str] | None = None) -> None:
    values = environment if environment is not None else os.environ
    runtime = values.get("LEXFLOW_ENV", "development").strip().lower()
    if runtime not in {"production", "prod"}:
        return
    required = (
        "LEXFLOW_ACCESS_TOKEN",
        "ADMIN_SETTINGS_TOKEN",
        "API_KEY_ENCRYPTION_SECRET",
    )
    missing = [name for name in required if not values.get(name, "").strip()]
    if missing:
        raise RuntimeError(f"生产环境缺少安全配置：{', '.join(missing)}")
    weak = [
        name
        for name in ("LEXFLOW_ACCESS_TOKEN", "ADMIN_SETTINGS_TOKEN")
        if len(values.get(name, "").strip()) < 24
    ]
    if weak:
        raise RuntimeError(f"生产环境安全口令长度不足：{', '.join(weak)}")
    from .services.secret_store import SecretStoreError, validate_encryption_secret

    try:
        validate_encryption_secret(values)
    except SecretStoreError as exc:
        raise RuntimeError("生产环境 API_KEY_ENCRYPTION_SECRET 无效") from exc
    storage_provider = values.get("STORAGE_PROVIDER", "local").strip().lower()
    ephemeral_allowed = values.get("ALLOW_EPHEMERAL_STORAGE", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    persistent_local = (
        values.get("ALLOW_PERSISTENT_LOCAL_STORAGE", "false").strip().lower() == "true"
    )
    if persistent_local:
        upload_path = Path(values.get("UPLOAD_DIR", ""))
        if not values.get("UPLOAD_DIR", "").strip() or not upload_path.is_absolute():
            raise RuntimeError("持久化本地存储要求绝对路径 UPLOAD_DIR 和挂载的数据卷")
    if storage_provider in {"local", "filesystem"} and not (ephemeral_allowed or persistent_local):
        raise RuntimeError("生产环境不得使用临时本地存储")
    storage_requirements = {
        "vercel_blob": ("BLOB_READ_WRITE_TOKEN",),
        "blob": ("BLOB_READ_WRITE_TOKEN",),
        "r2": ("S3_ENDPOINT_URL", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY", "S3_BUCKET_NAME"),
        "s3": ("S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY", "S3_BUCKET_NAME"),
    }
    if storage_provider not in {"local", "filesystem", *storage_requirements}:
        raise RuntimeError(f"生产环境存储 Provider 无效：{storage_provider}")
    storage_missing = [
        name
        for name in storage_requirements.get(storage_provider, ())
        if not values.get(name, "").strip()
    ]
    if storage_missing:
        raise RuntimeError(f"生产环境存储配置不完整：{', '.join(storage_missing)}")
    if values.get("LEXFLOW_SEED_DEMO", "false").strip().lower() in {"1", "true", "yes", "on"}:
        raise RuntimeError("生产环境不得启用 LEXFLOW_SEED_DEMO")
    if values.get("ALLOW_LOCAL_AI_FALLBACK", "false").strip().lower() in {"1", "true", "yes", "on"}:
        raise RuntimeError("生产环境不得启用 ALLOW_LOCAL_AI_FALLBACK")


def configured_access_token() -> str:
    return os.getenv("LEXFLOW_ACCESS_TOKEN", "").strip()


def access_token_matches(provided: str | None) -> bool:
    expected = configured_access_token()
    return not expected or bool(provided and hmac.compare_digest(provided, expected))


@app.middleware("http")
async def enforce_workspace_access(request: Request, call_next):
    expected = configured_access_token()
    public_paths = {"/health", "/access/status", "/access/verify"}
    if not expected or request.method == "OPTIONS" or request.url.path in public_paths:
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


EXPECTED_ALEMBIC_REVISION = "0017_evidence_artifacts"


def verify_database_revision(bind=engine) -> None:
    """Refuse startup on unversioned or partially upgraded schemas."""
    inspector = inspect(bind)
    if "alembic_version" not in inspector.get_table_names():
        raise RuntimeError("数据库尚未纳入 Alembic 管理，请先执行经审计的数据迁移方案")
    with bind.connect() as connection:
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    if revision != EXPECTED_ALEMBIC_REVISION:
        actual = revision or "<empty>"
        raise RuntimeError(
            f"数据库 Alembic revision 为 {actual}，应用要求 {EXPECTED_ALEMBIC_REVISION}；请先完成正式迁移"
        )


def require_admin_token(x_admin_token: Annotated[str | None, Header()] = None) -> None:
    expected = os.getenv("ADMIN_SETTINGS_TOKEN", "").strip()
    runtime = os.getenv("LEXFLOW_ENV", "development").strip().lower()
    if not expected:
        if runtime in {"production", "prod"}:
            raise HTTPException(status_code=503, detail="管理员入口尚未初始化")
        return
    if not x_admin_token or not hmac.compare_digest(x_admin_token, expected):
        raise HTTPException(status_code=403, detail="管理员凭证无效")


def serialize_llm_settings(db: Session) -> schemas.LLMSettingsOut:
    from .services.llm.config import LLM_PROVIDERS, get_active_provider
    from .services.secret_store import resolve_provider_secret

    active = get_active_provider(db=db)
    providers = []
    for definition in LLM_PROVIDERS.values():
        secret = resolve_provider_secret(
            db,
            provider=definition.code,
            environment=os.environ,
            environment_key=definition.key_env,
        )
        providers.append(
            schemas.LLMProviderOption(
                code=definition.code,
                label=definition.label,
                default_model=definition.default_model,
                configured=secret.configured,
                key_source=secret.source,
                key_hint=secret.hint,
            )
        )
    return schemas.LLMSettingsOut(
        provider=active.name,
        model=active.model,
        source="database" if active.source == "database" else "environment",
        providers=providers,
    )


@app.get(
    "/admin/llm-settings",
    response_model=schemas.LLMSettingsOut,
    dependencies=[Depends(require_admin_token)],
)
def read_llm_settings(db: Session = Depends(get_db)):
    return serialize_llm_settings(db)


@app.put(
    "/admin/llm-settings",
    response_model=schemas.LLMSettingsOut,
    dependencies=[Depends(require_admin_token)],
)
def update_llm_settings(payload: schemas.LLMSettingsUpdate, db: Session = Depends(get_db)):
    from .services.llm.config import save_active_provider

    try:
        save_active_provider(db, provider=payload.provider, model=payload.model)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return serialize_llm_settings(db)


@app.put(
    "/admin/llm-api-keys/{provider}",
    response_model=schemas.LLMApiKeyStatus,
    dependencies=[Depends(require_admin_token)],
)
def update_llm_api_key(
    provider: Literal["openai", "claude", "glm", "deepseek", "kimi", "qwen", "doubao", "gemini"],
    payload: schemas.LLMApiKeyUpdate,
    db: Session = Depends(get_db),
):
    from .services.secret_store import SecretStoreError, save_provider_secret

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
    return schemas.LLMApiKeyStatus(
        provider=provider,
        configured=secret.configured,
        key_source=secret.source,
        key_hint=secret.hint,
    )


@app.delete(
    "/admin/llm-api-keys/{provider}",
    response_model=schemas.LLMApiKeyStatus,
    dependencies=[Depends(require_admin_token)],
)
def remove_llm_api_key(
    provider: Literal["openai", "claude", "glm", "deepseek", "kimi", "qwen", "doubao", "gemini"],
    db: Session = Depends(get_db),
):
    from .services.llm.config import LLM_PROVIDERS
    from .services.secret_store import delete_provider_secret, resolve_provider_secret

    delete_provider_secret(db, provider=provider)
    definition = LLM_PROVIDERS[provider]
    secret = resolve_provider_secret(
        db,
        provider=provider,
        environment=os.environ,
        environment_key=definition.key_env,
    )
    return schemas.LLMApiKeyStatus(
        provider=provider,
        configured=secret.configured,
        key_source=secret.source,
        key_hint=secret.hint,
    )


@app.get(
    "/admin/ai-executions",
    response_model=list[schemas.AIExecutionLogOut],
    dependencies=[Depends(require_admin_token)],
)
def list_ai_executions(limit: int = Query(default=50, ge=1, le=200), db: Session = Depends(get_db)):
    return (
        db.query(models.AIExecutionLog).order_by(models.AIExecutionLog.id.desc()).limit(limit).all()
    )


@app.get(
    "/admin/integrations",
    response_model=list[schemas.IntegrationStatusOut],
    dependencies=[Depends(require_admin_token)],
)
def list_integrations(db: Session = Depends(get_db)):
    from .services.integration_status import integration_statuses

    return integration_statuses(db)


@app.post(
    "/admin/integrations/{code}/test",
    response_model=schemas.IntegrationTestOut,
    dependencies=[Depends(require_admin_token)],
)
def test_integration(
    code: Literal["llm", "legal_research", "case_retrieval"], db: Session = Depends(get_db)
):
    from .services.integration_status import test_integration_connection

    result = test_integration_connection(code, db)
    db.commit()
    return result


@app.post("/cases/{case_id}/reasoning/generate", response_model=dict)
def generate_reasoning_snapshot(
    case_id: int,
    payload: dict = Body(...),
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    """Generate a controlled legal reasoning snapshot for this case."""
    from .services.legal_reasoning.errors import LegalReasoningRuntimeError
    from .services.legal_reasoning.review_service import LegalReasoningReviewService
    from .services.legal_reasoning.service import LegalReasoningService

    require_case(db, case_id)
    try:
        service = LegalReasoningService(db)
        snapshot = service.generate_reasoning_snapshot(case_id)
        review_service = LegalReasoningReviewService(db)
        workspace = review_service.get_workspace(case_id, snapshot.id)
        return workspace
    except LegalReasoningRuntimeError as error:
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail={"code": error.code, "message": str(error), "details": error.details},
        ) from error


@app.get("/cases/{case_id}/reasoning-snapshots/latest", response_model=dict)
def get_latest_reasoning_snapshot(case_id: int, db: Session = Depends(get_db)):
    from .services.legal_reasoning.review_service import LegalReasoningReviewService

    require_case(db, case_id)
    review_service = LegalReasoningReviewService(db)
    try:
        return review_service.get_workspace(case_id)
    except Exception:
        # no snapshot yet → return empty workspace shape
        db.rollback()
        return {
            "case_id": case_id,
            "active_snapshot": None,
            "snapshots": [],
            "claims": [],
            "elements": [],
            "issue_nodes": [],
        }


def seed_demo_data() -> None:
    db = SessionLocal()
    try:
        case_title = "李某诉刘某AI生成图片著作权侵权案"
        sample_text = (MOCK_DIR / "ai_generated_image_case.txt").read_text(encoding="utf-8")
        case = db.query(models.Case).filter(models.Case.title == case_title).first()
        legacy_case = (
            db.query(models.Case)
            .filter(models.Case.title == "王某诉上海某科技公司劳动仲裁案")
            .first()
        )
        migrated = False
        if case is None and legacy_case is not None:
            case = legacy_case
            migrated = True
            for item in [*case.todos, *case.work_records, *case.follow_ups]:
                db.delete(item)
            case.title = case_title
            case.claimant = "李某"
            case.employer = "刘某"
            case.status = "created"
            case.summary = sample_text
            case.raw_facts = sample_text
            case.claims = "停止网络传播、赔礼道歉，并赔偿经济损失及合理开支。"
            case.defenses = "被告主张涉案图片由生成式人工智能完成，不构成受著作权法保护的作品。"
            case.procedural_posture = "一审判决已生效，作为真实案例研究工作区"
            case.claim_amount = "500 元及合理开支"
            case.case_no = "（2023）京0491民初11279号"
            case.case_type = "AI生成图片著作权"
            case.stage = "事实核验"
            case.workflow_mode = "ai_case"

        if case is None:
            case = models.Case(
                title=case_title,
                claimant="李某",
                employer="刘某",
                status="created",
                summary=sample_text,
                raw_facts=sample_text,
                claims="停止网络传播、赔礼道歉，并赔偿经济损失及合理开支。",
                defenses="被告主张涉案图片由生成式人工智能完成，不构成受著作权法保护的作品。",
                procedural_posture="一审判决已生效，作为真实案例研究工作区",
                claim_amount="500 元及合理开支",
                case_no="（2023）京0491民初11279号",
                case_type="AI生成图片著作权",
                stage="事实核验",
                workflow_mode="ai_case",
            )
            db.add(case)
            db.flush()

        document = (
            db.query(models.Document)
            .filter(models.Document.case_id == case.id)
            .order_by(models.Document.id.asc())
            .first()
        )
        if document is None:
            document = models.Document(
                case_id=case.id,
                filename="ai_generated_image_case.txt",
                original_filename="ai_generated_image_case.txt",
                file_type="txt",
                mime_type="text/plain",
                raw_text=sample_text,
                processing_status="ready",
                parsed_json=to_json(
                    {
                        "file_name": "ai_generated_image_case.txt",
                        "file_type": "txt",
                        "keywords": [
                            "生成式人工智能",
                            "著作权",
                            "独创性",
                            "署名权",
                            "信息网络传播权",
                        ],
                        "preview": sample_text[:500],
                    }
                ),
            )
            db.add(document)
        elif migrated:
            document.filename = "ai_generated_image_case.txt"
            document.original_filename = "ai_generated_image_case.txt"
            document.file_type = "txt"
            document.mime_type = "text/plain"
            document.raw_text = sample_text
            document.processing_status = "ready"
            document.parsed_json = to_json(
                {
                    "file_name": "ai_generated_image_case.txt",
                    "file_type": "txt",
                    "keywords": ["生成式人工智能", "著作权", "独创性", "署名权", "信息网络传播权"],
                    "preview": sample_text[:500],
                }
            )
        if (
            migrated
            or not db.query(models.WorkflowEvent)
            .filter(
                models.WorkflowEvent.case_id == case.id,
                models.WorkflowEvent.event_type == "demo_seeded",
            )
            .first()
        ):
            log_event(db, case.id, "demo_seeded", "已内置AI生成图片著作权案件材料")
        db.commit()

        if not db.query(models.LegalMemory).first():
            memories = json.loads((MOCK_DIR / "sample_memory.json").read_text(encoding="utf-8"))
            for item in memories:
                db.add(
                    models.LegalMemory(
                        title=item["title"],
                        scenario=item["scenario"],
                        legal_issue=item["legal_issue"],
                        rule_summary=item["rule_summary"],
                        decision_pattern=item["decision_pattern"],
                        tags=join_tags(item.get("tags", [])),
                    )
                )
            db.commit()

        case = db.query(models.Case).filter(models.Case.title == case_title).first()
        if case:
            case.case_no = "（2023）京0491民初11279号"
            case.case_type = "AI生成图片著作权"
            case.stage = case.stage or "事实核验"
            case.handler = case.handler or "张律师"
            case.next_follow_up_at = case.next_follow_up_at or "2026-07-15"
            case.next_action = "核验提示词、参数、生成过程及首次发布页面的完整证据链。"

            if not case.todos:
                db.add_all(
                    [
                        models.CaseTodo(
                            case_id=case.id,
                            title="核验提示词与生成过程记录",
                            due_date="2026-07-15",
                            priority="高",
                        ),
                        models.CaseTodo(
                            case_id=case.id,
                            title="整理首次发布与被诉传播页面",
                            due_date="2026-07-18",
                            priority="普通",
                        ),
                    ]
                )
            if not case.work_records:
                db.add(
                    models.CaseWorkRecord(
                        case_id=case.id,
                        content="已完成判决、生成记录、首次发布页面和被诉传播页面的基础材料梳理。",
                    )
                )
            if not case.follow_ups:
                db.add(
                    models.CaseFollowUp(
                        case_id=case.id,
                        progress="已核对案号与裁判要点，等待补充完整提示词和参数迭代记录。",
                        next_action=case.next_action,
                        follow_up_at=case.next_follow_up_at,
                        stage=case.stage,
                    )
                )
            ensure_standard_work_units(db, case)
            db.commit()
    finally:
        db.close()


def require_case(db: Session, case_id: int) -> models.Case:
    case = (
        db.query(models.Case)
        .filter(
            models.Case.id == case_id,
            models.Case.deleted_at.is_(None),
        )
        .first()
    )
    if not case:
        raise HTTPException(status_code=404, detail="未找到案件")
    return case


def require_case_including_deleted(db: Session, case_id: int) -> models.Case:
    case = db.query(models.Case).filter(models.Case.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="未找到案件")
    return case


def serialize_document(document: models.Document) -> dict:
    return {
        "id": document.id,
        "case_id": document.case_id,
        "filename": document.filename,
        "file_type": document.file_type,
        "raw_text": document.raw_text,
        "parsed_json": from_json(document.parsed_json, {}),
        "uploaded_at": document.uploaded_at,
        "original_filename": document.original_filename,
        "mime_type": document.mime_type,
        "file_size": document.file_size,
        "checksum": document.checksum,
        "storage_provider": document.storage_provider,
        "storage_key": document.storage_key,
        "processing_status": document.processing_status,
        "extraction_error": document.extraction_error,
        "updated_at": document.updated_at or document.uploaded_at,
    }


def document_text_checksum(document: models.Document) -> str:
    """Fingerprint the parsed source text shown to a human reviewer.

    The upload checksum describes the binary object and can stay unchanged when
    parsing is corrected. A redaction record must instead become stale whenever
    the user-visible text changes.
    """
    return hashlib.sha256((document.raw_text or "").encode("utf-8")).hexdigest()


def serialize_redaction_item(item: models.RedactionItem) -> dict:
    return {
        "id": item.id,
        "redaction_id": item.redaction_id,
        "entity_type": item.entity_type,
        "canonical_entity_id": item.canonical_entity_id,
        "risk_level": item.risk_level,
        "default_action": entity_policy(item.entity_type).default_action,
        "detection_method": item.detection_method,
        "requires_confirmation": bool(item.requires_confirmation),
        "start_offset": item.start_offset,
        "end_offset": item.end_offset,
        "replacement": item.replacement,
        "action": item.action,
        "confidence": float(item.confidence or 0),
        "rule_code": item.rule_code,
        "review_status": item.review_status,
        "original_fingerprint": item.original_fingerprint,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def serialize_redaction(record: models.RedactionRecord) -> dict:
    source_current = (
        document_text_checksum(record.document) == record.source_checksum
        and record.source_material_version == record.case.material_version
        and record.status not in {"stale", "superseded", "cancelled"}
    )
    return {
        "id": record.id,
        "case_id": record.case_id,
        "document_id": record.document_id,
        "source_checksum": record.source_checksum,
        "version": record.version,
        "status": record.status,
        "redacted_text": record.redacted_text,
        "analysis_mode": record.analysis_mode,
        "detection_mode": record.detection_mode,
        "policy": record.policy,
        "error_code": record.error_code,
        "error_message": record.error_message,
        "source_material_version": record.source_material_version,
        "confirmed_at": record.confirmed_at,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
        "source_current": source_current,
        "items": [
            serialize_redaction_item(item)
            for item in sorted(record.items, key=lambda value: (value.start_offset, value.id))
        ],
    }


def require_redaction(db: Session, redaction_id: int) -> models.RedactionRecord:
    record = (
        db.query(models.RedactionRecord).filter(models.RedactionRecord.id == redaction_id).first()
    )
    if not record:
        raise HTTPException(status_code=404, detail="未找到脱敏版本")
    require_case(db, record.case_id)
    return record


def fork_confirmed_redaction(
    db: Session,
    record: models.RedactionRecord,
    *,
    reason: str,
    source: str,
) -> tuple[models.RedactionRecord, dict[int, int]]:
    """Create an editable revision without overwriting confirmed history."""
    if record.status != "confirmed":
        return record, {item.id: item.id for item in record.items}
    next_version = (
        db.query(models.RedactionRecord.version)
        .filter(
            models.RedactionRecord.case_id == record.case_id,
            models.RedactionRecord.document_id == record.document_id,
        )
        .order_by(models.RedactionRecord.version.desc())
        .limit(1)
        .scalar()
        or 0
    ) + 1
    revision = models.RedactionRecord(
        case_id=record.case_id,
        document_id=record.document_id,
        source_checksum=record.source_checksum,
        version=next_version,
        status="draft",
        redacted_text=record.redacted_text,
        analysis_mode="redacted",
        detection_mode=record.detection_mode,
        policy=record.policy,
        source_material_version=record.case.material_version,
    )
    db.add(revision)
    db.flush()
    item_ids: dict[int, int] = {}
    for item in record.items:
        cloned = models.RedactionItem(
            redaction_id=revision.id,
            entity_type=item.entity_type,
            canonical_entity_id=item.canonical_entity_id,
            risk_level=item.risk_level,
            detection_method=item.detection_method,
            requires_confirmation=item.requires_confirmation,
            start_offset=item.start_offset,
            end_offset=item.end_offset,
            replacement=item.replacement,
            action=item.action,
            confidence=item.confidence,
            rule_code=item.rule_code,
            review_status=item.review_status,
            original_fingerprint=item.original_fingerprint,
        )
        db.add(cloned)
        db.flush()
        item_ids[item.id] = cloned.id
    version_result = advance_material_version(
        db,
        record.case_id,
        reason=reason,
        source=source,
    )
    revision.source_material_version = version_result.new_version
    db.add(
        models.WorkflowEvent(
            case_id=record.case_id,
            event_type="redaction_revision_created",
            message="已从确认版本创建新的脱敏修订版本",
            payload_json=to_json(
                {
                    "parent_redaction_id": record.id,
                    "redaction_id": revision.id,
                    "version": revision.version,
                    "source": source,
                }
            ),
        )
    )
    return revision, item_ids


def redaction_candidates(items: list[models.RedactionItem]) -> list[RedactionCandidate]:
    return [
        RedactionCandidate(
            entity_type=item.entity_type,
            start_offset=item.start_offset,
            end_offset=item.end_offset,
            replacement=item.replacement,
            action=item.action,
            confidence=float(item.confidence or 0),
            rule_code=item.rule_code,
            original_fingerprint=item.original_fingerprint,
            canonical_entity_id=item.canonical_entity_id,
            risk_level=item.risk_level,
            detection_method=item.detection_method,
            requires_confirmation=bool(item.requires_confirmation),
        )
        for item in items
    ]


def refresh_redaction_preview(record: models.RedactionRecord) -> None:
    service = RedactionService()
    try:
        record.redacted_text = service.build_preview(
            record.document.raw_text or "", redaction_candidates(record.items)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    record.updated_at = utc_now()


def case_subject_aliases(db: Session, case_id: int) -> dict[str, str]:
    """Reuse case-scoped aliases without reading or duplicating plaintext."""
    current_material_version = (
        db.query(models.Case.material_version)
        .filter(
            models.Case.id == case_id,
        )
        .scalar()
    )
    items = (
        db.query(models.RedactionItem)
        .join(models.RedactionRecord)
        .filter(
            models.RedactionRecord.case_id == case_id,
            models.RedactionRecord.status.notin_(["superseded", "cancelled"]),
            models.RedactionRecord.source_material_version == current_material_version,
            models.RedactionItem.action == "consistent_alias",
        )
        .order_by(models.RedactionItem.updated_at.asc(), models.RedactionItem.id.asc())
        .all()
    )
    aliases: dict[str, str] = {}
    for item in items:
        if not item.replacement:
            continue
        aliases[item.original_fingerprint] = item.replacement
        if item.canonical_entity_id:
            aliases[item.canonical_entity_id] = item.replacement
    return aliases


def create_redaction_record(
    db: Session,
    case: models.Case,
    document: models.Document,
    *,
    force: bool = False,
    detection_mode: str = "REGEX_ONLY",
) -> models.RedactionRecord:
    # REGEX_AND_LLM: run regex first, then attempt LLM semantic detection.
    # LLM detection is best-effort; failures keep the regex-only result.
    use_llm = detection_mode == "REGEX_AND_LLM"
    if not (document.raw_text or "").strip():
        raise HTTPException(
            status_code=422,
            detail=document.extraction_error or "未提取到有效文本；不支持扫描件或图片文字识别",
        )
    source_checksum = document_text_checksum(document)
    records = (
        db.query(models.RedactionRecord)
        .filter(
            models.RedactionRecord.case_id == case.id,
            models.RedactionRecord.document_id == document.id,
        )
        .order_by(models.RedactionRecord.version.desc())
        .all()
    )
    for previous in records:
        if previous.source_checksum != source_checksum and previous.status != "superseded":
            previous.status = "superseded"
            previous.updated_at = utc_now()
    current = next(
        (
            item
            for item in records
            if item.source_checksum == source_checksum and item.status != "superseded"
        ),
        None,
    )
    if current and not force:
        return current
    if current:
        current.status = "superseded"
        current.updated_at = utc_now()
    next_version = max((item.version for item in records), default=0) + 1
    service = RedactionService()
    subject_names = [case.claimant, case.employer]
    aliases = case_subject_aliases(db, case.id)
    candidates = service.detect(
        document.raw_text or "",
        subject_names=subject_names,
        aliases=aliases,
    )

    # Optional semantic enhancement.  The fast local detector always runs
    # first; AI is explicit because it adds latency and may cross a configured
    # external-model boundary.  Failure never discards the local result.
    if use_llm:
        try:
            import json as _json

            from .services.llm.gateway import LLMGateway

            doc_text = (document.raw_text or "")[:20000]
            llm_messages = [
                {
                    "role": "system",
                    "content": (
                        "你是法律文书隐私实体识别器。只提取原文中真实出现的自然人姓名和企业名称，"
                        "不得把角色词、法院名称、政府机关或普通名词当作企业。输出严格 JSON。"
                    ),
                },
                {
                    "role": "user",
                    "content": f"""识别以下法律文本中的实体并标注角色：

{doc_text}

输出格式：
{{"entities":[
  {{"text":"张三","type":"自然人姓名","role":"原告","confidence":0.9}},
  {{"text":"某科技公司","type":"企业名称","role":"被告","confidence":0.9}}
]}}
只返回JSON。""",
                },
            ]
            gateway = LLMGateway(db=db)
            llm_content, _ = gateway.generate(
                messages=llm_messages,
                task_type="redaction_llm_detection",
                json_schema={
                    "type": "object",
                    "properties": {
                        "entities": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "text": {"type": "string"},
                                    "type": {"type": "string", "enum": ["自然人姓名", "企业名称"]},
                                    "role": {"type": "string"},
                                    "confidence": {"type": "number"},
                                },
                                "required": ["text", "type", "confidence"],
                            },
                        },
                    },
                    "required": ["entities"],
                },
            )
            llm_result = _json.loads(llm_content)
            candidates = service.detect_with_llm(
                document.raw_text or "",
                llm_result,
                subject_names=subject_names,
                aliases=aliases,
            )
        except Exception as error:
            logger.warning(
                "Semantic redaction enhancement failed; local result retained case_id=%s document_id=%s error=%s",
                case.id,
                document.id,
                error.__class__.__name__,
            )

    record = models.RedactionRecord(
        case_id=case.id,
        document_id=document.id,
        source_checksum=source_checksum,
        version=next_version,
        status="detected",
        analysis_mode="redacted",
        detection_mode=detection_mode,
        policy="BALANCED",
        source_material_version=case.material_version,
    )
    db.add(record)
    db.flush()
    for candidate in candidates:
        db.add(
            models.RedactionItem(
                redaction_id=record.id,
                entity_type=candidate.entity_type,
                canonical_entity_id=candidate.canonical_entity_id,
                risk_level=candidate.risk_level,
                detection_method=candidate.detection_method,
                requires_confirmation=candidate.requires_confirmation,
                start_offset=candidate.start_offset,
                end_offset=candidate.end_offset,
                replacement=candidate.replacement,
                action=candidate.action,
                confidence=candidate.confidence,
                rule_code=candidate.rule_code,
                review_status="待确认",
                original_fingerprint=candidate.original_fingerprint,
            )
        )
    db.flush()
    refresh_redaction_preview(record)
    return record


def _save_upload_failure_document(
    db: Session,
    case_id: int,
    prepared: PreparedUpload,
    storage_provider: str,
    message: str,
) -> models.Document:
    document = models.Document(
        case_id=case_id,
        filename=prepared.safe_filename,
        original_filename=prepared.original_filename,
        file_type=prepared.file_type,
        mime_type=prepared.mime_type,
        file_size=prepared.file_size,
        checksum=prepared.checksum,
        storage_provider=storage_provider,
        processing_status="upload_failed",
        raw_text="",
        parsed_json="{}",
        updated_at=utc_now(),
    )
    document.extraction_error = message[:1000]
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def persist_prepared_document(
    db: Session,
    case_id: int,
    prepared: PreparedUpload,
    storage: StorageService | None = None,
    operation_id: str | None = None,
    reviewed_text: str | None = None,
) -> models.Document:
    storage = storage or get_storage_service()
    duplicate = (
        db.query(models.Document)
        .filter(
            models.Document.case_id == case_id,
            models.Document.checksum == prepared.checksum,
            models.Document.processing_status != "upload_failed",
        )
        .first()
    )
    if duplicate:
        prepared.close()
        raise HTTPException(
            status_code=409,
            detail=f"同一案件已上传相同文件：{duplicate.original_filename or duplicate.filename}",
        )

    document = models.Document(
        case_id=case_id,
        filename=prepared.safe_filename,
        original_filename=prepared.original_filename,
        file_type=prepared.file_type,
        mime_type=prepared.mime_type,
        file_size=prepared.file_size,
        checksum=prepared.checksum,
        storage_provider=storage.provider_name,
        processing_status="uploaded",
        raw_text="",
        parsed_json="{}",
        updated_at=utc_now(),
    )
    db.add(document)
    try:
        db.flush()
    except Exception as exc:
        db.rollback()
        prepared.close()
        raise HTTPException(status_code=500, detail="材料记录创建失败，未上传原始文件") from exc

    key = build_object_key(case_id, document.id, prepared.checksum, prepared.safe_filename)
    try:
        storage.put(key, prepared.stream, prepared.mime_type)
    except StorageError as exc:
        # A provider may finish writing and then fail while acknowledging the
        # upload. Deleting an absent key is safe for supported backends, so
        # always attempt compensation instead of relying on the local flag.
        with suppress(StorageError):
            storage.delete(key)
        db.rollback()
        _save_upload_failure_document(db, case_id, prepared, storage.provider_name, str(exc))
        prepared.close()
        raise HTTPException(
            status_code=502, detail="原始文件上传失败，材料记录已保留以便重试"
        ) from exc

    document.storage_key = key
    document.processing_status = "parsing"
    document.extraction_error = ""
    document.updated_at = utc_now()
    temporary: Path | None = None
    try:
        temporary = storage.download_to_temp(key, suffix=f".{prepared.file_type}")
        parsed = parse_document(temporary)
        parsed["parsed_json"]["file_name"] = prepared.original_filename
        if reviewed_text is not None:
            parsed["parsed_json"]["ocr_review"] = {
                "original_recognized_text": parsed["raw_text"],
                "reviewed_text": reviewed_text,
                "text_modified": reviewed_text != parsed["raw_text"],
                "source_sha256": prepared.checksum,
                "reviewed_at": utc_now().isoformat(),
            }
            parsed["raw_text"] = reviewed_text
        document.raw_text = parsed["raw_text"]
        document.parsed_json = to_json(parsed["parsed_json"])
        document.processing_status = "ready"
        document.extraction_error = ""
        document.updated_at = utc_now()
    except Exception as exc:
        document.processing_status = "parse_failed"
        document.extraction_error = f"文件解析失败：{exc}"[:1000]
        document.updated_at = utc_now()

    try:
        db.flush()
        advance_material_version(
            db,
            case_id,
            reason="新增并解析案件材料",
            source="document_upload",
            operation_id=operation_id,
        )
        if (document.raw_text or "").strip():
            case = require_case(db, case_id)
            create_redaction_record(db, case, document)
        db.commit()
        db.refresh(document)
    except Exception as exc:
        db.rollback()
        with suppress(StorageError):
            storage.delete(key)
        raise HTTPException(
            status_code=500, detail="材料事务保存失败，已回滚数据库并清理上传对象"
        ) from exc
    finally:
        prepared.close()
        if temporary:
            temporary.unlink(missing_ok=True)
    return document


def persist_upload(
    db: Session,
    case_id: int,
    upload: UploadFile,
    storage: StorageService | None = None,
    operation_id: str | None = None,
) -> models.Document:
    return persist_prepared_document(
        db,
        case_id,
        prepare_upload(upload),
        storage,
        operation_id=operation_id,
    )


def serialize_output(output: models.AIOutput, db: Session | None = None) -> dict:
    meta = from_json(output.meta_json, {})
    llm = meta.get("llm") or (meta.get("structured") or {}).get("_llm", {})
    reviewed_content = output.content
    if db is not None:
        trace = (
            db.query(models.DecisionTrace)
            .filter(
                models.DecisionTrace.ai_output_id == output.id,
                models.DecisionTrace.action == "修改",
            )
            .order_by(
                models.DecisionTrace.created_at.desc(),
                models.DecisionTrace.id.desc(),
            )
            .first()
        )
        if trace and trace.human_revision:
            reviewed_content = trace.human_revision
    return {
        "id": output.id,
        "case_id": output.case_id,
        "output_type": output.output_type,
        "title": output.title,
        "content": output.content,
        "reviewed_content": reviewed_content,
        "meta_json": meta,
        "execution_mode": llm.get(
            "execution_mode", "fallback" if llm.get("provider") == "local-fallback" else "llm"
        ),
        "work_unit_id": output.work_unit_id,
        "review_status": output.review_status,
        "version": output.version,
        "material_version": output.material_version,
        "fact_version": output.fact_version,
        "issue_version": output.issue_version,
        "analysis_version": output.analysis_version,
        "report_version": output.report_version,
        "input_snapshot_json": from_json(output.input_snapshot_json, {}),
        "created_at": output.created_at,
    }


def serialize_trace(trace: models.DecisionTrace) -> dict:
    return {
        "id": trace.id,
        "case_id": trace.case_id,
        "ai_output_id": trace.ai_output_id,
        "ai_suggestion": trace.ai_suggestion,
        "human_revision": trace.human_revision,
        "revision_reason": trace.revision_reason,
        "tags": split_tags(trace.tags),
        "work_unit_id": trace.work_unit_id,
        "action": trace.action,
        "object_type": trace.object_type,
        "object_id": trace.object_id,
        "created_at": trace.created_at,
    }


def serialize_memory(memory: models.LegalMemory) -> dict:
    return {
        "id": memory.id,
        "title": memory.title,
        "scenario": memory.scenario,
        "legal_issue": memory.legal_issue,
        "rule_summary": memory.rule_summary,
        "decision_pattern": memory.decision_pattern,
        "tags": split_tags(memory.tags),
        "source_trace_id": memory.source_trace_id,
        "source_work_unit_id": memory.source_work_unit_id,
        "category": memory.category,
        "status": memory.status,
        "review_reason": memory.review_reason,
        "created_at": memory.created_at,
    }


def serialize_work_unit(unit: models.WorkUnit) -> dict:
    return {
        "id": unit.id,
        "case_id": unit.case_id,
        "code": unit.code,
        "title": unit.title,
        "sequence": unit.sequence,
        "status": unit.status,
        "description": unit.description,
        "input_json": from_json(unit.input_json, {}),
        "output_json": from_json(unit.output_json, {}),
        "ai_output_id": unit.ai_output_id,
        "parent_issue_id": unit.parent_issue_id,
        "version": unit.version,
        "reviewer": unit.reviewer,
        "reviewed_at": unit.reviewed_at,
        "created_at": unit.created_at,
        "updated_at": unit.updated_at,
    }


def serialize_fact(item: models.CaseFact) -> dict:
    return {
        "id": item.id,
        "case_id": item.case_id,
        "work_unit_id": item.work_unit_id,
        "category": item.category,
        "ai_fact": item.ai_fact,
        "human_fact": item.human_fact,
        "source_document": item.source_document,
        "status": item.status,
        "confidence": item.confidence,
        "material_version": item.material_version,
        "fact_version": item.fact_version,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def serialize_issue(item: models.CaseIssue) -> dict:
    return {
        "id": item.id,
        "case_id": item.case_id,
        "work_unit_id": item.work_unit_id,
        "title": item.title,
        "description": item.description,
        "analysis_hint": item.analysis_hint,
        "issue_type": item.issue_type or "一般法律争点",
        "elements": from_json(item.elements_json, []),
        "burden_of_proof": from_json(item.burden_of_proof_json, []),
        "source": item.source,
        "status": item.status,
        "importance": item.importance,
        "related_facts": from_json(item.related_facts, []),
        "related_fact_ids": [str(value) for value in from_json(item.related_fact_ids, [])],
        "fact_version": item.fact_version,
        "issue_version": item.issue_version,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def ensure_standard_work_units(db: Session, case: models.Case) -> list[models.WorkUnit]:
    existing = {item.code for item in case.work_units}
    for sequence, (code, title, description) in enumerate(STANDARD_WORKFLOW, start=1):
        if code not in existing:
            db.add(
                models.WorkUnit(
                    case_id=case.id,
                    code=code,
                    title=title,
                    description=description,
                    sequence=sequence,
                    status="待处理",
                )
            )
    db.flush()
    return (
        db.query(models.WorkUnit)
        .filter(models.WorkUnit.case_id == case.id)
        .order_by(models.WorkUnit.sequence)
        .all()
    )


def ensure_ai_case_workflow(db: Session, case: models.Case) -> list[models.WorkUnit]:
    existing = {item.code for item in case.work_units}
    for sequence, (code, title, description) in enumerate(P1_INITIAL_WORKFLOW, start=1):
        if code not in existing:
            db.add(
                models.WorkUnit(
                    case_id=case.id,
                    code=code,
                    title=title,
                    description=description,
                    sequence=sequence,
                    status="待处理",
                )
            )
    db.flush()
    return (
        db.query(models.WorkUnit)
        .filter(models.WorkUnit.case_id == case.id)
        .order_by(models.WorkUnit.sequence)
        .all()
    )


def ensure_case_workflow(db: Session, case: models.Case) -> list[models.WorkUnit]:
    if case.workflow_mode == "ai_case":
        return ensure_ai_case_workflow(db, case)
    return ensure_standard_work_units(db, case)


def current_facts(db: Session, case: models.Case) -> list[models.CaseFact]:
    query = db.query(models.CaseFact).filter(models.CaseFact.case_id == case.id)
    if case.workflow_mode == "ai_case":
        query = query.filter(models.CaseFact.fact_version == case.fact_version)
    return query.order_by(models.CaseFact.created_at.asc()).all()


def current_issues(db: Session, case: models.Case) -> list[models.CaseIssue]:
    query = db.query(models.CaseIssue).filter(models.CaseIssue.case_id == case.id)
    if case.workflow_mode == "ai_case":
        query = query.filter(models.CaseIssue.issue_version == case.issue_version)
    return query.order_by(models.CaseIssue.created_at.asc()).all()


def case_material_text(db: Session, case: models.Case) -> str:
    documents = db.query(models.Document).filter(models.Document.case_id == case.id).all()
    documents = source_documents(documents)
    parts = [f"[{item.filename}]\n{item.raw_text}" for item in documents if item.raw_text]
    if case.raw_facts and case.raw_facts not in "\n".join(parts):
        parts.insert(0, f"[用户原始事实]\n{case.raw_facts}")
    elif case.summary and case.summary not in "\n".join(parts):
        parts.insert(0, f"[案件登记]\n{case.summary}")
    return "\n\n".join(parts) or "尚未提供可解析的案件事实。"


def next_output_version(db: Session, unit: models.WorkUnit) -> int:
    latest = (
        db.query(models.AIOutput.version)
        .filter(models.AIOutput.work_unit_id == unit.id)
        .order_by(models.AIOutput.version.desc())
        .first()
    )
    return (latest[0] if latest else 0) + 1


def validate_related_fact_ids(case: models.Case, values: list[str], db: Session) -> list[str]:
    available = {str(item.id) for item in current_facts(db, case) if item.status != "已驳回"}
    normalized = [str(value).strip() for value in values if str(value).strip()]
    invalid = [value for value in normalized if value not in available]
    if invalid:
        raise HTTPException(
            status_code=400, detail=f"关联事实 ID 不存在或已驳回：{', '.join(invalid)}"
        )
    return list(dict.fromkeys(normalized))


def mark_work_unit_failed(
    db: Session,
    case: models.Case,
    unit: models.WorkUnit,
    error: StructuredOutputError,
    *,
    input_snapshot: dict | None = None,
) -> models.WorkUnit:
    unit.status = "失败"
    snapshot = dict(input_snapshot or {})
    snapshot.setdefault("material_version", case.material_version)
    snapshot.setdefault("fact_version", case.fact_version)
    snapshot.setdefault("issue_version", case.issue_version)
    payload = {
        "error": {"code": error.code, "message": str(error), "attempts": error.attempts},
        "retryable": getattr(error, "retryable", True),
        "input_snapshot": snapshot,
    }
    unit.output_json = to_json(payload)
    log_event(
        db,
        case.id,
        "structured_ai_failed",
        f"{unit.title} 执行失败，可重新运行",
        {"work_unit_id": unit.id, "code": error.code},
    )
    return unit


def mark_redaction_input_blocked(
    db: Session,
    case: models.Case,
    unit: models.WorkUnit,
    error: RedactionInputRequiredError,
) -> models.WorkUnit:
    prerequisite_codes = {
        "NO_CONFIRMED_REDACTION",
        "REDACTION_NOT_REVIEWED",
        "REDACTION_SOURCE_VERSION_MISMATCH",
        "REDACTION_STALE",
    }
    if unit.code != "fact_extraction" or error.code not in prerequisite_codes:
        return mark_work_unit_failed(
            db,
            case,
            unit,
            StructuredOutputError(str(error), code=error.code, attempts=0),
            input_snapshot={
                "material_version": case.material_version,
                "fact_version": case.fact_version,
                "issue_version": case.issue_version,
            },
        )
    # Missing redaction review is an expected workflow prerequisite, not an AI
    # execution failure. Keeping it out of the failed state prevents a task
    # created before redaction confirmation from poisoning every later material
    # version. The blocked payload remains auditable and the run endpoint still
    # returns an actionable 409 response to premature callers.
    unit.status = "待处理"
    unit.output_json = to_json(
        {
            "blocked": {"code": error.code, "message": str(error), "attempts": 0},
            "retryable": True,
            "input_snapshot": {
                "material_version": case.material_version,
                "fact_version": case.fact_version,
                "issue_version": case.issue_version,
            },
        }
    )
    log_event(
        db,
        case.id,
        "fact_extraction_blocked",
        "事实整理正在等待脱敏版本确认",
        {"work_unit_id": unit.id, "code": error.code},
    )
    return unit


REDACTION_PREREQUISITE_CODES = {
    "NO_CONFIRMED_REDACTION",
    "REDACTION_NOT_REVIEWED",
    "REDACTION_SOURCE_VERSION_MISMATCH",
    "REDACTION_STALE",
}


def work_unit_redaction_prerequisite_code(unit: models.WorkUnit) -> str:
    payload = from_json(unit.output_json, {})
    if payload.get("waiting_for") == "redaction_confirmation":
        return "REDACTION_NOT_REVIEWED"
    detail = payload.get("blocked") or payload.get("error") or {}
    code = str(detail.get("code") or "")
    return code if code in REDACTION_PREREQUISITE_CODES else ""


def recover_fact_unit_after_redaction(db: Session, case: models.Case) -> bool:
    """Make a historically blocked fact task runnable once redaction is safe."""
    unit = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case.id,
            models.WorkUnit.code == "fact_extraction",
        )
        .first()
    )
    if not unit or not work_unit_redaction_prerequisite_code(unit):
        return False
    try:
        confirmed_redacted_material(db, case)
    except RedactionInputRequiredError:
        return False
    previous = from_json(unit.output_json, {})
    unit.status = "需重新生成"
    unit.output_json = to_json(
        {
            "ready": True,
            "reason": "redaction_confirmed",
            "input_snapshot": {
                "material_version": case.material_version,
                "fact_version": case.fact_version,
                "issue_version": case.issue_version,
            },
            "previous_block": previous.get("blocked") or previous.get("error"),
        }
    )
    log_event(
        db,
        case.id,
        "fact_extraction_ready",
        "脱敏版本已确认，事实整理任务可以开始",
        {"work_unit_id": unit.id, "material_version": case.material_version},
    )
    return True


def facts_are_confirmed(db: Session, case: models.Case) -> bool:
    facts = current_facts(db, case)
    return (
        bool(facts)
        and all(item.status in {"已确认", "已驳回"} for item in facts)
        and any(item.status == "已确认" for item in facts)
    )


def issues_are_confirmed(db: Session, case: models.Case) -> bool:
    issues = current_issues(db, case)
    reviewed_statuses = {"人工确认", "分析中", "已完成"}
    return (
        bool(issues)
        and all(item.status in reviewed_statuses for item in issues)
        and any(item.status in reviewed_statuses for item in issues)
    )


def current_analysis_outputs(
    db: Session,
    case: models.Case,
    *,
    analysis_version: int | None = None,
) -> list[models.AIOutput]:
    """Return the latest current-version legal analysis for each confirmed issue."""
    issue_ids = {
        item.id
        for item in current_issues(db, case)
        if item.status in {"人工确认", "分析中", "已完成"}
    }
    if not issue_ids:
        return []
    units = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case.id,
            models.WorkUnit.code.like("legal_analysis:%"),
        )
        .all()
    )
    outputs: list[models.AIOutput] = []
    for unit in units:
        if unit.parent_issue_id not in issue_ids:
            continue
        query = db.query(models.AIOutput).filter(
            models.AIOutput.work_unit_id == unit.id,
            models.AIOutput.output_type == "legal_analysis",
            models.AIOutput.fact_version == case.fact_version,
            models.AIOutput.issue_version == case.issue_version,
        )
        if analysis_version is not None:
            query = query.filter(
                models.AIOutput.material_version == case.material_version,
                models.AIOutput.analysis_version == analysis_version,
            )
        output = query.order_by(models.AIOutput.version.desc()).first()
        if output:
            outputs.append(output)
    return outputs


def latest_unit_output(
    db: Session,
    unit: models.WorkUnit,
    output_type=None,
):
    query = db.query(models.AIOutput).filter(models.AIOutput.work_unit_id == unit.id)
    if output_type:
        query = query.filter(models.AIOutput.output_type == output_type)
    return query.order_by(models.AIOutput.version.desc(), models.AIOutput.id.desc()).first()


def require_current_analysis_output(
    db: Session,
    case: models.Case,
    output: models.AIOutput,
) -> models.WorkUnit:
    unit = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.id == output.work_unit_id,
            models.WorkUnit.case_id == case.id,
        )
        .first()
    )
    if not unit or not unit.code.startswith("legal_analysis:"):
        raise HTTPException(status_code=400, detail="该输出未关联逐项法律分析任务")
    latest = latest_unit_output(db, unit, "legal_analysis")
    if not latest or latest.id != output.id:
        raise HTTPException(
            status_code=409, detail="该分析已成为历史版本，请切换到最新版本后再复核"
        )
    if output.fact_version != case.fact_version or output.issue_version != case.issue_version:
        raise HTTPException(
            status_code=409, detail="事实或争点已更新，请重新运行该项法律分析后再复核"
        )
    if analysis_research_is_stale(db, output, case):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LEGAL_RESEARCH_RUN_STALE",
                "message": "法律研究版本或 adopted citations 已变化，请重新运行分析",
            },
        )
    if analysis_reasoning_is_stale(db, output, case):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LEGAL_REASONING_CONTEXT_STALE",
                "message": "法律推理版本或律师修订内容已变化，请重新运行分析",
            },
        )
    current_issue_ids = {
        item.id
        for item in current_issues(db, case)
        if item.status in {"人工确认", "分析中", "已完成"}
    }
    if unit.parent_issue_id not in current_issue_ids:
        raise HTTPException(
            status_code=409, detail="关联争点已更新，请重新加载案件并运行当前争点分析"
        )
    return unit


def reconcile_ai_case_workflow(db: Session, case: models.Case) -> dict:
    """Keep aggregate work-unit states aligned with reviewed child records.

    Earlier versions updated facts, issues, and AI outputs without updating the
    corresponding work unit. Reconciliation also repairs those existing cases
    whenever their workspace is loaded.
    """
    if case.workflow_mode != "ai_case":
        return {
            "facts_confirmed": False,
            "issues_confirmed": False,
            "approved_analysis_count": 0,
            "analysis_count": 0,
            "report_ready": False,
            "report_current": False,
        }

    facts_confirmed = facts_are_confirmed(db, case)
    issues_confirmed = issues_are_confirmed(db, case)
    units = db.query(models.WorkUnit).filter(models.WorkUnit.case_id == case.id).all()
    fact_unit = next((item for item in units if item.code == "fact_extraction"), None)
    issue_unit = next((item for item in units if item.code == "issue_identification"), None)
    # Self-heal cases created by older releases, where an expected redaction
    # prerequisite was persisted as a permanent fact-extraction failure.
    if fact_unit and work_unit_redaction_prerequisite_code(fact_unit):
        recover_fact_unit_after_redaction(db, case)
    if fact_unit and facts_confirmed and fact_unit.status in {"待人工复核", "待处理", "失败"}:
        fact_unit.status = "已完成"
    if issue_unit and issues_confirmed and issue_unit.status in {"待人工复核", "待处理", "失败"}:
        issue_unit.status = "已完成"

    outputs = current_analysis_outputs(db, case)
    outputs_by_unit = {item.work_unit_id: item for item in outputs}
    approved_statuses = {"已接受", "已修改"}
    for unit in units:
        if not unit.code.startswith("legal_analysis:"):
            continue
        output = outputs_by_unit.get(unit.id)
        if not output:
            continue
        if output.review_status in approved_statuses:
            unit.status = "已批准"
        elif output.review_status == "待复核":
            unit.status = "待人工复核"
        elif output.review_status == "已驳回":
            unit.status = "需修改"

    approved_count = sum(item.review_status in approved_statuses for item in outputs)
    approved_ids = {item.id for item in outputs if item.review_status in approved_statuses}
    latest_report = (
        db.query(models.AIOutput)
        .filter(
            models.AIOutput.case_id == case.id,
            models.AIOutput.output_type == "legal_report",
            models.AIOutput.fact_version == case.fact_version,
            models.AIOutput.issue_version == case.issue_version,
        )
        .order_by(models.AIOutput.version.desc(), models.AIOutput.id.desc())
        .first()
    )
    report_analysis_ids = (
        set(from_json(latest_report.input_snapshot_json, {}).get("analysis_ids", []))
        if latest_report
        else set()
    )
    report_current = bool(
        approved_ids
        and latest_report
        and latest_report.report_version > 0
        and report_analysis_ids == approved_ids
    )
    report_unit = next((item for item in units if item.code == "legal_analysis_report"), None)
    if report_unit and latest_report:
        if latest_report.review_status not in approved_statuses:
            report_unit.status = "待人工复核"
        elif report_current:
            report_unit.status = "已完成"
        else:
            report_unit.status = "待发布" if latest_report.report_version <= 0 else "需重新生成"
    return {
        "facts_confirmed": facts_confirmed,
        "issues_confirmed": issues_confirmed,
        "approved_analysis_count": approved_count,
        "analysis_count": len(outputs),
        "report_ready": facts_confirmed and issues_confirmed and approved_count > 0,
        "report_current": report_current,
    }


def discard_unreviewed_fact_drafts(db: Session, case: models.Case, unit: models.WorkUnit) -> None:
    stale_drafts = (
        db.query(models.CaseFact)
        .filter(
            models.CaseFact.case_id == case.id,
            models.CaseFact.work_unit_id == unit.id,
            models.CaseFact.fact_version == case.fact_version,
            models.CaseFact.status == "待确认",
        )
        .all()
    )
    for draft in stale_drafts:
        if not draft.human_fact:
            db.delete(draft)
    db.flush()


def discard_unreviewed_issue_suggestions(
    db: Session, case: models.Case, unit: models.WorkUnit
) -> None:
    reviewed_issue_ids = {
        item[0]
        for item in db.query(models.DecisionTrace.object_id)
        .filter(
            models.DecisionTrace.case_id == case.id,
            models.DecisionTrace.object_type == "争点",
            models.DecisionTrace.action.in_(["修改", "确认"]),
            models.DecisionTrace.object_id.is_not(None),
        )
        .all()
    }
    stale_suggestions = (
        db.query(models.CaseIssue)
        .filter(
            models.CaseIssue.case_id == case.id,
            models.CaseIssue.work_unit_id == unit.id,
            models.CaseIssue.issue_version == case.issue_version,
            models.CaseIssue.status == "AI建议",
        )
        .all()
    )
    for suggestion in stale_suggestions:
        if suggestion.id not in reviewed_issue_ids:
            db.delete(suggestion)
    db.flush()


def run_ai_fact_extraction(
    db: Session, case: models.Case, unit: models.WorkUnit
) -> models.WorkUnit:
    try:
        redacted_input = confirmed_redacted_material(db, case)
        result = fact_extraction(case, redacted_input.text)
    except RedactionInputRequiredError as error:
        return mark_redaction_input_blocked(db, case, unit, error)
    except StructuredOutputError as error:
        return mark_work_unit_failed(
            db,
            case,
            unit,
            error,
            input_snapshot={
                "material_version": case.material_version,
                "redaction_versions": redacted_input.references,
                "input_text_sha256": hashlib.sha256(
                    redacted_input.text.encode("utf-8")
                ).hexdigest(),
                "input_hash": hashlib.sha256(redacted_input.text.encode("utf-8")).hexdigest(),
                "provider_mode": None,
            },
        )
    # A successful rerun replaces only untouched AI draft rows. Human-reviewed
    # facts remain part of the current version and are never silently removed.
    discard_unreviewed_fact_drafts(db, case, unit)

    case.summary = result.get("case_summary") or case.summary
    parties = result.get("parties", {})
    if case.claimant in {"", "待识别"}:
        case.claimant = parties.get("claimant") or case.claimant
    if case.employer in {"", "待识别"}:
        case.employer = parties.get("employer") or case.employer
    source_name = "现场输入或上传材料"
    for item in result.get("key_facts", []):
        db.add(
            models.CaseFact(
                case_id=case.id,
                work_unit_id=unit.id,
                category=item.get("category") or "一般事实",
                ai_fact=item.get("content") or "",
                source_document=item.get("source") or source_name,
                confidence=item.get("confidence") or result.get("fact_confidence") or "中",
                material_version=case.material_version,
                fact_version=case.fact_version,
            )
        )
    for item in result.get("pending_facts", []):
        db.add(
            models.CaseFact(
                case_id=case.id,
                work_unit_id=unit.id,
                category="待确认事项",
                ai_fact=item,
                source_document=source_name,
                confidence="待核验",
                material_version=case.material_version,
                fact_version=case.fact_version,
            )
        )
    db.flush()
    output = models.AIOutput(
        case_id=case.id,
        work_unit_id=unit.id,
        output_type="fact_extraction",
        title="AI 事实提取",
        content=json.dumps(result, ensure_ascii=False, indent=2),
        meta_json=to_json({"structured": result, "llm": result.get("_llm", {})}),
        review_status="待复核",
        version=next_output_version(db, unit),
        material_version=case.material_version,
        fact_version=case.fact_version,
        issue_version=case.issue_version,
        input_snapshot_json=to_json(
            {
                "material_version": case.material_version,
                "redaction_versions": redacted_input.references,
                "input_text_sha256": hashlib.sha256(
                    redacted_input.text.encode("utf-8")
                ).hexdigest(),
                "input_hash": hashlib.sha256(redacted_input.text.encode("utf-8")).hexdigest(),
                "provider_mode": result.get("_llm", {}).get("provider_mode"),
                "provider": result.get("_llm", {}).get("provider"),
            }
        ),
    )
    db.add(output)
    db.flush()
    unit.ai_output_id = output.id
    unit.version += 1
    unit.output_json = to_json(
        {"structured": result, "output_id": output.id, "fact_version": case.fact_version}
    )
    unit.status = "待人工复核"
    log_event(
        db,
        case.id,
        "fact_extraction_generated",
        "AI 已生成结构化事实，等待人工确认",
        {"fact_version": case.fact_version},
    )
    return unit


def run_ai_issue_identification(
    db: Session, case: models.Case, unit: models.WorkUnit
) -> models.WorkUnit:
    if not facts_are_confirmed(db, case):
        raise HTTPException(status_code=400, detail="请先确认或驳回全部事实，再进入争点识别")
    facts = current_facts(db, case)
    try:
        redacted_input = confirmed_redacted_material(db, case)
        safe_facts = redacted_facts_for_external_llm(db, case, facts, redacted_input=redacted_input)
        safe_claims = redact_derived_text_for_external_llm(
            db, case, case.claims or "", redacted_input=redacted_input
        )
        safe_defenses = redact_derived_text_for_external_llm(
            db, case, case.defenses or "", redacted_input=redacted_input
        )
        safe_procedural_posture = case.procedural_posture or case.stage or ""
        issue_input_payload = {
            "facts": [serialize_fact(item) for item in safe_facts],
            "claims": safe_claims,
            "defenses": safe_defenses,
            "procedural_posture": safe_procedural_posture,
        }
        issue_input_hash = hashlib.sha256(to_json(issue_input_payload).encode("utf-8")).hexdigest()
        try:
            result = issue_identification(
                case,
                safe_facts,
                claims=safe_claims,
                defenses=safe_defenses,
                procedural_posture=safe_procedural_posture,
            )
        except TypeError as error:
            # Preserve compatibility with injected test/delivery adapters that still
            # implement the pre-P2 two-argument callable. Do not mask model errors.
            if "unexpected keyword argument" not in str(error):
                raise
            result = issue_identification(case, safe_facts)
    except RedactionInputRequiredError as error:
        return mark_redaction_input_blocked(db, case, unit, error)
    except StructuredOutputError as error:
        return mark_work_unit_failed(
            db,
            case,
            unit,
            error,
            input_snapshot={
                "fact_version": case.fact_version,
                "claims": safe_claims,
                "defenses": safe_defenses,
                "procedural_posture": safe_procedural_posture,
                "redaction_versions": redacted_input.references,
                "input_hash": issue_input_hash,
                "provider_mode": None,
            },
        )
    try:
        for item in result.get("issues", []):
            item["related_fact_ids"] = validate_related_fact_ids(
                case, item.get("related_fact_ids") or [], db
            )
    except HTTPException as error:
        return mark_work_unit_failed(
            db,
            case,
            unit,
            StructuredOutputError(error.detail, code="invalid_related_fact_ids", attempts=1),
        )
    discard_unreviewed_issue_suggestions(db, case, unit)
    for item in result.get("issues", []):
        db.add(
            models.CaseIssue(
                case_id=case.id,
                work_unit_id=unit.id,
                title=item.get("title") or "待确认争点",
                description=item.get("description") or "",
                analysis_hint=item.get("analysis_hint")
                or "围绕请求权基础、构成要件、举证责任和抗辩逐项核验。",
                source="AI建议",
                status="AI建议",
                importance=item.get("importance") or "中",
                issue_type=item.get("issue_type") or "一般法律争点",
                elements_json=to_json(item.get("elements") or []),
                burden_of_proof_json=to_json(item.get("burden_of_proof") or []),
                related_facts=to_json([]),
                related_fact_ids=to_json(item.get("related_fact_ids") or []),
                fact_version=case.fact_version,
                issue_version=case.issue_version,
            )
        )
    db.flush()
    output = models.AIOutput(
        case_id=case.id,
        work_unit_id=unit.id,
        output_type="issue_identification",
        title="AI 争点识别",
        content=json.dumps(result, ensure_ascii=False, indent=2),
        meta_json=to_json({"structured": result, "llm": result.get("_llm", {})}),
        review_status="待复核",
        version=next_output_version(db, unit),
        material_version=case.material_version,
        fact_version=case.fact_version,
        issue_version=case.issue_version,
        input_snapshot_json=to_json(
            {
                "fact_version": case.fact_version,
                "facts": [serialize_fact(item) for item in safe_facts],
                "claims": safe_claims,
                "defenses": safe_defenses,
                "procedural_posture": safe_procedural_posture,
                "redaction_versions": redacted_input.references,
                "input_hash": issue_input_hash,
                "provider_mode": result.get("_llm", {}).get("provider_mode"),
                "provider": result.get("_llm", {}).get("provider"),
            }
        ),
    )
    db.add(output)
    db.flush()
    unit.ai_output_id = output.id
    unit.version += 1
    unit.output_json = to_json(
        {"structured": result, "output_id": output.id, "issue_version": case.issue_version}
    )
    unit.status = "待人工复核"
    log_event(
        db,
        case.id,
        "issue_identification_generated",
        "AI 已生成争点建议，等待人工确认",
        {"issue_version": case.issue_version},
    )
    return unit


def sync_analysis_units(db: Session, case: models.Case) -> list[models.WorkUnit]:
    confirmed = [
        item for item in current_issues(db, case) if item.status in {"人工确认", "分析中", "已完成"}
    ]
    existing = {
        item.parent_issue_id: item
        for item in db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case.id,
            models.WorkUnit.code.like("legal_analysis:%"),
        )
        .all()
    }
    sequence = db.query(models.WorkUnit).filter(models.WorkUnit.case_id == case.id).count() + 1
    units = []
    for issue in confirmed:
        unit = existing.get(issue.id)
        if not unit:
            unit = models.WorkUnit(
                case_id=case.id,
                code=f"legal_analysis:{issue.id}",
                title=f"法律分析：{issue.title}",
                description="围绕已确认争点运行结构化法律分析。",
                sequence=sequence,
                status="待处理",
                parent_issue_id=issue.id,
                input_json=to_json({"issue_id": issue.id}),
            )
            db.add(unit)
            sequence += 1
        else:
            unit.title = f"法律分析：{issue.title}"
            unit.description = "围绕已确认争点运行结构化法律分析。"
            unit.input_json = to_json({"issue_id": issue.id})
        units.append(unit)
    confirmed_ids = {item.id for item in confirmed}
    for issue_id, unit in existing.items():
        if issue_id not in confirmed_ids:
            unit.status = "已失效"
    db.flush()
    return units


def run_ai_legal_analysis(
    db: Session, case: models.Case, unit: models.WorkUnit, supplementary_material: str = ""
) -> models.WorkUnit:
    issue = (
        db.query(models.CaseIssue)
        .filter(
            models.CaseIssue.id == unit.parent_issue_id,
            models.CaseIssue.case_id == case.id,
            models.CaseIssue.issue_version == case.issue_version,
        )
        .first()
    )
    if not issue or issue.status not in {"人工确认", "分析中", "已完成"}:
        raise HTTPException(status_code=400, detail="请先确认该争点，再运行法律分析")
    facts = [item for item in current_facts(db, case) if item.status == "已确认"]
    # Legal memory has no case-scoped redaction lineage yet. Keep it out of the
    # external prompt until a later phase can prove a memory is safe to share.
    memory_context: list[dict] = []
    if supplementary_material.strip():
        raise HTTPException(
            status_code=409,
            detail="补充文本必须先作为案件材料进入脱敏复核，不能直接发送给外部模型",
        )
    try:
        redacted_input = confirmed_redacted_material(db, case)
        safe_facts = redacted_facts_for_external_llm(db, case, facts, redacted_input=redacted_input)
        safe_issue = redacted_issue_for_external_llm(db, case, issue, redacted_input=redacted_input)
        reasoning_context = None
        reasoning_lineage = None
        if issue.source == "legal_reasoning":
            adopted_reasoning = LegalReasoningContextBuilder(db).build_for_issue(case, issue.id)
            safe_reasoning_json = redact_derived_text_for_external_llm(
                db,
                case,
                to_json(reasoning_context_for_external(adopted_reasoning)),
                redacted_input=redacted_input,
            )
            reasoning_context = from_json(safe_reasoning_json, {})
            reasoning_lineage = {
                "legal_reasoning_snapshot_id": adopted_reasoning.snapshot_id,
                "legal_reasoning_adopted_version": adopted_reasoning.adopted_version,
                "legal_reasoning_input_hash": adopted_reasoning.input_hash,
                "legal_reasoning_output_digest": adopted_reasoning.output_digest,
                "legal_reasoning_projection_digest": adopted_reasoning.projection_digest,
                "legal_reasoning_context_digest": adopted_reasoning.context_digest,
            }
        research_run, citation_contexts = LegalResearchService(db).analysis_context(case, issue.id)
        analysis_input_hash = hashlib.sha256(
            to_json(
                {
                    "facts": [serialize_fact(item) for item in safe_facts],
                    "issue": serialize_issue(safe_issue),
                    "reasoning_context": reasoning_context,
                    "legal_research_run_id": research_run.id,
                    "legal_research_digest": research_run.query_set_digest,
                    "citations": [item.model_dump(mode="json") for item in citation_contexts],
                }
            ).encode("utf-8")
        ).hexdigest()
        result = legal_analysis(
            case,
            safe_issue,
            safe_facts,
            memory_context,
            [item.model_dump(mode="json") for item in citation_contexts],
            supplementary_material,
            reasoning_context,
        )
    except LegalResearchError:
        raise
    except LegalReasoningRuntimeError as error:
        raise HTTPException(
            status_code=409,
            detail={"code": error.code, "message": str(error), "details": error.details},
        ) from error
    except RedactionInputRequiredError as error:
        return mark_redaction_input_blocked(db, case, unit, error)
    except StructuredOutputError as error:
        return mark_work_unit_failed(
            db,
            case,
            unit,
            error,
            input_snapshot={
                "fact_version": case.fact_version,
                "issue_version": case.issue_version,
                "redaction_versions": redacted_input.references,
                "input_hash": analysis_input_hash,
                "provider_mode": None,
            },
        )
    snapshot = {
        "fact_version": case.fact_version,
        "issue_version": case.issue_version,
        "facts": [serialize_fact(item) for item in safe_facts],
        "issue": serialize_issue(safe_issue),
        "issue_id": issue.id,
        "legal_reasoning_context": reasoning_context,
        "legal_memory": memory_context,
        "supplementary_material": supplementary_material,
        "redaction_versions": redacted_input.references,
        "input_hash": analysis_input_hash,
        "provider_mode": result.get("_llm", {}).get("provider_mode"),
        "provider": result.get("_llm", {}).get("provider"),
        "legal_research_run_id": research_run.id,
        "legal_research_published_version": research_run.published_version,
        "legal_research_digest": research_run.query_set_digest,
        "query_ids": sorted({item.query_id for item in citation_contexts}),
        "citation_ids": sorted(item.citation_id for item in citation_contexts),
        "source_record_ids": sorted(item.source_record_id for item in citation_contexts),
        "source_content_hashes": {
            str(item.source_record_id): item.content_hash for item in citation_contexts
        },
        "validation_statuses": {
            str(item.source_record_id): item.validation_status for item in citation_contexts
        },
    }
    if reasoning_lineage:
        snapshot.update(reasoning_lineage)
    output = models.AIOutput(
        case_id=case.id,
        work_unit_id=unit.id,
        output_type="legal_analysis",
        title=f"法律分析：{issue.title}",
        content=render_analysis(result),
        meta_json=to_json(
            {
                "structured": result,
                "llm": result.get("_llm", {}),
                "legal_memory_matches": memory_context,
                "legal_citations": [item.model_dump(mode="json") for item in citation_contexts],
                "legal_reasoning_context": reasoning_context,
            }
        ),
        review_status="待复核",
        version=next_output_version(db, unit),
        material_version=case.material_version,
        fact_version=case.fact_version,
        issue_version=case.issue_version,
        input_snapshot_json=to_json(snapshot),
    )
    db.add(output)
    db.flush()
    unit.ai_output_id = output.id
    unit.output_json = to_json(
        {
            "structured": result,
            "output_id": output.id,
            "input_versions": {"facts": case.fact_version, "issues": case.issue_version},
        }
    )
    unit.status = "待人工复核"
    log_event(
        db,
        case.id,
        "legal_analysis_generated",
        f"已生成争点法律分析：{issue.title}",
        {"work_unit_id": unit.id, "version": output.version},
    )
    return unit


def reviewed_output_content(db: Session, output: models.AIOutput) -> str:
    trace = (
        db.query(models.DecisionTrace)
        .filter(
            models.DecisionTrace.ai_output_id == output.id,
            models.DecisionTrace.action == "修改",
        )
        .order_by(models.DecisionTrace.created_at.desc(), models.DecisionTrace.id.desc())
        .first()
    )
    return trace.human_revision if trace else output.content


def generate_legal_report(db: Session, case: models.Case) -> models.AIOutput:
    reconcile_ai_case_workflow(db, case)
    if case.analysis_version <= 0:
        raise HTTPException(status_code=409, detail="请先正式发布当前法律分析集")
    facts = [item for item in current_facts(db, case) if item.status == "已确认"]
    issues = [
        item for item in current_issues(db, case) if item.status in {"人工确认", "分析中", "已完成"}
    ]
    analyses = [
        item
        for item in current_analysis_outputs(
            db,
            case,
            analysis_version=case.analysis_version,
        )
        if item.review_status in {"已接受", "已修改"}
        and not analysis_research_is_stale(db, item, case)
        and not analysis_reasoning_is_stale(db, item, case)
    ]
    if not facts or not issues or not analyses:
        raise HTTPException(
            status_code=400, detail="请先确认事实和争点，并至少批准一份当前版本的法律分析"
        )
    analyses_by_issue = {item.work_unit_id: item for item in analyses}
    sections = []
    for issue in issues:
        unit = db.query(models.WorkUnit).filter(models.WorkUnit.parent_issue_id == issue.id).first()
        output = analyses_by_issue.get(unit.id if unit else None)
        if output:
            sections.append(
                {
                    "issue": serialize_issue(issue),
                    "analysis": reviewed_output_content(db, output),
                    "analysis_version": output.version,
                }
            )
    if not sections:
        raise HTTPException(status_code=400, detail="尚无与当前确认争点对应的已批准分析")
    from .skills.litigation.quality_review_v1 import (
        LegalAnalysisQualityContext,
        LegalAnalysisQualityReviewSkillV1,
    )
    from .skills.runtime import SkillExecutionContext, SkillRuntime

    analysis_ids = sorted(item.id for item in analyses)
    analysis_digest = compute_analysis_digest(db, case.id, analysis_ids)
    redaction_references: list[dict] = []
    seen_redaction_ids: set[int] = set()
    analysis_next_actions: list[str] = []
    analysis_evidence_needs: list[str] = []
    for analysis in analyses:
        analysis_snapshot = from_json(analysis.input_snapshot_json, {})
        structured = from_json(analysis.meta_json, {}).get("structured", {})
        if isinstance(structured, dict):
            analysis_next_actions.extend(
                str(item).strip()
                for item in (structured.get("next_actions") or [])
                if str(item).strip()
            )
            analysis_evidence_needs.extend(
                str(item).strip()
                for item in (structured.get("evidence_needs") or [])
                if str(item).strip()
            )
        for reference in analysis_snapshot.get("redaction_versions", []):
            redaction_id = reference.get("redaction_id")
            if isinstance(redaction_id, int) and redaction_id not in seen_redaction_ids:
                seen_redaction_ids.add(redaction_id)
                redaction_references.append(reference)
    report = {
        "case_summary": case.summary,
        "fact_framework": [item.human_fact or item.ai_fact for item in facts],
        "issues": [serialize_issue(item) for item in issues],
        "issue_analyses": sections,
        "risk_summary": "请结合每项分析中的风险等级、反方观点和不确定事项综合判断。",
        "evidence_recommendations": list(dict.fromkeys(analysis_evidence_needs))[:8]
        or ["优先固定原始载体、完整沟通上下文、权利凭证、履行记录和金额计算资料。"],
        "next_actions": list(dict.fromkeys(analysis_next_actions))[:8]
        or [
            "核对各项证据的真实性、完整性与关联性。",
            "根据已批准分析整理请求、抗辩及证据目录。",
        ],
    }
    quality_sources: list[str] = []
    for analysis in analyses:
        for citation in from_json(analysis.meta_json, {}).get("legal_citations", []):
            source_id = citation.get("source_record_id") or citation.get("citation_id")
            if source_id is not None:
                quality_sources.append(str(source_id))
    evidence_gaps = [
        item.notes or f"{item.name}的证明力和原件状态待核验"
        for item in db.query(models.Evidence).filter(models.Evidence.case_id == case.id).all()
        if item.strength in {"low", "弱"}
    ]
    quality_execution = SkillRuntime().execute(
        LegalAnalysisQualityReviewSkillV1(),
        LegalAnalysisQualityContext(
            case_id=case.id,
            draft="\n".join(item["analysis"] for item in sections),
            facts=report["fact_framework"],
            issues=[item.title for item in issues],
            sources=quality_sources,
            evidence_gaps=evidence_gaps,
        ),
        runtime_context=SkillExecutionContext(case_id=case.id, db=db),
    )
    quality_review = quality_execution.output
    # Legal-basis section: derive from the current published research run's adopted sources.
    basis_lines: list[str] = []
    try:
        research_run = (
            db.query(models.LegalResearchRun)
            .filter(
                models.LegalResearchRun.case_id == case.id,
                models.LegalResearchRun.status == "published",
            )
            .order_by(models.LegalResearchRun.id.desc())
            .first()
        )
        if research_run:
            # Adopted citations belong to queries of this published run.
            adopted = (
                db.query(models.IssueLegalCitation)
                .join(
                    models.LegalSearchQuery,
                    models.IssueLegalCitation.query_id == models.LegalSearchQuery.id,
                )
                .join(
                    models.LegalSourceRecord,
                    models.IssueLegalCitation.source_record_id == models.LegalSourceRecord.id,
                )
                .filter(
                    models.LegalSearchQuery.run_id == research_run.id,
                    models.IssueLegalCitation.selection_status == "adopted",
                )
                .all()
            )
            seen_citation = set()
            for citation in adopted:
                src = citation.source
                key = f"{src.title}|{src.article_number}"
                if key in seen_citation:
                    continue
                seen_citation.add(key)
                basis_lines.append(
                    f"- {src.title}" + (f"（{src.article_number}）" if src.article_number else "")
                )
    except Exception:
        basis_lines = []

    content = build_formal_legal_opinion(
        case_title=case.title,
        claimant=case.claimant,
        respondent=case.employer,
        case_summary=report["case_summary"],
        facts=report["fact_framework"],
        issues=[{"title": issue.title, "description": issue.description} for issue in issues],
        legal_basis=basis_lines,
        analyses=[
            {
                "title": item["issue"]["title"],
                "analysis": item["analysis"],
            }
            for item in sections
        ],
        risk_summary=report["risk_summary"],
        recommendations=[
            *report["next_actions"],
            *report["evidence_recommendations"],
        ],
    )
    document_quality = inspect_legal_opinion(content)
    report_unit = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case.id,
            models.WorkUnit.code == "legal_analysis_report",
        )
        .first()
    )
    if not report_unit:
        report_unit = models.WorkUnit(
            case_id=case.id,
            code="legal_analysis_report",
            title="法律分析报告",
            description="汇总已确认事实、争点和已批准法律分析。",
            sequence=db.query(models.WorkUnit).filter(models.WorkUnit.case_id == case.id).count()
            + 1,
            status="分析中",
        )
        db.add(report_unit)
        db.flush()
    output = models.AIOutput(
        case_id=case.id,
        work_unit_id=report_unit.id,
        output_type="legal_report",
        title="法律分析报告",
        content=content,
        meta_json=to_json(
            {
                "structured": report,
                "document_quality": {
                    "score": document_quality.score,
                    "issues": list(document_quality.issues),
                    "checks": dict(document_quality.checks),
                },
                "quality_review": (
                    {
                        "source_coverage": quality_review.source_coverage,
                        "element_coverage": quality_review.element_coverage,
                        "strongest_counterarguments": quality_review.strongest_counterarguments,
                        "weak_points": quality_review.weak_points,
                        "next_actions": quality_review.next_actions,
                        "publish_ready": quality_review.publish_ready,
                        "assessment": quality_review.assessment,
                    }
                    if quality_review
                    else {
                        "status": "blocked",
                        "error_code": quality_execution.invocation.error_code,
                    }
                ),
            }
        ),
        review_status="待复核",
        version=next_output_version(db, report_unit),
        material_version=case.material_version,
        fact_version=case.fact_version,
        issue_version=case.issue_version,
        analysis_version=case.analysis_version,
        report_version=0,
        input_snapshot_json=to_json(
            {
                "fact_version": case.fact_version,
                "issue_version": case.issue_version,
                "analysis_version": case.analysis_version,
                "analysis_digest": analysis_digest,
                "analysis_ids": analysis_ids,
                "redaction_versions": redaction_references,
                "input_hash": hashlib.sha256(
                    to_json(
                        {
                            "analysis_ids": analysis_ids,
                            "analysis_digest": analysis_digest,
                            "redaction_versions": redaction_references,
                        }
                    ).encode("utf-8")
                ).hexdigest(),
                "provider_mode": "LOCAL_DETERMINISTIC",
            }
        ),
    )
    db.add(output)
    db.flush()
    report_unit.ai_output_id = output.id
    report_unit.status = "已完成"
    report_unit.output_json = to_json({"structured": report, "output_id": output.id})
    log_event(
        db,
        case.id,
        "legal_report_generated",
        "已根据已批准分析生成法律分析报告",
        {"output_id": output.id},
    )
    return output


def execute_ai_case_work_unit(
    db: Session, case: models.Case, unit: models.WorkUnit
) -> models.WorkUnit:
    if unit.code == "fact_extraction":
        return run_ai_fact_extraction(db, case, unit)
    if unit.code == "issue_identification":
        return run_ai_issue_identification(db, case, unit)
    if unit.code.startswith("legal_analysis:"):
        return run_ai_legal_analysis(db, case, unit)
    if unit.code == "legal_analysis_report":
        generate_legal_report(db, case)
        return unit
    raise HTTPException(status_code=400, detail="该 AI 案件工作单元暂不支持直接运行")


def prepare_issue_identification_after_fact_review(db: Session, case: models.Case) -> None:
    """Create the next task after fact review without issuing an LLM request.

    Fact confirmation is often performed through several quick UI actions. Running
    issue identification from every fact-review request can create a burst of
    duplicate provider calls before the first request has completed.
    """
    if case.workflow_mode != "ai_case" or not facts_are_confirmed(db, case):
        return
    existing = current_issues(db, case)
    if existing:
        return
    unit = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case.id,
            models.WorkUnit.code == "issue_identification",
        )
        .first()
    )
    if not unit:
        unit = models.WorkUnit(
            case_id=case.id,
            code="issue_identification",
            title="争点识别",
            description="基于已确认事实识别需要人工确认的争点。",
            sequence=db.query(models.WorkUnit).filter(models.WorkUnit.case_id == case.id).count()
            + 1,
            status="待处理",
        )
        db.add(unit)
        db.flush()
    log_event(
        db,
        case.id,
        "issue_identification_ready",
        "事实已确认，可手动运行争点识别",
        {"work_unit_id": unit.id},
    )


def record_human_trace(
    db: Session,
    *,
    case_id: int,
    action: str,
    object_type: str,
    object_id: int | None,
    ai_suggestion: str,
    human_revision: str,
    reason: str,
    work_unit_id: int | None = None,
    ai_output_id: int | None = None,
    tags: list[str] | None = None,
) -> models.DecisionTrace:
    trace = models.DecisionTrace(
        case_id=case_id,
        ai_suggestion=ai_suggestion or "无 AI 原始建议",
        human_revision=human_revision or "未形成替代文本",
        revision_reason=reason,
        tags=join_tags(tags or [object_type, action]),
        work_unit_id=work_unit_id,
        ai_output_id=ai_output_id,
        action=action,
        object_type=object_type,
        object_id=object_id,
    )
    db.add(trace)
    db.flush()
    return trace


@app.get("/health")
def health() -> dict:
    release = os.getenv("RENDER_GIT_COMMIT") or os.getenv("GIT_COMMIT") or "local"
    return {
        "status": "ok",
        "service": "LexFlow MVP",
        "release": release[:12],
        "database_revision_required": EXPECTED_ALEMBIC_REVISION,
    }


@app.get("/access/status")
def access_status() -> dict[str, bool]:
    return {"required": bool(configured_access_token())}


@app.post("/access/verify")
def verify_access(x_lexflow_access: Annotated[str | None, Header()] = None) -> dict[str, bool]:
    if not access_token_matches(x_lexflow_access):
        raise HTTPException(
            status_code=401, detail={"code": "WORKSPACE_ACCESS_DENIED", "message": "访问口令无效。"}
        )
    return {"verified": True}


@app.post("/cases", response_model=schemas.CaseOut)
def create_case(payload: schemas.CaseCreate, db: Session = Depends(get_db)):
    case = models.Case(**payload.model_dump())
    if not case.raw_facts:
        case.raw_facts = case.summary
    db.add(case)
    db.commit()
    db.refresh(case)
    ensure_case_workflow(db, case)
    if (case.raw_facts or "").strip():
        source_text = case.raw_facts.strip()
        source_bytes = source_text.encode("utf-8")
        document = models.Document(
            case_id=case.id,
            filename="案件原始事实.txt",
            original_filename="案件原始事实.txt",
            file_type="txt",
            mime_type="text/plain",
            file_size=len(source_bytes),
            checksum=hashlib.sha256(source_bytes).hexdigest(),
            storage_provider="case_raw_facts",
            raw_text=source_text,
            processing_status="ready",
            parsed_json=to_json({"file_name": "案件原始事实.txt", "source": "case_raw_facts"}),
            updated_at=utc_now(),
        )
        db.add(document)
        db.flush()
        advance_material_version(
            db,
            case.id,
            reason="创建案件时录入原始事实",
            source="case_create_raw_facts",
        )
        create_redaction_record(db, case, document)
    db.commit()
    log_event(db, case.id, "case_created", "案件已创建", {"title": case.title})
    return case


@app.post("/ai-cases", response_model=schemas.CaseOut)
def create_ai_case(
    title: str = Form(...),
    claimant: str = Form("待识别"),
    employer: str = Form("待识别"),
    case_type: str = Form("劳动争议"),
    fact_text: str = Form(""),
    claims: str = Form(""),
    defenses: str = Form(""),
    procedural_posture: str = Form(""),
    files: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
):
    if not fact_text.strip() and not files:
        raise HTTPException(status_code=400, detail="请粘贴案件事实或至少上传一份材料")
    prepared_files: list[PreparedUpload] = []
    try:
        for file in files:
            prepared_files.append(prepare_upload(file))
        checksums = [item.checksum for item in prepared_files]
        if len(checksums) != len(set(checksums)):
            raise HTTPException(status_code=409, detail="本次选择中包含内容相同的重复文件")
    except Exception:
        for prepared in prepared_files:
            prepared.close()
        raise
    try:
        storage = get_storage_service()
    except StorageError:
        for prepared in prepared_files:
            prepared.close()
        raise HTTPException(status_code=503, detail="文件存储服务配置不完整") from None

    case = models.Case(
        title=title.strip(),
        claimant=claimant.strip() or "待识别",
        employer=employer.strip() or "待识别",
        summary=fact_text.strip(),
        raw_facts=fact_text.strip(),
        claims=claims.strip(),
        defenses=defenses.strip(),
        procedural_posture=procedural_posture.strip(),
        case_type=case_type.strip() or "其他",
        status="fact_review",
        stage="事实确认",
        next_action="确认 AI 提取的案件事实后进入争点识别。",
        workflow_mode="ai_case",
    )
    db.add(case)
    try:
        db.commit()
        db.refresh(case)
    except Exception:
        db.rollback()
        for prepared in prepared_files:
            prepared.close()
        raise
    if fact_text.strip():
        inline_bytes = fact_text.strip().encode("utf-8")
        inline_document = models.Document(
            case_id=case.id,
            filename="现场输入案件事实.txt",
            original_filename="现场输入案件事实.txt",
            file_type="txt",
            mime_type="text/plain",
            file_size=len(inline_bytes),
            checksum=hashlib.sha256(inline_bytes).hexdigest(),
            storage_provider="inline_text",
            raw_text=fact_text.strip(),
            processing_status="ready",
            parsed_json=to_json({"file_name": "现场输入案件事实.txt", "source": "现场粘贴"}),
        )
        db.add(inline_document)
        try:
            db.flush()
            advance_material_version(
                db,
                case.id,
                reason="新建 AI 案件时录入现场事实",
                source="ai_case_inline_text",
            )
            create_redaction_record(db, case, inline_document)
            db.commit()
        except Exception:
            db.rollback()
            for prepared in prepared_files:
                prepared.close()
            raise
    for prepared in prepared_files:
        try:
            document = persist_prepared_document(db, case.id, prepared, storage)
            log_event(
                db,
                case.id,
                "document_uploaded",
                f"已持久保存材料：{document.original_filename}",
                {"document_id": document.id, "processing_status": document.processing_status},
            )
        except HTTPException as exc:
            log_event(
                db,
                case.id,
                "document_upload_failed",
                "一份案件材料未能完成持久化",
                {"status_code": exc.status_code},
            )
    unit = ensure_ai_case_workflow(db, case)[0]
    # Fact extraction must never start until every current material has an
    # explicitly confirmed redacted version. The fact panel starts this unit
    # after redaction confirmation, where running state and retries are visible.
    unit.status = "待处理"
    unit.output_json = to_json(
        {
            "waiting_for": "redaction_confirmation",
            "input_snapshot": {
                "material_version": case.material_version,
                "fact_version": case.fact_version,
                "issue_version": case.issue_version,
            },
        }
    )
    db.commit()
    db.refresh(case)
    log_event(
        db,
        case.id,
        "ai_case_created",
        "已保存原始材料，等待确认脱敏版本后开始事实整理",
        {"work_unit_id": unit.id, "redaction_required": True},
    )
    return case


@app.get("/cases", response_model=list[schemas.CaseOut])
def list_cases(db: Session = Depends(get_db)):
    return (
        db.query(models.Case)
        .filter(models.Case.deleted_at.is_(None))
        .order_by(models.Case.created_at.desc())
        .all()
    )


@app.get("/cases/overview", response_model=list[schemas.CaseOverviewOut])
def list_case_overviews(
    db: Session = Depends(get_db),
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    cases = (
        db.query(models.Case)
        .filter(models.Case.deleted_at.is_(None))
        .order_by(models.Case.created_at.desc(), models.Case.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return build_case_overviews(db, cases)


@app.get("/cases/trash", response_model=list[schemas.CaseOut])
def list_deleted_cases(db: Session = Depends(get_db)):
    return (
        db.query(models.Case)
        .filter(models.Case.deleted_at.is_not(None))
        .order_by(models.Case.deleted_at.desc())
        .all()
    )


@app.delete("/cases/{case_id}", response_model=schemas.CaseLifecycleOut)
def delete_case(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    case.deleted_from_status = case.status
    case.status = "deleted"
    case.deleted_at = utc_now()
    log_event(db, case.id, "case_archived", "案件已移入回收站")
    db.commit()
    return schemas.CaseLifecycleOut(case_id=case.id, status=case.status, deleted_at=case.deleted_at)


@app.post("/cases/{case_id}/restore", response_model=schemas.CaseLifecycleOut)
def restore_case(case_id: int, db: Session = Depends(get_db)):
    case = require_case_including_deleted(db, case_id)
    if case.deleted_at is None:
        return schemas.CaseLifecycleOut(
            case_id=case.id, status=case.status, deleted_at=None, replayed=True
        )
    case.status = case.deleted_from_status or "created"
    case.deleted_from_status = None
    case.deleted_at = None
    log_event(db, case.id, "case_restored", "案件已从回收站恢复")
    db.commit()
    return schemas.CaseLifecycleOut(case_id=case.id, status=case.status, deleted_at=None)


@app.delete("/cases/{case_id}/permanent", response_model=dict)
def permanently_delete_case(
    case_id: int,
    payload: schemas.CasePermanentDeleteRequest,
    db: Session = Depends(get_db),
):
    case = require_case_including_deleted(db, case_id)
    if case.deleted_at is None:
        raise HTTPException(status_code=409, detail="案件必须先移入回收站，才能永久删除")
    if payload.confirmation_title.strip() != case.title:
        raise HTTPException(status_code=422, detail="确认标题与案件标题不一致")

    documents = list(db.query(models.Document).filter(models.Document.case_id == case.id).all())
    backups: list[tuple[StorageService, str, Path, str]] = []
    try:
        seen_objects: set[tuple[str, str]] = set()
        for document in documents:
            if not document.storage_key or document.storage_provider in {
                "legacy_local",
                "inline_text",
                "case_raw_facts",
            }:
                continue
            identity = (document.storage_provider, document.storage_key)
            if identity in seen_objects:
                continue
            seen_objects.add(identity)
            storage = document_storage(document)
            backup_path = storage.download_to_temp(
                document.storage_key, suffix=f".{document.file_type}"
            )
            backups.append((storage, document.storage_key, backup_path, document.mime_type))
            storage.delete(document.storage_key)

        db.delete(case)
        db.flush()
        db.commit()
    except StorageError as exc:
        db.rollback()
        for storage, key, backup_path, mime_type in backups:
            try:
                with backup_path.open("rb") as source:
                    storage.put(key, source, mime_type)
            except StorageError:
                pass
        raise HTTPException(status_code=503, detail="案件原始文件删除失败，案件未永久删除") from exc
    except Exception:
        db.rollback()
        for storage, key, backup_path, mime_type in backups:
            try:
                with backup_path.open("rb") as source:
                    storage.put(key, source, mime_type)
            except StorageError:
                pass
        raise
    finally:
        for _, _, backup_path, _ in backups:
            backup_path.unlink(missing_ok=True)
    return {"ok": True, "case_id": case_id, "status": "permanently_deleted"}


@app.get("/cases/{case_id}")
def get_case(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    outputs = (
        db.query(models.AIOutput)
        .filter(models.AIOutput.case_id == case_id)
        .order_by(models.AIOutput.created_at.desc())
        .all()
    )
    return {
        **schemas.CaseOut.model_validate(case).model_dump(mode="json"),
        "documents": [serialize_document(item) for item in case.documents],
        "evidences": case.evidences,
        "ai_outputs": [serialize_output(item, db) for item in outputs],
    }


@app.get("/cases/{case_id}/workspace", response_model=schemas.WorkspaceSchema)
def get_workspace(case_id: int, db: Session = Depends(get_db)):
    with db.no_autoflush:
        case = require_case(db, case_id)
        workflow_state = compute_workflow_state(db, case)
        old_state = compute_legacy_workflow_state(db, case)
        compare_and_log_workflow_states(case.id, old_state, workflow_state)
        outputs = (
            db.query(models.AIOutput)
            .filter(models.AIOutput.case_id == case_id)
            .order_by(models.AIOutput.created_at.desc())
            .all()
        )
        work_units = (
            db.query(models.WorkUnit)
            .filter(models.WorkUnit.case_id == case_id)
            .order_by(models.WorkUnit.sequence)
            .all()
        )
        facts = current_facts(db, case)
        issues = current_issues(db, case)
        traces = (
            db.query(models.DecisionTrace)
            .filter(models.DecisionTrace.case_id == case_id)
            .order_by(models.DecisionTrace.created_at.desc())
            .all()
        )
        candidates = []
        if work_units:
            candidates = (
                db.query(models.LegalMemory)
                .filter(
                    models.LegalMemory.source_work_unit_id.in_([item.id for item in work_units])
                )
                .order_by(models.LegalMemory.created_at.desc())
                .all()
            )
        audit_events = (
            db.query(models.WorkflowEvent)
            .filter(
                models.WorkflowEvent.case_id == case_id,
            )
            .order_by(models.WorkflowEvent.id.desc())
            .limit(200)
            .all()
        )
        operation_ids: list[str] = []
        stale_reasons: list[str] = []
        for event in audit_events:
            payload = from_json(event.payload_json, {})
            operation_id = payload.get("operation_id")
            if isinstance(operation_id, str) and operation_id and operation_id not in operation_ids:
                operation_ids.append(operation_id)
            reason = payload.get("stale_reason")
            if isinstance(reason, str) and reason and reason not in stale_reasons:
                stale_reasons.append(reason)
        stale_reasons.extend(
            item.stale_reason
            for item in workflow_state.stale_outputs
            if item.stale_reason and item.stale_reason not in stale_reasons
        )
        _, current_analysis_digest = current_analysis_lineage(db, case)
        digests: dict[str, str | None] = {
            "material_digest": case.material_digest,
            "analysis_digest": current_analysis_digest,
            "report_digest": case.report_digest,
        }
        for output in outputs:
            snapshot = from_json(output.input_snapshot_json, {})
            for key in (
                "input_hash",
                "query_set_digest",
                "retrieval_digest",
                "analysis_digest",
                "report_digest",
            ):
                value = snapshot.get(key)
                if isinstance(value, str) and value and not digests.get(key):
                    digests[key] = value
        return schemas.WorkspaceSchema(
            case=schemas.CaseOut.model_validate(case),
            documents=[serialize_document(item) for item in case.documents],
            evidences=[schemas.EvidenceOut.model_validate(item) for item in case.evidences],
            work_units=[serialize_work_unit(item) for item in work_units],
            facts=[serialize_fact(item) for item in facts],
            issues=[serialize_issue(item) for item in issues],
            ai_outputs=[serialize_output(item, db) for item in outputs],
            traces=[serialize_trace(item) for item in traces],
            memory_candidates=[serialize_memory(item) for item in candidates],
            legal_research=LegalResearchService(db).get_workspace(case)
            if case.workflow_mode == "ai_case"
            else None,
            facts_adopted=current_fact_publish_event(db, case, facts) is not None,
            issues_adopted=current_issue_publish_event(db, case, issues) is not None,
            workflow_state=workflow_state,
            audit=schemas.WorkspaceAuditSchema(
                versions=workflow_state.versions,
                digests={key: value for key, value in digests.items() if value},
                operation_ids=operation_ids,
                stale_reasons=stale_reasons,
            ),
        )


def require_work_unit(db: Session, case_id: int, work_unit_id: int) -> models.WorkUnit:
    unit = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.id == work_unit_id,
            models.WorkUnit.case_id == case_id,
        )
        .first()
    )
    if not unit:
        raise HTTPException(status_code=404, detail="未找到工作单元")
    return unit


def require_legacy_labor_template(case: models.Case) -> None:
    # These retained templates describe employment disputes. Do not let another
    # case type, or a current AI workflow, receive their preset labor findings.
    if case.workflow_mode == "ai_case" or not re.search(
        r"劳动|劳资|雇佣|\blabor\b|\bemployment\b", case.case_type or "", re.IGNORECASE
    ):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LEGACY_LABOR_TEMPLATE_NOT_APPLICABLE",
                "message": "当前案件不适用旧劳动争议模板。请使用 AI 案件的事实确认、争点分析流程，或在法律文书工作台选择对应事项。",
            },
        )


def create_structured_output(
    db: Session,
    case: models.Case,
    unit: models.WorkUnit,
    title: str,
    supplementary_material: str = "",
) -> models.AIOutput:
    require_legacy_labor_template(case)
    issues = db.query(models.CaseIssue).filter(models.CaseIssue.case_id == case.id).all()
    payload = structured_analysis(case, issues)
    if supplementary_material:
        payload["next_evidence"].append(f"已收到补充材料：{supplementary_material}")
        payload["confidence"] = "0.78"
    output = models.AIOutput(
        case_id=case.id,
        work_unit_id=unit.id,
        output_type="analysis",
        title=title,
        content=analysis_content(payload),
        meta_json=to_json({"structured": payload}),
        review_status="待复核",
    )
    db.add(output)
    db.flush()
    return output


def execute_work_unit(db: Session, case: models.Case, unit: models.WorkUnit) -> models.WorkUnit:
    if case.workflow_mode == "ai_case":
        return execute_ai_case_work_unit(db, case, unit)
    require_legacy_labor_template(case)
    documents = db.query(models.Document).filter(models.Document.case_id == case.id).all()
    source_document = documents[0].filename if documents else "案件摘要"
    unit.status = "分析中"
    payload: dict = {}

    if unit.code == "material_understanding":
        payload = {
            "summary": case.summary[:800] or "暂未上传材料，已基于案件登记信息创建理解任务。",
            "document_count": len(documents),
            "material_focus": ["劳动关系", "工资支付", "解除行为", "仲裁请求"],
        }
    elif unit.code == "fact_structuring":
        facts = db.query(models.CaseFact).filter(models.CaseFact.case_id == case.id).all()
        if not facts:
            for item in mock_facts(case, source_document):
                db.add(models.CaseFact(case_id=case.id, work_unit_id=unit.id, **item))
            db.flush()
            facts = db.query(models.CaseFact).filter(models.CaseFact.case_id == case.id).all()
        payload = {"facts": [serialize_fact(item) for item in facts]}
    elif unit.code == "issue_identification":
        issues = db.query(models.CaseIssue).filter(models.CaseIssue.case_id == case.id).all()
        if not issues:
            for item in mock_issues():
                db.add(models.CaseIssue(case_id=case.id, work_unit_id=unit.id, **item))
            db.flush()
            issues = db.query(models.CaseIssue).filter(models.CaseIssue.case_id == case.id).all()
        payload = {"issues": [serialize_issue(item) for item in issues]}
    elif unit.code in {"legal_research", "similar_case_analysis", "integrated_argument"}:
        title = {
            "legal_research": "AI 法律检索",
            "similar_case_analysis": "AI 类案分析",
            "integrated_argument": "AI 综合论证",
        }[unit.code]
        output = create_structured_output(db, case, unit, title)
        unit.ai_output_id = output.id
        payload = from_json(output.meta_json, {})
    elif unit.code == "document_generation":
        analysis = (
            db.query(models.AIOutput)
            .filter(
                models.AIOutput.case_id == case.id,
                models.AIOutput.output_type == "analysis",
            )
            .order_by(models.AIOutput.created_at.desc())
            .first()
        )
        draft = generate_draft(case, analysis.content if analysis else None, case.evidences)
        output = models.AIOutput(
            case_id=case.id,
            work_unit_id=unit.id,
            output_type="draft",
            title=draft["title"],
            content=draft["content"],
            meta_json=to_json(
                {"structured": {"核心结论": "劳动仲裁申请书初稿", "AI 置信度": "0.72"}}
            ),
            review_status="待复核",
        )
        db.add(output)
        db.flush()
        unit.ai_output_id = output.id
        payload = {"draft_ready": True, "output_id": output.id}
    elif unit.code == "human_review":
        payload = {"instruction": "请在事实、争点和分析视图中完成接受、修改或驳回。"}
    elif unit.code == "knowledge_deposition":
        payload = {"instruction": "批准工作单元后，可生成候选 Legal Memory。"}

    unit.output_json = to_json(payload)
    unit.status = (
        "待人工复核" if unit.code not in {"human_review", "knowledge_deposition"} else "待处理"
    )
    db.flush()
    log_event(
        db,
        case.id,
        "work_unit_completed",
        f"工作单元已生成：{unit.title}",
        {"work_unit_id": unit.id},
    )
    return unit


@app.get("/cases/{case_id}/work-units", response_model=list[schemas.WorkUnitOut])
def list_work_units(case_id: int, db: Session = Depends(get_db)):
    with db.no_autoflush:
        require_case(db, case_id)
        items = (
            db.query(models.WorkUnit)
            .filter(models.WorkUnit.case_id == case_id)
            .order_by(models.WorkUnit.sequence)
            .all()
        )
        return [serialize_work_unit(item) for item in items]


@app.post("/cases/{case_id}/analyses/prepare", response_model=list[schemas.WorkUnitOut])
def prepare_analysis_work_units(case_id: int, db: Session = Depends(get_db)):
    """Idempotently materialize one analysis task for every current issue.

    Older cases can have a published issue version without child analysis work
    units.  The browser cannot execute tasks that do not exist, so preparation
    is an explicit fast request and never calls the LLM itself.
    """
    case = require_case(db, case_id)
    if case.workflow_mode != "ai_case":
        raise HTTPException(status_code=400, detail="该入口仅用于辅助分析案件")
    if not issues_are_confirmed(db, case):
        raise HTTPException(status_code=409, detail="请先确认并发布当前争点版本")
    units = sync_analysis_units(db, case)
    reconcile_ai_case_workflow(db, case)
    db.commit()
    return [serialize_work_unit(item) for item in units]


@app.get("/work-units/{work_unit_id}", response_model=schemas.WorkUnitOut)
def get_work_unit(work_unit_id: int, db: Session = Depends(get_db)):
    unit = db.query(models.WorkUnit).filter(models.WorkUnit.id == work_unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="未找到工作单元")
    require_case(db, unit.case_id)
    return serialize_work_unit(unit)


@app.post("/cases/{case_id}/work-units/{work_unit_id}/run", response_model=schemas.WorkUnitOut)
def run_work_unit(case_id: int, work_unit_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    unit = require_work_unit(db, case_id, work_unit_id)
    if case.workflow_mode != "ai_case":
        require_legacy_labor_template(case)
    if unit.status == "运行中":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "WORK_UNIT_ALREADY_RUNNING",
                "message": f"{unit.title}仍在处理中，请等待当前任务完成。",
                "retryable": True,
                "work_unit_id": unit.id,
                "work_unit": unit.title,
            },
        )
    previous_status = unit.status
    unit.status = "运行中"
    db.commit()
    try:
        # Re-read after committing the visible running state. This lets another
        # request (including a browser recovery poll after a proxy timeout)
        # observe that the task is still active instead of inviting a duplicate
        # model call.
        case = require_case(db, case_id)
        unit = require_work_unit(db, case_id, work_unit_id)
        execute_work_unit(db, case, unit)
        db.commit()
    except LegalResearchError as error:
        db.rollback()
        unit = require_work_unit(db, case_id, work_unit_id)
        unit.status = previous_status
        db.commit()
        raise_legal_research_http(error)
    except HTTPException:
        db.rollback()
        unit = require_work_unit(db, case_id, work_unit_id)
        unit.status = previous_status
        db.commit()
        raise
    except Exception as error:
        db.rollback()
        case = require_case(db, case_id)
        unit = require_work_unit(db, case_id, work_unit_id)
        mark_work_unit_failed(
            db,
            case,
            unit,
            StructuredOutputError(
                f"{unit.title}发生未预期的服务端错误，请稍后重试。",
                code="work_unit_execution_failed",
                attempts=0,
                retryable=True,
            ),
        )
        db.commit()
        logger.exception(
            "Unexpected work unit failure case_id=%s work_unit_id=%s code=%s",
            case_id,
            work_unit_id,
            unit.code,
        )
        raise HTTPException(
            status_code=500,
            detail={
                "code": "work_unit_execution_failed",
                "message": f"{unit.title}发生未预期的服务端错误，请稍后重试。",
                "retryable": True,
                "work_unit_id": unit.id,
                "work_unit": unit.title,
            },
        ) from error
    db.refresh(unit)
    blocked_payload = from_json(unit.output_json, {})
    blocked = blocked_payload.get("blocked") or {}
    if blocked.get("code"):
        raise HTTPException(
            status_code=409,
            detail={
                "code": str(blocked.get("code")),
                "message": str(blocked.get("message") or "请先完成材料脱敏确认。"),
                "retryable": bool(blocked_payload.get("retryable", True)),
                "work_unit_id": unit.id,
                "work_unit": unit.title,
            },
        )
    if unit.status == "失败":
        failure = from_json(unit.output_json, {})
        error = failure.get("error") or {}
        code = str(error.get("code") or "work_unit_failed")
        message = str(error.get("message") or f"{unit.title}未能完成，请重试。")
        retryable = bool(failure.get("retryable", True))
        status_code = (
            409 if code.startswith("REDACTION_") or code == "NO_CONFIRMED_REDACTION" else 502
        )
        raise HTTPException(
            status_code=status_code,
            detail={
                "code": code,
                "message": message,
                "retryable": retryable,
                "work_unit_id": unit.id,
                "work_unit": unit.title,
            },
        )
    return serialize_work_unit(unit)


@app.post("/cases/{case_id}/workflow/run-standard")
def run_standard_workflow(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    if case.workflow_mode == "ai_case":
        raise HTTPException(
            status_code=400, detail="AI 案件请按事实确认、争点确认和逐项分析顺序运行"
        )
    require_legacy_labor_template(case)
    units = ensure_standard_work_units(db, case)
    for unit in units:
        if unit.code not in {"human_review", "knowledge_deposition"}:
            execute_work_unit(db, case, unit)
    case.status = "review_ready"
    db.commit()
    return {
        "message": "P0 标准工作流已生成，等待人工复核",
        "work_units": [serialize_work_unit(item) for item in units],
    }


@app.post("/cases/{case_id}/work-units/{work_unit_id}/review", response_model=schemas.WorkUnitOut)
def review_work_unit(
    case_id: int, work_unit_id: int, payload: schemas.WorkUnitReview, db: Session = Depends(get_db)
):
    case = require_case(db, case_id)
    unit = require_work_unit(db, case_id, work_unit_id)
    ai_output = None
    if case.workflow_mode == "ai_case" and unit.code.startswith("legal_analysis:"):
        ai_output = latest_unit_output(db, unit, "legal_analysis")
        if not ai_output:
            raise HTTPException(status_code=400, detail="请先运行当前争点的法律分析")
        require_current_analysis_output(db, case, ai_output)
        ai_output.review_status = "已接受" if payload.action == "批准" else "已驳回"
    unit.status = "已批准" if payload.action == "批准" else "需修改"
    unit.reviewer = payload.reviewer
    unit.reviewed_at = utc_now()
    record_human_trace(
        db,
        case_id=case_id,
        work_unit_id=unit.id,
        action=payload.action,
        object_type="WorkUnit",
        object_id=unit.id,
        ai_output_id=ai_output.id if ai_output else None,
        ai_suggestion=ai_output.content
        if ai_output
        else from_json(unit.output_json, {}).get("summary", unit.title),
        human_revision=unit.status,
        reason=payload.reason,
        tags=["工作单元", payload.action],
    )
    reconcile_ai_case_workflow(db, case)
    log_event(db, case_id, "work_unit_reviewed", f"人工复核：{unit.title} {unit.status}")
    db.commit()
    db.refresh(unit)
    return serialize_work_unit(unit)


@app.get("/cases/{case_id}/facts", response_model=list[schemas.FactOut])
def list_facts(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    items = current_facts(db, case)
    return [serialize_fact(item) for item in items]


@app.post("/facts/{fact_id}/review", response_model=schemas.FactOut)
def review_fact(fact_id: int, payload: schemas.FactReview, db: Session = Depends(get_db)):
    fact = db.query(models.CaseFact).filter(models.CaseFact.id == fact_id).first()
    if not fact:
        raise HTTPException(status_code=404, detail="未找到事实")
    case = require_case(db, fact.case_id)
    status_map = {"接受": "已确认", "修改": "已确认", "驳回": "已驳回"}
    if payload.action not in status_map:
        raise HTTPException(status_code=400, detail="不支持的事实操作")
    if payload.action == "接受" and fact.status == "已确认" and fact.human_fact == fact.ai_fact:
        reconcile_ai_case_workflow(db, case)
        db.commit()
        return serialize_fact(fact)
    if payload.action == "驳回" and fact.status == "已驳回":
        reconcile_ai_case_workflow(db, case)
        db.commit()
        return serialize_fact(fact)
    fact.status = status_map[payload.action]
    if payload.action == "修改":
        fact.human_fact = payload.human_fact.strip()
        if not fact.human_fact:
            raise HTTPException(status_code=400, detail="修改事实时需要填写人工版本")
    elif payload.action == "接受":
        fact.human_fact = fact.ai_fact
    record_human_trace(
        db,
        case_id=fact.case_id,
        work_unit_id=fact.work_unit_id,
        action=payload.action,
        object_type="事实",
        object_id=fact.id,
        ai_suggestion=fact.ai_fact,
        human_revision=fact.human_fact or "已驳回该事实",
        reason=payload.reason,
        tags=["事实结构化", payload.action],
    )
    log_event(db, fact.case_id, "fact_reviewed", f"事实已{payload.action}", {"fact_id": fact.id})
    prepare_issue_identification_after_fact_review(db, case)
    reconcile_ai_case_workflow(db, case)
    db.commit()
    db.refresh(fact)
    return serialize_fact(fact)


@app.post("/cases/{case_id}/facts/confirm-all", response_model=list[schemas.FactOut])
def confirm_all_facts(case_id: int, payload: schemas.BatchReview, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    facts = [item for item in current_facts(db, case) if item.status == "待确认"]
    if not facts:
        reconcile_ai_case_workflow(db, case)
        db.commit()
        return [serialize_fact(item) for item in current_facts(db, case)]
    for fact in facts:
        fact.status = "已确认"
        fact.human_fact = fact.ai_fact
        record_human_trace(
            db,
            case_id=case.id,
            work_unit_id=fact.work_unit_id,
            action="批量接受",
            object_type="事实",
            object_id=fact.id,
            ai_suggestion=fact.ai_fact,
            human_revision=fact.human_fact,
            reason=payload.reason,
            tags=["事实结构化", "批量确认"],
        )
    log_event(
        db, case.id, "facts_confirmed_in_batch", "已批量确认待确认事实", {"count": len(facts)}
    )
    prepare_issue_identification_after_fact_review(db, case)
    reconcile_ai_case_workflow(db, case)
    db.commit()
    return [serialize_fact(item) for item in current_facts(db, case)]


FACT_VERSION_PUBLISHED_EVENT = "FACT_VERSION_PUBLISHED"


def find_fact_publish_event(
    db: Session,
    case_id: int,
    operation_id: str,
) -> tuple[models.WorkflowEvent, dict] | None:
    events = (
        db.query(models.WorkflowEvent)
        .filter(
            models.WorkflowEvent.case_id == case_id,
            models.WorkflowEvent.event_type == FACT_VERSION_PUBLISHED_EVENT,
        )
        .order_by(models.WorkflowEvent.id.desc())
        .all()
    )
    for event in events:
        payload = from_json(event.payload_json, {})
        if payload.get("operation_id") == operation_id:
            return event, payload
    return None


def current_fact_publish_event(
    db: Session,
    case: models.Case,
    facts: list[models.CaseFact] | None = None,
) -> tuple[models.WorkflowEvent, dict] | None:
    current_ids = {item.id for item in (facts if facts is not None else current_facts(db, case))}
    if not current_ids:
        return None
    events = (
        db.query(models.WorkflowEvent)
        .filter(
            models.WorkflowEvent.case_id == case.id,
            models.WorkflowEvent.event_type == FACT_VERSION_PUBLISHED_EVENT,
        )
        .order_by(models.WorkflowEvent.id.desc())
        .all()
    )
    for event in events:
        payload = from_json(event.payload_json, {})
        if (
            int(payload.get("new_version") or -1) == case.fact_version
            and {int(item) for item in payload.get("fact_ids", [])} == current_ids
        ):
            return event, payload
    return None


def fact_publish_response(
    case_id: int,
    payload: dict,
    *,
    replayed: bool,
) -> schemas.FactPublishOut:
    return schemas.FactPublishOut(
        case_id=case_id,
        old_version=int(payload["old_version"]),
        new_version=int(payload["new_version"]),
        material_version=int(payload["material_version"]),
        fact_ids=[int(fact_id) for fact_id in payload.get("fact_ids", [])],
        replayed=replayed,
    )


@app.post("/cases/{case_id}/facts/adopt", response_model=schemas.FactPublishOut)
def adopt_facts(
    case_id: int,
    payload: schemas.FactPublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    """Atomically adopt the reviewed fact draft and advance its formal version."""
    operation_id = payload.operation_id.strip()
    reason = payload.reason.strip()
    if not operation_id or not reason:
        raise HTTPException(status_code=422, detail="operation_id 和 reason 不能为空")
    if idempotency_key is not None and idempotency_key.strip() != operation_id:
        raise HTTPException(status_code=409, detail="Idempotency-Key 与 operation_id 不一致")
    try:
        case = lock_case(db, case_id)
        replay = find_fact_publish_event(db, case.id, operation_id)
        if replay:
            _, event_payload = replay
            return fact_publish_response(case.id, event_payload, replayed=True)
        facts = (
            db.query(models.CaseFact)
            .filter(
                models.CaseFact.case_id == case.id,
                models.CaseFact.fact_version == case.fact_version,
            )
            .order_by(models.CaseFact.id)
            .all()
        )
        if not facts:
            raise HTTPException(status_code=400, detail="当前事实集为空，无法采用")
        current_publish = current_fact_publish_event(db, case, facts)
        if current_publish:
            _, event_payload = current_publish
            return fact_publish_response(case.id, event_payload, replayed=True)
        for fact in facts:
            if fact.status not in {"已确认", "已驳回"}:
                fact.status = "已确认"
                fact.human_fact = fact.ai_fact
                record_human_trace(
                    db,
                    case_id=case.id,
                    work_unit_id=fact.work_unit_id,
                    action="采用事实版本",
                    object_type="事实",
                    object_id=fact.id,
                    ai_suggestion=fact.ai_fact,
                    human_revision=fact.human_fact,
                    reason=reason,
                    tags=["事实结构化", "采用版本"],
                )
        if not any(fact.status == "已确认" for fact in facts):
            raise HTTPException(status_code=409, detail="事实集没有可采用的已确认事实")
        result = publish_fact_version(db, case.id)
        fact_ids = [fact.id for fact in facts]
        for fact in facts:
            fact.fact_version = result.new_version
            fact.material_version = case.material_version
        LegalResearchService(db).mark_stale(case.id, "fact_version_changed")
        event_payload = {
            "old_version": result.old_version,
            "new_version": result.new_version,
            "material_version": case.material_version,
            "fact_ids": fact_ids,
            "reason": reason,
            "source": "facts_adopt",
            "operation_id": operation_id,
        }
        db.add(
            models.WorkflowEvent(
                case_id=case.id,
                event_type=FACT_VERSION_PUBLISHED_EVENT,
                message=f"事实版本已从 V{result.old_version} 采用至 V{result.new_version}",
                payload_json=to_json(event_payload),
            )
        )
        db.flush()
        prepare_issue_identification_after_fact_review(db, case)
        reconcile_ai_case_workflow(db, case)
        db.commit()
        return fact_publish_response(case.id, event_payload, replayed=False)
    except HTTPException:
        db.rollback()
        raise
    except CaseNotFoundError as error:
        db.rollback()
        raise HTTPException(status_code=404, detail="未找到案件") from error
    except ConcurrentVersionUpdateError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(error)) from error
    except Exception:
        db.rollback()
        raise


@app.post("/cases/{case_id}/facts/publish", response_model=schemas.FactPublishOut)
def publish_facts(
    case_id: int,
    payload: schemas.FactPublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[
        str | None,
        Header(alias="Idempotency-Key"),
    ] = None,
):
    operation_id = payload.operation_id.strip()
    reason = payload.reason.strip()
    if not operation_id or not reason:
        raise HTTPException(status_code=422, detail="operation_id 和 reason 不能为空")
    if idempotency_key is not None and idempotency_key.strip() != operation_id:
        raise HTTPException(status_code=409, detail="Idempotency-Key 与 operation_id 不一致")

    try:
        case = lock_case(db, case_id)
        replay = find_fact_publish_event(db, case.id, operation_id)
        if replay:
            _, event_payload = replay
            return fact_publish_response(case.id, event_payload, replayed=True)

        facts = (
            db.query(models.CaseFact)
            .filter(
                models.CaseFact.case_id == case.id,
                models.CaseFact.fact_version == case.fact_version,
            )
            .order_by(models.CaseFact.id)
            .all()
        )
        if not facts:
            raise HTTPException(status_code=400, detail="当前事实集为空，无法发布")
        pending_ids = [fact.id for fact in facts if fact.status not in {"已确认", "已驳回"}]
        if pending_ids:
            raise HTTPException(
                status_code=409,
                detail={"message": "事实集仍有待复核项，无法发布", "fact_ids": pending_ids},
            )
        confirmed_ids = [fact.id for fact in facts if fact.status == "已确认"]
        if not confirmed_ids:
            raise HTTPException(status_code=409, detail="事实集没有已确认事实，无法发布")

        result = publish_fact_version(db, case.id)
        fact_ids = [fact.id for fact in facts]
        for fact in facts:
            fact.fact_version = result.new_version
            fact.material_version = case.material_version
        LegalResearchService(db).mark_stale(case.id, "fact_version_changed")

        event_payload = {
            "old_version": result.old_version,
            "new_version": result.new_version,
            "material_version": case.material_version,
            "fact_ids": fact_ids,
            "reason": reason,
            "source": "facts_publish",
            "operation_id": operation_id,
        }
        db.add(
            models.WorkflowEvent(
                case_id=case.id,
                event_type=FACT_VERSION_PUBLISHED_EVENT,
                message=f"事实版本已从 V{result.old_version} 发布至 V{result.new_version}",
                payload_json=to_json(event_payload),
            )
        )
        reconcile_ai_case_workflow(db, case)
        db.flush()
        db.commit()
        return fact_publish_response(case.id, event_payload, replayed=False)
    except HTTPException:
        db.rollback()
        raise
    except CaseNotFoundError as error:
        db.rollback()
        raise HTTPException(status_code=404, detail="未找到案件") from error
    except ConcurrentVersionUpdateError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(error)) from error
    except Exception:
        db.rollback()
        raise


@app.get("/cases/{case_id}/issues", response_model=list[schemas.IssueOut])
def list_issues(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    items = current_issues(db, case)
    return [serialize_issue(item) for item in items]


@app.post("/cases/{case_id}/issues", response_model=schemas.IssueOut)
def add_issue(case_id: int, payload: schemas.IssueCreate, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    if case.workflow_mode == "ai_case" and not facts_are_confirmed(db, case):
        raise HTTPException(status_code=400, detail="请先确认事实，再新增争点")
    unit = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case_id,
            models.WorkUnit.code == "issue_identification",
        )
        .first()
    )
    issue = models.CaseIssue(
        case_id=case_id,
        work_unit_id=unit.id if unit else None,
        title=payload.title,
        description=payload.description,
        analysis_hint=payload.analysis_hint,
        source="人工新增",
        status="人工确认",
        importance=payload.importance,
        issue_type=payload.issue_type or "一般法律争点",
        elements_json=to_json(payload.elements),
        burden_of_proof_json=to_json(payload.burden_of_proof),
        related_facts=to_json(payload.related_facts),
        related_fact_ids=to_json(validate_related_fact_ids(case, payload.related_fact_ids, db)),
        fact_version=case.fact_version,
        issue_version=case.issue_version,
    )
    db.add(issue)
    db.flush()
    record_human_trace(
        db,
        case_id=case_id,
        work_unit_id=issue.work_unit_id,
        action="新增",
        object_type="争点",
        object_id=issue.id,
        ai_suggestion="无 AI 原始建议",
        human_revision=issue.title,
        reason=payload.reason,
        tags=["争点识别", "人工新增"],
    )
    log_event(db, case_id, "issue_added", f"已新增争点：{issue.title}")
    if case.workflow_mode == "ai_case":
        sync_analysis_units(db, case)
        reconcile_ai_case_workflow(db, case)
    db.commit()
    db.refresh(issue)
    return serialize_issue(issue)


@app.patch("/issues/{issue_id}", response_model=schemas.IssueOut)
def update_issue(issue_id: int, payload: schemas.IssueUpdate, db: Session = Depends(get_db)):
    issue = db.query(models.CaseIssue).filter(models.CaseIssue.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="未找到争点")
    case = require_case(db, issue.case_id)
    original = f"{issue.title}\n{issue.description}"
    issue.title = payload.title
    issue.description = payload.description
    issue.analysis_hint = payload.analysis_hint
    issue.status = payload.status
    issue.importance = payload.importance
    issue.issue_type = payload.issue_type or issue.issue_type or "一般法律争点"
    if payload.elements:
        issue.elements_json = to_json(payload.elements)
    if payload.burden_of_proof:
        issue.burden_of_proof_json = to_json(payload.burden_of_proof)
    issue.related_facts = to_json(payload.related_facts)
    issue.related_fact_ids = to_json(validate_related_fact_ids(case, payload.related_fact_ids, db))
    record_human_trace(
        db,
        case_id=issue.case_id,
        work_unit_id=issue.work_unit_id,
        action="修改",
        object_type="争点",
        object_id=issue.id,
        ai_suggestion=original,
        human_revision=f"{issue.title}\n{issue.description}",
        reason=payload.reason,
        tags=["争点识别", "修改"],
    )
    log_event(db, issue.case_id, "issue_updated", f"争点已修改：{issue.title}")
    if case.workflow_mode == "ai_case":
        sync_analysis_units(db, case)
        reconcile_ai_case_workflow(db, case)
    db.commit()
    db.refresh(issue)
    return serialize_issue(issue)


@app.post("/issues/{issue_id}/action", response_model=schemas.IssueOut)
def issue_action(issue_id: int, payload: schemas.IssueAction, db: Session = Depends(get_db)):
    issue = db.query(models.CaseIssue).filter(models.CaseIssue.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="未找到争点")
    case = require_case(db, issue.case_id)
    # The current UI uses “确认”, while older workspace builds sent “接受”.
    # Treat both as the same human-review action so a stale tab cannot turn a
    # valid one-click review into an opaque “unsupported operation” error.
    status_map = {"确认": "人工确认", "接受": "人工确认", "开始分析": "分析中", "完成": "已完成"}
    target_status = status_map.get(payload.action)
    if not target_status:
        raise HTTPException(status_code=400, detail="不支持的争点操作")
    if case.workflow_mode == "ai_case" and issue.issue_version != case.issue_version:
        raise HTTPException(status_code=409, detail="争点版本已更新，请重新加载案件后再操作")
    if issue.status == target_status:
        if case.workflow_mode == "ai_case" and payload.action == "确认":
            sync_analysis_units(db, case)
            reconcile_ai_case_workflow(db, case)
            db.commit()
        return serialize_issue(issue)
    issue.status = target_status
    record_human_trace(
        db,
        case_id=issue.case_id,
        work_unit_id=issue.work_unit_id,
        action=payload.action,
        object_type="争点",
        object_id=issue.id,
        ai_suggestion=issue.title,
        human_revision=issue.status,
        reason=payload.reason,
        tags=["争点识别", payload.action],
    )
    log_event(db, issue.case_id, "issue_action", f"争点状态更新为：{issue.status}")
    if case.workflow_mode == "ai_case":
        sync_analysis_units(db, case)
    reconcile_ai_case_workflow(db, case)
    db.commit()
    db.refresh(issue)
    return serialize_issue(issue)


@app.post("/cases/{case_id}/issues/confirm-all", response_model=list[schemas.IssueOut])
def confirm_all_issues(case_id: int, payload: schemas.BatchReview, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    if case.workflow_mode == "ai_case" and not facts_are_confirmed(db, case):
        raise HTTPException(status_code=400, detail="请先确认事实，再批量确认争点")
    issues = [item for item in current_issues(db, case) if item.status == "AI建议"]
    if not issues:
        if case.workflow_mode == "ai_case":
            sync_analysis_units(db, case)
            reconcile_ai_case_workflow(db, case)
            db.commit()
        return [serialize_issue(item) for item in current_issues(db, case)]
    for issue in issues:
        issue.status = "人工确认"
        record_human_trace(
            db,
            case_id=case.id,
            work_unit_id=issue.work_unit_id,
            action="批量确认",
            object_type="争点",
            object_id=issue.id,
            ai_suggestion=f"{issue.title}\n{issue.description}",
            human_revision="人工确认进入法律分析",
            reason=payload.reason,
            tags=["争点识别", "批量确认"],
        )
    if case.workflow_mode == "ai_case":
        sync_analysis_units(db, case)
        reconcile_ai_case_workflow(db, case)
    log_event(
        db, case.id, "issues_confirmed_in_batch", "已批量确认 AI 争点", {"count": len(issues)}
    )
    db.commit()
    return [serialize_issue(item) for item in current_issues(db, case)]


@app.delete("/issues/{issue_id}")
def delete_issue(issue_id: int, payload: schemas.IssueAction, db: Session = Depends(get_db)):
    issue = db.query(models.CaseIssue).filter(models.CaseIssue.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="未找到争点")
    record_human_trace(
        db,
        case_id=issue.case_id,
        work_unit_id=issue.work_unit_id,
        action="删除",
        object_type="争点",
        object_id=issue.id,
        ai_suggestion=issue.title,
        human_revision="已删除",
        reason=payload.reason,
        tags=["争点识别", "删除"],
    )
    case_id = issue.case_id
    title = issue.title
    case = require_case(db, case_id)
    db.delete(issue)
    db.flush()
    if case.workflow_mode == "ai_case":
        sync_analysis_units(db, case)
        reconcile_ai_case_workflow(db, case)
    log_event(db, case_id, "issue_deleted", f"已删除争点：{title}")
    db.commit()
    return {"message": "争点已删除"}


ISSUE_VERSION_PUBLISHED_EVENT = "ISSUE_VERSION_PUBLISHED"


def find_issue_publish_event(
    db: Session,
    case_id: int,
    operation_id: str,
) -> tuple[models.WorkflowEvent, dict] | None:
    events = (
        db.query(models.WorkflowEvent)
        .filter(
            models.WorkflowEvent.case_id == case_id,
            models.WorkflowEvent.event_type == ISSUE_VERSION_PUBLISHED_EVENT,
        )
        .order_by(models.WorkflowEvent.id.desc())
        .all()
    )
    for event in events:
        payload = from_json(event.payload_json, {})
        if payload.get("operation_id") == operation_id:
            return event, payload
    return None


def current_issue_publish_event(
    db: Session,
    case: models.Case,
    issues: list[models.CaseIssue] | None = None,
) -> tuple[models.WorkflowEvent, dict] | None:
    current_ids = {item.id for item in (issues if issues is not None else current_issues(db, case))}
    if not current_ids:
        return None
    events = (
        db.query(models.WorkflowEvent)
        .filter(
            models.WorkflowEvent.case_id == case.id,
            models.WorkflowEvent.event_type == ISSUE_VERSION_PUBLISHED_EVENT,
        )
        .order_by(models.WorkflowEvent.id.desc())
        .all()
    )
    for event in events:
        payload = from_json(event.payload_json, {})
        if (
            int(payload.get("new_version") or -1) == case.issue_version
            and {int(item) for item in payload.get("issue_ids", [])} == current_ids
        ):
            return event, payload
    return None


def issue_publish_response(
    case_id: int,
    payload: dict,
    *,
    replayed: bool,
) -> schemas.IssuePublishOut:
    return schemas.IssuePublishOut(
        case_id=case_id,
        old_version=int(payload["old_version"]),
        new_version=int(payload["new_version"]),
        fact_version=int(payload["fact_version"]),
        issue_ids=[int(issue_id) for issue_id in payload.get("issue_ids", [])],
        replayed=replayed,
    )


@app.post("/cases/{case_id}/issues/adopt", response_model=schemas.IssuePublishOut)
def adopt_issues(
    case_id: int,
    payload: schemas.IssuePublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    """Atomically adopt the reviewed issue draft and advance its formal version."""
    operation_id = payload.operation_id.strip()
    reason = payload.reason.strip()
    if not operation_id or not reason:
        raise HTTPException(status_code=422, detail="operation_id 和 reason 不能为空")
    if idempotency_key is not None and idempotency_key.strip() != operation_id:
        raise HTTPException(status_code=409, detail="Idempotency-Key 与 operation_id 不一致")
    try:
        case = lock_case(db, case_id)
        replay = find_issue_publish_event(db, case.id, operation_id)
        if replay:
            _, event_payload = replay
            return issue_publish_response(case.id, event_payload, replayed=True)
        if case.fact_version <= 0:
            raise HTTPException(status_code=409, detail="当前案件尚无已采用事实版本")
        issues = (
            db.query(models.CaseIssue)
            .filter(
                models.CaseIssue.case_id == case.id,
                models.CaseIssue.issue_version == case.issue_version,
            )
            .order_by(models.CaseIssue.id)
            .all()
        )
        if not issues:
            raise HTTPException(status_code=400, detail="当前争点集为空，无法采用")
        current_publish = current_issue_publish_event(db, case, issues)
        if current_publish:
            _, event_payload = current_publish
            return issue_publish_response(case.id, event_payload, replayed=True)
        for issue in issues:
            if issue.status in {"AI建议", "待确认", "待人工复核"}:
                issue.status = "人工确认"
                record_human_trace(
                    db,
                    case_id=case.id,
                    work_unit_id=issue.work_unit_id,
                    action="采用争点版本",
                    object_type="争点",
                    object_id=issue.id,
                    ai_suggestion=f"{issue.title}\n{issue.description}",
                    human_revision="人工采用进入法律分析",
                    reason=reason,
                    tags=["争点识别", "采用版本"],
                )
        pending_ids = [
            issue.id for issue in issues if issue.status not in {"人工确认", "分析中", "已完成"}
        ]
        if pending_ids:
            raise HTTPException(
                status_code=409,
                detail={"message": "争点仍有待复核项，无法采用", "issue_ids": pending_ids},
            )
        result = publish_issue_version(db, case.id)
        issue_ids = [issue.id for issue in issues]
        for issue in issues:
            issue.issue_version = result.new_version
            issue.fact_version = case.fact_version
        # Publishing the lawyer-reviewed issue version is the transaction's
        # only business outcome. Legal-research preparation may involve the
        # Skill runtime, an LLM and an external MCP provider, so it must run in
        # the separate prepare-draft request after this commit. A downstream
        # research failure must never roll back the lawyer's formal version.
        research_service = LegalResearchService(db)
        research_service.mark_stale(case.id, "issue_version_changed")
        research_service.ensure_work_unit(case)
        event_payload = {
            "old_version": result.old_version,
            "new_version": result.new_version,
            "fact_version": case.fact_version,
            "issue_ids": issue_ids,
            "reason": reason,
            "source": "issues_adopt",
            "operation_id": operation_id,
        }
        db.add(
            models.WorkflowEvent(
                case_id=case.id,
                event_type=ISSUE_VERSION_PUBLISHED_EVENT,
                message=f"争点版本已从 V{result.old_version} 采用至 V{result.new_version}",
                payload_json=to_json(event_payload),
            )
        )
        db.flush()
        db.commit()
        return issue_publish_response(case.id, event_payload, replayed=False)
    except HTTPException:
        db.rollback()
        raise
    except CaseNotFoundError as error:
        db.rollback()
        raise HTTPException(status_code=404, detail="未找到案件") from error
    except ConcurrentVersionUpdateError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(error)) from error
    except Exception:
        db.rollback()
        raise


@app.post("/cases/{case_id}/issues/publish", response_model=schemas.IssuePublishOut)
def publish_issues(
    case_id: int,
    payload: schemas.IssuePublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[
        str | None,
        Header(alias="Idempotency-Key"),
    ] = None,
):
    operation_id = payload.operation_id.strip()
    reason = payload.reason.strip()
    if not operation_id or not reason:
        raise HTTPException(status_code=422, detail="operation_id 和 reason 不能为空")
    if idempotency_key is not None and idempotency_key.strip() != operation_id:
        raise HTTPException(status_code=409, detail="Idempotency-Key 与 operation_id 不一致")

    try:
        case = lock_case(db, case_id)
        replay = find_issue_publish_event(db, case.id, operation_id)
        if replay:
            _, event_payload = replay
            return issue_publish_response(case.id, event_payload, replayed=True)
        if case.fact_version <= 0:
            raise HTTPException(status_code=409, detail="当前案件尚无已发布事实版本")

        issues = (
            db.query(models.CaseIssue)
            .filter(
                models.CaseIssue.case_id == case.id,
                models.CaseIssue.issue_version == case.issue_version,
            )
            .order_by(models.CaseIssue.id)
            .all()
        )
        if not issues:
            raise HTTPException(status_code=400, detail="当前争点集为空，无法发布")
        pending_ids = [
            issue.id for issue in issues if issue.status not in {"人工确认", "分析中", "已完成"}
        ]
        if pending_ids:
            raise HTTPException(
                status_code=409,
                detail={"message": "争点集仍有待审核项，无法发布", "issue_ids": pending_ids},
            )

        result = publish_issue_version(db, case.id)
        issue_ids = [issue.id for issue in issues]
        for issue in issues:
            issue.issue_version = result.new_version
            issue.fact_version = case.fact_version
        research_service = LegalResearchService(db)
        research_service.mark_stale(case.id, "issue_version_changed")
        research_service.ensure_work_unit(case)

        event_payload = {
            "old_version": result.old_version,
            "new_version": result.new_version,
            "fact_version": case.fact_version,
            "issue_ids": issue_ids,
            "reason": reason,
            "source": "issues_publish",
            "operation_id": operation_id,
        }
        db.add(
            models.WorkflowEvent(
                case_id=case.id,
                event_type=ISSUE_VERSION_PUBLISHED_EVENT,
                message=f"争点版本已从 V{result.old_version} 发布至 V{result.new_version}",
                payload_json=to_json(event_payload),
            )
        )
        db.flush()
        db.commit()
        return issue_publish_response(case.id, event_payload, replayed=False)
    except HTTPException:
        db.rollback()
        raise
    except CaseNotFoundError as error:
        db.rollback()
        raise HTTPException(status_code=404, detail="未找到案件") from error
    except ConcurrentVersionUpdateError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(error)) from error
    except Exception:
        db.rollback()
        raise


@app.post("/cases/{case_id}/analyses/publish", response_model=schemas.AnalysisPublishOut)
def publish_analyses(
    case_id: int,
    payload: schemas.AnalysisPublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[
        str | None,
        Header(alias="Idempotency-Key"),
    ] = None,
):
    operation_id = payload.operation_id.strip()
    reason = payload.reason.strip()
    analysis_ids = sorted(set(payload.analysis_ids))
    if not operation_id or not reason or not analysis_ids:
        raise HTTPException(
            status_code=422,
            detail="analysis_ids、operation_id 和 reason 不能为空",
        )
    if idempotency_key is not None and idempotency_key.strip() != operation_id:
        raise HTTPException(status_code=409, detail="Idempotency-Key 与 operation_id 不一致")

    try:
        case = lock_case(db, case_id)
        if case.fact_version <= 0:
            raise HTTPException(status_code=409, detail="当前案件尚无已发布事实版本")
        if case.issue_version <= 0:
            raise HTTPException(status_code=409, detail="当前案件尚无已发布争点版本")

        outputs = (
            db.query(models.AIOutput)
            .filter(models.AIOutput.id.in_(analysis_ids))
            .order_by(models.AIOutput.id)
            .all()
        )
        found_ids = {output.id for output in outputs}
        missing_ids = sorted(set(analysis_ids) - found_ids)
        if missing_ids:
            raise HTTPException(
                status_code=404,
                detail={"message": "部分分析输出不存在", "analysis_ids": missing_ids},
            )
        wrong_case_ids = [output.id for output in outputs if output.case_id != case.id]
        if wrong_case_ids:
            raise HTTPException(
                status_code=409,
                detail={"message": "部分分析不属于当前案件", "analysis_ids": wrong_case_ids},
            )
        wrong_type_ids = [output.id for output in outputs if output.output_type != "legal_analysis"]
        if wrong_type_ids:
            raise HTTPException(
                status_code=409,
                detail={"message": "只能发布法律分析输出", "analysis_ids": wrong_type_ids},
            )
        stale_ids = [
            output.id
            for output in outputs
            if output.material_version != case.material_version
            or output.fact_version != case.fact_version
            or output.issue_version != case.issue_version
            or analysis_research_is_stale(db, output, case)
            or analysis_reasoning_is_stale(db, output, case)
        ]
        if stale_ids:
            raise HTTPException(
                status_code=409,
                detail={"message": "部分分析的输入版本已过期", "analysis_ids": stale_ids},
            )
        unreviewed_ids = [
            output.id for output in outputs if output.review_status not in {"已接受", "已修改"}
        ]
        if unreviewed_ids:
            raise HTTPException(
                status_code=409,
                detail={"message": "部分分析尚未完成审核", "analysis_ids": unreviewed_ids},
            )

        result = publish_analysis_version(
            db,
            case.id,
            analysis_ids=analysis_ids,
            reason=reason,
            source="analyses_publish",
            operation_id=operation_id,
        )
        db.commit()
        return schemas.AnalysisPublishOut(
            case_id=result.case_id,
            old_version=result.old_version,
            new_version=result.new_version,
            analysis_digest=result.analysis_digest,
            analysis_ids=list(result.analysis_ids),
            replayed=result.replayed,
        )
    except HTTPException:
        db.rollback()
        raise
    except CaseNotFoundError as error:
        db.rollback()
        raise HTTPException(status_code=404, detail="未找到案件") from error
    except ConcurrentVersionUpdateError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception:
        db.rollback()
        raise


@app.post(
    "/cases/{case_id}/reports/{report_id}/publish",
    response_model=schemas.ReportPublishOut,
)
def publish_report(
    case_id: int,
    report_id: int,
    payload: schemas.ReportPublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[
        str | None,
        Header(alias="Idempotency-Key"),
    ] = None,
):
    operation_id = payload.operation_id.strip()
    reason = payload.reason.strip()
    if not operation_id or not reason:
        raise HTTPException(status_code=422, detail="operation_id 和 reason 不能为空")
    if idempotency_key is not None and idempotency_key.strip() != operation_id:
        raise HTTPException(status_code=409, detail="Idempotency-Key 与 operation_id 不一致")

    try:
        case = lock_case(db, case_id)
        report = db.query(models.AIOutput).filter(models.AIOutput.id == report_id).first()
        if not report:
            raise HTTPException(status_code=404, detail="未找到报告")
        if report.case_id != case.id or report.output_type != "legal_report":
            raise HTTPException(status_code=409, detail="报告不属于当前案件")
        if report.review_status not in {"已接受", "已修改"}:
            raise HTTPException(status_code=409, detail="报告尚未完成审核")
        if case.analysis_version <= 0 or report.analysis_version != case.analysis_version:
            raise HTTPException(status_code=409, detail="报告未绑定当前正式分析版本")

        snapshot = from_json(report.input_snapshot_json, {})
        try:
            snapshot_analysis_version = int(snapshot.get("analysis_version", 0))
            analysis_ids = sorted({int(value) for value in snapshot.get("analysis_ids", [])})
        except (TypeError, ValueError) as error:
            raise HTTPException(status_code=409, detail="报告分析谱系快照无效") from error
        analysis_digest = str(snapshot.get("analysis_digest") or "")
        if (
            snapshot_analysis_version != case.analysis_version
            or not analysis_ids
            or not analysis_digest
        ):
            raise HTTPException(status_code=409, detail="报告分析谱系快照不完整")
        analyses = (
            db.query(models.AIOutput)
            .filter(
                models.AIOutput.case_id == case.id,
                models.AIOutput.id.in_(analysis_ids),
                models.AIOutput.output_type == "legal_analysis",
                models.AIOutput.analysis_version == case.analysis_version,
            )
            .order_by(models.AIOutput.id)
            .all()
        )
        if [output.id for output in analyses] != analysis_ids:
            raise HTTPException(status_code=409, detail="报告引用的分析不属于当前正式版本")
        current_analysis_digest = compute_analysis_digest(db, case.id, analysis_ids)
        if current_analysis_digest != analysis_digest:
            raise HTTPException(status_code=409, detail="报告引用的分析 digest 已过期")

        result = publish_report_version(
            db,
            case.id,
            report_id=report.id,
            reason=reason,
            source="reports_publish",
            operation_id=operation_id,
        )
        db.commit()
        return schemas.ReportPublishOut(
            case_id=result.case_id,
            report_id=result.report_id,
            old_version=result.old_version,
            new_version=result.new_version,
            report_digest=result.report_digest,
            analysis_version=result.analysis_version,
            analysis_digest=result.analysis_digest,
            analysis_ids=list(result.analysis_ids),
            replayed=result.replayed,
        )
    except HTTPException:
        db.rollback()
        raise
    except CaseNotFoundError as error:
        db.rollback()
        raise HTTPException(status_code=404, detail="未找到案件") from error
    except ConcurrentVersionUpdateError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception:
        db.rollback()
        raise


@app.post("/cases/{case_id}/legal-analysis-report", response_model=schemas.AIOutputOut)
def create_legal_analysis_report(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    if case.workflow_mode != "ai_case":
        raise HTTPException(status_code=400, detail="该报告入口仅用于新建 AI 案件")
    output = generate_legal_report(db, case)
    db.commit()
    db.refresh(output)
    return serialize_output(output, db)


@app.get("/ai-outputs/{output_id}/export.docx")
def export_legal_report_docx(output_id: int, db: Session = Depends(get_db)):
    output = db.query(models.AIOutput).filter(models.AIOutput.id == output_id).first()
    if not output:
        raise HTTPException(status_code=404, detail="未找到法律意见书")
    if output.output_type != "legal_report":
        raise HTTPException(status_code=400, detail="仅法律意见书支持 Word 导出")

    case = require_case(db, output.case_id)
    content = reviewed_output_content(db, output)
    document = render_legal_opinion_docx(
        case_title=case.title,
        content=content,
        report_version=output.report_version or output.version,
    )
    safe_title = re.sub(r'[\\/:*?"<>|]+', "-", case.title).strip() or "案件"
    filename = quote(f"{safe_title}-法律意见书.docx")
    return StreamingResponse(
        BytesIO(document),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@app.post("/ai-outputs/{output_id}/review", response_model=schemas.AIOutputOut)
def review_ai_output(output_id: int, payload: schemas.AIReview, db: Session = Depends(get_db)):
    output = db.query(models.AIOutput).filter(models.AIOutput.id == output_id).first()
    if not output:
        raise HTTPException(status_code=404, detail="未找到 AI 输出")
    case = require_case(db, output.case_id)
    unit = None
    if output.output_type == "legal_analysis":
        unit = require_current_analysis_output(db, case, output)
    if payload.action == "接受" and output.review_status == "已接受":
        if unit:
            unit.status = "已批准"
        reconcile_ai_case_workflow(db, case)
        db.commit()
        return serialize_output(output, db)
    if payload.action == "驳回" and output.review_status == "已驳回":
        if unit:
            unit.status = "需修改"
        reconcile_ai_case_workflow(db, case)
        db.commit()
        return serialize_output(output, db)
    if payload.action == "接受":
        output.review_status = "已接受"
        human_revision = reviewed_output_content(db, output)
    elif payload.action == "修改":
        if not payload.human_revision.strip():
            raise HTTPException(status_code=400, detail="修改 AI 内容时需要填写人工版本")
        output.review_status = "已修改"
        human_revision = payload.human_revision
    elif payload.action == "驳回":
        output.review_status = "已驳回"
        human_revision = "已驳回该 AI 输出"
    elif payload.action == "补充材料后重新分析":
        unit = (
            unit
            or db.query(models.WorkUnit).filter(models.WorkUnit.id == output.work_unit_id).first()
        )
        if not unit:
            raise HTTPException(status_code=400, detail="该输出未关联工作单元，无法重新分析")
        output.review_status = "待补充材料"
        record_human_trace(
            db,
            case_id=case.id,
            work_unit_id=unit.id,
            ai_output_id=output.id,
            action=payload.action,
            object_type="AI输出",
            object_id=output.id,
            ai_suggestion=output.content,
            human_revision=payload.supplementary_material or "待补充材料",
            reason=payload.reason,
            tags=["AI复核", "补充材料"],
        )
        if case.workflow_mode == "ai_case" and unit.code.startswith("legal_analysis:"):
            run_ai_legal_analysis(db, case, unit, payload.supplementary_material)
            new_output = (
                db.query(models.AIOutput).filter(models.AIOutput.id == unit.ai_output_id).first()
            )
        elif output.output_type == "draft":
            execute_work_unit(db, case, unit)
            new_output = (
                db.query(models.AIOutput).filter(models.AIOutput.id == unit.ai_output_id).first()
            )
        else:
            new_output = create_structured_output(
                db, case, unit, "AI 补充材料后重新分析", payload.supplementary_material
            )
            unit.ai_output_id = new_output.id
        unit.status = "待人工复核"
        log_event(db, case.id, "analysis_regenerated", "已根据补充材料重新生成结构化分析")
        db.commit()
        if not new_output:
            raise HTTPException(status_code=500, detail="重新生成 AI 输出失败")
        db.refresh(new_output)
        return serialize_output(new_output, db)
    else:
        raise HTTPException(status_code=400, detail="不支持的 AI 复核操作")

    record_human_trace(
        db,
        case_id=case.id,
        work_unit_id=output.work_unit_id,
        action=payload.action,
        object_type="AI输出",
        object_id=output.id,
        ai_output_id=output.id,
        ai_suggestion=output.content,
        human_revision=human_revision,
        reason=payload.reason,
        tags=["AI复核", payload.action],
    )
    unit = (
        unit or db.query(models.WorkUnit).filter(models.WorkUnit.id == output.work_unit_id).first()
    )
    if unit and case.workflow_mode == "ai_case" and unit.code.startswith("legal_analysis:"):
        unit.status = "已批准" if payload.action in {"接受", "修改"} else "需修改"
    reconcile_ai_case_workflow(db, case)
    log_event(
        db, case.id, "ai_output_reviewed", f"AI 输出已{payload.action}", {"output_id": output.id}
    )
    db.commit()
    db.refresh(output)
    return serialize_output(output, db)


@app.post("/cases/{case_id}/analyses/confirm-all", response_model=list[schemas.AIOutputOut])
def confirm_all_analyses(case_id: int, payload: schemas.BatchReview, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    units = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case.id,
            models.WorkUnit.code.like("legal_analysis:%"),
        )
        .all()
    )
    current_outputs = current_analysis_outputs(db, case)

    pending = [output for output in current_outputs if output.review_status == "待复核"]
    for output in pending:
        output.review_status = "已接受"
        unit = next((item for item in units if item.id == output.work_unit_id), None)
        if unit:
            unit.status = "已批准"
        record_human_trace(
            db,
            case_id=case.id,
            work_unit_id=output.work_unit_id,
            ai_output_id=output.id,
            action="批量接受",
            object_type="AI输出",
            object_id=output.id,
            ai_suggestion=output.content,
            human_revision=output.content,
            reason=payload.reason,
            tags=["AI复核", "批量确认"],
        )
    if pending:
        log_event(
            db,
            case.id,
            "analyses_confirmed_in_batch",
            "已批量接受当前版本法律分析",
            {"count": len(pending)},
        )
    reconcile_ai_case_workflow(db, case)
    db.commit()
    return [serialize_output(output, db) for output in current_outputs]


@app.post("/cases/{case_id}/analyses/deliver", response_model=schemas.AIOutputOut)
def deliver_analysis_and_report(
    case_id: int,
    payload: schemas.AnalysisDeliveryRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[
        str | None,
        Header(alias="Idempotency-Key"),
    ] = None,
):
    """Confirm the complete analysis set and form one reviewable opinion draft.

    The request is the lawyer's explicit batch-confirmation action. It does not
    publish the report as final: the resulting opinion remains pending review,
    preserving the human-control and version-audit boundary.
    """
    operation_id = payload.operation_id.strip()
    reason = payload.reason.strip()
    if not operation_id or not reason:
        raise HTTPException(status_code=422, detail="operation_id 和 reason 不能为空")
    if idempotency_key is not None and idempotency_key.strip() != operation_id:
        raise HTTPException(status_code=409, detail="Idempotency-Key 与 operation_id 不一致")

    try:
        case = lock_case(db, case_id)
        if case.workflow_mode != "ai_case":
            raise HTTPException(status_code=400, detail="该入口仅用于辅助分析案件")
        units = sync_analysis_units(db, case)
        current_outputs = current_analysis_outputs(db, case)
        outputs_by_unit = {output.work_unit_id: output for output in current_outputs}
        missing_issue_ids = [
            unit.parent_issue_id for unit in units if unit.id not in outputs_by_unit
        ]
        if missing_issue_ids:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "ANALYSIS_SET_INCOMPLETE",
                    "message": "仍有争点尚未形成分析草稿。",
                    "issue_ids": missing_issue_ids,
                },
            )
        outputs = [outputs_by_unit[unit.id] for unit in units]
        unreviewable_ids = [
            output.id
            for output in outputs
            if output.review_status not in {"待复核", "已接受", "已修改"}
        ]
        if unreviewable_ids:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "ANALYSIS_REVIEW_REQUIRED",
                    "message": "部分分析已驳回或等待补充材料，不能批量确认。",
                    "analysis_ids": unreviewable_ids,
                },
            )

        for output in outputs:
            unit = next(item for item in units if item.id == output.work_unit_id)
            if output.review_status == "待复核":
                output.review_status = "已接受"
                unit.status = "已批准"
                record_human_trace(
                    db,
                    case_id=case.id,
                    work_unit_id=output.work_unit_id,
                    ai_output_id=output.id,
                    action="批量接受并形成意见书",
                    object_type="AI输出",
                    object_id=output.id,
                    ai_suggestion=output.content,
                    human_revision=output.content,
                    reason=reason,
                    tags=["分析意见", "批量确认", "意见书形成"],
                )

        analysis_ids = sorted(output.id for output in outputs)
        publish_result = publish_analysis_version(
            db,
            case.id,
            analysis_ids=analysis_ids,
            reason=reason,
            source="analysis_delivery",
            operation_id=operation_id,
        )
        reconcile_ai_case_workflow(db, case)
        db.commit()

        if publish_result.replayed:
            existing_report = (
                db.query(models.AIOutput)
                .filter(
                    models.AIOutput.case_id == case.id,
                    models.AIOutput.output_type == "legal_report",
                    models.AIOutput.analysis_version == case.analysis_version,
                    models.AIOutput.fact_version == case.fact_version,
                    models.AIOutput.issue_version == case.issue_version,
                )
                .order_by(models.AIOutput.version.desc(), models.AIOutput.id.desc())
                .first()
            )
            if existing_report:
                return serialize_output(existing_report, db)

        report = generate_legal_report(db, case)
        log_event(
            db,
            case.id,
            "analysis_delivery_completed",
            "已确认完整分析集并形成法律意见书草稿",
            {
                "operation_id": operation_id,
                "analysis_ids": analysis_ids,
                "analysis_version": case.analysis_version,
                "report_id": report.id,
            },
        )
        db.commit()
        db.refresh(report)
        return serialize_output(report, db)
    except HTTPException:
        db.rollback()
        raise
    except (CaseNotFoundError, ConcurrentVersionUpdateError, ValueError) as error:
        db.rollback()
        status_code = 404 if isinstance(error, CaseNotFoundError) else 409
        raise HTTPException(status_code=status_code, detail=str(error)) from error
    except Exception:
        db.rollback()
        raise


@app.post("/work-units/{work_unit_id}/memory-candidate", response_model=schemas.MemoryOut)
def create_memory_candidate(work_unit_id: int, db: Session = Depends(get_db)):
    unit = db.query(models.WorkUnit).filter(models.WorkUnit.id == work_unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="未找到工作单元")
    case = require_case(db, unit.case_id)
    reconcile_ai_case_workflow(db, case)
    if case.workflow_mode == "ai_case" and unit.code.startswith("legal_analysis:"):
        current_output = latest_unit_output(db, unit, "legal_analysis")
        if not current_output:
            raise HTTPException(status_code=400, detail="请先运行当前争点的法律分析")
        require_current_analysis_output(db, case, current_output)
        if current_output.review_status not in {"已接受", "已修改"}:
            raise HTTPException(status_code=400, detail="请先批准当前版本法律分析，再生成候选知识")
    if unit.status != "已批准":
        raise HTTPException(status_code=400, detail="仅已批准的工作单元可以生成候选知识")
    existing = (
        db.query(models.LegalMemory)
        .filter(models.LegalMemory.source_work_unit_id == unit.id)
        .first()
    )
    if existing:
        return serialize_memory(existing)
    output = from_json(unit.output_json, {})
    memory = models.LegalMemory(
        title=f"{unit.title}：{case.title}",
        scenario=case.summary[:500] or f"{case.claimant} 与 {case.employer} 的劳动争议",
        legal_issue=unit.title,
        rule_summary=str(
            output.get("summary") or output.get("instruction") or "人工批准的工作单元结论"
        ),
        decision_pattern=json.dumps(output, ensure_ascii=False)[:1200],
        tags=join_tags(["候选知识", unit.title, "劳动仲裁"]),
        source_work_unit_id=unit.id,
        category="案件经验",
        status="候选",
    )
    db.add(memory)
    db.flush()
    record_human_trace(
        db,
        case_id=case.id,
        work_unit_id=unit.id,
        action="生成候选知识",
        object_type="LegalMemory",
        object_id=memory.id,
        ai_suggestion=unit.title,
        human_revision=memory.title,
        reason="已批准工作单元，可进入知识沉淀审核",
        tags=["Legal Memory", "候选"],
    )
    log_event(db, case.id, "memory_candidate_created", f"已生成候选 Legal Memory：{memory.title}")
    db.commit()
    db.refresh(memory)
    return serialize_memory(memory)


@app.post("/memory/{memory_id}/decision", response_model=schemas.MemoryOut)
def decide_memory(memory_id: int, payload: schemas.MemoryDecision, db: Session = Depends(get_db)):
    memory = db.query(models.LegalMemory).filter(models.LegalMemory.id == memory_id).first()
    if not memory:
        raise HTTPException(status_code=404, detail="未找到 Legal Memory")
    unit = (
        db.query(models.WorkUnit).filter(models.WorkUnit.id == memory.source_work_unit_id).first()
    )
    if payload.action == "批准沉淀":
        memory.status = "已沉淀"
    elif payload.action == "修改后沉淀":
        memory.status = "已沉淀"
        memory.title = payload.title or memory.title
        memory.rule_summary = payload.rule_summary or memory.rule_summary
        memory.decision_pattern = payload.decision_pattern or memory.decision_pattern
    elif payload.action == "忽略":
        memory.status = "已忽略"
    else:
        raise HTTPException(status_code=400, detail="不支持的知识沉淀操作")
    memory.category = payload.category or memory.category
    memory.review_reason = payload.reason
    if unit:
        record_human_trace(
            db,
            case_id=unit.case_id,
            work_unit_id=unit.id,
            action=payload.action,
            object_type="LegalMemory",
            object_id=memory.id,
            ai_suggestion=memory.title,
            human_revision=memory.status,
            reason=payload.reason,
            tags=["Legal Memory", payload.action],
        )
        log_event(db, unit.case_id, "memory_reviewed", f"Legal Memory 已{payload.action}")
    db.commit()
    db.refresh(memory)
    return serialize_memory(memory)


@app.patch("/cases/{case_id}/management", response_model=schemas.CaseOut)
def update_case_management(
    case_id: int, payload: schemas.CaseManagementUpdate, db: Session = Depends(get_db)
):
    case = require_case(db, case_id)
    changes = payload.model_dump(exclude_unset=True)
    raw_facts_changed = (
        "raw_facts" in changes
        and (changes["raw_facts"] or "").strip() != (case.raw_facts or "").strip()
    )
    case_type_changed = (
        "case_type" in changes
        and (changes["case_type"] or "").strip() != (case.case_type or "").strip()
    )
    for field, value in changes.items():
        setattr(case, field, value)
    if raw_facts_changed:
        source_text = (case.raw_facts or "").strip()
        document = (
            db.query(models.Document)
            .filter(
                models.Document.case_id == case.id,
                models.Document.storage_provider.in_(["case_raw_facts", "inline_text"]),
            )
            .order_by(models.Document.id.asc())
            .first()
        )
        if not document:
            document = models.Document(
                case_id=case.id,
                filename="案件原始事实.txt",
                original_filename="案件原始事实.txt",
                file_type="txt",
                mime_type="text/plain",
                storage_provider="case_raw_facts",
                parsed_json=to_json({"file_name": "案件原始事实.txt", "source": "case_raw_facts"}),
                processing_status="ready",
            )
            db.add(document)
        for redaction in document.redactions:
            if redaction.status not in {"superseded", "stale"}:
                redaction.status = "superseded"
                redaction.updated_at = utc_now()
        source_bytes = source_text.encode("utf-8")
        document.raw_text = source_text
        document.file_size = len(source_bytes)
        document.checksum = hashlib.sha256(source_bytes).hexdigest()
        document.processing_status = "ready" if source_text else "uploaded"
        document.extraction_error = "" if source_text else "案件原始事实已清空"
        document.updated_at = utc_now()
        db.flush()
        advance_material_version(
            db,
            case.id,
            reason="修改案件原始事实",
            source="case_raw_facts_updated",
        )
        if source_text:
            create_redaction_record(db, case, document, force=True)
        db.add(
            models.WorkflowEvent(
                case_id=case.id,
                event_type="case_raw_facts_updated",
                message="案件原始事实已更新，旧脱敏版本和下游结果已失效",
                payload_json=to_json({"document_id": document.id}),
            )
        )
    elif case_type_changed:
        LegalResearchService(db).mark_stale(case.id, "case_type_changed")
    db.commit()
    db.refresh(case)
    log_event(db, case_id, "case_management_updated", "案件管理信息已更新")
    return case


@app.get("/cases/{case_id}/work-records", response_model=list[schemas.WorkRecordOut])
def list_work_records(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return (
        db.query(models.CaseWorkRecord)
        .filter(models.CaseWorkRecord.case_id == case_id)
        .order_by(models.CaseWorkRecord.created_at.desc())
        .all()
    )


@app.post("/cases/{case_id}/work-records", response_model=schemas.WorkRecordOut)
def add_work_record(case_id: int, payload: schemas.WorkRecordCreate, db: Session = Depends(get_db)):
    require_case(db, case_id)
    record = models.CaseWorkRecord(case_id=case_id, **payload.model_dump())
    db.add(record)
    db.commit()
    db.refresh(record)
    log_event(db, case_id, "work_record_added", "已新增工作记录")
    return record


@app.get("/cases/{case_id}/todos", response_model=list[schemas.TodoOut])
def list_todos(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return (
        db.query(models.CaseTodo)
        .filter(models.CaseTodo.case_id == case_id)
        .order_by(models.CaseTodo.completed.asc(), models.CaseTodo.due_date.asc())
        .all()
    )


@app.post("/cases/{case_id}/todos", response_model=schemas.TodoOut)
def add_todo(case_id: int, payload: schemas.TodoCreate, db: Session = Depends(get_db)):
    require_case(db, case_id)
    todo = models.CaseTodo(case_id=case_id, **payload.model_dump())
    db.add(todo)
    db.commit()
    db.refresh(todo)
    log_event(db, case_id, "todo_added", f"已新增待办：{todo.title}")
    return todo


@app.patch("/todos/{todo_id}", response_model=schemas.TodoOut)
def update_todo(todo_id: int, payload: schemas.TodoUpdate, db: Session = Depends(get_db)):
    todo = db.query(models.CaseTodo).filter(models.CaseTodo.id == todo_id).first()
    if not todo:
        raise HTTPException(status_code=404, detail="未找到待办事项")
    require_case(db, todo.case_id)
    todo.completed = payload.completed
    db.commit()
    db.refresh(todo)
    message = f"已完成待办：{todo.title}" if todo.completed else f"已恢复待办：{todo.title}"
    log_event(db, todo.case_id, "todo_updated", message)
    return todo


@app.get("/cases/{case_id}/follow-ups", response_model=list[schemas.FollowUpOut])
def list_follow_ups(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return (
        db.query(models.CaseFollowUp)
        .filter(models.CaseFollowUp.case_id == case_id)
        .order_by(models.CaseFollowUp.created_at.desc())
        .all()
    )


@app.post("/cases/{case_id}/follow-ups", response_model=schemas.FollowUpOut)
def add_follow_up(case_id: int, payload: schemas.FollowUpCreate, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    follow_up = models.CaseFollowUp(case_id=case_id, **payload.model_dump())
    if payload.stage:
        case.stage = payload.stage
    if payload.next_action:
        case.next_action = payload.next_action
    if payload.follow_up_at:
        case.next_follow_up_at = payload.follow_up_at
    db.add(follow_up)
    db.commit()
    db.refresh(follow_up)
    log_event(db, case_id, "follow_up_added", "已记录案件跟进")
    return follow_up


@app.post("/cases/{case_id}/documents/upload", response_model=schemas.DocumentOut)
def upload_document(
    case_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    operation_id: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    reviewed_text: Annotated[str | None, Form(max_length=500000)] = None,
    source_sha256: Annotated[str | None, Form(pattern=r"^[a-f0-9]{64}$")] = None,
):
    require_case(db, case_id)
    if source_sha256 is not None and reviewed_text is None:
        raise HTTPException(422, "核对文字不能为空")
    if reviewed_text is not None:
        # Browser multipart fields use CRLF even when the textarea and OCR use LF.
        # Canonicalize line endings before comparison and downstream redaction.
        reviewed_text = reviewed_text.replace("\r\n", "\n").replace("\r", "\n")
        if not source_sha256:
            raise HTTPException(422, "归档核对文字时必须提供原件 SHA-256")
        prepared = prepare_upload(file)
        if prepared.checksum != source_sha256:
            prepared.close()
            raise HTTPException(409, "归档原件与识别原件不一致")
        document = persist_prepared_document(
            db, case_id, prepared, operation_id=operation_id, reviewed_text=reviewed_text
        )
    else:
        document = persist_upload(db, case_id, file, operation_id=operation_id)
    log_event(
        db,
        case_id,
        "document_uploaded",
        f"已持久保存材料：{document.original_filename}",
        {"document_id": document.id, "processing_status": document.processing_status},
    )
    record_human_trace(
        db,
        case_id=case_id,
        action="核对并归档 OCR 材料" if reviewed_text is not None else "补充材料",
        object_type="材料",
        object_id=document.id,
        ai_suggestion=from_json(document.parsed_json, {})
        .get("ocr_review", {})
        .get("original_recognized_text", "无 AI 原始建议"),
        human_revision=reviewed_text if reviewed_text is not None else document.original_filename,
        reason="人工核对文字并归档原件" if reviewed_text is not None else "人工上传案件材料",
        tags=["材料", "OCR", "核对"] if reviewed_text is not None else ["材料", "上传"],
    )
    db.commit()
    return serialize_document(document)


@app.get("/cases/{case_id}/documents", response_model=list[schemas.DocumentOut])
def list_documents(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    documents = db.query(models.Document).filter(models.Document.case_id == case_id).all()
    return [serialize_document(item) for item in documents]


def require_document(db: Session, document_id: int) -> models.Document:
    document = db.query(models.Document).filter(models.Document.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="未找到材料")
    require_case(db, document.case_id)
    return document


def document_storage(document: models.Document) -> StorageService:
    if (
        document.storage_provider in {"legacy_local", "inline_text", "case_raw_facts"}
        or not document.storage_key
    ):
        raise HTTPException(status_code=410, detail="旧材料或现场输入未保留可下载的原始文件")
    try:
        return get_storage_service(document.storage_provider)
    except StorageError as exc:
        raise HTTPException(status_code=503, detail="材料存储服务暂时不可用") from exc


@app.get("/documents/{document_id}/download-url")
def get_document_download_url(
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    document = require_document(db, document_id)
    storage = document_storage(document)
    try:
        if not storage.exists(document.storage_key):
            raise HTTPException(status_code=410, detail="原始文件已不可用")
        url = storage.create_presigned_download_url(document.storage_key, expires_in=300)
    except StorageError as exc:
        raise HTTPException(status_code=503, detail="暂时无法生成下载地址") from exc
    if not url:
        url = str(request.url_for("download_document", document_id=document.id))
    return {"url": url, "expires_in": 300}


@app.get("/documents/{document_id}/download", name="download_document")
def download_document(document_id: int, db: Session = Depends(get_db)):
    document = require_document(db, document_id)
    storage = document_storage(document)
    if document.storage_provider not in {"local", "vercel_blob", "blob"}:
        raise HTTPException(status_code=400, detail="对象存储文件请先获取短期下载地址")
    try:
        stream = storage.open_stream(document.storage_key)
    except StorageError as exc:
        raise HTTPException(status_code=410, detail="原始文件已不可用") from exc
    filename = quote(document.original_filename or document.filename)

    def stream_chunks():
        try:
            while chunk := stream.read(1024 * 1024):
                yield chunk
        finally:
            stream.close()

    return StreamingResponse(
        stream_chunks(),
        media_type=document.mime_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.delete("/cases/{case_id}/documents/{document_id}")
def delete_document(
    case_id: int,
    document_id: int,
    db: Session = Depends(get_db),
    operation_id: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    require_case(db, case_id)
    document = (
        db.query(models.Document)
        .filter(
            models.Document.id == document_id,
            models.Document.case_id == case_id,
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="未找到材料")
    filename = document.original_filename or document.filename
    derived = is_derived_document(document)
    storage = None
    backup_path: Path | None = None
    if document.storage_key and document.storage_provider not in {"legacy_local", "inline_text"}:
        storage = document_storage(document)
        try:
            backup_path = storage.download_to_temp(
                document.storage_key,
                suffix=f".{document.file_type}",
            )
            storage.delete(document.storage_key)
        except StorageError as exc:
            if backup_path:
                try:
                    with backup_path.open("rb") as source:
                        storage.put(document.storage_key, source, document.mime_type)
                except StorageError:
                    pass
                backup_path.unlink(missing_ok=True)
            raise HTTPException(status_code=503, detail="原始文件删除失败，材料记录未删除") from exc
    record_human_trace(
        db,
        case_id=case_id,
        action="删除材料",
        object_type="材料",
        object_id=document.id,
        ai_suggestion="无 AI 原始建议",
        human_revision=filename,
        reason="人工删除案件材料及其原始文件",
        tags=["材料", "删除"],
    )
    db.delete(document)
    try:
        db.flush()
        if not derived:
            advance_material_version(
                db,
                case_id,
                reason="删除案件材料",
                source="document_delete",
                operation_id=operation_id,
            )
        db.commit()
    except Exception:
        db.rollback()
        if storage and backup_path and document.storage_key:
            try:
                with backup_path.open("rb") as source:
                    storage.put(document.storage_key, source, document.mime_type)
            except StorageError:
                pass
        raise
    finally:
        if backup_path:
            backup_path.unlink(missing_ok=True)
    log_event(db, case_id, "document_deleted", f"已删除材料：{filename}")
    return {"ok": True}


@app.post("/cases/{case_id}/redactions/case-facts-source", response_model=schemas.DocumentOut)
def materialize_case_facts_for_redaction(case_id: int, db: Session = Depends(get_db)):
    """Expose legacy ``Case.raw_facts`` as an auditable, redaction-able material.

    AI-created cases already persist pasted facts as ``inline_text`` documents.
    This endpoint covers older and standard cases without overwriting their
    original Case field or inventing a second text-source model.
    """
    case = require_case(db, case_id)
    source_text = (case.raw_facts or "").strip()
    if not source_text:
        raise HTTPException(status_code=422, detail="案件尚无可纳入脱敏的原始事实文本")
    checksum = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
    document = (
        db.query(models.Document)
        .filter(
            models.Document.case_id == case.id,
            models.Document.storage_provider == "case_raw_facts",
        )
        .order_by(models.Document.id.desc())
        .first()
    )
    changed = document is None or document.raw_text != source_text
    if not changed:
        return serialize_document(document)

    if document is None:
        document = models.Document(
            case_id=case.id,
            filename="案件原始事实.txt",
            original_filename="案件原始事实.txt",
            file_type="txt",
            mime_type="text/plain",
            storage_provider="case_raw_facts",
            raw_text=source_text,
            file_size=len(source_text.encode("utf-8")),
            checksum=checksum,
            processing_status="ready",
            parsed_json=to_json({"file_name": "案件原始事实.txt", "source": "case_raw_facts"}),
            updated_at=utc_now(),
        )
        db.add(document)
    else:
        document.raw_text = source_text
        document.file_size = len(source_text.encode("utf-8"))
        document.checksum = checksum
        document.processing_status = "ready"
        document.extraction_error = ""
        document.updated_at = utc_now()
        for record in document.redactions:
            if record.status != "superseded":
                record.status = "superseded"
                record.updated_at = utc_now()
    try:
        db.flush()
        advance_material_version(
            db,
            case.id,
            reason="将案件原始事实纳入脱敏材料",
            source="case_raw_facts_materialized",
        )
        create_redaction_record(db, case, document, force=changed and bool(document.redactions))
        record_human_trace(
            db,
            case_id=case.id,
            action="纳入脱敏材料",
            object_type="案件原始事实",
            object_id=document.id,
            ai_suggestion="无 AI 原始建议",
            human_revision="已将案件原始事实作为独立材料副本纳入脱敏复核",
            reason="原始事实不会被脱敏副本覆盖",
            tags=["脱敏", "原始事实"],
        )
        db.add(
            models.WorkflowEvent(
                case_id=case.id,
                event_type="case_facts_materialized_for_redaction",
                message="案件原始事实已纳入脱敏材料",
                payload_json=to_json({"document_id": document.id}),
            )
        )
        db.commit()
        db.refresh(document)
    except Exception:
        db.rollback()
        raise
    return serialize_document(document)


@app.post("/cases/{case_id}/redactions/detect", response_model=schemas.RedactionRecordOut)
def detect_redaction(
    case_id: int,
    payload: schemas.RedactionDetectRequest,
    db: Session = Depends(get_db),
):
    case = require_case(db, case_id)
    document = (
        db.query(models.Document)
        .filter(
            models.Document.id == payload.document_id,
            models.Document.case_id == case_id,
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="未找到案件材料")
    previous_current = (
        db.query(models.RedactionRecord)
        .filter(
            models.RedactionRecord.case_id == case_id,
            models.RedactionRecord.document_id == document.id,
            models.RedactionRecord.status == "confirmed",
        )
        .order_by(models.RedactionRecord.version.desc(), models.RedactionRecord.id.desc())
        .first()
    )
    try:
        record = create_redaction_record(
            db,
            case,
            document,
            force=payload.force,
            detection_mode=payload.detection_mode,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.force and previous_current and previous_current.id != record.id:
        advance_material_version(
            db,
            case_id,
            reason="已确认脱敏版本重新进入检测，旧版本失效",
            source="redaction_redetect",
        )
    db.commit()
    db.refresh(record)
    log_event(
        db,
        case_id,
        "redaction_detected",
        "已生成材料脱敏检测版本",
        {
            "redaction_id": record.id,
            "document_id": document.id,
            "version": record.version,
            "item_count": len(record.items),
        },
    )
    db.commit()
    return serialize_redaction(record)


@app.get("/cases/{case_id}/redactions", response_model=list[schemas.RedactionRecordOut])
def list_redactions(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    records = (
        db.query(models.RedactionRecord)
        .filter(
            models.RedactionRecord.case_id == case_id,
        )
        .order_by(models.RedactionRecord.document_id.asc(), models.RedactionRecord.version.desc())
        .all()
    )
    return [serialize_redaction(record) for record in records]


@app.get("/redactions/{redaction_id}", response_model=schemas.RedactionRecordOut)
def get_redaction(redaction_id: int, db: Session = Depends(get_db)):
    return serialize_redaction(require_redaction(db, redaction_id))


def ensure_current_redaction(record: models.RedactionRecord) -> None:
    if record.status == "failed":
        raise HTTPException(
            status_code=409, detail=record.error_message or "脱敏识别失败，请重新检测"
        )
    if (
        record.status in {"stale", "superseded", "cancelled"}
        or document_text_checksum(record.document) != record.source_checksum
    ):
        raise HTTPException(status_code=409, detail="原始材料已变化，请重新检测并确认新的脱敏版本")
    if record.source_material_version != record.case.material_version:
        raise HTTPException(
            status_code=409, detail="案件材料版本已经变化，请基于当前材料重新检测脱敏"
        )


def add_redaction_trace(
    db: Session,
    record: models.RedactionRecord,
    *,
    action: str,
    reason: str,
    item_id: int | None = None,
) -> None:
    record_human_trace(
        db,
        case_id=record.case_id,
        action=action,
        object_type="脱敏版本" if item_id is None else "脱敏项",
        object_id=item_id or record.id,
        ai_suggestion="系统脱敏检测结果（敏感原文不写入决策记录）",
        human_revision=f"脱敏版本 v{record.version} 的规则与确认状态已更新",
        reason=reason,
        tags=["脱敏", action],
    )


REVIEWED_REDACTION_STATUSES = {"已确认", "已接受", "人工新增", "已保留", "已驳回"}


def unconfirmed_required_redaction_items(
    record: models.RedactionRecord,
) -> list[models.RedactionItem]:
    return [
        item
        for item in record.items
        if item.requires_confirmation and item.review_status not in REVIEWED_REDACTION_STATUSES
    ]


def invalidate_confirmed_redaction(
    db: Session,
    record: models.RedactionRecord,
    *,
    reason: str,
    source: str,
) -> None:
    """Make downstream material-derived outputs stale after a confirmed edit."""
    if record.status != "confirmed":
        return
    record.status = "draft"
    record.confirmed_at = None
    record.updated_at = utc_now()
    advance_material_version(
        db,
        record.case_id,
        reason=reason,
        source=source,
    )
    db.add(
        models.WorkflowEvent(
            case_id=record.case_id,
            event_type="redaction_invalidated",
            message="已确认脱敏版本发生变更，后续产物需要重新生成",
            payload_json=to_json(
                {"redaction_id": record.id, "version": record.version, "source": source}
            ),
        )
    )


@app.post("/redactions/{redaction_id}/items", response_model=schemas.RedactionRecordOut)
def add_redaction_item(
    redaction_id: int,
    payload: schemas.RedactionItemCreate,
    db: Session = Depends(get_db),
):
    record = require_redaction(db, redaction_id)
    ensure_current_redaction(record)
    record, _ = fork_confirmed_redaction(
        db,
        record,
        reason="从已确认版本新增敏感项",
        source="redaction_item_added",
    )
    service = RedactionService()
    try:
        candidate = service.manual_item(
            record.document.raw_text or "",
            start_offset=payload.start_offset,
            end_offset=payload.end_offset,
            entity_type=payload.entity_type,
            replacement=payload.replacement,
            action=payload.action,
            confidence=payload.confidence,
            rule_code=payload.rule_code,
            canonical_entity_id=payload.canonical_entity_id,
        )
        if candidate.action == "consistent_alias":
            aliases = case_subject_aliases(db, record.case_id)
            existing_alias = aliases.get(candidate.canonical_entity_id or "") or aliases.get(
                candidate.original_fingerprint
            )
            if existing_alias and payload.replacement and payload.replacement != existing_alias:
                raise ValueError("同一案件内相同实体必须使用既有占位符")
            if existing_alias:
                candidate = RedactionCandidate(
                    entity_type=candidate.entity_type,
                    start_offset=candidate.start_offset,
                    end_offset=candidate.end_offset,
                    replacement=existing_alias,
                    action=candidate.action,
                    confidence=candidate.confidence,
                    rule_code=candidate.rule_code,
                    original_fingerprint=candidate.original_fingerprint,
                    canonical_entity_id=candidate.canonical_entity_id,
                    risk_level=candidate.risk_level,
                    detection_method=candidate.detection_method,
                    requires_confirmation=candidate.requires_confirmation,
                )
            elif not payload.replacement:
                replacement = service.create_alias(candidate.entity_type, aliases.values())
                candidate = RedactionCandidate(
                    entity_type=candidate.entity_type,
                    start_offset=candidate.start_offset,
                    end_offset=candidate.end_offset,
                    replacement=replacement,
                    action=candidate.action,
                    confidence=candidate.confidence,
                    rule_code=candidate.rule_code,
                    original_fingerprint=candidate.original_fingerprint,
                    canonical_entity_id=candidate.canonical_entity_id,
                    risk_level=candidate.risk_level,
                    detection_method=candidate.detection_method,
                    requires_confirmation=candidate.requires_confirmation,
                )
        service.validate(
            record.document.raw_text or "", [*redaction_candidates(record.items), candidate]
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    item = models.RedactionItem(
        redaction_id=record.id,
        entity_type=candidate.entity_type,
        canonical_entity_id=candidate.canonical_entity_id,
        risk_level=candidate.risk_level,
        detection_method=candidate.detection_method,
        requires_confirmation=candidate.requires_confirmation,
        start_offset=candidate.start_offset,
        end_offset=candidate.end_offset,
        replacement=candidate.replacement,
        action=candidate.action,
        confidence=candidate.confidence,
        rule_code=candidate.rule_code,
        review_status=payload.review_status,
        original_fingerprint=candidate.original_fingerprint,
    )
    db.add(item)
    db.flush()
    refresh_redaction_preview(record)
    invalidate_confirmed_redaction(
        db,
        record,
        reason="已确认脱敏版本新增敏感项",
        source="redaction_item_added",
    )
    if record.status != "draft":
        record.status = "draft"
    add_redaction_trace(
        db, record, action="新增脱敏项", reason="人工新增或补充敏感项", item_id=item.id
    )
    db.commit()
    db.refresh(record)
    return serialize_redaction(record)


@app.patch("/redactions/{redaction_id}/items/{item_id}", response_model=schemas.RedactionRecordOut)
def update_redaction_item(
    redaction_id: int,
    item_id: int,
    payload: schemas.RedactionItemUpdate,
    db: Session = Depends(get_db),
):
    record = require_redaction(db, redaction_id)
    ensure_current_redaction(record)
    record, item_ids = fork_confirmed_redaction(
        db,
        record,
        reason="从已确认版本修改敏感项",
        source="redaction_item_updated",
    )
    current_item_id = item_ids.get(item_id, item_id)
    item = (
        db.query(models.RedactionItem)
        .filter(
            models.RedactionItem.id == current_item_id,
            models.RedactionItem.redaction_id == record.id,
        )
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="未找到脱敏项")
    changes = payload.model_dump(exclude_unset=True)
    target_type = changes.get("entity_type", item.entity_type)
    policy = entity_policy(target_type)
    if "entity_type" in changes:
        changes.update(
            risk_level=policy.risk_level,
            detection_method="USER",
            requires_confirmation=policy.requires_confirmation,
        )
    target_canonical = changes.get("canonical_entity_id", item.canonical_entity_id)
    aliases = case_subject_aliases(db, record.case_id)
    if target_canonical and "replacement" not in changes and aliases.get(target_canonical):
        changes["replacement"] = aliases[target_canonical]
    replacement = changes.get("replacement", item.replacement)
    if not replacement:
        replacement = RedactionService().create_alias(target_type, aliases.values())
        changes["replacement"] = replacement
    if replacement == (record.document.raw_text or "")[item.start_offset : item.end_offset]:
        raise HTTPException(status_code=422, detail="替换占位符不得与原文相同")
    for field, value in changes.items():
        setattr(item, field, value)
    revised_peer_records: list[models.RedactionRecord] = []
    if target_canonical and item.action == "consistent_alias":
        peer_items = (
            db.query(models.RedactionItem)
            .join(models.RedactionRecord)
            .filter(
                models.RedactionRecord.case_id == record.case_id,
                models.RedactionRecord.status.notin_(["superseded", "cancelled"]),
                models.RedactionRecord.source_material_version == record.case.material_version,
                models.RedactionItem.canonical_entity_id == target_canonical,
                models.RedactionItem.id != item.id,
            )
            .all()
        )
        peer_records = {peer.redaction for peer in peer_items if peer.redaction_id != record.id}
        for peer_record in peer_records:
            editable_peer, peer_item_ids = fork_confirmed_redaction(
                db,
                peer_record,
                reason="同一 canonical entity 的占位符被人工修改",
                source="redaction_canonical_alias_updated",
            )
            for peer in peer_items:
                if peer.redaction_id != peer_record.id:
                    continue
                editable_item_id = peer_item_ids.get(peer.id, peer.id)
                editable_item = db.get(models.RedactionItem, editable_item_id)
                if editable_item:
                    editable_item.replacement = replacement
            refresh_redaction_preview(editable_peer)
            revised_peer_records.append(editable_peer)
    try:
        RedactionService().validate(
            record.document.raw_text or "", redaction_candidates(record.items)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    refresh_redaction_preview(record)
    if revised_peer_records:
        current_material_version = record.case.material_version
        record.source_material_version = current_material_version
        for peer_record in revised_peer_records:
            peer_record.source_material_version = current_material_version
    invalidate_confirmed_redaction(
        db,
        record,
        reason="已确认脱敏版本修改敏感项",
        source="redaction_item_updated",
    )
    if record.status != "draft":
        record.status = "draft"
    add_redaction_trace(
        db, record, action="修改脱敏项", reason="人工复核后调整脱敏规则或保留状态", item_id=item.id
    )
    db.commit()
    db.refresh(record)
    return serialize_redaction(record)


@app.delete("/redactions/{redaction_id}/items/{item_id}", response_model=schemas.RedactionRecordOut)
def delete_redaction_item(redaction_id: int, item_id: int, db: Session = Depends(get_db)):
    record = require_redaction(db, redaction_id)
    ensure_current_redaction(record)
    record, item_ids = fork_confirmed_redaction(
        db,
        record,
        reason="从已确认版本删除敏感项",
        source="redaction_item_deleted",
    )
    current_item_id = item_ids.get(item_id, item_id)
    item = (
        db.query(models.RedactionItem)
        .filter(
            models.RedactionItem.id == current_item_id,
            models.RedactionItem.redaction_id == record.id,
        )
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="未找到脱敏项")
    record.items.remove(item)
    db.delete(item)
    db.flush()
    refresh_redaction_preview(record)
    invalidate_confirmed_redaction(
        db,
        record,
        reason="已确认脱敏版本删除敏感项",
        source="redaction_item_deleted",
    )
    if record.status != "draft":
        record.status = "draft"
    add_redaction_trace(
        db, record, action="删除脱敏项", reason="人工确认该识别项不需要脱敏", item_id=item_id
    )
    db.commit()
    db.refresh(record)
    return serialize_redaction(record)


@app.post(
    "/redactions/{redaction_id}/items/batch-accept", response_model=schemas.RedactionRecordOut
)
def batch_accept_redaction_items(
    redaction_id: int,
    payload: schemas.RedactionBatchAccept,
    db: Session = Depends(get_db),
):
    record = require_redaction(db, redaction_id)
    ensure_current_redaction(record)
    record, _ = fork_confirmed_redaction(
        db,
        record,
        reason="从已确认版本批量调整敏感项",
        source="redaction_items_batch_updated",
    )
    accepted = 0
    for item in record.items:
        if item.rule_code != "manual" and item.confidence >= 0.85 and item.action != "keep":
            item.review_status = payload.review_status
            accepted += 1
    refresh_redaction_preview(record)
    invalidate_confirmed_redaction(
        db,
        record,
        reason="已确认脱敏版本批量调整敏感项",
        source="redaction_items_batch_updated",
    )
    if record.status != "draft":
        record.status = "draft"
    add_redaction_trace(
        db, record, action="批量接受脱敏项", reason=f"人工批量接受 {accepted} 条高置信度规则"
    )
    db.commit()
    db.refresh(record)
    return serialize_redaction(record)


def confirm_redaction_record(
    db: Session,
    record: models.RedactionRecord,
    *,
    use_original: bool = False,
    operation_id: str | None = None,
) -> dict:
    """Confirm one current redaction revision in a single transaction."""
    if record.status == "confirmed":
        return serialize_redaction(record)
    try:
        if use_original:
            raise HTTPException(
                status_code=409,
                detail="MVP2 仅允许已确认脱敏文本进入外部模型，不能确认原文分析",
            )
        pending_items = unconfirmed_required_redaction_items(record)
        if pending_items:
            labels = "、".join(sorted({item.entity_type for item in pending_items}))
            raise HTTPException(
                status_code=422, detail=f"请先明确处理所有需要人工确认的敏感项：{labels}"
            )
        source_text = record.document.raw_text or ""
        for item in record.items:
            if not 0 <= item.start_offset < item.end_offset <= len(source_text):
                raise HTTPException(status_code=422, detail="敏感项位置超出原文范围")
        refresh_redaction_preview(record)
        record.analysis_mode = "redacted"
        record.status = "confirmed"
        action = "确认脱敏版本"
        reason = "人工确认当前脱敏副本可作为后续外部 AI 输入"
        record.confirmed_at = utc_now()
        add_redaction_trace(db, record, action=action, reason=reason)
        db.flush()
        version_result = advance_material_version(
            db,
            record.case_id,
            reason=reason,
            source="redaction_confirm",
            operation_id=operation_id,
        )
        record.source_material_version = version_result.new_version
        # Repair both current and historical prerequisite failures now that the
        # newly advanced material version has a confirmed safe model input.
        recover_fact_unit_after_redaction(db, db.get(models.Case, record.case_id))
        db.add(
            models.WorkflowEvent(
                case_id=record.case_id,
                event_type="redaction_confirmed",
                message="已确认材料脱敏版本",
                payload_json=to_json(
                    {
                        "redaction_id": record.id,
                        "version": record.version,
                        "analysis_mode": record.analysis_mode,
                    }
                ),
            )
        )
        db.commit()
        db.refresh(record)
    except Exception:
        db.rollback()
        raise
    return serialize_redaction(record)


@app.post("/redactions/{redaction_id}/confirm", response_model=schemas.RedactionRecordOut)
def confirm_redaction(
    redaction_id: int,
    payload: schemas.RedactionConfirm,
    db: Session = Depends(get_db),
    operation_id: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    record = require_redaction(db, redaction_id)
    ensure_current_redaction(record)
    return confirm_redaction_record(
        db,
        record,
        use_original=payload.use_original,
        operation_id=operation_id,
    )


@app.post("/redactions/{redaction_id}/quick-apply", response_model=schemas.RedactionRecordOut)
def quick_apply_redaction(
    redaction_id: int,
    db: Session = Depends(get_db),
    operation_id: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    """Accept the current generated substitutions and confirm their revision."""
    record = require_redaction(db, redaction_id)
    ensure_current_redaction(record)
    if record.status == "confirmed":
        return serialize_redaction(record)
    accepted = 0
    preserved = 0
    try:
        for item in record.items:
            if item.review_status in REVIEWED_REDACTION_STATUSES:
                continue
            if item.action == "keep":
                item.review_status = "已保留"
                preserved += 1
            else:
                item.review_status = "已接受"
                accepted += 1
        add_redaction_trace(
            db,
            record,
            action="一键采用脱敏版本",
            reason=f"人工一键采用当前 AI 脱敏建议：接受 {accepted} 项，保留 {preserved} 项",
        )
        return confirm_redaction_record(db, record, operation_id=operation_id)
    except Exception:
        db.rollback()
        raise


@app.post("/redactions/{redaction_id}/cancel", response_model=schemas.RedactionRecordOut)
def cancel_redaction(redaction_id: int, db: Session = Depends(get_db)):
    record = require_redaction(db, redaction_id)
    ensure_current_redaction(record)
    was_confirmed = record.status == "confirmed"
    record.status = "cancelled"
    record.confirmed_at = None
    record.updated_at = utc_now()
    add_redaction_trace(
        db,
        record,
        action="取消脱敏版本",
        reason="人工取消当前脱敏版本，不允许其继续作为外部模型输入",
    )
    try:
        if was_confirmed:
            advance_material_version(
                db,
                record.case_id,
                reason="已取消确认的脱敏版本",
                source="redaction_cancelled",
            )
        db.add(
            models.WorkflowEvent(
                case_id=record.case_id,
                event_type="redaction_cancelled",
                message="已取消脱敏版本",
                payload_json=to_json({"redaction_id": record.id, "version": record.version}),
            )
        )
        db.commit()
        db.refresh(record)
    except Exception:
        db.rollback()
        raise
    return serialize_redaction(record)


@app.post("/redactions/{redaction_id}/retry", response_model=schemas.RedactionRecordOut)
def retry_redaction(redaction_id: int, db: Session = Depends(get_db)):
    record = require_redaction(db, redaction_id)
    was_confirmed = record.status == "confirmed"
    record.status = "superseded"
    db.flush()
    try:
        next_record = create_redaction_record(db, record.case, record.document, force=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    add_redaction_trace(
        db, next_record, action="重新检测脱敏", reason="人工要求基于当前原文重新执行敏感项检测"
    )
    if was_confirmed:
        advance_material_version(
            db,
            record.case_id,
            reason="已确认脱敏版本重新检测，旧版本失效",
            source="redaction_retry",
        )
    db.commit()
    db.refresh(next_record)
    return serialize_redaction(next_record)


@app.post("/cases/{case_id}/workflow/run-evidence", response_model=list[schemas.EvidenceOut])
def run_evidence(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    documents = db.query(models.Document).filter(models.Document.case_id == case_id).all()
    documents = source_documents(documents)
    db.query(models.Evidence).filter(models.Evidence.case_id == case_id).delete()
    # Run the Evidence Analysis Skill (LLM-backed, versioned, audited).
    generated = generate_evidences_with_llm(db, case, documents)
    for item in generated:
        db.add(models.Evidence(case_id=case_id, **item))
    case.status = "evidence_ready"
    db.commit()
    evidences = db.query(models.Evidence).filter(models.Evidence.case_id == case_id).all()
    log_event(
        db,
        case_id,
        "evidence_generated",
        "证据表已生成",
        {"count": len(evidences), "skill": "evidence_analysis_skill_v1"},
    )
    return evidences


@app.get("/cases/{case_id}/evidences", response_model=list[schemas.EvidenceOut])
def get_evidences(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return db.query(models.Evidence).filter(models.Evidence.case_id == case_id).all()


@app.patch("/evidences/{evidence_id}", response_model=schemas.EvidenceOut)
def update_evidence(
    evidence_id: int, payload: schemas.EvidenceUpdate, db: Session = Depends(get_db)
):
    evidence = db.query(models.Evidence).filter(models.Evidence.id == evidence_id).first()
    if not evidence:
        raise HTTPException(status_code=404, detail="未找到证据记录")
    for key, val in payload.model_dump(exclude_unset=True).items():
        setattr(evidence, key, val)
    db.commit()
    db.refresh(evidence)
    log_event(
        db, evidence.case_id, "evidence_updated", "律师更新证据信息", {"evidence_id": evidence.id}
    )
    return evidence


@app.get("/cases/{case_id}/evidence-proof-chain", response_model=list[dict])
def get_evidence_proof_chain(case_id: int, db: Session = Depends(get_db)):
    """Build the three-layer chain: Evidence → Facts → Issues."""
    require_case(db, case_id)
    facts = (
        db.query(models.CaseFact)
        .filter(models.CaseFact.case_id == case_id, models.CaseFact.status == "已确认")
        .all()
    )
    evidences = db.query(models.Evidence).filter(models.Evidence.case_id == case_id).all()
    issues = (
        db.query(models.CaseIssue)
        .filter(models.CaseIssue.case_id == case_id, models.CaseIssue.status == "人工确认")
        .all()
    )

    def _evidence_matches(
        name: str, fact_to_prove: str, fact_text: str, fact_keywords: set[str]
    ) -> bool:
        # Direct containment either way.
        if name and name in fact_text:
            return True
        if fact_to_prove and fact_to_prove in fact_text:
            return True
        # Keyword overlap: any slice of evidence text (>=2 han chars) present in fact.
        ev_terms = {term for term in (name + fact_to_prove).split("，") if len(term) >= 2}
        if fact_keywords & ev_terms:
            return True
        # fall back to any 2+ char substring shared between fact and evidence labels
        return any(kw in name + fact_to_prove for kw in fact_keywords)

    chain = []
    for fact in facts:
        fact_text = fact.human_fact or fact.ai_fact
        fact_keywords = {
            t for t in fact_text.replace("，", " ").replace("。", " ").split() if len(t) >= 2
        }
        supporting = []
        for ev in evidences:
            ev_text = f"{ev.name} {ev.fact_to_prove} {ev.notes or ''}"
            if _evidence_matches(ev.name, ev.fact_to_prove, fact_text, fact_keywords) or any(
                kw in ev_text for kw in fact_keywords
            ):
                supporting.append(
                    {
                        "evidence_id": ev.id,
                        "evidence_name": ev.name,
                        "strength": ev.strength,
                        "fact_to_prove": ev.fact_to_prove,
                    }
                )
        linked = []
        for issue in issues:
            related = issue.related_facts or []
            if fact_text in related or fact.category in issue.title:
                linked.append({"issue_id": issue.id, "issue_title": issue.title})
        chain.append(
            {
                "fact_id": fact.id,
                "fact_category": fact.category,
                "fact_text": fact_text,
                "supporting_evidence": supporting,
                "evidence_count": len(supporting),
                "strong_evidence_count": sum(1 for e in supporting if e["strength"] == "high"),
                "linked_issues": linked,
            }
        )
    return chain


@app.get("/cases/{case_id}/evidence-gaps", response_model=list[dict])
def get_evidence_gaps(case_id: int, db: Session = Depends(get_db)):
    """Analyze evidence gaps by confirmed issue."""
    require_case(db, case_id)
    issues = (
        db.query(models.CaseIssue)
        .filter(models.CaseIssue.case_id == case_id, models.CaseIssue.status == "人工确认")
        .all()
    )
    evidences = db.query(models.Evidence).filter(models.Evidence.case_id == case_id).all()
    gaps = []
    for issue in issues:
        issue_text = f"{issue.title} {issue.description or ''} {issue.analysis_hint or ''}"
        relevant = [
            e
            for e in evidences
            if any(kw in e.name + e.fact_to_prove for kw in issue.title.split("对")[-1].split())
        ]
        if not relevant:
            relevant = evidences
        strong = sum(1 for e in relevant if e.strength == "high")
        medium = sum(1 for e in relevant if e.strength == "medium")
        weak = [e.name for e in relevant if e.strength in ("weak", "low")]
        missing = []
        if "合同" in issue_text and not any("合同" in e.name for e in evidences):
            missing.append("书面合同原件")
        if ("解除" in issue_text or "通知" in issue_text) and not any(
            "解除" in e.name or "通知" in e.name for e in evidences
        ):
            missing.append("解除通知或沟通记录")
        if "工资" in issue_text and not any(
            "工资" in e.name or "流水" in e.name for e in evidences
        ):
            missing.append("工资发放记录")
        if ("赔偿" in issue_text or "损失" in issue_text) and not any(
            "损失" in e.name or "金额" in e.name for e in evidences
        ):
            missing.append("损失计算依据")
        suggestion = ""
        if missing:
            suggestion = f"建议补充：{'、'.join(missing[:3])}"
        elif weak:
            suggestion = f"当前证据较弱：{'、'.join(weak[:2])}，建议补强"
        elif strong >= 2:
            suggestion = "当前证据链基本完整"
        else:
            suggestion = "建议继续收集相关证据材料"
        gaps.append(
            {
                "issue_id": issue.id,
                "issue_title": issue.title,
                "relevant_evidence_count": len(relevant),
                "strong_count": strong,
                "medium_count": medium,
                "weak_evidence": weak[:3],
                "missing_evidence": missing[:3],
                "suggestion": suggestion,
            }
        )
    return gaps


@app.get("/cases/{case_id}/stage", response_model=dict)
def get_case_stage(case_id: int, db: Session = Depends(get_db)):
    """Return actionable workflow stage for the CaseStatusBar contract."""
    from .services.workflow.constants import WORKFLOW_STEP_ORDER

    case = require_case(db, case_id)
    ws = compute_workflow_state(db, case)

    step_labels = {
        "case_input": "案件输入",
        "materials": "材料与脱敏",
        "fact_review": "事实确认",
        "issue_review": "争点确认",
        "legal_analysis": "法律分析",
        "report": "报告生成",
    }
    current = ws.current_step
    completed = list(ws.completed_steps)
    order = list(WORKFLOW_STEP_ORDER)
    # remaining steps after current
    rem = order[order.index(current) :] if current in order else [current]
    progress = round(len(completed) / max(len(order), 1) * 100) if order else 0

    next_steps = []
    if ws.next_action:
        next_steps.append({"action": ws.next_action.code, "label": ws.next_action.label})
    blocker_list = [
        {
            "code": b.code.value if hasattr(b.code, "value") else str(b.code),
            "message": b.message,
            "severity": b.severity.value if hasattr(b.severity, "value") else str(b.severity),
        }
        for b in ws.blockers
    ]

    return {
        "case_id": case.id,
        "stage": current,
        "stage_label": step_labels.get(current, current),
        "progress_percent": progress,
        "progress_detail": {
            "current_stage": step_labels.get(current, current),
            "completed_stages": len(completed),
            "total_stages": len(order),
            "remaining_stages": [step_labels.get(s, s) for s in rem],
        },
        "blockers": blocker_list,
        "next_steps": next_steps,
    }


@app.post("/cases/{case_id}/workflow/run-analysis", response_model=schemas.AIOutputOut)
def run_analysis(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    require_legacy_labor_template(case)
    evidences = db.query(models.Evidence).filter(models.Evidence.case_id == case_id).all()
    result = generate_analysis(case, evidences)
    output = models.AIOutput(
        case_id=case_id,
        output_type="analysis",
        title=result["title"],
        content=result["content"],
        meta_json=to_json({"rules": result["rules"]}),
    )
    case.status = "analysis_ready"
    db.add(output)
    db.commit()
    db.refresh(output)
    log_event(db, case_id, "analysis_generated", "AI 法律分析已生成")
    return serialize_output(output, db)


@app.post("/cases/{case_id}/workflow/run-draft", response_model=schemas.AIOutputOut)
def run_draft(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    require_legacy_labor_template(case)
    evidences = db.query(models.Evidence).filter(models.Evidence.case_id == case_id).all()
    analysis = (
        db.query(models.AIOutput)
        .filter(
            models.AIOutput.case_id == case_id,
            models.AIOutput.output_type == "analysis",
        )
        .order_by(models.AIOutput.created_at.desc())
        .first()
    )
    result = generate_draft(case, analysis.content if analysis else None, evidences)
    output = models.AIOutput(
        case_id=case_id,
        output_type="draft",
        title=result["title"],
        content=result["content"],
    )
    case.status = "draft_ready"
    db.add(output)
    db.commit()
    db.refresh(output)
    log_event(db, case_id, "draft_generated", "劳动仲裁申请书初稿已生成")
    return serialize_output(output, db)


@app.post("/cases/{case_id}/workflow/run-risk", response_model=schemas.AIOutputOut)
def run_risk(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    require_legacy_labor_template(case)
    evidences = db.query(models.Evidence).filter(models.Evidence.case_id == case_id).all()
    result = generate_risk(case, evidences)
    output = models.AIOutput(
        case_id=case_id,
        output_type="risk",
        title=result["title"],
        content=result["content"],
    )
    db.add(output)
    db.commit()
    db.refresh(output)
    log_event(db, case_id, "risk_generated", "风险提示已生成")
    return serialize_output(output, db)


@app.post("/cases/{case_id}/workflow/run-demo")
def run_demo(case_id: int, db: Session = Depends(get_db)):
    require_legacy_labor_template(require_case(db, case_id))
    run_evidence(case_id, db)
    analysis = run_analysis(case_id, db)
    draft = run_draft(case_id, db)
    risk = run_risk(case_id, db)
    return {"message": "演示工作流已完成", "analysis": analysis, "draft": draft, "risk": risk}


@app.post("/cases/{case_id}/traces", response_model=schemas.TraceOut)
def add_trace(case_id: int, payload: schemas.TraceCreate, db: Session = Depends(get_db)):
    require_case(db, case_id)
    trace = create_trace(
        db,
        case_id=case_id,
        ai_output_id=payload.ai_output_id,
        ai_suggestion=payload.ai_suggestion,
        human_revision=payload.human_revision,
        revision_reason=payload.revision_reason,
        tags=payload.tags,
    )
    log_event(
        db, case_id, "decision_trace_created", "已记录人工修改与决策原因", {"trace_id": trace.id}
    )
    return serialize_trace(trace)


@app.get("/cases/{case_id}/traces", response_model=list[schemas.TraceOut])
def list_traces(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    traces = (
        db.query(models.DecisionTrace)
        .filter(models.DecisionTrace.case_id == case_id)
        .order_by(models.DecisionTrace.created_at.desc())
        .all()
    )
    return [serialize_trace(item) for item in traces]


@app.post("/memory/from-trace/{trace_id}", response_model=schemas.MemoryOut)
def create_memory_from_trace(trace_id: int, db: Session = Depends(get_db)):
    trace = db.query(models.DecisionTrace).filter(models.DecisionTrace.id == trace_id).first()
    if not trace:
        raise HTTPException(status_code=404, detail="未找到决策留痕记录")
    case = require_case(db, trace.case_id)
    payload = memory_from_trace(trace, case)
    memory = models.LegalMemory(source_trace_id=trace.id, **payload)
    db.add(memory)
    db.commit()
    db.refresh(memory)
    log_event(db, case.id, "memory_created", "已从决策留痕沉淀法律知识", {"memory_id": memory.id})
    return serialize_memory(memory)


@app.get("/memory", response_model=list[schemas.MemoryOut])
def list_memory(db: Session = Depends(get_db)):
    memories = (
        db.query(models.LegalMemory)
        .filter(models.LegalMemory.status == "已沉淀")
        .order_by(models.LegalMemory.created_at.desc())
        .all()
    )
    return [serialize_memory(item) for item in memories]


@app.get("/cases/{case_id}/memory-recommendations")
def memory_recommendations(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    memories = db.query(models.LegalMemory).filter(models.LegalMemory.status == "已沉淀").all()
    return recommend_memories(case, memories)


def validate_legal_research_operation(operation_id: str, idempotency_key: str | None) -> str:
    normalized = operation_id.strip()
    if not normalized:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "LEGAL_RESEARCH_OPERATION_ID_REQUIRED",
                "message": "operation_id 不能为空",
            },
        )
    if idempotency_key is not None and idempotency_key.strip() != normalized:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LEGAL_RESEARCH_IDEMPOTENCY_CONFLICT",
                "message": "Idempotency-Key 与 operation_id 不一致",
            },
        )
    return normalized


def raise_legal_research_http(error: LegalResearchError) -> None:
    raise HTTPException(status_code=error.status_code, detail=error.as_detail()) from error


@app.post(
    "/cases/{case_id}/legal-research/generate-queries", response_model=schemas.LegalResearchRunOut
)
def generate_legal_research_queries(
    case_id: int,
    payload: schemas.LegalResearchGenerateRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = validate_legal_research_operation(payload.operation_id, idempotency_key)
    try:
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        run = service.generate_queries(
            case,
            effective_at=payload.effective_at,
            reason=payload.reason,
            operation_id=operation_id,
        )
        db.commit()
        return service.serialize_run(run)
    except LegalResearchError as error:
        db.rollback()
        raise_legal_research_http(error)


@app.post(
    "/cases/{case_id}/legal-research/prepare-draft", response_model=schemas.LegalResearchRunOut
)
def prepare_legal_research_draft(
    case_id: int,
    payload: schemas.LegalResearchPrepareDraftRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = validate_legal_research_operation(payload.operation_id, idempotency_key)
    try:
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        run = service.prepare_recommendation_draft(
            case,
            reason=payload.reason,
            operation_id=operation_id,
            force=payload.force,
        )
        db.commit()
        return service.serialize_run(run)
    except LegalResearchError as error:
        db.commit()
        raise_legal_research_http(error)
    except Exception as error:
        db.rollback()
        logger.exception("Unexpected legal research draft failure for case %s", case_id)
        raise HTTPException(
            status_code=502,
            detail={
                "code": "LEGAL_RESEARCH_PREPARATION_FAILED",
                "message": "法律依据准备失败，后端未创建研究任务。请稍后重试或联系管理员查看服务日志。",
            },
        ) from error


@app.get("/cases/{case_id}/legal-research", response_model=schemas.LegalResearchWorkspaceOut)
def get_legal_research_workspace(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    return LegalResearchService(db).get_workspace(case)


@app.patch(
    "/cases/{case_id}/legal-research/support-plans/{plan_id}",
    response_model=schemas.LegalSupportPlanOut,
)
def review_legal_support_plan(
    case_id: int,
    plan_id: int,
    payload: schemas.LegalSupportPlanReviewRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = validate_legal_research_operation(payload.operation_id, idempotency_key)
    try:
        case = require_case(db, case_id)
        plan = LegalResearchService(db).review_support_plan(
            case,
            plan_id,
            support_requirement=payload.support_requirement,
            reason=payload.reason,
            slots=[item.model_dump() for item in payload.slots]
            if payload.slots is not None
            else None,
            review_reason=payload.review_reason,
            reviewer=payload.reviewer,
            operation_id=operation_id,
        )
        db.commit()
        return LegalResearchService(db).serialize_support_plan(plan)
    except LegalResearchError as error:
        db.rollback()
        raise_legal_research_http(error)


@app.patch(
    "/cases/{case_id}/legal-research/queries/{query_id}", response_model=schemas.LegalSearchQueryOut
)
def revise_legal_research_query(
    case_id: int,
    query_id: int,
    payload: schemas.LegalResearchQueryUpdate,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = validate_legal_research_operation(payload.operation_id, idempotency_key)
    try:
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        changes = payload.model_dump(exclude={"operation_id", "reason"}, exclude_unset=True)
        query = service.revise_query(
            case, query_id, changes=changes, reason=payload.reason, operation_id=operation_id
        )
        db.commit()
        return service.serialize_query(query)
    except LegalResearchError as error:
        db.rollback()
        raise_legal_research_http(error)


@app.post(
    "/cases/{case_id}/legal-research/queries/{query_id}/confirm",
    response_model=schemas.LegalSearchQueryOut,
)
def confirm_legal_research_query(
    case_id: int,
    query_id: int,
    payload: schemas.LegalResearchOperationRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = validate_legal_research_operation(payload.operation_id, idempotency_key)
    try:
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        query = service.confirm_query(
            case, query_id, reason=payload.reason, operation_id=operation_id
        )
        db.commit()
        return service.serialize_query(query)
    except LegalResearchError as error:
        db.rollback()
        raise_legal_research_http(error)


@app.post(
    "/cases/{case_id}/legal-research/queries/{query_id}/run",
    response_model=schemas.LegalSearchQueryOut,
)
def run_legal_research_query(
    case_id: int,
    query_id: int,
    payload: schemas.LegalResearchOperationRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    del payload.reason
    operation_id = validate_legal_research_operation(payload.operation_id, idempotency_key)
    try:
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        query = service.run_query(case, query_id, operation_id=operation_id)
        db.commit()
        return service.serialize_query(query)
    except LegalResearchError as error:
        db.commit()
        raise_legal_research_http(error)


@app.post(
    "/cases/{case_id}/case-retrieval/recommend-cases",
    response_model=schemas.CaseSearchQueryDetailOut,
)
def recommend_case_retrieval_results(
    case_id: int,
    payload: schemas.CaseRetrievalRankRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    """Rank only cases returned by the current query; never create a case."""
    operation_id = validate_legal_research_operation(payload.operation_id, idempotency_key)
    try:
        case = require_case(db, case_id)
        service = CaseRetrievalService(db)
        query = service.rank_query_cases(case, payload.query_id, operation_id=operation_id)
        db.commit()
        return service.serialize_query(query)
    except CaseRetrievalError as error:
        db.rollback()
        raise HTTPException(
            status_code=error.status_code,
            detail={"code": error.code, "message": str(error), "details": error.details},
        ) from error


@app.post(
    "/cases/{case_id}/legal-research/recommend-sources", response_model=schemas.LegalSearchQueryOut
)
def recommend_legal_sources(
    case_id: int,
    payload: schemas.LegalResearchRankRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    """Rank only citations produced by the current query; never create law."""
    operation_id = validate_legal_research_operation(payload.operation_id, idempotency_key)
    try:
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        query = service.rank_query_sources(case, payload.query_id, operation_id=operation_id)
        db.commit()
        return service.serialize_query(query)
    except LegalResearchError as error:
        db.rollback()
        raise_legal_research_http(error)


@app.get("/cases/{case_id}/legal-research/sources", response_model=list[schemas.LegalSourceOut])
def list_legal_research_sources(
    case_id: int,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    db: Session = Depends(get_db),
):
    require_case(db, case_id)
    service = LegalResearchService(db)
    return [
        service.serialize_source(source)
        for source in service.list_sources(case_id, offset=offset, limit=limit)
    ]


@app.patch(
    "/cases/{case_id}/legal-research/citations/{citation_id}",
    response_model=schemas.IssueLegalCitationOut,
)
def decide_legal_research_citation(
    case_id: int,
    citation_id: int,
    payload: schemas.LegalResearchCitationDecision,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = validate_legal_research_operation(payload.operation_id, idempotency_key)
    try:
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        citation = service.select_citation(
            case,
            citation_id,
            selection_status=payload.selection_status,
            reason=payload.reason,
            selected_excerpt=payload.selected_excerpt,
            acknowledge_warning=payload.acknowledge_warning,
            operation_id=operation_id,
        )
        db.commit()
        return service.serialize_citation(citation)
    except LegalResearchError as error:
        db.rollback()
        raise_legal_research_http(error)


@app.post(
    "/cases/{case_id}/legal-research/sources/{source_id}/revalidate",
    response_model=schemas.LegalSourceOut,
)
def revalidate_legal_research_source(
    case_id: int,
    source_id: int,
    payload: schemas.LegalResearchOperationRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    del payload.reason
    operation_id = validate_legal_research_operation(payload.operation_id, idempotency_key)
    try:
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        source = service.revalidate_source(case, source_id, operation_id=operation_id)
        db.commit()
        return service.serialize_source(source)
    except LegalResearchError as error:
        db.rollback()
        raise_legal_research_http(error)


@app.post("/cases/{case_id}/legal-research/publish", response_model=schemas.LegalResearchPublishOut)
def publish_legal_research(
    case_id: int,
    payload: schemas.LegalResearchPublishRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = validate_legal_research_operation(payload.operation_id, idempotency_key)
    try:
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        run, replayed = service.publish_run(
            case, payload.run_id, reason=payload.reason, operation_id=operation_id
        )
        db.commit()
        return schemas.LegalResearchPublishOut(
            case_id=case.id,
            run_id=run.id,
            published_version=run.published_version or 0,
            research_digest=run.query_set_digest or "",
            replayed=replayed,
        )
    except LegalResearchError as error:
        db.rollback()
        raise_legal_research_http(error)


@app.post(
    "/cases/{case_id}/legal-research/confirm-draft", response_model=schemas.LegalResearchPublishOut
)
def confirm_legal_research_draft(
    case_id: int,
    payload: schemas.LegalResearchConfirmDraftRequest,
    db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    operation_id = validate_legal_research_operation(payload.operation_id, idempotency_key)
    try:
        case = require_case(db, case_id)
        service = LegalResearchService(db)
        run, replayed = service.confirm_recommendation_draft(
            case,
            payload.run_id,
            adopted_citation_ids=payload.adopted_citation_ids,
            acknowledge_warning_citation_ids=payload.acknowledge_warning_citation_ids,
            reason=payload.reason,
            operation_id=operation_id,
        )
        db.commit()
        return schemas.LegalResearchPublishOut(
            case_id=case.id,
            run_id=run.id,
            published_version=run.published_version or 0,
            research_digest=run.query_set_digest or "",
            replayed=replayed,
        )
    except LegalResearchError as error:
        db.rollback()
        raise_legal_research_http(error)


@app.get("/cases/{case_id}/workflow/events", response_model=list[schemas.WorkflowEventOut])
def workflow_events(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    events = (
        db.query(models.WorkflowEvent)
        .filter(models.WorkflowEvent.case_id == case_id)
        .order_by(models.WorkflowEvent.created_at.asc())
        .all()
    )
    return [
        {
            "id": item.id,
            "event_type": item.event_type,
            "message": item.message,
            "payload_json": from_json(item.payload_json, {}),
            "created_at": item.created_at,
        }
        for item in events
    ]


@app.get(
    "/cases/{case_id}/version-history",
    response_model=schemas.VersionHistoryPage,
)
def version_history(
    case_id: int,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    db: Session = Depends(get_db),
):
    with db.no_autoflush:
        case = require_case(db, case_id)
        return get_version_history(db, case, page=page, page_size=page_size)


@app.get(
    "/cases/{case_id}/reasoning-trace",
    response_model=schemas.ReasoningTracePage,
)
def reasoning_trace(
    case_id: int,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    db: Session = Depends(get_db),
):
    with db.no_autoflush:
        case = require_case(db, case_id)
        return get_reasoning_trace(db, case, page=page, page_size=page_size)
