"""Software comparisons share LexFlow access control, not the media job queues."""

import base64
import hashlib
import os
import subprocess
import threading
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .. import models
from ..clock import utc_now
from ..database import get_db
from ..services import software_comparison as service
from ..services.evidence_cards import adopted_lines, edition
from ..services.software_github import resolve
from ..services.software_insights import estimate, sketch
from ..utils import from_json, to_json

router = APIRouter(prefix="/software-comparisons", tags=["software-comparisons"])
_slot = threading.BoundedSemaphore(1)
_limit = 8 * 1024 * 1024


def require_local(request: Request):
    if not request.client or request.client.host not in {"127.0.0.1", "::1", "testclient"}:
        raise HTTPException(403, "软件作品比较仅支持本机工作台。")
    if (
        os.getenv("LEXFLOW_SOFTWARE_ISOLATED_ONLY") == "1"
        and request.method == "POST"
        and not request.scope["route"].path.endswith("/tools/isolated")
    ):
        raise HTTPException(403, "已开启隔离专用模式，请使用专项分析中的外部材料隔离比较。")


def check_case(db, case_id):
    case = (
        db.query(models.Case)
        .filter(models.Case.id == case_id, models.Case.deleted_at.is_(None))
        .first()
    )
    if not case:
        raise HTTPException(404, "案件不存在或已删除。")


def snapshot(upload):
    name = (upload.filename or "").replace("\\", "/").split("/")[-1]
    if not name or len(name) > 180 or not name.isprintable():
        raise HTTPException(422, "请检查上传文件名。")
    data = upload.file.read(_limit + 1)
    if len(data) > _limit:
        raise HTTPException(413, "每份上传文件不能超过 8 MiB。")
    return name, data


@router.post("/cases/{case_id}/search", dependencies=[Depends(require_local)])
def search(
    case_id: int,
    left: UploadFile | None = File(None),
    left_url: str | None = Form(None, max_length=400),
    db: Session = Depends(get_db),
):
    check_case(db, case_id)
    if not _slot.acquire(blocking=False):
        raise HTTPException(429, "已有分析任务运行中。")
    try:
        material, origin = resolve([(left, left_url)], snapshot)[0]
        query = service.analyze(material)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except subprocess.TimeoutExpired as error:
        raise HTTPException(504, "检索超时，请缩小范围。") from error
    except (OSError, RuntimeError) as error:
        raise HTTPException(503, "分析服务不可用。") from error
    finally:
        _slot.release()
    signature = sketch(query)
    rows = (
        db.query(models.EvidenceArtifact)
        .filter_by(
            case_id=case_id,
            deleted_at=None,
            engine="os-compare-v1",
            artifact_type="comparison",
            created_by="software-comparison",
        )
        .filter(models.EvidenceArtifact.status.in_(["pending_review", "confirmed"]))
        .order_by(models.EvidenceArtifact.id.desc())
        .limit(100)
    )
    matches, scanned, skipped = {}, 0, 0
    for artifact in rows:
        payload = from_json(artifact.payload, {})
        try:
            service.verify(artifact, payload)
        except (ValueError, TypeError, KeyError, IndexError):
            skipped += 1
            continue
        scanned += 1
        for profile in payload["software_report"]["profiles"][:2]:
            exact = profile["sha256"] == query["sha256"]
            score = 1 if exact else estimate(signature, profile.get("sketch"))
            if score:
                matches.setdefault(
                    profile["sha256"],
                    {
                        "artifact_id": artifact.id,
                        "name": profile["name"],
                        "exact": exact,
                        "score": score,
                    },
                )
    return {
        "scanned": scanned,
        "invalid": skipped,
        "origin": origin,
        "matches": sorted(matches.values(), key=lambda row: (-row["score"], -row["exact"]))[:10],
    }


