"""Scenario intake and evidence-backed progress for content-rights matters."""

from __future__ import annotations

import json
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session, selectinload

from .. import models, schemas
from ..database import get_db
from ..services import forensic_runs, video_comparison
from ..services.cases.intake import create_case
from ..services.evidence_cards import edition, verified_base
from ..services.local_vision import VisionError
from ..services.material_scope import is_derived_document, source_documents
from ..utils import from_json

router = APIRouter(prefix="/content-matters", tags=["content-matters"])
SCENARIOS = [
    {
        "id": "video-reuse",
        "title": "视频二创核验",
        "case_type": "视频二创版权核验",
        "tool": "/copyright/video-verification",
        "action": "比对原片与疑似视频",
        "reference": "cn-shanghai-ai-face-copyright",
        "kind": "comparison",
        "materials": ["作品原片与疑似使用片段", "权属或授权材料", "发布页面与传播记录"],
        "output": "匹配片段、取证方案与证据目录",
    },
    {
        "id": "voice-misuse",
        "title": "AI 仿声核验",
        "case_type": "AI声音权益核验",
        "tool": "/audio",
        "action": "检测待核验录音",
        "reference": "cn-ai-voice-yin",
        "kind": "audio",
        "materials": ["待核验录音", "本人声音与授权材料", "使用页面与传播记录"],
        "output": "分段线索、声音权益研判与证据目录",
    },
    {
        "id": "face-misuse",
        "title": "换脸与肖像核验",
        "case_type": "AI换脸肖像核验",
        "tool": "/aigc",
        "action": "检测图片或视频",
        "reference": "cn-ai-portrait-peng",
        "kind": "visual",
        "materials": ["待核验图片或视频", "肖像来源与授权材料", "发布主体与传播记录"],
        "output": "采样线索、取证方案与证据目录",
    },
]


def scenario_by_id(value):
    item = next((s for s in SCENARIOS if s["id"] == value), None)
    if not item:
        raise HTTPException(422, "请选择有效的核验任务类型。")
    return item


def require_matter(db, case_id):
    case = (
        db.query(models.Case)
        .filter(models.Case.id == case_id, models.Case.deleted_at.is_(None))
        .first()
    )
    if not case:
        raise HTTPException(404, "任务不存在或已移入回收站。")
    scenario = registered_scenario(db, case)
    if not scenario or case.workflow_mode != "ai_case":
        raise HTTPException(404, "该案件尚未建立内容核验任务。")
    return case, scenario


def registered_scenario(db, case):
    # Keep the scenario stable when users edit the ordinary case type label.
    record = (
        db.query(models.CaseWorkRecord)
        .filter(
            models.CaseWorkRecord.case_id == case.id,
            models.CaseWorkRecord.record_type.in_(["核验任务:" + s["id"] for s in SCENARIOS]),
        )
        .order_by(models.CaseWorkRecord.id)
        .first()
    )
    return next(
        (
            s
            for s in SCENARIOS
            if (
                record.record_type == "核验任务:" + s["id"]
                if record
                else s["case_type"] == case.case_type
            )
        ),
        None,
    )


def comparison_summary(value: dict) -> str:
    items = value.get("comparisons") or []
    if not items or not all(
        "compared_samples" in item and "matched_samples" in item for item in items
    ):
        return "片段比对已完成"
    total = sum(item["compared_samples"] for item in items)
    matched = sum(item["matched_samples"] for item in items)
    return f"{len(items)} 份比对视频 · {total} 个采样点中 {matched} 个匹配"


