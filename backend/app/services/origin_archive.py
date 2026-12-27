"""Case-bound snapshots of verified origin measurements. No original bytes or credentials."""

import os
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..clock import utc_now
from ..models import Case, EvidenceArtifact, EvidenceReview
from ..utils import from_json, to_json
from .evidence_cards import digest, edition

ENGINE = "lexflow-origin-v1"
KINDS = {
    "text": "中文文本",
    "code": "源码",
    "image": "图片",
    "audio": "音频",
    "video": "视频",
}


class Archive(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Literal[1, 2]
    result_sha256: str = Field(pattern="^[a-f0-9]{64}$")


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reviewer: str = Field(min_length=1, max_length=100)
    note: str = Field(min_length=1, max_length=1500)
    decision: Literal["confirmed", "rejected", "needs_more"]
    tip: Literal["locate", "source", "limits"]
    version: str = Field(pattern="^[a-f0-9]{64}$")
    previous: int = Field(ge=0)


def enabled():
    return os.getenv("LEXFLOW_ORIGIN_REVIEW_DISABLED") != "1"


def cards(r, case_id):
    checksum = r["result_sha256"]
    if digest({k: v for k, v in r.items() if k != "result_sha256"}) != checksum:
        raise ValueError("digest")
    c = r["card"]
    entries = [
        {
            "id": "A1",
            "observation": c["observation"],
            "support": c["support"],
            "limit": c["limit"] + " 技术结果不能单独确定证据效力。",
        }
    ]
    doc = r.get("document")
    if doc:
        units = doc["units"]
        hits = [u for u in units if u.get("tags")]
        loc = "、".join(f"{u['start']}–{u['end']}" for u in hits[:5])
        entries.append(
            {
                "id": "A2",
                "observation": f"共 {len(units)} 个单元，{len(hits)} 个含复核标记。"
                + (f"优先核对行号 {loc}。" if hits else ""),
                "support": "对照相应原文、引用上下文、修订及提交记录。",
                "limit": "模板、引用及自动化工具可能影响结果。未评分单元不能按零分计算。",
            }
        )
    coverage = r.get("coverage") or {}
    if conflicts := coverage.get("conflicts"):
        entries.append(
            {
                "id": "A3",
                "observation": f"有 {len(conflicts)} 处模型分歧或时间窗重叠。",
                "support": "按报告定位回放原始片段，分别核对音轨和画面。",
                "limit": "分歧未解决前不能据此确认合成来源。",
            }
        )
    if remote := r.get("remote"):
        if (
            remote["job"] != r["run_id"]
            or remote["source_sha256"] != r["source_sha256"]
            or remote["state"] != "completed"
        ):
            raise ValueError("remote")
        result = remote["result"]
        entries.append(
            {
                "id": "A4",
                "observation": f"{remote['target']['recipient']} 对第 {remote['first']}–{remote['last']} 行返回原始分数 {result['score']}。"
                + ("服务提示低置信度。" if result["low_confidence"] else ""),
                "support": "仅供复核本次授权范围内的片段。",
                "limit": "不可推算全文 AI 比例。相同模型重复检测不能提供独立佐证。",
            }
        )
    return {
        "schema": "lexflow.origin.cards.v1",
        "case_id": case_id,
        "run_id": r["run_id"],
        "source_sha256": r["source_sha256"],
        "result_sha256": checksum,
        "cards": entries,
        "reading": c["alternative"],
        "next": c["next"],
    }


def verify(a, p):
    r = p["origin_report"]
    base = cards(r, a.case_id)
    if (
        a.engine != ENGINE
        or a.created_by != "ai-origin"
        or a.source_sha256 != r["source_sha256"]
        or a.derived_sha256 != r["result_sha256"]
        or p["evidence_cards"] != base
        or p["run_id"] != r["run_id"]
    ):
        raise ValueError("archive")
    return base


def verified(a):
    try:
        p = from_json(a.payload, {})
        return p, verify(a, p)
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(409, "归档报告或事实卡校验失败") from exc


def query(db, case_id):
    return db.query(EvidenceArtifact).filter_by(case_id=case_id, engine=ENGINE, deleted_at=None)


def archive(db, case_id, r):
    # Serialize archive creation per case, including SQLite without FOR UPDATE.
    if (
        not db.query(Case)
        .filter_by(id=case_id, deleted_at=None)
        .update({Case.title: Case.title}, synchronize_session=False)
    ):
        raise HTTPException(404, "案件已删除")
    existing = query(db, case_id).filter_by(derived_sha256=r["result_sha256"]).first()
    if existing:
        verified(existing)
        db.commit()
        return existing.id
    p = {
        "origin_report": r,
        "evidence_cards": cards(r, case_id),
        "explanation_reviews": {},
        "run_id": r["run_id"],
    }
    a = EvidenceArtifact(
        case_id=case_id,
        artifact_type="detection",
        title=f"{KINDS[r['kind']]}来源分析 · V{r.get('revision', 1)} · {r['source_sha256'][:10]}",
        engine=ENGINE,
        created_by="ai-origin",
        storage_policy="local_case_store",
        source_type="case_material" if r.get("record") else "upload",
        source_sha256=r["source_sha256"],
        derived_sha256=r["result_sha256"],
        size=r["size"],
        status="pending_review",
        payload=to_json(p),
    )
    db.add(a)
    db.commit()
    return a.id


def detail(a):
    p, base = verified(a)
    versions = {tip: edition(base, tip) for tip in ("locate", "source", "limits")}
    history = []
    for review in sorted(a.reviews, key=lambda row: row.id, reverse=True):
        snap = p["explanation_reviews"].get(str(review.id), {})
        if snap.get("tip") not in versions or snap.get("sha256") != versions[snap["tip"]]["sha256"]:
            raise HTTPException(409, "历史复核版本不符")
        history.append(
            dict(
                id=review.id,
                reviewer=review.reviewer,
                decision=review.decision,
                note=review.note,
                at=review.reviewed_at,
                **snap,
            )
        )
    return {
        "id": a.id,
        "title": a.title,
        "status": a.status,
        "versions": versions,
        "history": history,
    }


def review(db, a, body):
    info = detail(a)
    previous = info["history"][0]["id"] if info["history"] else 0
    version = info["versions"][body.tip]
    if previous != body.previous or version["sha256"] != body.version:
        raise HTTPException(409, "复核版本已经变化，请刷新后重读")
    p = from_json(a.payload, {})
    row = EvidenceReview(
        artifact_id=a.id, reviewer=body.reviewer, decision=body.decision, note=body.note
    )
    db.add(row)
    db.flush()
    p["explanation_reviews"][str(row.id)] = {"tip": body.tip, "sha256": body.version}
    changed = (
        query(db, a.case_id)
        .filter_by(id=a.id, payload=a.payload, status=a.status)
        .update(
            {
                "payload": to_json(p),
                "updated_at": utc_now(),
                "status": "confirmed" if body.decision == "confirmed" else "pending_review",
            },
            synchronize_session=False,
        )
    )
    if not changed:
        db.rollback()
        raise HTTPException(409, "有其他复核提交，请刷新后重读")
    db.commit()
    db.expire_all()
    return detail(a)
