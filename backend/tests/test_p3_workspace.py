"""Real API, migration and evidence-version regressions for software issue research."""

import json
import sqlite3
from contextlib import closing

import pytest
from test_migrations import run_alembic
from test_p0_counsel_facts import archived as archived
from test_p3_counsel import package, ready
from test_p21_counsel import draft, release, review
from test_software_comparison import client_db as client_db

from app import models
from app.api import case_evidence, counsel, software_research
from app.services.cases.lifecycle import archive_case, permanently_delete_case, restore_case
from app.services.software_research import corpus

ROOT = "/cases/1/software-research"
QUERY = "委托开发的软件著作权如何归属"


@pytest.fixture
def project(client_db):
    client, db = client_db
    for module in (software_research, case_evidence, counsel):
        client.app.include_router(module.router)
    db.add_all(
        [
            models.CaseIssue(case_id=1, title=QUERY, status="人工确认"),
            models.CaseIssue(case_id=1, title="独立开发软件表达有限相似", status="人工确认"),
            models.CaseIssue(case_id=1, title="待研究", status="AI建议"),
            models.Case(title="另案", claimant="乙", employer="丙"),
            models.Evidence(case_id=1, name="开发协议", category="合同", fact_to_prove="交付安排"),
        ]
    )
    db.commit()
    db.add(models.CaseIssue(case_id=2, title=QUERY, status="人工确认"))
    db.commit()
    return client, db


def item(c, i=1):
    r = c.get(ROOT)
    assert r.is_success and r.headers["Cache-Control"] == "no-store"
    return next(x for x in r.json()["issues"] if x["issue_id"] == i)


def candidate(c):
    q = {"basis": item(c)["basis"], "query": QUERY}
    hit = c.post(ROOT + "/1/search", json=q).json()["items"][0]
    assert hit["id"] == "sw-11"
    return hit, dict(
        q,
        version_key=hit["version_key"],
        source_id=hit["id"],
        previous=0,
        reviewer="复核甲",
        note="限定于委托开发约定本身",
        direction="supports",
        confirmed=True,
    )


def test_query_cutoff_and_separation(project):
    c, db = project
    assert len(c.get(ROOT).json()["issues"]) == 2
    a, b = item(c), item(c, 2)

    def ask(i, basis, text, cutoff=None):
        return c.post(f"{ROOT}/{i}/search", json={"basis": basis, "query": text, "cutoff": cutoff})

    assert ask(1, a["basis"], QUERY, "1990-01-01").json()["abstained"]
    assert ask(1, a["basis"], QUERY, "2013-02-28").json()["abstained"]
    assert ask(1, a["basis"], QUERY, "2013-03-01").json()["items"][0]["id"] == "sw-11"
    assert ask(1, a["basis"], "苹果果树如何嫁接").json()["abstained"]
    assert ask(1, a["basis"], " ").status_code == 422
    assert ask(2, a["basis"], QUERY).status_code == 409
    for i in (3, 4):
        assert ask(i, a["basis"], QUERY).status_code == 404
    # Combining two issues without separators diluted the score below the
    # threshold in the initial evaluation. Do not substitute a guessed article.
    ambiguous = ask(2, b["basis"], b["title"]).json()
    assert ambiguous["abstained"] and not ambiguous["items"]
    assert "独立开发" in ambiguous["refinements"]
    assert ask(2, b["basis"], "独立开发").json()["items"][0]["id"] == "sw-4"
    assert ask(2, b["basis"], "表达方式有限").json()["items"][0]["id"] == "sw-29"
    assert not db.query(models.ResearchDecision).count()


def test_manual_range_rejects_stale_review_and_candidate(project):
    c, db = project
    hit, body = candidate(c)
    route = ROOT + "/1/reviews"
    for bad in (
        {"start": 2},
        {"start": 0, "end": 99999},
        {"start": 0, "end": 3},
        {"confirmed": False},
        {"reviewer": " "},
        {"excerpt": "任意自拟文字"},
        {"note": ""},
    ):
        assert c.post(route, json=body | bad).status_code == 422
    for bad in (
        {"source_id": "sw-2"},
        {"version_key": "0" * 64},
        {"cutoff": "1900-01-01"},
        {"previous": 1},
    ):
        assert c.post(route, json=body | bad).status_code == 409
    start = hit["text"].index("接受他人")
    chosen = dict(body, start=start, end=len(hit["text"]))
    first = c.post(route, json=chosen).json()["id"]
    assert c.post(route, json=body).status_code == 409
    current = item(c)
    assert current["selectable"] and current["sources"][0]["excerpt"] == hit["text"][start:]
    assert item(c, 2)["sources"] == []
    assert c.post(ROOT.replace("/1/", "/2/") + "/1/reviews", json=chosen).status_code == 404
    updated = c.post(route, json=body | {"previous": first, "direction": "pending"})
    assert updated.is_success
    pending = item(c)
    assert not pending["selectable"] and pending["pending"] and not pending["sources"]
    assert pending["history"][1]["source"]["excerpt"] == hit["text"][start:]
    assert pending["version"] != current["version"]
    assert c.post(
        route, json=body | {"previous": updated.json()["id"], "direction": "withdrawn"}
    ).is_success
    assert not item(c)["pending"]
    assert db.query(models.ResearchDecision).count() == 3