@router.post("", dependencies=[Depends(require_local)])
def create_comparison(
    left: UploadFile | None = File(None),
    right: UploadFile | None = File(None),
    left_url: str | None = Form(None, max_length=400),
    right_url: str | None = Form(None, max_length=400),
    advanced: bool = Form(False),
    semantic: bool = Form(False),
    refactoring: bool = Form(False),
    professional: bool = Form(False),
    alignment: bool = Form(False),
    attribution: bool = Form(False),
    left_more: list[str] | None = Form(None),
    right_more: list[str] | None = Form(None),
    architecture: bool = Form(False),
    archaeology: bool = Form(False),
    baseline_url: str | None = Form(None, max_length=400),
    baseline: UploadFile | None = File(None),
    case_id: int | None = Form(None, gt=0),
    db: Session = Depends(get_db),
):
    if (
        os.getenv("LEXFLOW_OS_ROOT")
        and not (service.engine_src() / "os_compare_agent" / "analyzer.py").is_file()
    ):
        raise HTTPException(503, "未找到 OS 比较引擎，请配置 LEXFLOW_OS_ROOT。")
    if not _slot.acquire(blocking=False):
        raise HTTPException(429, "已有软件比较任务运行中，请稍后重试。")
    try:
        if case_id is not None:
            check_case(db, case_id)
        manifests = []
        if left_more or right_more:
            from ..services.software_p7.multi import resolve as multi

            materials, manifests = multi(
                [
                    (left, left_url, left_more or []),
                    (right, right_url, right_more or []),
                    (baseline, baseline_url, []),
                ],
                snapshot,
                attribution=attribution,
            )
        else:
            materials = resolve(
                [(left, left_url), (right, right_url), (baseline, baseline_url)], snapshot
            )
        snapshots = [item for item, _ in materials]
        previews = {}
        try:
            report = service.compare(
                snapshots,
                [origin for _, origin in materials],
                attribution=attribution,
                previews=previews,
            )
        except subprocess.TimeoutExpired as error:
            raise HTTPException(504, "分析超过 40 秒，请按模块缩小比较范围。") from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        except (OSError, RuntimeError) as error:
            raise HTTPException(503, "OS 引擎不可用，请检查路径和 Python 依赖。") from error
        if advanced:
            from ..services.software_p0.analysis import attach

            attach(report, snapshots, [origin for _, origin in materials])
            report["sha256"] = service.report_digest(report)
        if architecture:
            from ..services.software_p4 import attach as attach_architecture

            attach_architecture(report, snapshots, case_id)
            report["sha256"] = service.report_digest(report)
        if refactoring:
            from ..services.software_p3 import attach as attach_refactoring

            attach_refactoring(report, snapshots)
            report["sha256"] = service.report_digest(report)
        if semantic:
            from ..services.software_p2.local import attach as attach_semantic

            attach_semantic(report, snapshots, expanded=refactoring)
            report["sha256"] = service.report_digest(report)
        if archaeology:
            from ..services.software_p5 import attach as attach_archaeology

            attach_archaeology(report, snapshots)
            report["sha256"] = service.report_digest(report)
        for profile, entries in zip(report["profiles"], manifests, strict=False):
            if entries:
                profile["repositories"] = entries
        if professional or alignment:
            from ..services.software_p7 import attach as professional_analysis

            professional_analysis(report, snapshots, alignment=alignment)
        if professional or alignment or manifests:
            report["sha256"] = service.report_digest(report)
        artifact_id = None
        if case_id is not None:
            check_case(db, case_id)
            artifact = (
                db.query(models.EvidenceArtifact)
                .filter_by(
                    case_id=case_id,
                    deleted_at=None,
                    engine="os-compare-v1",
                    derived_sha256=report["sha256"],
                    artifact_type="comparison",
                    created_by="software-comparison",
                )
                .first()
            )
            if artifact is None:
                artifact = models.EvidenceArtifact(
                    case_id=case_id,
                    artifact_type="comparison",
                    title="软件作品技术比较 · " + snapshots[0][0],
                    engine="os-compare-v1",
                    source_type="external" if materials[0][1] else "upload",
                    storage_policy="local_case_store",
                    status="pending_review",
                    created_by="software-comparison",
                    source_sha256=report["profiles"][0]["sha256"],
                    derived_sha256=report["sha256"],
                    payload=to_json({"software_report": report}),
                )
                db.add(artifact)
                db.flush()
            artifact_id = artifact.id
            db.commit()
        result = (
            archived(db, artifact)
            if artifact_id
            else {
                "report": report,
                "artifact_id": None,
                "explanation": edition(service.evidence_base(report)),
            }
        )
        if previews:
            result["attribution_preview"] = previews
        if any(manifests):
            result["combined"] = {
                str(i): base64.b64encode(snapshots[i][1]).decode()
                for i, m in enumerate(manifests)
                if m
            }
        positions = report["pairs"] + report["ir_pairs"] + report["lineage"]["pairs"]
        for section in ("professional", "architecture", "refactoring", "semantic"):
            positions.extend(report.get(section, {}).get("pairs", []))
        expression = report.get("professional", {}).get("expression", {})
        positions.extend(expression.get("pairs", []))
        positions.extend(expression.get("alignment", {}).get("pairs", []))
        return {**result, "preview": service.preview(snapshots, positions)}
    finally:
        _slot.release()


