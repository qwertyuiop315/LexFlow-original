import remote
import inference
from typing import Literal
import asyncio
import documents
from contextlib import asynccontextmanager, closing
import hmac
import hashlib
import logging
import json
import os
from pathlib import Path
import sqlite3
import time
from datetime import datetime, timezone
from uuid import UUID, uuid4
from fastapi import FastAPI, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from media import identify, EXTENSIONS, MIB
from review import enrich
from provider import AICheck, Provider, TOOLS, canonical, digest

HOME = Path(os.environ.get("LEXFLOW_ORIGIN_DATA", TOOLS / "data")).resolve()
LIMIT = 16 * 1024 * 1024
engine: Provider = AICheck()
active: dict[str, asyncio.Task] = {}
CACHE_LIMIT = 512 * 1024 * 1024


def collect(db):
    cutoff = time.time() - 86400
    db.execute(
        "DELETE FROM jobs WHERE created < ? AND state NOT IN ('queued','running')",
        (cutoff,),
    )
    db.execute(
        "DELETE FROM materials WHERE created < ? AND id NOT IN (SELECT material FROM jobs)",
        (cutoff,),
    )
    sweep(db, cutoff)


def sweep(db, cutoff):
    """Drop whatever belonged to deleted jobs and materials, files included."""
    remote.collect(db)
    db.execute("DELETE FROM linked WHERE job NOT IN (SELECT id FROM jobs)")
    db.execute("DELETE FROM documents WHERE job NOT IN (SELECT id FROM jobs)")
    retained = {r[0] for r in db.execute("SELECT sha || ext FROM materials")}
    for path in HOME.iterdir():
        if (
            path.name not in retained
            and path.suffix in {*EXTENSIONS, ".part", ".docdata"}
            and len(path.stem) in (32, 64)
            and all(c in "0123456789abcdef" for c in path.stem)
        ):
            if path.suffix != ".part" or path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)


def connect():
    db = sqlite3.connect(HOME / "jobs.sqlite", isolation_level=None)
    db.row_factory = sqlite3.Row
    return db


def owner(
    x_origin_key: str = Header(...),
    x_origin_owner: str = Header(..., pattern="^[a-f0-9]{64}$"),
):
    key = os.getenv("LEXFLOW_ORIGIN_KEY", "")
    if not key or not hmac.compare_digest(key.encode(), x_origin_key.encode()):
        raise HTTPException(403, "无访问权限")
    return x_origin_owner


def initialize():
    HOME.mkdir(parents=True, exist_ok=True)
    with closing(connect()) as db:
        db.executescript("""CREATE TABLE IF NOT EXISTS materials(id TEXT PRIMARY KEY,owner TEXT,sha TEXT,ext TEXT,size INTEGER,created REAL,UNIQUE(owner,sha));
        CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,owner TEXT,material TEXT,operation TEXT,state TEXT,created REAL,result TEXT,UNIQUE(owner,operation));
        CREATE TABLE IF NOT EXISTS documents(job TEXT PRIMARY KEY,filename TEXT);
        CREATE TABLE IF NOT EXISTS linked(job TEXT PRIMARY KEY, snapshot TEXT);
        UPDATE jobs SET state='queued' WHERE state='running';""")

        remote.initialize(db)


def get_job(db, user, id):
    row = db.execute(
        "SELECT * FROM jobs WHERE owner=? AND id=?", (user, str(id))
    ).fetchone()
    if not row:
        raise HTTPException(404, "没有此任务")
    return row


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


