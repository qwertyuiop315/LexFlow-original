from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import func, literal, select, union_all
from sqlalchemy.orm import Session

from .. import models, schemas
from ..utils import from_json
from .material_scope import source_documents
from .redaction_gateway import document_text_checksum
from .workflow.constants import (
    ANALYSIS_APPROVED_STATUSES,
    FACT_REVIEWED_STATUSES,
    ISSUE_REVIEWED_STATUSES,
)

STAGE_LABELS = {
    "case_input": "案件信息",
    "materials": "材料处理",
    "fact_review": "事实整理",
    "issue_review": "争点梳理",
    "legal_research": "法律依据",
    "case_retrieval": "类案参考",
    "legal_analysis": "分析意见",
    "report": "意见书形成",
}


def build_case_overviews(
    db: Session,
    cases: Iterable[models.Case],
) -> list[schemas.CaseOverviewOut]:
    selected_cases = list(cases)
    case_ids = [case.id for case in selected_cases]
    if not case_ids:
        return []

    documents = _group_by_case(
        db.query(models.Document).filter(models.Document.case_id.in_(case_ids)).all()
    )
    redactions = _group_by_case(
        db.query(models.RedactionRecord).filter(models.RedactionRecord.case_id.in_(case_ids)).all()
    )
    facts = _group_by_case(
        db.query(models.CaseFact).filter(models.CaseFact.case_id.in_(case_ids)).all()
    )
    issues = _group_by_case(
        db.query(models.CaseIssue).filter(models.CaseIssue.case_id.in_(case_ids)).all()
    )
    work_units = _group_by_case(
        db.query(models.WorkUnit).filter(models.WorkUnit.case_id.in_(case_ids)).all()
    )
    outputs = _group_by_case(
        db.query(models.AIOutput).filter(models.AIOutput.case_id.in_(case_ids)).all()
    )
    research_runs = _group_by_case(
        db.query(models.LegalResearchRun)
        .filter(
            models.LegalResearchRun.case_id.in_(case_ids),
            models.LegalResearchRun.published_version.isnot(None),
        )
        .all()
    )
    retrieval_runs = _group_by_case(
        db.query(models.CaseRetrievalRun)
        .filter(
            models.CaseRetrievalRun.case_id.in_(case_ids),
            models.CaseRetrievalRun.published_version.isnot(None),
        )
        .all()
    )

    # Aggregate timestamps only. Notes and attachments are not needed by the list.
    record, artifact, review = models.CaseWorkRecord, models.EvidenceArtifact, models.EvidenceReview
    activities = union_all(
        select(record.case_id, func.max(record.created_at), literal("工作记录"))
        .where(record.case_id.in_(case_ids))
        .group_by(record.case_id),
        select(artifact.case_id, func.max(artifact.created_at), literal("证据归档"))
        .where(artifact.case_id.in_(case_ids), artifact.deleted_at.is_(None))
        .group_by(artifact.case_id),
        select(artifact.case_id, func.max(review.reviewed_at), literal("证据复核"))
        .join(review, review.artifact_id == artifact.id)
        .where(artifact.case_id.in_(case_ids), artifact.deleted_at.is_(None))
        .group_by(artifact.case_id),
    )
    activity_by_case = defaultdict(list)
    for case_id, timestamp, label in db.execute(activities):
        if timestamp:
            activity_by_case[case_id].append((timestamp, label))

    return [
        _overview_for_case(
            case,
            documents[case.id],
            redactions[case.id],
            facts[case.id],
            issues[case.id],
            work_units[case.id],
            outputs[case.id],
            research_runs[case.id],
            retrieval_runs[case.id],
            activity_by_case[case.id],
        )
        for case in selected_cases
    ]


