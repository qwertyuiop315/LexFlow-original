"""Scoped consent ledger and independent dispatch queue. No excerpt or credential in SQL."""

import asyncio
import json
import time
from contextlib import closing
from uuid import uuid4
import httpx
from fastapi import HTTPException
import documents
import inference
import style_model
from provider import canonical, digest


def initialize(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS grants(
      id TEXT PRIMARY KEY, owner TEXT, material TEXT, filename TEXT, plan TEXT,
      fingerprint TEXT, expires REAL, state TEXT, job TEXT UNIQUE, approved REAL,
      dispatched REAL, finished REAL, response TEXT, revoked REAL);
    CREATE TABLE IF NOT EXISTS combined_reports(job TEXT PRIMARY KEY, report TEXT NOT NULL);
    CREATE UNIQUE INDEX IF NOT EXISTS one_attempt ON grants(owner,fingerprint)
      WHERE dispatched IS NOT NULL OR state='queued';
    UPDATE grants SET state='uncertain' WHERE state='sending';
    UPDATE grants SET state='expired' WHERE state IN ('queued','preview');
    """)


def collect(db):
    db.execute("DELETE FROM combined_reports WHERE job NOT IN (SELECT id FROM jobs)")
    db.execute(
        "DELETE FROM grants WHERE (job IS NULL AND expires<?) OR (job IS NOT NULL AND job NOT IN (SELECT id FROM jobs))",
        (time.time(),),
    )


def excerpt(home, sha, first, last):
    data = (home / (sha + ".docdata")).read_bytes()
    if digest(data) != sha:
        raise ValueError
    lines = documents.validate(data).split("\n")
    if not 1 <= first <= last <= len(lines):
        raise ValueError
    text = "\n".join(lines[first - 1 : last])
    if len(text) > 5000 or not style_model.eligible(text, "cn"):
        raise ValueError
    return text


def preview(db, home, user, body):
    cfg = inference.config(body.provider)
    if not cfg:
        raise HTTPException(503, "接收方未配置或已停用")
    material = str(body.material_id)
    row = db.execute(
        "SELECT sha FROM materials WHERE owner=? AND id=? AND ext='.docdata'",
        (user, material),
    ).fetchone()
    if not row:
        raise HTTPException(404, "无此文本")
    try:
        if documents.language(body.filename) not in ("txt", "md"):
            raise ValueError
        text = excerpt(home, row["sha"], body.first, body.last)
    except (OSError, ValueError) as exc:
        raise HTTPException(
            422, "请检查 TXT / MD 原件和行号，片段至少 80 个汉字、最多 5000 字符"
        ) from exc
    sha = digest(text.encode())
    plan = dict(
        target=cfg[0],
        source_sha256=row["sha"],
        excerpt_sha256=sha,
        first=body.first,
        last=body.last,
        characters=len(text),
        purpose="中文片段生成特征复核",
    )
    fingerprint = digest(canonical([body.provider, sha]))
    grant = str(uuid4())
    expires = time.time() + 300
    db.execute(
        "INSERT INTO grants(id,owner,material,filename,plan,fingerprint,expires,state) VALUES(?,?,?,?,?,?,?,'preview')",
        (
            grant,
            user,
            material,
            body.filename,
            canonical(plan).decode(),
            fingerprint,
            expires,
        ),
    )
    return dict(**plan, id=grant, material_id=material, expires=expires, text=text)


def lookup(db, user, id):
    row = db.execute(
        "SELECT * FROM grants WHERE owner=? AND id=?", (user, str(id))
    ).fetchone()
    if not row:
        raise HTTPException(404, "授权记录不存在")
    return row


def bind(db, user, body, job):
    row = lookup(db, user, body.approved_preview)
    plan = json.loads(row["plan"])
    cfg = inference.config(plan["target"]["provider"])
    if (
        row["state"] != "preview"
        or row["expires"] <= time.time()
        or row["material"] != str(body.material_id)
        or row["filename"] != body.filename
        or not cfg
        or cfg[0] != plan["target"]
    ):
        raise HTTPException(409, "预览已失效或材料、接收方发生变化，请重新预览")
    prior = db.execute(
        "SELECT job FROM grants WHERE owner=? AND fingerprint=? AND (dispatched IS NOT NULL OR state='queued')",
        (user, row["fingerprint"]),
    ).fetchone()
    if prior:
        raise HTTPException(
            409, "同一片段已有发送记录，已阻止重复请求。可继续仅在本地核验。"
        )
    db.execute(
        "UPDATE grants SET job=?,approved=?,state='queued' WHERE id=?",
        (job, time.time(), row["id"]),
    )


def revoke(db, job):
    db.execute(
        "UPDATE grants SET revoked=coalesce(revoked,?),state=CASE WHEN state IN ('queued','preview','sending') THEN 'revoked' ELSE state END WHERE id=?",
        (time.time(), str(job)),
    )


def status(row):
    state = row["state"]
    if state in ("preview", "queued") and row["expires"] <= time.time():
        state = "expired"
    return dict(
        id=row["id"],
        job=row["job"],
        state=state,
        expires=row["expires"],
        approved=row["approved"],
        dispatched=row["dispatched"],
        finished=row["finished"],
        revoked=row["revoked"],
        **json.loads(row["plan"]),
        result=json.loads(row["response"]) if row["response"] else None,
    )


def seal(db, job):
    # Both workers may finish first. Only the second can seal the pair.
    row = db.execute(
        "SELECT grants.*, jobs.result AS original FROM grants JOIN jobs ON jobs.id=grants.job WHERE job=? AND grants.state='completed' AND jobs.result IS NOT NULL",
        (job,),
    ).fetchone()
    if not row:
        return
    local = json.loads(row["original"])
    snapshot = status(row)
    snapshot.pop("revoked")
    result = dict(local, mode="hybrid", revision=2, remote=snapshot)
    result["previous_sha256"] = result.pop("result_sha256")
    result["result_sha256"] = digest(canonical(result))
    db.execute(
        "INSERT OR IGNORE INTO combined_reports VALUES(?,?)",
        (job, canonical(result).decode()),
    )


def combined(db, user, local):
    row = db.execute(
        "SELECT report FROM combined_reports JOIN jobs ON jobs.id=combined_reports.job WHERE owner=? AND job=?",
        (user, local["run_id"]),
    ).fetchone()
    if not row:
        raise HTTPException(409, "尚无可合并结果")
    report = json.loads(row[0])
    expected = report.pop("result_sha256", None)
    if (
        digest(canonical(report)) != expected
        or report["previous_sha256"] != local["result_sha256"]
        or report["remote"]["source_sha256"] != local["source_sha256"]
    ):
        raise HTTPException(409, "合并报告摘要不符")
    return dict(report, result_sha256=expected)


def claim(db, home):
    db.execute("BEGIN IMMEDIATE")
    row = db.execute(
        "SELECT * FROM grants WHERE state='queued' ORDER BY approved LIMIT 1"
    ).fetchone()
    if not row:
        db.commit()
        return None
    plan = json.loads(row["plan"])
    cfg = inference.config(plan["target"]["provider"])
    try:
        text = excerpt(home, plan["source_sha256"], plan["first"], plan["last"])
        if (
            not cfg
            or cfg[0] != plan["target"]
            or digest(text.encode()) != plan["excerpt_sha256"]
        ):
            raise ValueError
    except (OSError, ValueError):
        db.execute("UPDATE grants SET state='blocked' WHERE id=?", (row["id"],))
        db.commit()
        return None
    now = time.time()
    if row["expires"] <= now:
        db.execute("UPDATE grants SET state='expired' WHERE id=?", (row["id"],))
        db.commit()
        return None
    db.execute(
        "UPDATE grants SET state='sending',dispatched=? WHERE id=?", (now, row["id"])
    )
    db.commit()
    return *cfg, text, row["id"]


def finish(db, id, state, result):
    changed = db.execute(
        "UPDATE grants SET state=?,finished=?,response=? WHERE id=? AND state='sending'",
        (state, time.time(), canonical(result).decode() if result else None, id),
    )

    if changed.rowcount and state == "completed":
        seal(db, db.execute("SELECT job FROM grants WHERE id=?", (id,)).fetchone()[0])


async def worker(connect, home):
    while True:
        await asyncio.sleep(0.15)
        with closing(connect()) as db:
            args = claim(db, home)
        if not args:
            continue
        try:
            state, result = await inference.infer(*args)
        except (TimeoutError, httpx.HTTPError, OSError):
            state, result = "uncertain", None
        except Exception:
            state, result = "invalid", None
        with closing(connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            finish(db, args[-1], state, result)
            db.commit()