@router.get("/cases/{case_id}", dependencies=[Depends(require_local)])
def list_reports(case_id: int, db: Session = Depends(get_db), artifact_id: int | None = None):
    check_case(db, case_id)
    rows = db.query(models.EvidenceArtifact).filter_by(
        case_id=case_id,
        deleted_at=None,
        engine="os-compare-v1",
        artifact_type="comparison",
        created_by="software-comparison",
    )
    # A citation can outlive the thirty most recent reports. Keep the case filters.
    if artifact_id is not None:
        rows = rows.filter_by(id=artifact_id)
    rows = rows.order_by(models.EvidenceArtifact.id.desc()).limit(30)
    results = []
    for artifact in rows:
        payload = from_json(artifact.payload, {})
        report = payload.get("software_report") if isinstance(payload, dict) else None
        if isinstance(report, dict) and report.get(
            "sha256"
        ) == artifact.derived_sha256 == service.report_digest(report):
            results.append(archived(db, artifact))
    return results


def archived(db, artifact):
    payload = from_json(artifact.payload, {})
    try:
        base = service.verify(artifact, payload)
    except (KeyError, ValueError, IndexError, TypeError) as error:
        raise HTTPException(409, "报告校验失败") from error
    review = (
        db.query(models.EvidenceReview)
        .filter_by(artifact_id=artifact.id)
        .order_by(models.EvidenceReview.id.desc())
        .first()
    )
    version = payload.get("explanation_reviews", {}).get(str(review.id)) if review else None
    explanation = edition(base, version["tip"] if version else "locate")
    confirmed = (
        review
        and review.decision == "confirmed"
        and artifact.status == "confirmed"
        and version
        and version["sha256"] == explanation["sha256"]
    )
    return {
        "artifact_id": artifact.id,
        "report": payload["software_report"],
        "explanation": explanation,
        "status": "confirmed" if confirmed else "pending_review",
        "review_id": review.id if review else None,
        "note": review.note if review else "",
        "decision": review.decision if review else None,
    }


class AttributionEdit(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    expected_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    region: str = Field(pattern=r"^[a-f0-9]{64}$")
    action: Literal["retain", "restore"]
    reviewer: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=500)


@router.post("/cases/{case_id}/{artifact_id}/attribution", dependencies=[Depends(require_local)])
def adjust_attribution(
    case_id: int, artifact_id: int, body: AttributionEdit, db: Session = Depends(get_db)
):
    """Only change the line-based attribution. A previous approval never follows an edit."""
    from ..services.software_attribution import adjust

    check_case(db, case_id)
    query = db.query(models.EvidenceArtifact).filter_by(
        id=artifact_id,
        case_id=case_id,
        deleted_at=None,
        engine="os-compare-v1",
        artifact_type="comparison",
        created_by="software-comparison",
    )
    artifact = query.with_for_update().first()
    if not artifact:
        raise HTTPException(404, "本案无此软件报告")
    current = archived(db, artifact)
    if current["report"]["sha256"] != body.expected_sha256:
        raise HTTPException(409, "报告已变化，请重新打开归档。")
    payload = from_json(artifact.payload, {})
    report = payload["software_report"]
    if "attribution" not in report:
        raise HTTPException(422, "此报告未启用组件归因。")
    now = utc_now()
    event = {
        **body.model_dump(exclude={"expected_sha256"}),
        "at": now.isoformat() + "Z",
        "parent": body.expected_sha256,
    }
    try:
        adjust(report["attribution"], event)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    report["sha256"] = service.report_digest(report)
    changed = query.filter_by(
        derived_sha256=body.expected_sha256, payload=artifact.payload, status=artifact.status
    ).update(
        {
            "payload": to_json(payload),
            "derived_sha256": report["sha256"],
            "status": "pending_review",
            "updated_at": now,
        },
        synchronize_session=False,
    )
    if changed != 1:
        db.rollback()
        raise HTTPException(409, "报告或采纳状态已变化，请刷新后重试。")
    db.add(
        models.EvidenceReview(
            artifact_id=artifact_id,
            reviewer=body.reviewer,
            decision="needs_more",
            note=f"上游区间 {body.region[:12]} 已调整，请重新复核。{body.reason}",
        )
    )
    db.commit()
    db.refresh(artifact)
    return archived(db, artifact)


