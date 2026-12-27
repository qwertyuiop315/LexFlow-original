"""发布争点版本：采用或发布当前争点集，并把依赖旧争点的法律研究标为过期。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models, schemas
from ...utils import from_json, to_json
from ..current_versions import current_issues
from ..decision_traces import record_human_trace
from ..legal_research import LegalResearchService
from ..versioning import CaseNotFoundError, ConcurrentVersionUpdateError, publish_issue_version
from ..versioning.common import lock_case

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


def adopt_issues(
    db: Session, case_id: int, *, operation_id: str, reason: str
) -> schemas.IssuePublishOut:
    """采用整个争点草稿：未处理的建议视为确认，与版本推进在同一事务里完成。"""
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


def publish_issues(
    db: Session, case_id: int, *, operation_id: str, reason: str
) -> schemas.IssuePublishOut:
    """发布争点版本：与采用不同，只要还有未确认的争点就拒绝。"""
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