def verified_records(db, case, scenario):
    rows = (
        db.query(models.EvidenceArtifact)
        .options(selectinload(models.EvidenceArtifact.reviews))
        .filter(
            models.EvidenceArtifact.case_id == case.id,
            models.EvidenceArtifact.deleted_at.is_(None),
            models.EvidenceArtifact.status.in_(["pending_review", "confirmed"]),
        )
        .order_by(models.EvidenceArtifact.id)
        .all()
    )
    records, unavailable = [], []
    seen = set()
    for artifact in rows:
        # Other modules store their own run identifiers in the shared evidence table.
        if artifact.engine in {"lexflow-origin-v1", "os-compare-v1"}:
            continue
        payload = from_json(artifact.payload, {})
        run_id = payload.get("run_id") if isinstance(payload, dict) else None
        if (
            not isinstance(run_id, str)
            or not run_id
            or artifact.artifact_type not in {"detection", "comparison"}
        ):
            continue
        comparison = payload.get("schema_version") == "lexflow.video-comparison.v1"
        if comparison != (scenario["kind"] == "comparison"):
            continue
        try:
            value = (
                video_comparison.read_result(run_id, verify_originals=True)
                if comparison
                else forensic_runs.get_run(run_id, verify_original=True)
            )
            if not comparison and (value["kind"] == "audio") != (scenario["kind"] == "audio"):
                continue
            source = value["source"]["sha256"] if comparison else value["source_sha256"]
            if (
                value["state"] != "complete"
                or value["result_sha256"] != artifact.derived_sha256
                or source != artifact.source_sha256
            ):
                raise VisionError("原件或记录与归档不一致。", 409)
            review = max(
                artifact.reviews, key=lambda item: (item.reviewed_at, item.id), default=None
            )
            base = verified_base(artifact, payload, value) if "evidence_cards" in payload else None
            reviewed = (
                payload.get("explanation_reviews", {}).get(str(review.id))
                if review and base
                else None
            )
            explanation = edition(base, reviewed["tip"] if reviewed else "locate") if base else None
            adopted = bool(
                explanation
                and reviewed
                and review.decision == "confirmed"
                and explanation["sha256"] == reviewed["sha256"]
            )
        except (VisionError, KeyError, TypeError, ValueError, OSError, AttributeError):
            unavailable.append(artifact.id)
            continue
        if run_id in seen:
            continue
        seen.add(run_id)
        status = "pending_review" if base and not adopted else artifact.status
        records.append(
            {
                "explanation": explanation,
                "explanation_adopted": adopted,
                "id": artifact.id,
                "run_id": run_id,
                "title": artifact.title,
                "status": status,
                "latest_review": {
                    key: getattr(review, key)
                    for key in ("decision", "reviewer", "note", "reviewed_at")
                }
                if review
                else None,
                "kind": "comparison" if comparison else value["kind"],
                "source_sha256": source,
                "result_sha256": value["result_sha256"],
                "engine": artifact.engine,
                "conclusion": comparison_summary(value)
                if comparison
                else value.get("summary", {}).get("title", "检测已完成"),
            }
        )
    return records, unavailable


def overview(db, case, scenario):
    documents = db.query(models.Document).filter_by(case_id=case.id).all()
    originals = [
        d
        for d in source_documents(documents)
        if d.storage_key and d.processing_status not in {"upload_failed", "parse_failed"}
    ]
    reports = [
        d
        for d in documents
        if is_derived_document(d)
        and from_json(d.parsed_json, {}).get("source_type") == "verified_legal_document"
    ]
    records, unavailable = verified_records(db, case, scenario)
    confirmed = sum(r["status"] == "confirmed" for r in records)
    params = {"matter": case.id, "reference": scenario["reference"]}
    if records:
        latest = next((r for r in reversed(records) if r["status"] == "confirmed"), records[-1])
        params["comparison" if latest["kind"] == "comparison" else "forensic"] = latest["run_id"]
    legal_href = "/legal-docs?" + urlencode(params)
    tool_href = scenario["tool"] + "?" + urlencode({"matter": case.id})
    milestones = [
        {
            "id": "originals",
            "title": "整理原件",
            "done": bool(originals or records),
            "href": tool_href,
        },
        {"id": "analysis", "title": "技术核验", "done": bool(records), "href": tool_href},
        {
            "id": "review",
            "title": "人工复核",
            "done": bool(records) and confirmed == len(records),
            "href": f"/content-matters/{case.id}#review",
        },
        {"id": "document", "title": "形成文书", "done": bool(reports), "href": legal_href},
    ]
    next_step = next((m for m in milestones if not m["done"]), None)
    return {
        "case_id": case.id,
        "title": case.title,
        "scenario": scenario,
        "created_at": case.created_at,
        "facts": case.raw_facts,
        "milestones": milestones,
        "next_step": next_step,
        "state": "ready" if next_step is None and not unavailable else "in_progress",
        "metrics": {
            "originals": len(
                {d.checksum or f"document:{d.id}" for d in originals}
                | {r["source_sha256"] for r in records}
            ),
            "analyses": len(records),
            "confirmed": confirmed,
            "documents": len(reports),
        },
        "records": records,
        "unavailable_artifact_ids": unavailable,
        "legal_href": legal_href,
        "tool_href": tool_href,
        "documents": [
            {
                "id": d.id,
                "title": d.filename,
                "report_id": from_json(d.parsed_json, {}).get("report_id"),
            }
            for d in reports
        ],
    }


