"""Fragment history inside one case index. A graph describes observations only."""

import json
import re
import time
from collections import Counter
from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import PurePosixPath
from typing import Annotated, Literal

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .. import software_github
from . import fingerprints, fragment, store

VERSION = "fragment-history-v1"
MAX_FILES = 4096
MAX_BYTES = 32 * 1024**2
MAX_HITS = 48
MAX_SECONDS = 40
MAX_STORED = 100
Key = Annotated[str, Field(pattern="^[0-9a-f]{24}$")]
Digest = Annotated[str, Field(pattern="^[0-9a-f]{64}$")]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: int = Field(ge=0, strict=True)


class Focus(Request):
    file_id: int = Field(ge=1, le=2**63 - 1, strict=True)
    digest: Digest
    start: int = Field(ge=1, le=524289, strict=True)
    end: int = Field(ge=1, le=524289, strict=True)


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: Key
    kind: Literal["snapshot", "release", "delivery", "commit"] = "snapshot"
    observed: date | None = None
    reference: str = Field(default="", max_length=200)
    parents: list[Key] = Field(default_factory=list, max_length=23)
    gap: bool = Field(default=False, strict=True)


class Trace(Focus):
    nodes: list[Node] = Field(min_length=2, max_length=24)
    title: str = Field(default="", max_length=100)