def _overview_for_case(
    case: models.Case,
    documents: list[models.Document],
    redactions: list[models.RedactionRecord],
    facts: list[models.CaseFact],
    issues: list[models.CaseIssue],
    work_units: list[models.WorkUnit],
    outputs: list[models.AIOutput],
    research_runs: list[models.LegalResearchRun],
    retrieval_runs: list[models.CaseRetrievalRun],
    activities: list[tuple[datetime, str]],
) -> schemas.CaseOverviewOut:
    current_facts = [item for item in facts if item.fact_version == case.fact_version]
    current_issues = [item for item in issues if item.issue_version == case.issue_version]
    reviewed_issues = [item for item in current_issues if item.status in ISSUE_REVIEWED_STATUSES]
    latest_analyses = _latest_analyses(case, reviewed_issues, work_units, outputs)
    latest_report = _latest_output(
        outputs, "legal_report", current_versions=(case.fact_version, case.issue_version)
    )

    pending_facts = sum(item.status not in FACT_REVIEWED_STATUSES for item in current_facts)
    pending_issues = sum(item.status not in ISSUE_REVIEWED_STATUSES for item in current_issues)
    pending_analyses = max(len(reviewed_issues) - len(latest_analyses), 0) + sum(
        item.review_status not in ANALYSIS_APPROVED_STATUSES for item in latest_analyses.values()
    )
    pending_count = pending_facts + pending_issues + pending_analyses

    stage_code, status, blocker_count = _actionable_state(
        case,
        documents,
        redactions,
        current_facts,
        current_issues,
        reviewed_issues,
        latest_analyses,
        latest_report,
        research_runs,
        retrieval_runs,
    )
    if any(unit.status in {"失败", "需修改"} for unit in work_units):
        status = "failed"

    latest = max(outputs, key=lambda item: (item.created_at, item.id), default=None)
    if latest:
        activities.append((latest.created_at, f"{latest.title} · V{latest.version}"))
    activities.extend((doc.uploaded_at, doc.filename) for doc in documents if doc.uploaded_at)
    last_at, last_label = max(activities, key=lambda item: item[0], default=(None, "尚无分析记录"))
    archived = []
    for doc in sorted(documents, key=lambda item: item.id, reverse=True):
        metadata = from_json(doc.parsed_json, {})
        if (
            isinstance(metadata, dict)
            and metadata.get("source_type") == "verified_legal_document"
            and metadata.get("report_id")
        ):
            archived.append(
                schemas.ArchivedDocumentRef(
                    report_id=str(metadata["report_id"]),
                    filename=doc.filename,
                    uploaded_at=doc.uploaded_at,
                )
            )
    return schemas.CaseOverviewOut(
        case=schemas.CaseOut.model_validate(case),
        stage_code=stage_code,
        stage_label=STAGE_LABELS[stage_code],
        status=status,
        pending_count=pending_count,
        blocker_count=blocker_count,
        latest_action=last_label,
        latest_action_at=last_at,
        legal_document_count=len(archived),
        legal_documents=archived,
    )


