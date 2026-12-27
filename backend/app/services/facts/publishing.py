"""发布事实版本：采用或发布当前事实集，按操作编号识别重复请求并返回原结果。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models, schemas
from ...utils import from_json, to_json
from ..current_versions import current_facts
from ..decision_traces import record_human_trace
from ..legal_research import LegalResearchService
from ..versioning import CaseNotFoundError, ConcurrentVersionUpdateError, publish_fact_version
from ..versioning.common import lock_case
from ..work_units.provisioning import prepare_issue_identification_after_fact_review
from ..work_units.status import reconcile_ai_case_workflow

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


def adopt_facts(
    db: Session, case_id: int, *, operation_id: str, reason: str
) -> schemas.FactPublishOut:
    """采用整个事实草稿：未处理的条目视为接受，与版本推进在同一事务里完成。"""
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


def publish_facts(
    db: Session, case_id: int, *, operation_id: str, reason: str
) -> schemas.FactPublishOut:
    """发布事实版本：与采用不同，只要还有未复核的条目就拒绝。"""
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