async def worker():
    cleanup_at = 0
    while True:
        if time.monotonic() >= cleanup_at:
            with closing(connect()) as db:
                collect(db)
            cleanup_at = time.monotonic() + 600
        with closing(connect()) as db:
            row = db.execute(
                "SELECT jobs.id,sha,ext,size,snapshot,filename FROM jobs JOIN materials ON material=materials.id LEFT JOIN linked ON linked.job=jobs.id LEFT JOIN documents ON documents.job=jobs.id WHERE state='queued' ORDER BY jobs.created LIMIT 1"
            ).fetchone()
            if row:
                db.execute("UPDATE jobs SET state='running' WHERE id=?", (row["id"],))
        if not row:
            await asyncio.sleep(0.2)
            continue
        path = HOME / (row["sha"] + row["ext"])
        result = None
        state = "failed"
        started = time.monotonic()
        try:
            if await asyncio.to_thread(file_digest, path) != row["sha"]:
                raise ValueError("digest")
            doc = row["filename"]
            active[row["id"]] = asyncio.create_task(
                documents.detect(path, doc) if doc else engine.detect(path)
            )
            record = json.loads(row["snapshot"]) if row["snapshot"] else None
            try:
                analysis = await active[row["id"]]
            except (TimeoutError, ValueError, OSError, KeyError, TypeError):
                if not record:
                    raise
                analysis = dict(
                    engine="AICheck",
                    level="unavailable",
                    signals=[],
                    software=[],
                    raw_sha256=None,
                    card=dict(
                        observation="来源引擎未能完成核验，仅保留已有模型记录",
                        limit="来源凭证和元数据状态均未知。",
                    ),
                )
            if not doc:
                enrich(analysis, record)
            if await asyncio.to_thread(file_digest, path) != row["sha"]:
                raise ValueError("digest")
            report = dict(
                schema="lexflow.origin.v2",
                analyzed_at=datetime.now(timezone.utc).isoformat(),
                **(
                    {}
                    if doc
                    else dict(kind=EXTENSIONS[row["ext"]], format=row["ext"][1:])
                ),
                mode="local",
                elapsed_ms=round(1000 * (time.monotonic() - started)),
                run_id=row["id"],
                source_sha256=row["sha"],
                size=row["size"],
                **analysis,
            )
            result = canonical(
                dict(**report, result_sha256=digest(canonical(report)))
            ).decode()
            state = "partial" if analysis["level"] == "unavailable" else "completed"
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
        except Exception as exc:
            logging.warning("Origin job %s failed (%s)", row["id"], type(exc).__name__)
        finally:
            active.pop(row["id"], None)
        with closing(connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE jobs SET state=?,result=? WHERE id=? AND state='running'",
                (
                    state,
                    result,
                    row["id"],
                ),
            )

            if result and row["filename"]:
                remote.seal(db, row["id"])
            db.commit()


@asynccontextmanager
async def lifespan(app):
    initialize()
    task = asyncio.create_task(worker())
    outbound = asyncio.create_task(remote.worker(connect, HOME))
    try:
        yield
    finally:
        task.cancel()
        outbound.cancel()
        await asyncio.gather(task, outbound, return_exceptions=True)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/challenge")
def challenge(nonce: UUID):
    key = os.getenv("LEXFLOW_ORIGIN_KEY", "")
    if not key:
        raise HTTPException(403)
    return hmac.digest(key.encode(), nonce.bytes, "sha256").hex()


@app.get("/capabilities")
def capabilities(user=Depends(owner)):
    return dict(
        available=engine.available(),
        documents=os.getenv("LEXFLOW_ORIGIN_DOCUMENTS_DISABLED") != "1",
        mode="local",
        formats=["PNG", "JPEG", "WebP", "MP4", "WebM", "WAV", "MP3"],
        limits={"image": LIMIT, "audio": 50 * MIB, "video": 200 * MIB},
        limit=LIMIT,
    )


