"""Immutable, case-scoped function observations. Source bytes are always opt-in."""

import sqlite3
from hashlib import sha256

from sqlalchemy.orm import object_session

from ... import models
from ...clock import utc_now
from ...utils import from_json, to_json
from ..evidence_cards import digest, edition
from . import catalog, fingerprints, store

ENGINE = "repository-match-v1"


def locations_for(payload):
    report = payload["repository_match"]
    return {
        "S27": [
            {
                "side": f["side"],
                "path": f["path"],
                "start": span[field][0],
                "end": span[field][1],
                "file_hash": f["digest"],
                "snapshot_hash": report["origins"][f["side"]].get("sha256") or f["digest"],
            }
            for span in report["verification"]["ranges"]
            for field, f in (("left", report["left"]), ("right", report["right"]))
        ]
    }


def base_for(report):
    proof = report["verification"]
    n = len(proof["ranges"])
    return {
        "schema": "lexflow.software.cards.v1",
        "result_sha256": digest(report),
        "run_id": f"{report['index_id']}/{report['revision']}/{report['query']}/{report['position']}",
        "reading": "仅在指定版本及函数内核对。上游指纹过滤只影响检索排序。",
        "cards": [
            {
                "id": "S27",
                "title": "全仓检索对应区间",
                "observation": f"已定位对应区间 {n} 段，匹配词元 {proof['matched_tokens']} 个。",
                "support": "可对照所选两份源码的具体位置，结合上下文和来源复核。",
                "limit": "不代表全仓相似度、作者身份、复制方向或独创性。",
            }
        ],
    }


def freeze(case_id, idx, row_id, pos, retained):
    with idx.snapshot() as conn:
        q = idx._row(conn, row_id)
        if not 0 <= pos < len(q["candidates"]):
            raise FileNotFoundError
        hit = q["candidates"][pos]
        left, right = q["left"], hit["right"]
        a, b = idx._source(conn, left), idx._source(conn, right)
        proof = fingerprints.verify(left["path"], a, left, right["path"], b, right)
        if not proof or not hit["checked"] or proof != hit.get("verification"):
            raise store.Busy("请先预览并核验该候选，未定位区间不能加入复核")
        summary = idx._summary(conn)
        origins = {}
        upstream = []
        for item in summary["batches"]:
            side = item["side"]
            origin = {
                k: v
                for k, v in item["origin"].items()
                if k in ("kind", "sha256", "commit", "url", "ref")
            }
            if side == "U":
                upstream.append({"batch": item["batch"], **origin})
            elif item["batch"] == (left if side == "A" else right)["batch"]:
                origins[side] = origin
        report = {
            "case_id": case_id,
            "index_id": idx.id,
            "name": summary["name"],
            "revision": summary["revision"],
            "version": summary["version"],
            "query": row_id,
            "position": pos,
            "left": left,
            "right": right,
            "origins": origins,
            "upstream": upstream,
            "excluded": q["upstream"],
            "shared": hit["shared"],
            "score": hit["score"],
            "issues": q["issues"],
            "verification": proof,
            "check_mode": hit.get("check_mode", "automatic"),
            "retained": retained,
        }
        return report, (a, b)


def rows_for(db, case_id):
    return db.query(models.EvidenceArtifact).filter_by(
        case_id=case_id, engine=ENGINE, deleted_at=None
    )


def save_bytes(db, item, data):
    for side, raw in zip(("A", "B"), data, strict=True):
        db.add(
            models.RepositoryMatchSource(
                artifact_id=item.id, side=side, data=raw, digest=sha256(raw).hexdigest()
            )
        )


def add(db, case_id, idx, row_id, pos, retained):
    with idx.guard():
        report, data = freeze(case_id, idx, row_id, pos, retained)
        key = digest(report)
        previous = rows_for(db, case_id).filter_by(derived_sha256=key).first()
        if previous:
            return previous
        item = models.EvidenceArtifact(
            case_id=case_id,
            engine=ENGINE,
            created_by="repository-index",
            title=f"全仓区间 · {report['left']['name']} ↔ {report['right']['name']}"[:240],
            artifact_type="comparison",
            source_type="case_material",
            status="pending_review",
            storage_policy="local_case_store" if retained else "external_reference",
            source_sha256=report["left"]["digest"],
            derived_sha256=key,
            payload=to_json({"repository_match": report}),
        )
        db.add(item)
        db.flush()
        if retained:
            save_bytes(db, item, data)
        db.commit()
        return item


def invalidate(db, case_id, idx):
    """A changed corpus changes the retrieval context. Keep the old review for history."""
    revision = idx.summary()["revision"]
    for item in rows_for(db, case_id).filter(models.EvidenceArtifact.status != "superseded"):
        report = from_json(item.payload, {}).get("repository_match", {})
        if report.get("index_id") == idx.id and report.get("revision") != revision:
            item.status = "superseded"
            item.updated_at = utc_now()
    db.commit()


def report_of(item, payload):
    r = payload["repository_match"]
    if (
        item.engine != ENGINE
        or item.deleted_at
        or item.case_id != r["case_id"]
        or digest(r) != item.derived_sha256
        or item.source_sha256 != r["left"]["digest"]
    ):
        raise store.Busy("区间归档校验失败")
    return r


