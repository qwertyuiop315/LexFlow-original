from __future__ import annotations

import hashlib
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..services import ai_legal_workbench as workbench
from ..services.ai_legal_export import render_docx, render_pdf
from ..services.cases.intake import create_ai_case
from ..services.decision_traces import record_human_trace
from ..services.local_vision import VisionError
from ..services.lookup import require_case
from ..services.work_units.provisioning import ensure_ai_case_workflow
from ..utils import from_json, to_json
from .content_matters import overview, registered_scenario

router = APIRouter(prefix="/legal-workbench", tags=["legal-workbench"])


def guarded(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except VisionError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.get("/catalog")
def catalog():
    return guarded(workbench.catalog)


@router.post("/cases/{reference_id}/open")
def open_case(reference_id: str, db: Session = Depends(get_db)):
    case = guarded(workbench.reference_case, reference_id)
    title = "案例研读 · " + case["title"]
    existing = (
        db.query(models.Case)
        .filter(models.Case.title == title, models.Case.deleted_at.is_(None))
        .first()
    )
    if existing:
        # Upgrade only an untouched reading workspace created by this feature.
        # Preserve all files and any factual, analytical or human-reviewed work.
        documents = db.query(models.Document).filter_by(case_id=existing.id).all()
        known_source = any(
            from_json(item.parsed_json, {}).get("reference_case_id") == reference_id
            and from_json(item.parsed_json, {}).get("source_type") == "published_case_digest"
            for item in documents
        )
        units = db.query(models.WorkUnit).filter_by(case_id=existing.id).all()
        untouched = (
            not db.query(models.CaseFact).filter_by(case_id=existing.id).first()
            and not db.query(models.CaseIssue).filter_by(case_id=existing.id).first()
            and not db.query(models.AIOutput).filter_by(case_id=existing.id).first()
            and all(
                unit.status == "待处理" and not unit.ai_output_id and not unit.reviewer
                for unit in units
            )
            and not db.query(models.DecisionTrace)
            .filter(models.DecisionTrace.work_unit_id.in_([unit.id for unit in units]))
            .first()
        )
        if (
            existing.workflow_mode == "standard"
            and known_source
            and existing.raw_facts == workbench.case_digest(case)
            and untouched
        ):
            for unit in units:
                db.delete(unit)
            db.flush()
            db.expire(existing, ["work_units"])
            existing.workflow_mode = "ai_case"
            existing.status = "fact_review"
            existing.stage = "事实确认"
            ensure_ai_case_workflow(db, existing)
            db.commit()
        return {"case_id": existing.id, "title": existing.title}
    item = create_ai_case(
        db,
        title=title,
        claimant="公开案例研读",
        employer="公开案例研读",
        case_type=case["topic"],
        fact_text=workbench.case_digest(case),
        claims="",
        defenses="",
        procedural_posture="案例研读",
        files=[],
    )
    item.case_no = case["case_number"]
    item.next_action = "核对公开来源、证据要点与本案适用差异"
    for document in db.query(models.Document).filter(models.Document.case_id == item.id).all():
        metadata = from_json(document.parsed_json, {})
        metadata.update(
            source_type="published_case_digest",
            reference_case_id=reference_id,
            sources=case["sources"],
        )
        document.parsed_json = to_json(metadata)
    db.commit()
    return {"case_id": item.id, "title": item.title}


class DocumentRequest(BaseModel):
    reference_case_id: str = Field(min_length=1, max_length=100)
    template_id: str = Field(min_length=1, max_length=100)
    matter_case_id: int | None = Field(default=None, gt=0)
    matter_title: str = Field(default="", max_length=255)
    client: str = Field(default="", max_length=150)
    opponent: str = Field(default="", max_length=150)
    facts: str = Field(default="", max_length=30000)
    comparison_run_id: str | None = Field(default=None, max_length=36)
    forensic_run_id: str | None = Field(default=None, max_length=36)
    rights_status: Literal["unknown", "owned", "authorized", "none"] = "unknown"


@router.post("/documents", status_code=201)
def create_document(body: DocumentRequest, db: Session = Depends(get_db)):
    adopted = []
    if body.matter_case_id:
        case = require_case(db, body.matter_case_id)
        scenario = registered_scenario(db, case)
        if scenario:
            if (scenario["kind"] == "comparison" and body.forensic_run_id) or (
                scenario["kind"] != "comparison" and body.comparison_run_id
            ):
                raise HTTPException(409, "技术记录类型与当前核验任务不一致。")
            matter = overview(db, case, scenario)
            confirmed = {r["run_id"] for r in matter["records"] if r["status"] == "confirmed"}
            requested = {r for r in (body.forensic_run_id, body.comparison_run_id) if r}
            if not requested or not requested.issubset(confirmed):
                raise HTTPException(
                    409, "请先将本任务的技术记录归档并完成人工复核，再关联形成文书。"
                )
            selected = [
                r for r in matter["records"] if r["run_id"] in requested and r.get("explanation")
            ]
            if any(not r["explanation_adopted"] for r in selected):
                raise HTTPException(409, "请先阅读并采纳对应版本的证据卡解释。")
            adopted = [r["explanation"] for r in selected]
            if not body.facts.strip():
                raise HTTPException(422, "请填写本任务的已知情况，不以参考案例替代本案事实。")
    report = guarded(
        workbench.build_document,
        body.reference_case_id,
        body.template_id,
        matter_title=body.matter_title,
        client=body.client,
        opponent=body.opponent,
        facts=body.facts,
        comparison_run_id=body.comparison_run_id,
        forensic_run_id=body.forensic_run_id,
        rights_status=body.rights_status,
        adopted_explanations=adopted,
    )
    attachment = None
    if body.matter_case_id:
        text = workbench.markdown_document(report)
        document = models.Document(
            case_id=body.matter_case_id,
            filename=report["title"] + ".md",
            original_filename=report["title"] + ".md",
            file_type="txt",
            mime_type="text/markdown",
            file_size=len(text.encode("utf-8")),
            checksum=hashlib.sha256(text.encode("utf-8")).hexdigest(),
            storage_provider="case_raw_facts",
            raw_text=text,
            parsed_json=to_json(
                {
                    "source_type": "verified_legal_document",
                    "report_id": report["id"],
                    "reference_case_id": body.reference_case_id,
                    "sources": report["sources"],
                    "material_scope": "derived_output",
                }
            ),
            processing_status="derived",
        )
        db.add(document)
        db.flush()
        record_human_trace(
            db,
            case_id=body.matter_case_id,
            action="形成法律研判文书",
            object_type="材料",
            object_id=document.id,
            ai_suggestion="公开来源规则辅助",
            human_revision=body.facts or "参考公开案例事实",
            reason="承办人选择案例与文书类型后生成",
        )
        db.commit()
        attachment = {"matter_case_id": body.matter_case_id, "document_id": document.id}
    return {"report": report, "attachment": attachment}


@router.get("/documents/{report_id}")
def read_document(report_id: str):
    return guarded(workbench.read_document, report_id)


@router.get("/documents/{report_id}/download")
def download_document(report_id: str, format: str = "md"):
    report = guarded(workbench.read_document, report_id)
    if format in {"pdf", "docx"}:
        data = render_pdf(report) if format == "pdf" else render_docx(report)
        mime = (
            "application/pdf"
            if format == "pdf"
            else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )
    elif format == "json":
        data = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
        mime = "application/json"
    elif format in {"md", "txt"}:
        data = workbench.markdown_document(report).encode("utf-8")
        mime = "text/plain; charset=utf-8"
    else:
        raise HTTPException(422, "文书格式不支持")
    return Response(
        data,
        media_type=mime,
        headers={
            "Content-Disposition": f'attachment; filename="LexFlow-Legal-{report_id}.{format}"'
        },
    )