@app.post("/materials")
async def register(request: Request, user=Depends(owner)):
    temp = HOME / (uuid4().hex + ".part")
    size = 0
    hasher = hashlib.sha256()
    try:
        with temp.open("xb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > 200 * MIB:
                    raise HTTPException(413, "媒体文件超过 200 MiB")
                out.write(chunk)
                hasher.update(chunk)
        if request.query_params.get("document") == "1":
            if os.getenv("LEXFLOW_ORIGIN_DOCUMENTS_DISABLED") == "1":
                raise HTTPException(503, "文本分析未启用")
            if size > documents.LIMIT:
                raise HTTPException(413, "文本或代码上限 512 KiB")
            try:
                documents.validate(temp.read_bytes())
            except ValueError as e:
                raise HTTPException(422, str(e)) from e
            ext = ".docdata"
        else:
            ext = identify(temp, size, LIMIT)
        return store(user, temp, ext, size, hasher.hexdigest())
    finally:
        temp.unlink(missing_ok=True)


def store(user, temp, ext, size, sha):
    with closing(connect()) as db:
        if (
            not db.execute(
                "SELECT 1 FROM materials WHERE owner=? AND sha=?", (user, sha)
            ).fetchone()
            and db.execute("SELECT COALESCE(sum(size),0) FROM materials").fetchone()[0]
            + size
            > CACHE_LIMIT
        ):
            raise HTTPException(429, "媒体缓存已满，请等待临时材料清理后重试")
    path = HOME / (sha + ext)
    if not path.exists() or file_digest(path) != sha:
        temp.replace(path)
    with closing(connect()) as db:
        db.execute(
            "INSERT INTO materials VALUES(?,?,?,?,?,?) ON CONFLICT(owner,sha) DO UPDATE SET created=excluded.created",
            (str(uuid4()), user, sha, ext, size, time.time()),
        )
        return dict(
            db.execute(
                "SELECT id,sha,size FROM materials WHERE owner=? AND sha=?", (user, sha)
            ).fetchone()
        )


class Preview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    material_id: UUID
    filename: str
    provider: Literal["private", "sapling"]
    first: int
    last: int


class Start(BaseModel):
    approved_preview: UUID | None = None
    model_config = ConfigDict(extra="forbid")
    material_id: UUID
    operation_id: UUID
    record: dict | None = None
    filename: str | None = None


@app.post("/runs")
async def start(body: Start, user=Depends(owner)):
    with closing(connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            "SELECT * FROM jobs WHERE owner=? AND operation=?",
            (user, str(body.operation_id)),
        ).fetchone()
        snapshot = canonical(body.record).decode() if body.record else None
        if previous:
            grant = db.execute(
                "SELECT id FROM grants WHERE job=?", (previous["id"],)
            ).fetchone()
            if (grant[0] if grant else None) != (
                str(body.approved_preview) if body.approved_preview else None
            ):
                raise HTTPException(409, "请求与原授权不一致")
            prior = db.execute(
                "SELECT filename FROM documents WHERE job=?", (previous["id"],)
            ).fetchone()
            if (prior[0] if prior else None) != body.filename:
                raise HTTPException(409, "文件名不一致")
            link = db.execute(
                "SELECT snapshot FROM linked WHERE job=?", (previous["id"],)
            ).fetchone()
            if (link[0] if link else None) != snapshot:
                raise HTTPException(409, "请求与原任务引用不一致")
            if previous["material"] != str(body.material_id):
                raise HTTPException(409, "请求编号已使用")
            return dict(id=previous["id"], state=previous["state"])
        material = db.execute(
            "SELECT sha,ext FROM materials WHERE owner=? AND id=?",
            (user, str(body.material_id)),
        ).fetchone()
        if not material:
            raise HTTPException(404, "材料不可用")
        if material["ext"] == ".docdata":
            if os.getenv("LEXFLOW_ORIGIN_DOCUMENTS_DISABLED") == "1":
                raise HTTPException(503, "文本分析未启用")
            if body.record:
                raise HTTPException(422, "不能绑定媒体记录")
            try:
                documents.language(body.filename)
            except ValueError as e:
                raise HTTPException(422, str(e)) from e
        elif body.filename is not None:
            raise HTTPException(422, "材料类型不一致")
        if body.record and (
            body.record["source_sha256"] != material["sha"]
            or body.record["kind"] != EXTENSIONS[material["ext"]]
        ):
            raise HTTPException(409, "材料与模型记录不匹配")
        if not body.filename and not body.record and not engine.available():
            raise HTTPException(503, "AICheck 未安装或校验失败")
        if (
            db.execute(
                "SELECT COUNT(*) FROM jobs WHERE state IN ('running','queued')"
            ).fetchone()[0]
            >= 8
        ):
            raise HTTPException(429, "队列已满，请稍后重试")
        id = str(uuid4())
        if body.approved_preview:
            remote.bind(db, user, body, id)
        db.execute(
            "INSERT INTO jobs VALUES(?,?,?,?,?,?,NULL)",
            (
                id,
                user,
                str(body.material_id),
                str(body.operation_id),
                "queued",
                time.time(),
            ),
        )
        if body.filename:
            db.execute("INSERT INTO documents VALUES(?,?)", (id, body.filename))
        if snapshot:
            db.execute("INSERT INTO linked VALUES(?,?)", (id, snapshot))
        db.commit()
        return dict(id=id, state="queued")


@app.get("/runs/{id}")
def status(id: UUID, user=Depends(owner)):
    with closing(connect()) as db:
        row = get_job(db, user, id)
        return dict(id=str(id), state=row["state"])


@app.get("/runs/{id}/results")
def results(id: UUID, user=Depends(owner)):
    with closing(connect()) as db:
        row = get_job(db, user, id)
        if row["state"] not in ("completed", "partial"):
            raise HTTPException(409, "任务未完成")
        value = json.loads(row["result"])
        expected = value.pop("result_sha256")
        if digest(canonical(value)) != expected:
            raise HTTPException(409, "报告摘要不一致")
        return dict(**value, result_sha256=expected)


@app.post("/runs/{id}/cancel")
async def cancel(id: UUID, user=Depends(owner)):
    with closing(connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        get_job(db, user, id)
        if grant := db.execute(
            "SELECT id FROM grants WHERE job=?", (str(id),)
        ).fetchone():
            remote.revoke(db, grant[0])
        db.execute(
            "UPDATE jobs SET state='cancelled' WHERE id=? AND state IN ('queued','running')",
            (str(id),),
        )
        db.commit()
        if task := active.get(str(id)):
            task.cancel()
        return dict(id=str(id), state=get_job(db, user, id)["state"])


@app.delete("/runs/{id}")
def forget(id: UUID, user=Depends(owner)):
    """Delete a finished run, and its original unless another run still needs it."""
    with closing(connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        row = get_job(db, user, id)
        if row["state"] in ("queued", "running"):
            raise HTTPException(409, "任务还没有结束")
        db.execute("DELETE FROM jobs WHERE id=?", (str(id),))
        db.execute(
            "DELETE FROM materials WHERE id=? AND id NOT IN (SELECT material FROM jobs)",
            (row["material"],),
        )
        sweep(db, time.time() - 86400)
        db.commit()
        return dict(id=str(id), state="deleted")


@app.get("/providers")
def providers(user=Depends(owner)):
    return [cfg[0] for name in inference.NAMES if (cfg := inference.config(name))]


@app.post("/previews")
def preview(body: Preview, user=Depends(owner)):
    with closing(connect()) as db:
        return remote.preview(db, HOME, user, body)


@app.get("/previews/{id}")
def consent(id: UUID, user=Depends(owner)):
    with closing(connect()) as db:
        return remote.status(remote.lookup(db, user, id))


@app.post("/previews/{id}/revoke")
async def withdraw(id: UUID, user=Depends(owner)):
    with closing(connect()) as db:
        remote.lookup(db, user, id)
        remote.revoke(db, id)
        return remote.status(remote.lookup(db, user, id))


@app.get("/runs/{id}/combined")
def combined(id: UUID, user=Depends(owner)):
    with closing(connect()) as db:
        return remote.combined(db, user, results(id, user))


@app.post("/runs/{id}/verify/{revision}")
def verify_archive(id: UUID, revision: int, user=Depends(owner)):
    if revision not in (1, 2):
        raise HTTPException(422, "无效报告版本")
    report = results(id, user) if revision == 1 else combined(id, user)
    with closing(connect()) as db:
        job = get_job(db, user, id)
        m = db.execute(
            "SELECT sha,ext FROM materials WHERE owner=? AND id=?",
            (user, job["material"]),
        ).fetchone()
    try:
        if (
            m
            and m["sha"] == report["source_sha256"]
            and file_digest(HOME / (m["sha"] + m["ext"])) == m["sha"]
        ):
            return report
    except OSError:
        pass
    raise HTTPException(409, "原件无法核验，请重新提交")