def _actionable_state(
    case: models.Case,
    documents: list[models.Document],
    redactions: list[models.RedactionRecord],
    facts: list[models.CaseFact],
    issues: list[models.CaseIssue],
    reviewed_issues: list[models.CaseIssue],
    analyses: dict[int, models.AIOutput],
    report: models.AIOutput | None,
    research_runs: list[models.LegalResearchRun],
    retrieval_runs: list[models.CaseRetrievalRun],
) -> tuple[str, str, int]:
    if not (case.raw_facts or "").strip() and not (case.summary or "").strip():
        return "case_input", "ai_generated", 1
    if not documents and not (case.raw_facts or "").strip():
        return "materials", "ai_generated", 1
    if case.workflow_mode == "ai_case" and not _materials_confirmed(case, documents, redactions):
        return "materials", "pending_review", 1

    if not facts:
        return "fact_review", "ai_generated", 1
    stale_facts = [item for item in facts if item.material_version != case.material_version]
    pending_facts = [item for item in facts if item.status not in FACT_REVIEWED_STATUSES]
    if stale_facts:
        return "fact_review", "rerun_required", 1
    if pending_facts or not any(item.status == "已确认" for item in facts):
        return "fact_review", "pending_review", 1

    if not issues:
        return "issue_review", "ai_generated", 1
    stale_issues = [item for item in issues if item.fact_version != case.fact_version]
    pending_issues = [item for item in issues if item.status not in ISSUE_REVIEWED_STATUSES]
    if stale_issues:
        return "issue_review", "rerun_required", 1
    if pending_issues:
        return "issue_review", "pending_review", 1

    if case.workflow_mode == "ai_case":
        research = _latest_published(research_runs)
        if research is None:
            return "legal_research", "ai_generated", 1
        if (
            research.status != "published"
            or research.material_version != case.material_version
            or research.fact_version != case.fact_version
            or research.issue_version != case.issue_version
        ):
            return "legal_research", "rerun_required", 1
        retrieval = _latest_published(retrieval_runs)
        if retrieval is None:
            return "case_retrieval", "ai_generated", 1
        if (
            retrieval.status != "published"
            or retrieval.material_version != case.material_version
            or retrieval.fact_version != case.fact_version
            or retrieval.issue_version != case.issue_version
        ):
            return "case_retrieval", "rerun_required", 1

    issue_ids = {item.id for item in reviewed_issues}
    if not analyses:
        return "legal_analysis", "ai_generated", 1
    stale_analyses = [
        item
        for item in analyses.values()
        if item.material_version != case.material_version
        or item.fact_version != case.fact_version
        or item.issue_version != case.issue_version
    ]
    missing_analyses = issue_ids - analyses.keys()
    pending_analyses = [
        item for item in analyses.values() if item.review_status not in ANALYSIS_APPROVED_STATUSES
    ]
    if stale_analyses:
        return "legal_analysis", "rerun_required", 1
    if missing_analyses or pending_analyses or case.analysis_version <= 0:
        return "legal_analysis", "pending_review" if pending_analyses else "ai_generated", 1

    if report is None:
        return "report", "ai_generated", 1
    if (
        report.material_version != case.material_version
        or report.fact_version != case.fact_version
        or report.issue_version != case.issue_version
        or report.analysis_version != case.analysis_version
    ):
        return "report", "rerun_required", 1
    if report.review_status not in ANALYSIS_APPROVED_STATUSES or report.report_version <= 0:
        return "report", "pending_review", 1
    return "report", "human_confirmed", 0


def _materials_confirmed(
    case: models.Case,
    documents: list[models.Document],
    redactions: list[models.RedactionRecord],
) -> bool:
    documents = source_documents(documents)
    if not documents:
        return False
    latest_by_document: dict[int, models.RedactionRecord] = {}
    for record in redactions:
        previous = latest_by_document.get(record.document_id)
        if previous is None or (record.version, record.id) > (previous.version, previous.id):
            latest_by_document[record.document_id] = record
    for document in documents:
        if not (document.raw_text or "").strip():
            return False
        record = latest_by_document.get(document.id)
        if not record or not (
            record.source_checksum == document_text_checksum(document)
            and record.source_material_version == case.material_version
            and record.status == "confirmed"
            and record.analysis_mode == "redacted"
        ):
            return False
    return True


def _latest_analyses(
    case: models.Case,
    issues: list[models.CaseIssue],
    work_units: list[models.WorkUnit],
    outputs: list[models.AIOutput],
) -> dict[int, models.AIOutput]:
    issue_ids = {item.id for item in issues}
    unit_to_issue = {
        unit.id: unit.parent_issue_id
        for unit in work_units
        if unit.code.startswith("legal_analysis:") and unit.parent_issue_id in issue_ids
    }
    latest: dict[int, models.AIOutput] = {}
    for output in outputs:
        if output.output_type != "legal_analysis" or output.work_unit_id not in unit_to_issue:
            continue
        if case.analysis_version > 0 and output.analysis_version != case.analysis_version:
            continue
        issue_id = unit_to_issue[output.work_unit_id]
        previous = latest.get(issue_id)
        if previous is None or (output.version, output.id) > (previous.version, previous.id):
            latest[issue_id] = output
    return latest


def _latest_output(
    outputs: list[models.AIOutput],
    output_type: str,
    *,
    current_versions: tuple[int, int],
) -> models.AIOutput | None:
    candidates = [item for item in outputs if item.output_type == output_type]
    if not candidates:
        return None
    current = [
        item for item in candidates if (item.fact_version, item.issue_version) == current_versions
    ]
    return max(current or candidates, key=lambda item: (item.version, item.id))


def _latest_published(items):
    return max(items, key=lambda item: (item.published_version or 0, item.id), default=None)


def _group_by_case(items):
    grouped = defaultdict(list)
    for item in items:
        grouped[item.case_id].append(item)
    return grouped