def saved(db, item, r):
    parts = {
        row.side: row
        for row in db.query(models.RepositoryMatchSource).filter_by(artifact_id=item.id)
    }
    if set(parts) != {"A", "B"}:
        raise store.Busy("保留的源码缺失，请补交两份原文件")
    output = []
    for side, field in (("A", "left"), ("B", "right")):
        part = parts[side]
        if part.digest != r[field]["digest"] or sha256(part.data).hexdigest() != part.digest:
            raise store.Busy("保留的源码摘要异常，请核查原件")
        output.append(part.data)
    return output


def current(db, item, r):
    if item.status == "superseded":
        raise store.Busy("索引材料已变更，仅供历史回看")
    idx = store.Repository(catalog.root(db), item.case_id, r["index_id"])
    if idx.path.is_file():
        try:
            with idx.connect() as conn:
                revision = conn.execute("SELECT revision FROM job").fetchone()[0]
            if revision != r["revision"]:
                raise store.Busy("材料版本已变更，需要重新采纳")
        except (sqlite3.Error, OSError) as exc:
            raise store.Busy("暂时无法核对索引版本") from exc
    return idx


def verify(item, payload):
    r = report_of(item, payload)
    db = object_session(item)
    if db is None:
        raise store.Busy("请在案件中核对该区间")
    current(db, item, r)
    if r["retained"]:
        saved(db, item, r)
    return base_for(r)


def originals(db, item, r):
    if r["retained"]:
        return saved(db, item, r)
    idx = current(db, item, r)
    if not idx.path.is_file():
        raise store.Busy("原索引已删除且未独立保存源码，请提供同摘要原件")
    with idx.snapshot() as conn:
        return idx._source(conn, r["left"]), idx._source(conn, r["right"])


def reproduce(r, data):
    a, b = data
    lft, rgt = r["left"], r["right"]
    if sha256(a).hexdigest() != lft["digest"] or sha256(b).hexdigest() != rgt["digest"]:
        raise store.Busy("文件与归档摘要不一致")
    proof = fingerprints.verify(lft["path"], a, lft, rgt["path"], b, rgt)
    if proof != r["verification"]:
        raise store.Busy("当前解析结果与原归档不同，请重新比较")
    return {
        "left": a[lft["first"] : lft["last"]].decode("utf-8"),
        "right": b[rgt["first"] : rgt["last"]].decode("utf-8"),
        "verification": proof,
        "version": store.version(),
    }


def issue_key(issue):
    return digest(
        [
            issue.id,
            issue.title,
            issue.description,
            issue.fact_version,
            issue.issue_version,
            str(issue.created_at),
        ]
    )


def decision(db, item, body):
    before = item.payload
    payload = from_json(before, {})
    r = report_of(item, payload)
    base = base_for(r)
    card = edition(base)
    if (
        body.sha256 != card["sha256"]
        or (item.reviews[-1].id if item.reviews else 0) != body.previous
    ):
        raise store.Busy("复核版本已变化，请刷新后再提交")
    if body.decision == "confirmed":
        current(db, item, r)
        reproduce(r, originals(db, item, r))
    issue = None
    if body.issue_id is not None:
        issue = (
            db.query(models.CaseIssue)
            .filter_by(id=body.issue_id, case_id=item.case_id, status="人工确认")
            .first()
        )
        if issue is None or body.issue_key != issue_key(issue):
            raise store.Busy("争点已变更，请刷新")
    review = models.EvidenceReview(
        artifact_id=item.id, decision=body.decision, reviewer=body.reviewer, note=body.note
    )
    db.add(review)
    db.flush()
    entry = {"tip": card["tip"], "sha256": card["sha256"], "reason": body.reason}
    if issue:
        entry["issue"] = {
            "id": issue.id,
            "key": issue_key(issue),
            "title": issue.title,
            "direction": body.direction,
        }
    payload.setdefault("explanation_reviews", {})[str(review.id)] = entry
    status = "confirmed" if body.decision == "confirmed" else "pending_review"
    changed = (
        db.query(models.EvidenceArtifact)
        .filter_by(id=item.id, deleted_at=None, payload=before, status=item.status)
        .update(
            {
                "payload": to_json(payload),
                "updated_at": utc_now(),
                "status": status if item.status != "superseded" else "superseded",
            },
            synchronize_session=False,
        )
    )
    if changed != 1:
        db.rollback()
        raise store.Busy("复核记录已变化，请刷新")
    db.commit()
    db.refresh(item)


def render(db, item):
    payload = from_json(item.payload, {})
    r = report_of(item, payload)
    card = edition(base_for(r))
    reviews = [
        dict(
            id=x.id,
            reviewer=x.reviewer,
            note=x.note,
            decision=x.decision,
            time=x.reviewed_at,
            **payload.get("explanation_reviews", {}).get(str(x.id), {}),
        )
        for x in item.reviews
    ]
    missing = False
    if r["retained"]:
        try:
            saved(db, item, r)
        except store.Busy:
            missing = True
    warning = None
    try:
        idx = current(db, item, r)
        if missing:
            warning = "原件缺失或摘要不符。请补交同一版本的 A、B 原文件，补齐前暂停引用。"
        elif not r["retained"] and not idx.path.is_file():
            warning = "未独立保存源码，已删除原索引。可提供同摘要原文件复验。"
    except store.Busy as exc:
        warning = str(exc)
    return {
        "id": item.id,
        "title": item.title,
        "report": r,
        "card": card,
        "reviews": reviews,
        "status": item.status,
        "missing": missing,
        "warning": warning,
        "created": item.created_at,
        "digest": item.derived_sha256,
    }