class Attachment(BaseModel):
    explanation_sha256: str
    review_id: int


@router.post("/cases/{case_id}/{artifact_id}/document", dependencies=[Depends(require_local)])
def document(case_id: int, artifact_id: int, body: Attachment, db: Session = Depends(get_db)):
    check_case(db, case_id)
    artifact = (
        db.query(models.EvidenceArtifact)
        .filter_by(
            id=artifact_id,
            case_id=case_id,
            deleted_at=None,
            engine="os-compare-v1",
            artifact_type="comparison",
            created_by="software-comparison",
        )
        .with_for_update()
        .first()
    )
    if not artifact:
        raise HTTPException(404, "本案无此软件报告")
    result = archived(db, artifact)
    if (
        result["status"] != "confirmed"
        or result["explanation"]["sha256"] != body.explanation_sha256
        or result["review_id"] != body.review_id
    ):
        raise HTTPException(409, "请先复核并采纳当前版本")
    report = result["report"]
    review = db.get(models.EvidenceReview, body.review_id)
    lines = [
        "软件作品技术比较 · 证据说明",
        f"案件 #{case_id} · 证据 #{artifact_id} · 复核 #{review.id}",
        *[
            f"{role}  {profile['name']}  SHA-256 {profile['sha256']}"
            for role, profile in zip(
                ("作品 A", "作品 B", "共同上游"), report["profiles"], strict=False
            )
        ],
        *[
            f"{item['name']}  {item['github']['url']}/commit/{item['github']['commit']}"
            for item in report["profiles"]
            if item.get("github")
        ],
        *adopted_lines(result["explanation"]),
        report["limits"],
        f"复核人  {review.reviewer}  {review.reviewed_at}",
        "人工意见  " + (review.note or "未填写"),
        "本说明仅记录技术发现，供案件文书引用。",
    ]
    text = "\n\n".join(lines)
    checksum = hashlib.sha256(text.encode()).hexdigest()
    doc = (
        db.query(models.Document)
        .filter_by(case_id=case_id, checksum=checksum, processing_status="derived")
        .first()
    )
    if not doc:
        title = f"软件作品技术比较证据说明-{artifact_id}-{review.id}.txt"
        doc = models.Document(
            case_id=case_id,
            filename=title,
            original_filename=title,
            file_type="txt",
            raw_text=text,
            mime_type="text/plain",
            file_size=len(text.encode()),
            checksum=checksum,
            storage_provider="case_raw_facts",
            processing_status="derived",
            parsed_json=to_json(
                {
                    "source_type": "software_evidence",
                    "material_scope": "derived_output",
                    "artifact_id": artifact_id,
                    "review_id": review.id,
                    "explanation_sha256": body.explanation_sha256,
                }
            ),
        )
        db.add(doc)
        db.flush()
        db.add(
            models.EvidenceLink(
                artifact_id=artifact_id, target_type="document_section", target_id=str(doc.id)
            )
        )
        db.commit()
    return {"document_id": doc.id, "filename": doc.filename, "text": text}


@router.post("/cases/{case_id}/{artifact_id}/delivery", dependencies=[Depends(require_local)])
def delivery(case_id: int, artifact_id: int, body: Attachment, db: Session = Depends(get_db)):
    from ..services.software_p7.delivery import build

    check_case(db, case_id)
    artifact = (
        db.query(models.EvidenceArtifact)
        .filter_by(
            id=artifact_id,
            case_id=case_id,
            deleted_at=None,
            engine="os-compare-v1",
            artifact_type="comparison",
            created_by="software-comparison",
        )
        .first()
    )
    if not artifact:
        raise HTTPException(404, "本案无此软件报告")
    result = archived(db, artifact)
    if (
        result["status"] != "confirmed"
        or result["explanation"]["sha256"] != body.explanation_sha256
        or result["review_id"] != body.review_id
    ):
        raise HTTPException(409, "请先复核并采纳当前版本")
    if not _slot.acquire(blocking=False):
        raise HTTPException(429, "比较工作台繁忙，请稍后再试。")
    try:
        return build(case_id, result, db.get(models.EvidenceReview, body.review_id))
    except ImportError as exc:
        raise HTTPException(503, "请安装 requirements-software-p7.txt 中的报告依赖。") from exc
    finally:
        _slot.release()