def test_related_evidence_and_reapproval(project):
    c, db = project
    _, body = candidate(c)
    prior = c.post(ROOT + "/1/reviews", json=body).json()["id"]
    initial = item(c)
    p = initial["positions"][0]
    assert c.put(
        "/cases/1/evidence-gaps/1/1",
        json={"basis": p["basis"], "direction": "refutes", "note": "约定内容待核"},
    ).is_success
    state = item(c)
    assert state["refutes"] and not state["supports"] and state["gaps"]
    assert state["stale"] == ["sw-11"] and not state["selectable"]
    assert c.post(ROOT + "/1/reviews", json=body | {"previous": prior}).status_code == 409
    assert c.post(
        ROOT + "/1/reviews", json=body | {"previous": prior, "basis": state["basis"]}
    ).is_success
    assert item(c)["selectable"] and initial["version"] != item(c)["version"]
    db.get(models.CaseIssue, 1).description = "补充约定"
    db.commit()
    assert not item(c)["selectable"]


def test_digest_failures_and_no_fallback(project, monkeypatch, tmp_path):
    c, db = project
    _, body = candidate(c)
    first = c.post(ROOT + "/1/reviews", json=body).json()["id"]
    rows = corpus.passages()
    next(r for r in rows if r["id"] == "sw-11")["version"] = "变更版本"
    with monkeypatch.context() as m:
        m.setattr(corpus, "passages", lambda: rows)
        assert not item(c)["selectable"] and item(c)["stale"]
    row = db.get(models.ResearchDecision, first)
    row.snapshot = json.dumps({**json.loads(row.snapshot), "note": "改写记录"})
    db.commit()
    assert item(c)["history"][0]["direction"] == "invalid" and not item(c)["selectable"]
    with monkeypatch.context() as m:
        m.setattr(corpus, "DATA", tmp_path / "missing.json")
        assert c.get(ROOT).status_code == 503
        assert (
            c.post(ROOT + "/1/search", json={"query": QUERY, "basis": body["basis"]}).status_code
            == 503
        )


def test_current_issue_and_case_lifecycle(project):
    c, db = project
    _, body = candidate(c)
    assert c.post(ROOT + "/1/reviews", json=body).is_success
    case = db.get(models.Case, 1)
    case.workflow_mode = "ai_case"
    case.issue_version = 2
    db.commit()
    assert not c.get(ROOT).json()["issues"]
    case.issue_version = 0
    db.commit()
    archive_case(db, case)
    assert c.get(ROOT).status_code == 404
    restore_case(db, case)
    assert item(c)["selectable"]
    archive_case(db, case)
    permanently_delete_case(db, case, case.title)
    assert not db.query(models.ResearchDecision).count()


def test_migration_keeps_p2_and_returns_to_prior_head(tmp_path):
    path = tmp_path / "p2.db"
    run_alembic(path, "upgrade", "0020_reviewed_matches")
    with closing(sqlite3.connect(path)) as db:
        db.execute("INSERT INTO cases(id,title,claimant,employer) VALUES (3,'旧案','甲','乙')")
        db.execute(
            "INSERT INTO counsel_drafts(case_id,title,created_at,snapshot,sha256) VALUES (3,'旧稿',CURRENT_TIMESTAMP,'{}','abc')"
        )
        db.commit()
    run_alembic(path, "upgrade", "head")
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("select count(*) from research_decisions").fetchone()[0] == 0
        assert not db.execute("pragma foreign_key_check").fetchall()
    run_alembic(path, "downgrade", "0020_reviewed_matches")
    with closing(sqlite3.connect(path)) as db:
        assert (
            db.execute("select title from counsel_drafts where case_id=3").fetchone()[0] == "旧稿"
        )
        assert not db.execute(
            "select name from sqlite_master where name='research_decisions'"
        ).fetchone()


@pytest.mark.parametrize("template", ["letter", "claim", "defense", "memo"])
def test_combined_technical_and_legal_review(archived, template):
    client, db, brief, _ = archived
    client.app.include_router(software_research.router)
    client.app.include_router(case_evidence.router)
    issue = models.CaseIssue(case_id=1, title=QUERY, status="人工确认")
    ev = models.Evidence(
        case_id=1, name="受托开发交付说明", category="履约", fact_to_prove="交付情况"
    )
    db.add_all([issue, ev])
    db.commit()
    i = item(client)
    p = next(p for p in i["positions"] if p["evidence_id"] == ev.id)
    assert client.put(
        f"/cases/1/evidence-gaps/1/{ev.id}",
        json={"basis": p["basis"], "direction": "supports", "note": "交付确认"},
    ).is_success
    hit, data = candidate(client)
    assert client.post(ROOT + "/1/reviews", json=data).is_success
    brief.update(
        trace_software=True, research=[{"issue_id": 1, "version": item(client)["version"]}]
    )
    body, plan = draft(client, brief, template)
    body = ready(body)
    assert "85.00%" in body["text"] and "第十一条" in body["text"]
    output = review(client, body, export=True)
    assert output["checks"]["technical"] == "exact"
    assert output["checks"]["research"] == "exact"
    assert output["external"]["ready"], output["external"]
    external = package(release(client, body, output["external"]).json())
    assert hit["excerpt"] in external and "85.00%" in external
    assert (
        "src/old.py" not in external
        and "复核甲" not in external
        and "受托开发交付说明" not in external
    )
    for old, new, key in (("85.00%", "58%", "technical"), ("第十一条", "第三条", "research")):
        result = review(client, body, text=body["text"].replace(old, new), export=True)
        assert (
            result["checks"][key] == "conflict"
            and not result["external"]["ready"]
            and "docx" not in result
        )
