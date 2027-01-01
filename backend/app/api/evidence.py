from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import models, schemas
from ..clock import utc_now
from ..database import get_db
from ..services.evidence_advice import AdviceRequest, AdviceResponse, GatewayAdviceProvider, advise
from ..services.evidence_cards import edition, verified_base
from ..services.local_vision import VisionError
from ..utils import from_json, to_json

router = APIRouter(tags=["evidence"])


# Target types that may only reference a *confirmed* artifact. Enforces the
# "unconfirmed evidence cannot be referenced" rule from Prompt 09.
_CONFIRMATION_REQUIRED_TARGETS = {"fact", "legal_source", "document_section"}


class _EvidenceError(Exception):
    """Internal control-flow error carrying a consistent 4xx JSON payload."""

    def __init__(self, status_code: int, detail: str, recovery: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.recovery = recovery


def _error_response(error: _EvidenceError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content={"detail": error.detail, "recovery": error.recovery},
    )


def _require_case(db: Session, case_id: int) -> models.Case:
    case = (
        db.query(models.Case)
        .filter(models.Case.id == case_id, models.Case.deleted_at.is_(None))
        .first()
    )
    if not case:
        raise _EvidenceError(
            404,
            f"未找到案件 {case_id}，或该案件已被删除。",
            "请确认 case_id 是否正确，或改用一个未删除的案件后重试。",
        )
    return case


def _require_artifact(db: Session, artifact_id: int) -> models.EvidenceArtifact:
    artifact = (
        db.query(models.EvidenceArtifact)
        .filter(
            models.EvidenceArtifact.id == artifact_id,
            models.EvidenceArtifact.deleted_at.is_(None),
        )
        .first()
    )
    if not artifact:
        raise _EvidenceError(
            404,
            f"未找到证据 {artifact_id}，或该证据已被软删除。",
            "请确认 artifact id 是否正确；被删除的证据不可再复核、引用或派生。",
        )
    return artifact


def _decode(value: str | None) -> Any:
    if not value:
        return None
    return from_json(value, None)


def _artifact_out(artifact: models.EvidenceArtifact) -> schemas.EvidenceArtifactOut:
    return schemas.EvidenceArtifactOut(
        id=artifact.id,
        case_id=artifact.case_id,
        artifact_type=artifact.artifact_type,
        title=artifact.title,
        source_type=artifact.source_type,
        original_filename=artifact.original_filename,
        mime_type=artifact.mime_type,
        size=artifact.size,
        duration=artifact.duration,
        dimensions=artifact.dimensions,
        source_sha256=artifact.source_sha256,
        derived_sha256=artifact.derived_sha256,
        storage_policy=artifact.storage_policy,
        confidentiality_level=artifact.confidentiality_level,
        status=artifact.status,
        model_hash=artifact.model_hash,
        engine=artifact.engine,
        payload=_decode(artifact.payload),
        created_by=artifact.created_by,
        created_at=artifact.created_at,
        updated_at=artifact.updated_at,
        deleted_at=artifact.deleted_at,
    )


def _review_out(review: models.EvidenceReview) -> schemas.EvidenceReviewOut:
    return schemas.EvidenceReviewOut(
        id=review.id,
        artifact_id=review.artifact_id,
        reviewer=review.reviewer,
        decision=review.decision,
        note=review.note,
        reviewed_at=review.reviewed_at,
    )


def _link_out(link: models.EvidenceLink) -> schemas.EvidenceLinkOut:
    return schemas.EvidenceLinkOut(
        id=link.id,
        artifact_id=link.artifact_id,
        target_type=link.target_type,
        target_id=link.target_id,
        relation=link.relation,
        created_at=link.created_at,
    )


def _derivation_out(derivation: models.EvidenceDerivation) -> schemas.EvidenceDerivationOut:
    return schemas.EvidenceDerivationOut(
        id=derivation.id,
        parent_artifact_id=derivation.parent_artifact_id,
        child_artifact_id=derivation.child_artifact_id,
        operation=derivation.operation,
        tool_name=derivation.tool_name,
        tool_version=derivation.tool_version,
        model_hash=derivation.model_hash,
        parameters=_decode(derivation.parameters),
        started_at=derivation.started_at,
        completed_at=derivation.completed_at,
    )


@router.post("/cases/{case_id}/evidence-artifacts", response_model=schemas.EvidenceArtifactOut)
def create_evidence_artifact(
    case_id: int,
    body: schemas.EvidenceArtifactCreate,
    db: Session = Depends(get_db),
):
    try:
        case = _require_case(db, case_id)

        # Fold an optional idempotency handle into the stored engine payload so a
        # replayed request returns the existing artifact instead of duplicating.
        engine_payload = body.payload
        if (
            body.engine == "lexflow-origin-v1"
            or body.created_by == "ai-origin"
            or (isinstance(engine_payload, dict) and "origin_report" in engine_payload)
        ):
            raise _EvidenceError(422, "来源报告由服务端归档", "请使用来源分析页面")
        if body.engine == "repository-history-v1" or (
            isinstance(engine_payload, dict) and "repository_history" in engine_payload
        ):
            raise _EvidenceError(422, "演变记录须从已保存的追踪复算", "请从版本演变加入复核")
        if body.engine == "repository-match-v1" or (
            isinstance(engine_payload, dict) and "repository_match" in engine_payload
        ):
            raise _EvidenceError(422, "全仓区间须由检索服务核验", "请从全仓检索加入复核")
        if body.engine == "os-compare-v1" or (
            isinstance(engine_payload, dict) and "software_report" in engine_payload
        ):
            raise _EvidenceError(422, "软件比较报告须由比较服务生成", "请使用软件作品技术比较")
        if isinstance(engine_payload, dict) and {
            "evidence_cards",
            "explanation_reviews",
        }.intersection(engine_payload):
            raise _EvidenceError(422, "解释版本只能来自服务端检测归档", "请使用检测归档接口")
        if body.operation_id:
            if isinstance(engine_payload, dict):
                engine_payload = {**engine_payload, "operation_id": body.operation_id}
            elif engine_payload is None:
                engine_payload = {"operation_id": body.operation_id}
            else:
                engine_payload = {"operation_id": body.operation_id, "value": engine_payload}

            dedup_query = db.query(models.EvidenceArtifact).filter(
                models.EvidenceArtifact.case_id == case.id,
                models.EvidenceArtifact.deleted_at.is_(None),
            )
            if body.source_sha256 is None:
                dedup_query = dedup_query.filter(models.EvidenceArtifact.source_sha256.is_(None))
            else:
                dedup_query = dedup_query.filter(
                    models.EvidenceArtifact.source_sha256 == body.source_sha256
                )
            for existing in dedup_query.all():
                existing_payload = from_json(existing.payload, None)
                if (
                    isinstance(existing_payload, dict)
                    and existing_payload.get("operation_id") == body.operation_id
                ):
                    return _artifact_out(existing)

        artifact = models.EvidenceArtifact(
            case_id=case.id,
            artifact_type=body.artifact_type,
            title=body.title,
            source_type=body.source_type,
            original_filename=body.original_filename,
            mime_type=body.mime_type,
            size=body.size,
            duration=body.duration,
            dimensions=body.dimensions,
            source_sha256=body.source_sha256,
            derived_sha256=body.derived_sha256,
            storage_policy=body.storage_policy,
            confidentiality_level=body.confidentiality_level,
            status=body.status,
            model_hash=body.model_hash,
            engine=body.engine,
            payload=to_json(engine_payload) if engine_payload is not None else None,
            created_by=body.created_by,
        )
        db.add(artifact)
        db.commit()
        db.refresh(artifact)
        return _artifact_out(artifact)
    except _EvidenceError as error:
        db.rollback()
        return _error_response(error)


@router.get("/cases/{case_id}/evidence-artifacts", response_model=list[schemas.EvidenceArtifactOut])
def list_evidence_artifacts(case_id: int, db: Session = Depends(get_db)):
    try:
        case = _require_case(db, case_id)
        artifacts = (
            db.query(models.EvidenceArtifact)
            .filter(
                models.EvidenceArtifact.case_id == case.id,
                models.EvidenceArtifact.deleted_at.is_(None),
            )
            .order_by(models.EvidenceArtifact.id.desc())
            .all()
        )
        return [_artifact_out(artifact) for artifact in artifacts]
    except _EvidenceError as error:
        return _error_response(error)


@router.get("/evidence-artifacts/{artifact_id}", response_model=schemas.EvidenceArtifactOut)
def get_evidence_artifact(artifact_id: int, db: Session = Depends(get_db)):
    try:
        artifact = _require_artifact(db, artifact_id)
        return _artifact_out(artifact)
    except _EvidenceError as error:
        return _error_response(error)


def _verified_cards(artifact, payload):
    if artifact.engine == "repository-history-v1":
        raise _EvidenceError(409, "版本演变须核对选定位置及原件", "请使用演变复核入口")
    if artifact.engine == "repository-match-v1":
        raise _EvidenceError(409, "请在全仓检索中确认版本及复核理由", "打开本案区间复核")
    if artifact.engine == "lexflow-origin-v1":
        raise _EvidenceError(409, "请在来源分析页面核对当前版本", "选择案件并打开归档复核")
    if artifact.engine == "os-compare-v1":
        from ..services.software_comparison import verify

        try:
            return verify(artifact, payload)
        except (ValueError, KeyError, TypeError, IndexError) as error:
            raise _EvidenceError(409, "软件报告校验失败", "请重新比较原件") from error
    if not isinstance(payload, dict) or "evidence_cards" not in payload:
        return None
    try:
        return verified_base(artifact, payload)
    except (VisionError, ValueError, TypeError, KeyError, OSError, AttributeError) as error:
        raise _EvidenceError(409, "证据卡或原件无法核验", "请检查原件与归档记录") from error


@router.post("/evidence-artifacts/{artifact_id}/reviews", response_model=schemas.EvidenceReviewOut)
def create_evidence_review(
    artifact_id: int,
    body: schemas.EvidenceReviewCreate,
    db: Session = Depends(get_db),
):
    try:
        artifact = _require_artifact(db, artifact_id)
        payload = from_json(artifact.payload, {})
        base = _verified_cards(artifact, payload)
        if base and not body.explanation_sha256:
            raise _EvidenceError(409, "缺少本次复核的解释版本", "请刷新证据卡并重新复核")
        snapshot = None
        if body.explanation_sha256:
            if not base or base.get("result_sha256") != artifact.derived_sha256:
                raise _EvidenceError(409, "解释与检测记录不一致", "请刷新后重新复核")
            snapshot = edition(base, body.explanation_tip)
            if snapshot["sha256"] != body.explanation_sha256:
                raise _EvidenceError(409, "解释版本已变化", "请重新阅读当前证据卡")
        # Reviews are append-only; existing decisions are never overwritten.
        review = models.EvidenceReview(
            artifact_id=artifact.id,
            reviewer=body.reviewer,
            decision=body.decision,
            note=body.note,
        )
        db.add(review)
        if snapshot:
            db.flush()
            # Immutable base + selected wording identifies the exact reviewed edition.
            payload.setdefault("explanation_reviews", {})[str(review.id)] = {
                "tip": snapshot["tip"],
                "sha256": snapshot["sha256"],
            }
            if artifact.engine == "os-compare-v1" and "attribution" in payload.get(
                "software_report", {}
            ):
                # An adjustment and an approval can arrive in either order. Never
                # let a stale review restore its old payload over a newer report.
                changed = (
                    db.query(models.EvidenceArtifact)
                    .filter_by(
                        id=artifact.id,
                        deleted_at=None,
                        derived_sha256=artifact.derived_sha256,
                        payload=artifact.payload,
                    )
                    .update({"payload": to_json(payload)}, synchronize_session=False)
                )
                if changed != 1:
                    raise _EvidenceError(409, "归档复核版本已更新", "请重新打开当前报告")
                db.expire(artifact, ["payload"])
            else:
                artifact.payload = to_json(payload)
        if base and body.decision != "confirmed":
            artifact.status = "pending_review"
            artifact.updated_at = utc_now()
        if body.decision == "confirmed":
            artifact.status = "confirmed"
            artifact.updated_at = utc_now()
        db.commit()
        db.refresh(review)
        return _review_out(review)
    except _EvidenceError as error:
        db.rollback()
        return _error_response(error)


@router.post("/evidence-artifacts/{artifact_id}/links", response_model=schemas.EvidenceLinkOut)
def create_evidence_link(
    artifact_id: int,
    body: schemas.EvidenceLinkCreate,
    db: Session = Depends(get_db),
):
    try:
        artifact = _require_artifact(db, artifact_id)
        if artifact.engine == "repository-history-v1":
            raise _EvidenceError(
                409, "版本演变证据须在专用复核中关联本案争点", "请使用演变复核入口"
            )
        if body.target_type in _CONFIRMATION_REQUIRED_TARGETS and artifact.status != "confirmed":
            raise _EvidenceError(
                409,
                (
                    f"证据 {artifact.id} 当前状态为 “{artifact.status}”，未经确认不可被 "
                    f"{body.target_type} 引用。"
                ),
                (
                    "请先调用 POST /evidence-artifacts/{id}/reviews 并提交 decision=confirmed "
                    "完成复核，证据状态变为 confirmed 后再建立引用。"
                ),
            )
        link = models.EvidenceLink(
            artifact_id=artifact.id,
            target_type=body.target_type,
            target_id=body.target_id,
            relation=body.relation,
        )
        db.add(link)
        db.commit()
        db.refresh(link)
        return _link_out(link)
    except _EvidenceError as error:
        db.rollback()
        return _error_response(error)


@router.get("/evidence-artifacts/{artifact_id}/lineage", response_model=schemas.EvidenceLineageOut)
def get_evidence_lineage(artifact_id: int, db: Session = Depends(get_db)):
    try:
        artifact = _require_artifact(db, artifact_id)
        derivations = (
            db.query(models.EvidenceDerivation)
            .filter(
                or_(
                    models.EvidenceDerivation.parent_artifact_id == artifact.id,
                    models.EvidenceDerivation.child_artifact_id == artifact.id,
                )
            )
            .order_by(models.EvidenceDerivation.id)
            .all()
        )
        reviews = (
            db.query(models.EvidenceReview)
            .filter(models.EvidenceReview.artifact_id == artifact.id)
            .order_by(models.EvidenceReview.id)
            .all()
        )
        links = (
            db.query(models.EvidenceLink)
            .filter(models.EvidenceLink.artifact_id == artifact.id)
            .order_by(models.EvidenceLink.id)
            .all()
        )
        return schemas.EvidenceLineageOut(
            artifact=_artifact_out(artifact),
            derivations=[_derivation_out(item) for item in derivations],
            reviews=[_review_out(item) for item in reviews],
            links=[_link_out(item) for item in links],
        )
    except _EvidenceError as error:
        return _error_response(error)


@router.delete("/evidence-artifacts/{artifact_id}", response_model=schemas.EvidenceArtifactOut)
def delete_evidence_artifact(artifact_id: int, db: Session = Depends(get_db)):
    try:
        artifact = _require_artifact(db, artifact_id)
        now = utc_now()
        if artifact.engine == "repository-history-v1":
            db.query(models.RepositoryHistorySource).filter_by(artifact_id=artifact.id).delete()
        if artifact.engine == "repository-match-v1":
            db.query(models.RepositoryMatchSource).filter_by(artifact_id=artifact.id).delete()
        # Soft-delete only: the row is retained for audit; it is marked invalid.
        artifact.deleted_at = now
        artifact.status = "invalid"
        artifact.updated_at = now

        # Cascade to derived (child) artifacts so downstream evidence is flagged
        # as superseded rather than silently orphaned. Never hard-delete.
        child_ids = [
            row.child_artifact_id
            for row in db.query(models.EvidenceDerivation)
            .filter(models.EvidenceDerivation.parent_artifact_id == artifact.id)
            .all()
        ]
        if child_ids:
            children = (
                db.query(models.EvidenceArtifact)
                .filter(
                    models.EvidenceArtifact.id.in_(set(child_ids)),
                    models.EvidenceArtifact.deleted_at.is_(None),
                    models.EvidenceArtifact.status.notin_(["superseded", "invalid"]),
                )
                .all()
            )
            for child in children:
                child.status = "superseded"
                child.updated_at = now

        db.commit()
        db.refresh(artifact)
        return _artifact_out(artifact)
    except _EvidenceError as error:
        db.rollback()
        return _error_response(error)


@router.post(
    "/evidence-artifacts/{artifact_id}/explanation-suggestion", response_model=AdviceResponse
)
@router.post("/v1/evidence-artifacts/{artifact_id}/advice", response_model=AdviceResponse)
def suggest_review_order(
    artifact_id: int, body: AdviceRequest | None = None, db: Session = Depends(get_db)
):
    """Read-only advice. The legacy endpoint also accepts an empty POST body."""
    try:
        artifact = _require_artifact(db, artifact_id)
        payload = from_json(artifact.payload, {})
        base = _verified_cards(artifact, payload)
        if not base:
            raise _EvidenceError(409, "本记录没有可用的版本化解释", "请查看原始检测报告")
        request = body or AdviceRequest()
        if (
            request.expected_result_sha256
            and request.expected_result_sha256 != artifact.derived_sha256
        ):
            raise _EvidenceError(409, "检测结果版本不一致", "请刷新后重新选择证据卡")
        provider = GatewayAdviceProvider(db) if request.strategy == "ai" else None
        answer = advise(base, provider)
        if provider is not None:
            db.commit()  # Persist the gateway audit, never an evidence review.
        return answer
    except _EvidenceError as error:
        return _error_response(error)