class MatterCreate(BaseModel):
    scenario_id: str = Field(max_length=40)
    title: str = Field(min_length=1, max_length=255)
    facts: str = Field(default="", max_length=20000)

    @field_validator("title")
    @classmethod
    def title_required(cls, value):
        if not value.strip():
            raise ValueError("请填写任务名称。")
        return value.strip()


@router.get("/scenarios")
def scenarios():
    return SCENARIOS


@router.post("", status_code=201)
def create_matter(body: MatterCreate, db: Session = Depends(get_db)):
    scenario = scenario_by_id(body.scenario_id)
    case = create_case(
        db,
        schemas.CaseCreate(
            title=body.title,
            claimant="待识别",
            employer="待识别",
            case_type=scenario["case_type"],
            workflow_mode="ai_case",
            raw_facts=body.facts.strip(),
        ),
    )
    db.add(
        models.CaseWorkRecord(
            case_id=case.id,
            record_type="核验任务:" + scenario["id"],
            content=f"已建立{scenario['title']}任务。",
        )
    )
    db.commit()
    return overview(db, case, scenario)


@router.get("")
def list_matters(db: Session = Depends(get_db)):
    registered = db.query(models.CaseWorkRecord.case_id).filter(
        models.CaseWorkRecord.record_type.in_(["核验任务:" + s["id"] for s in SCENARIOS])
    )
    rows = (
        db.query(models.Case)
        .filter(
            models.Case.deleted_at.is_(None),
            models.Case.workflow_mode == "ai_case",
            or_(
                models.Case.case_type.in_([s["case_type"] for s in SCENARIOS]),
                models.Case.id.in_(registered),
            ),
        )
        .order_by(models.Case.created_at.desc())
        .all()
    )
    return [
        {
            "case_id": case.id,
            "title": case.title,
            "scenario_id": registered_scenario(db, case)["id"],
        }
        for case in rows
    ]


@router.get("/{case_id}")
def get_matter(case_id: int, db: Session = Depends(get_db)):
    return overview(db, *require_matter(db, case_id))


@router.get("/{case_id}/brief")
def matter_brief(case_id: int, format: str = "md", db: Session = Depends(get_db)):
    value = overview(db, *require_matter(db, case_id))
    if format == "json":
        content = json.dumps(value, ensure_ascii=False, indent=2, default=str)
    elif format == "md":
        lines = [
            f"# {value['title']}",
            "",
            value["scenario"]["title"],
            "",
            "## 当事人录入",
            value["facts"] or "尚未录入事实。",
            "",
            "## 办理进度",
        ]
        lines += [f"- [{'x' if m['done'] else ' '}] {m['title']}" for m in value["milestones"]]
        lines += ["", "## 技术记录"]
        for record in value["records"]:
            lines += [
                f"- {record['title']}：{record['conclusion']}；案件复核状态：{record['status']}",
                f"  - 原件 SHA-256：{record['source_sha256']}",
                f"  - 结果 SHA-256：{record['result_sha256']}",
            ]
        if not value["records"]:
            lines += ["尚无可校验的技术记录。"]
        lines += ["", "## 已归档文书"] + [f"- {d['title']}" for d in value["documents"]]
        if value["unavailable_artifact_ids"]:
            lines += ["", "部分归档记录无法完成原件与结果校验，未计入已完成核验。"]
        lines += [
            "",
            "## 下一步",
            value["next_step"]["title"] if value["next_step"] else "复核文书及附件后交付。",
        ]
        content = "\n".join(lines)
    else:
        raise HTTPException(422, "仅支持 md 或 json 格式。")
    return Response(
        content,
        media_type="application/json" if format == "json" else "text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="LexFlow-Matter-{case_id}.{format}"'
        },
    )
