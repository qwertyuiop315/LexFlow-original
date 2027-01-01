"""Optional local feedback. Explicit consent does not grant training or export rights."""

from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import and_, update
from sqlalchemy.orm import Session

from ..improvement_models import FactFeedback, ImprovementConsent
from ..models import Case, CaseFact
from .lookup import require_case

_REVIEWED = ("已确认", "已驳回")


def _lock(db: Session, case_id: int):
    # Acquire SQLite's write lock before reading consent. PostgreSQL locks just
    # this active case. Revoking and submitting cannot race past one another.
    if db.get_bind().dialect.name == "sqlite":
        db.execute(
            update(Case)
            .where(Case.id == case_id, Case.deleted_at.is_(None))
            .values(fact_version=Case.fact_version)
            .execution_options(synchronize_session=False)
        )
    case = (
        db.query(Case)
        .filter_by(id=case_id, deleted_at=None)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if case is None:
        raise HTTPException(404, "未找到案件")
    return case


def _consent(db, case_id):
    return db.query(ImprovementConsent).filter_by(case_id=case_id).populate_existing().first()


def _state(db, case, consent):
    enabled = bool(consent and consent.enabled)
    items = []
    if enabled:
        # A previous label ceases to count once its source has changed.
        rows = (
            db.query(FactFeedback.fact_id, FactFeedback.reason)
            .join(
                CaseFact,
                and_(
                    CaseFact.id == FactFeedback.fact_id,
                    CaseFact.case_id == FactFeedback.case_id,
                    CaseFact.updated_at == FactFeedback.fact_updated_at,
                    CaseFact.material_version == FactFeedback.material_version,
                    CaseFact.fact_version == FactFeedback.fact_version,
                ),
            )
            .filter(
                FactFeedback.case_id == case.id,
                CaseFact.status.in_(_REVIEWED),
                CaseFact.material_version == case.material_version,
                CaseFact.fact_version == case.fact_version,
            )
            .order_by(FactFeedback.fact_id)
        )
        items = [{"fact_id": row.fact_id, "reason": row.reason} for row in rows]
    return {
        "case_id": case.id,
        "enabled": enabled,
        "revision": consent.revision if consent else "off",
        "items": items,
    }


def overview(db: Session, case_id: int):
    return _state(db, require_case(db, case_id), _consent(db, case_id))


def _finish(db, case, consent):
    db.flush()
    result = _state(db, case, consent)
    db.commit()
    return result


def set_consent(db: Session, case_id: int, body):
    if not body.confirmed:
        raise HTTPException(422, "请明确确认本案反馈授权变更")
    case = _lock(db, case_id)
    consent = _consent(db, case_id)
    if body.revision != (consent.revision if consent else "off"):
        raise HTTPException(409, "反馈授权已变化，请刷新后重试")
    if consent is None:
        consent = ImprovementConsent(case_id=case_id)
        db.add(consent)
    if consent.enabled != body.enabled:
        consent.enabled = body.enabled
        consent.revision = uuid4().hex
    if not body.enabled:
        db.query(FactFeedback).filter_by(case_id=case_id).delete(synchronize_session="fetch")
    return _finish(db, case, consent)


def submit(db: Session, case_id: int, body):
    case = _lock(db, case_id)
    consent = _consent(db, case_id)
    if consent is None or not consent.enabled:
        raise HTTPException(403, "本案未授权记录反馈")
    if body.revision != consent.revision:
        raise HTTPException(409, "反馈授权已变化，请刷新后重试")
    fact = (
        db.query(CaseFact)
        .filter_by(id=body.fact_id, case_id=case_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if fact is None:
        raise HTTPException(404, "未找到本案事实")
    if fact.status not in _REVIEWED:
        raise HTTPException(409, "请先复核该事实")
    if not (
        fact.updated_at == body.fact_updated_at
        and fact.material_version == body.material_version == case.material_version
        and fact.fact_version == body.fact_version == case.fact_version
    ):
        raise HTTPException(409, "事实或材料已更新，请刷新后重新核对")
    entry = db.get(FactFeedback, (case_id, fact.id), populate_existing=True)
    if entry is None:
        entry = FactFeedback(case_id=case_id, fact_id=fact.id)
        db.add(entry)
    entry.fact_updated_at = fact.updated_at
    entry.material_version = fact.material_version
    entry.fact_version = fact.fact_version
    entry.reason = body.reason
    return _finish(db, case, consent)