def _hash(doc):
    return sha256(
        json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def _exists(db, table):
    return bool(
        db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    )


def _check(db, revision):
    if db.execute("SELECT revision FROM job").fetchone()[0] != revision:
        raise store.Busy("索引材料已变化，请刷新后重新选取。")


def _versions(db):
    groups = {}
    for row in db.execute("""SELECT b.*,count(f.id) AS count,coalesce(sum(f.size),0) AS size
            FROM batches b LEFT JOIN files f USING(side,batch)
            GROUP BY b.side,b.batch ORDER BY b.side,b.batch"""):
        src = json.loads(row["origin"])
        label = src.get("group") or row["batch"]
        key = _hash([row["side"], bool(src.get("group")), label])[:24]
        item = groups.setdefault(
            key,
            {
                "id": key,
                "side": row["side"],
                "label": label,
                "source": src["kind"],
                "batches": [],
                "files": 0,
                "size": 0,
                "ignored": 0,
                "commit": src.get("commit"),
                "url": src.get("url"),
                "git": None,
                "incomplete": False,
            },
        )
        item["files"] += row["count"]
        item["size"] += row["size"]
        item["ignored"] += row["ignored"]
        item["batches"].append(
            {
                "batch": row["batch"],
                "sha256": src.get("sha256"),
                "part": src.get("part"),
                "parts": src.get("parts"),
                "upload_id": src.get("upload_id"),
            }
        )
    metadata = {}
    if _exists(db, "evolution_commits"):
        metadata = dict(db.execute("SELECT sha,doc FROM evolution_commits"))
    for item in groups.values():
        parts = item["batches"]
        uploads = {b["upload_id"] for b in parts}
        item["incomplete"] = (
            any(b["parts"] and b["parts"] != len(parts) for b in parts)
            or len(uploads) > 1
            or (len(parts) > 1 and None in uploads)
        )
        if item["commit"] in metadata:
            item["git"] = json.loads(metadata[item["commit"]])
    return groups


def catalog(idx):
    with idx.connect() as db:
        db.execute("BEGIN")
        revision = db.execute("SELECT revision FROM job").fetchone()[0]
        saved = []
        if _exists(db, "evolution_reports"):
            saved = [
                dict(row)
                for row in db.execute(
                    "SELECT sha,title,revision,created FROM evolution_reports ORDER BY rowid DESC"
                )
            ]
        return {"revision": revision, "versions": list(_versions(db).values()), "saved": saved}


def _node(db, revision, key):
    _check(db, revision)
    version = _versions(db).get(key)
    if not version:
        raise FileNotFoundError
    return version


def _files(db, version):
    batches = {b["batch"] for b in version["batches"]}
    for row in db.execute(
        "SELECT id AS file_id,side,batch,path,digest,size FROM files WHERE side=? ORDER BY path,batch",
        (version["side"],),
    ):
        if row["batch"] in batches:
            yield dict(row)


def files(idx, revision, key, q, offset):
    with idx.connect() as db:
        db.execute("BEGIN")
        version = _node(db, revision, key)
        rows = [r for r in _files(db, version) if q.casefold() in r["path"].casefold()]
        return {"total": len(rows), "items": rows[offset : offset + 100]}


def _read(db, focus):
    _check(db, focus.revision)
    row = db.execute(
        "SELECT id AS file_id,side,batch,path,digest FROM files WHERE id=? AND digest=?",
        (focus.file_id, focus.digest),
    ).fetchone()
    if not row:
        raise FileNotFoundError
    raw = store.Repository._source(db, row)
    try:
        text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError as exc:
        raise ValueError("当前文件无法按 UTF-8 预览") from exc
    if "\x00" in text:
        raise ValueError("当前文件不是文本")
    if focus.end < focus.start:
        raise ValueError("结束行不能早于起始行")
    return dict(row), raw, text.split("\n")


def preview(idx, focus):
    with idx.connect() as db:
        db.execute("BEGIN")
        row, _, lines = _read(db, focus)
        if focus.start > len(lines):
            raise ValueError("起始行超出文件范围")
        end = min(len(lines), focus.end, focus.start + 299)
        text = "\n".join(lines[focus.start - 1 : end])
        return {**row, "text": text, "start": focus.start, "end": end, "total": len(lines)}


def _remote(version):
    """Read only a server-pinned public commit. No local code or notes go into the request."""
    repo, ref = software_github.repository(version["url"])
    commit = version["commit"]
    if ref != "HEAD" or not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("提交编号无效")
    try:
        with httpx.Client(follow_redirects=False, trust_env=False, timeout=6) as client:
            body = software_github.read(
                client,
                f"https://api.github.com/repos/{repo}/git/commits/{commit}",
                1024 * 1024,
                time.monotonic() + 12,
                "application/vnd.github+json",
            )
        result = json.loads(body)
        parents = [r["sha"] for r in result["parents"]]
        when = datetime.fromisoformat(result["committer"]["date"])
        if (
            result["sha"] != commit
            or when.tzinfo is None
            or len(parents) > 64
            or commit in parents
            or len(set(parents)) != len(parents)
            or not all(re.fullmatch("[0-9a-f]{40}", s) for s in parents)
        ):
            raise ValueError
        return {
            "parents": parents,
            "committed": when.astimezone(UTC).isoformat(),
            "response_sha256": sha256(body).hexdigest(),
        }
    except (ValueError, TypeError, KeyError, httpx.HTTPError, OverflowError, RecursionError) as exc:
        raise HTTPException(502, "未能核实提交时间和父提交，请重试或按历史空白处理。") from exc


def github(idx, key, revision):
    with idx.connect() as db:
        db.execute("BEGIN")
        version = _node(db, revision, key)
        if version["source"] != "github":
            raise ValueError("只有已导入的公开 GitHub 提交可查父提交")
        if version["git"]:
            return version["git"]
    info = _remote(version)
    with idx.guard(), idx.connect() as db, db:
        db.execute("BEGIN IMMEDIATE")
        _check(db, revision)
        db.execute(
            "CREATE TABLE IF NOT EXISTS evolution_commits(sha TEXT PRIMARY KEY,doc TEXT NOT NULL)"
        )
        db.execute(
            "INSERT OR IGNORE INTO evolution_commits VALUES (?,?)",
            (version["commit"], store.dump(info)),
        )
        return json.loads(
            db.execute(
                "SELECT doc FROM evolution_commits WHERE sha=?", (version["commit"],)
            ).fetchone()[0]
        )


def _graph(available, selected):
    nodes = {}
    for config in selected:
        if (
            config.id in nodes
            or config.id not in available
            or len(set(config.parents)) != len(config.parents)
        ):
            raise ValueError("版本不存在或重复，请检查前序关系")
        if config.reference and not config.reference.isprintable():
            raise ValueError("请使用单行交付记录或版本说明")
        v = available[config.id]
        if v["commit"] and (config.observed or config.parents):
            raise ValueError("公开提交的时间和父节点仅使用已读取的 Git 记录")
        if not v["commit"] and config.kind == "commit":
            raise ValueError("未核实的本地材料请按快照或交付记录标记")
        item = {**v, **config.model_dump(mode="json"), "missing": [], "warnings": []}
        if v["commit"]:
            item["kind"] = "commit"
            if v["git"]:
                item["observed"] = v["git"]["committed"][:10]
            else:
                item["gap"] = True
                item["warnings"].append("未读取父提交，提交时间和上游分支未知")
        if item["incomplete"]:
            item["warnings"].append("目录分片缺失或无法确认同次上传，请重新导入完整目录")
        nodes[config.id] = item
    commits = {}
    for k, row in nodes.items():
        if row["commit"]:
            if row["commit"] in commits:
                raise ValueError("选择了同一提交的多个副本，请只选一个")
            commits[row["commit"]] = k
    for row in nodes.values():
        if row["git"]:
            for sha in row["git"]["parents"]:
                if sha in commits:
                    row["parents"].append(commits[sha])
                else:
                    row["missing"].append(sha)
        for parent in row["parents"]:
            if parent not in nodes:
                raise ValueError("前序版本不在本次选择范围内")
            before = nodes[parent]["observed"]
            if before and row["observed"] and before > row["observed"]:
                row["warnings"].append("前序日期晚于当前日期，请核对记录，不能据日期推断先后")
    ordered = {}
    while len(ordered) < len(nodes):
        ready = [
            r
            for k, r in nodes.items()
            if k not in ordered and all(p in ordered for p in r["parents"])
        ]
        if not ready:
            raise ValueError("前序关系存在循环，请检查关联")
        item = min(ready, key=lambda n: (n["observed"] or "9999-12-31", n["label"], n["id"]))
        ordered[item["id"]] = item
    return ordered


def _shared(a, b):
    """Overlap on the anchor, never just a shared name or target line number."""
    first, second = a["anchor_tokens"], b["anchor_tokens"]
    i = j = total = 0
    while i < len(first) and j < len(second):
        start, end = first[i]
        left, right = second[j]
        total += max(0, min(end, right) - max(start, left))
        if end <= right:
            i += 1
        else:
            j += 1
    return total


def _location_changes(a, b):
    changes = []
    if a["path"] != b["path"]:
        changes.append("路径变化")
    if a["name"] and b["name"] and a["name"] != b["name"]:
        changes.append("函数改名候选")
    if a["digest"] != b["digest"] and (a["method"] == "partial" or b["method"] == "partial"):
        changes.append("局部变化待核")
    if a["start"] != b["start"]:
        changes.append("行号变化")

    return changes


def _relation(before, after, focus):
    if not before["hits"] or not after["hits"]:
        return ["存在未定位版本，无法判断连续性"]
    pairs = []
    for a in before["hits"]:
        for b in after["hits"]:
            shared = _shared(a, b)
            if shared >= max(6, min(a["matched_tokens"], b["matched_tokens"]) * 0.5):
                pairs.append((shared, a, b))
    if not pairs:
        return ["对应到片段的不同部分，连续性待核"]

    # A new copy sorting before the original is not evidence of a move.
    def rank(pair):
        shared, a, b = pair
        return (shared, a["path"] == b["path"], a["name"] == b["name"], a["digest"] == b["digest"])

    strongest = max(map(rank, pairs))
    tied = [pair for pair in pairs if rank(pair) == strongest]
    _, a, b = tied[0]
    changes = []
    if len(tied) > 1:
        changes.append("多组对应并列，逐处核对")
    if len(tied) == 1:
        changes.extend(_location_changes(a, b))

    def branching(source, target):
        for h in source["hits"]:
            related = [
                p
                for p in target["hits"]
                if _shared(h, p) >= max(6, min(h["matched_tokens"], p["matched_tokens"]) * 0.5)
            ]
            if (
                len(related) > 1
                and focus.coverage(related) >= max(x["coverage"] for x in related) + 0.12
            ):
                return True
        return False

    if after["distributed"] and not before["distributed"] and branching(before, after):
        changes.append("拆分候选")
    if before["distributed"] and not after["distributed"] and branching(after, before):
        changes.append("合并候选")
    if after["repeated"] and not before["repeated"]:
        changes.append("多处复现")
    if before["repeated"] and not after["repeated"]:
        changes.append("复现位置减少")
    return changes or ["对应位置延续"]


def _scan(db, nodes, focus, selected, raw):
    deadline = time.monotonic() + MAX_SECONDS
    seen = {}
    gaps = Counter()
    files = sum(v["files"] for v in nodes.values())
    if files > MAX_FILES or sum(v["size"] for v in nodes.values()) > MAX_BYTES:
        raise ValueError("一次最多追踪 4096 份源码、32 MiB，请分组或缩小范围。")
    for node in nodes.values():
        hits = []
        reasons = Counter()
        examples = []
        processed = 0
        for row in _files(db, node):
            if time.monotonic() >= deadline:
                raise ValueError(
                    "达到单次追踪时间上限，请减少版本或缩小目录后重试。未生成不完整报告。"
                )
            data = raw if row["file_id"] == selected else store.Repository._source(db, row)
            key = (PurePosixPath(row["path"]).suffix.lower(), row["digest"])
            if key not in seen:
                seen[key] = focus.scan(row["path"], data)
                if time.monotonic() >= deadline:
                    raise ValueError("片段核对超时，请减少版本或缩小目录后重试。")
            result = seen[key]
            problems = result["gaps"]
            if problems:
                reasons.update(set(problems))
                if len(examples) < 8:
                    examples.append({"path": row["path"], "reasons": problems})
            if not problems or result["hits"]:
                processed += 1
            for hit in result["hits"]:
                hits.append({**row, **hit})
            if len(hits) > MAX_HITS:
                raise ValueError("单版本对应位置超过 48 处，请选择更具区分度的片段或缩小目录。")
        if node["ignored"]:
            reasons["导入时已忽略"] = node["ignored"]
        hits.sort(key=lambda h: (-h["coverage"], h["path"], h["start"], h["batch"]))
        coverage = focus.coverage(hits) if hits else 0
        repeated = any(
            _shared(a, b) >= max(8, min(a["matched_tokens"], b["matched_tokens"]) * 0.8)
            for i, a in enumerate(hits)
            for b in hits[i + 1 :]
            if a["file_id"] != b["file_id"] or a["end"] < b["start"] or b["end"] < a["start"]
        )
        node.update(
            hits=hits,
            coverage=coverage,
            processed=processed,
            limitations=dict(reasons),
            samples=examples,
            repeated=repeated,
            distributed=bool(hits and coverage >= hits[0]["coverage"] + 0.12),
            limited=bool(reasons or node["gap"] or node["incomplete"] or node["missing"]),
        )
        gaps.update(reasons)
    return {
        "files": files,
        "unique_scans": len(seen),
        "positions": sum(len(n["hits"]) for n in nodes.values()),
        "limitations": dict(gaps),
        "ignored": sum(n["ignored"] for n in nodes.values()),
    }


def _summarize(nodes, focus):
    frontier = []
    complete = []
    edges = []
    seen = {}
    fully_seen = {}
    for key, row in nodes.items():
        prior = any(seen[k] for k in row["parents"])
        seen[key] = prior or bool(row["hits"])
        full_prior = any(fully_seen[k] for k in row["parents"])
        fully_seen[key] = full_prior or row["coverage"] == 1
        if row["coverage"] == 1 and not full_prior:
            complete.append(key)
        if row["hits"] and not prior:
            frontier.append(key)
        for prev in row["parents"]:
            edges.append(
                {
                    "parent": prev,
                    "child": key,
                    "events": _relation(nodes[prev], row, focus),
                    "basis": "git" if row["git"] else "declared",
                }
            )
    return frontier, complete, edges


def _build(db, idx, body):
    anchor, raw, lines = _read(db, body)
    if body.end > len(lines) or body.end - body.start >= 300:
        raise ValueError("请选择文件内连续的 1 至 300 行")
    nodes = _graph(_versions(db), body.nodes)
    selected = next(
        (
            k
            for k, v in nodes.items()
            if v["side"] == anchor["side"]
            and any(b["batch"] == anchor["batch"] for b in v["batches"])
        ),
        None,
    )
    if not selected:
        raise ValueError("本次追踪必须包含选定片段所属版本")
    if any(node["incomplete"] for node in nodes.values()):
        raise ValueError("目录分片缺失或无法确认同次上传，请重新导入完整目录或取消选择该版本")
    focus = fragment.Fragment(anchor["path"], raw, body.start, body.end)
    stats = _scan(db, nodes, focus, body.file_id, raw)
    if not any(
        h["file_id"] == body.file_id
        and any(r["right"][0] <= body.end and r["right"][1] >= body.start for r in h["ranges"])
        for h in nodes[selected]["hits"]
    ):
        raise ValueError("所选范围不能可靠回查到原片段，请扩大范围或选择完整函数。")
    first, complete, edges = _summarize(nodes, focus)
    anchor.update(
        start=body.start,
        end=body.end,
        name=focus.name,
        version=selected,
        language=focus.language,
        token_count=focus.token_count,
    )
    plan = body.model_dump(mode="json")
    return {
        "engine": VERSION,
        "matcher": fragment.VERSION,
        "parser": fingerprints.VERSION,
        "index_id": idx.id,
        "case_id": int(idx.path.parent.name),
        "revision": body.revision,
        "anchor": anchor,
        "plan": plan,
        "versions": list(nodes.values()),
        "first": first,
        "first_complete": complete,
        "edges": edges,
        "stats": stats,
        "notice": "仅记录所选材料和已知前序关系中最早可见的位置。候选对应不能认定创作时间、复制方向、作者或侵权。",
    }


def trace(idx, body):
    with idx.connect() as db:
        db.execute("BEGIN")
        result = _build(db, idx, body)
    digest = _hash(result)
    if len(store.dump(result).encode()) > 4 * 1024**2:
        raise ValueError("演变报告超过 4 MiB，请缩小范围")
    with idx.guard(), idx.connect() as db, db:
        db.execute("BEGIN IMMEDIATE")
        _check(db, body.revision)
        current = _versions(db)
        if any(v["git"] != current[v["id"]]["git"] for v in result["versions"]):
            raise store.Busy("提交信息已更新，请重新追踪")
    return {"report": result, "sha": digest}


def save(idx, body, expected):
    if not body.title or not body.title.isprintable():
        raise ValueError("请填写单行追踪记录名称")
    current = trace(idx, body)
    if current["sha"] != expected:
        raise store.Busy("结果已经变化，请重新追踪后保存")
    with idx.guard(), idx.connect() as db, db:
        db.execute("BEGIN IMMEDIATE")
        _check(db, body.revision)
        material = _versions(db)
        if any(v["git"] != material[v["id"]]["git"] for v in current["report"]["versions"]):
            raise store.Busy("提交信息已更新，请重新追踪")
        db.execute("""CREATE TABLE IF NOT EXISTS evolution_reports(
            sha TEXT PRIMARY KEY, title TEXT, created TEXT, revision INTEGER,doc TEXT NOT NULL)""")
        if (
            db.execute("SELECT count(*) FROM evolution_reports").fetchone()[0] >= MAX_STORED
            and not db.execute(
                "SELECT 1 FROM evolution_reports WHERE sha=?", (expected,)
            ).fetchone()
        ):
            raise ValueError("本索引最多保存 100 份追踪记录，请下载本次报告或另建索引")
        db.execute(
            "INSERT OR IGNORE INTO evolution_reports VALUES (?,?,?,?,?)",
            (
                expected,
                body.title,
                datetime.now(UTC).isoformat(),
                body.revision,
                store.dump(current["report"]),
            ),
        )
    return {"sha": expected}


def saved(idx, sha):
    with idx.connect() as db:
        db.execute("BEGIN")
        if not _exists(db, "evolution_reports"):
            raise FileNotFoundError
        row = db.execute("SELECT doc FROM evolution_reports WHERE sha=?", (sha,)).fetchone()
        if not row:
            raise FileNotFoundError
        try:
            report = json.loads(row[0])
        except (ValueError, TypeError, RecursionError) as exc:
            raise store.Busy("追踪记录损坏，不能继续使用") from exc
        if (
            _hash(report) != sha
            or report.get("index_id") != idx.id
            or report.get("case_id") != int(idx.path.parent.name)
        ):
            raise store.Busy("演变记录与保存摘要不一致，不能继续使用")
        revision = db.execute("SELECT revision FROM job").fetchone()[0]
        stale = (
            report["revision"] != revision
            or report["matcher"] != fragment.VERSION
            or report["parser"] != fingerprints.VERSION
            or report["engine"] != VERSION
        )
        if not stale:
            current = _versions(db)
            stale = any(
                v["id"] not in current or v["git"] != current[v["id"]]["git"]
                for v in report["versions"]
            )
        return {"sha": sha, "report": report, "stale": stale}
