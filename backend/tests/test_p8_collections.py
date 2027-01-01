"""Frozen collections never confer approval on new or withdrawn material."""

import json

import pytest
from test_p5_counsel import choose_law, setup
from test_p5_evidence import decision
from test_p5_evidence import history_case as history_case
from test_p21_counsel import draft
from test_software_comparison import client_db as client_db

from app import models
from app.api import counsel_collections
from app.clock import utc_now
from app.collection_models import CounselIssueSet
from app.services import counsel_collections as sets
from app.services.cases import lifecycle

BASE = "/counsel/cases/1/collections"


def options(c):
    response = c.get(BASE)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()["issues"][0]


def body(issue, law=False):
    return {
        "issue_id": issue["issue_id"],
        "basis": issue["basis"],
        "previous": (issue["saved"] or {}).get("id", 0),
        "evidence_ids": [s["id"] for s in issue["choices"]],
        "include_research": law,
    }


def save(c, issue, law=False):
    r = c.post(BASE, json=body(issue, law))
    assert r.status_code == 200, r.text
    return r.json()


def resolve(c, *refs, path=BASE):
    return c.post(path + "/resolve", json={"collections": refs})


@pytest.fixture
def linked(history_case):
    c, db, link, item, brief = setup(history_case, "refutes")
    c.app.include_router(counsel_collections.router)
    return c, db, link, item, brief


def test_binding_law_and_reverse_direction_s28(linked):
    c, db, _, _, brief = linked
    law = choose_law(c)
    item = options(c)
    assert item["choices"][0]["direction"] == "refutes"
    assert item["sources"][0]["direction"] == "supports"
    ref = save(c, item, True)
    db.expire_all()
    saved = options(c)["saved"]
    assert saved["id"] == ref["id"] and not saved["stale"] and saved["include_research"]
    row = db.query(CounselIssueSet).one()
    assert (
        "复核人甲" not in row.snapshot
        and "内部意见" not in row.snapshot
        and "演练甲" not in row.snapshot
    )
    assert "secret/invoice.py" not in row.snapshot
    result = resolve(c, ref)
    assert result.status_code == 200, result.text
    assert result.json() == {"selections": brief["selections"], "research": law}
    manuscript, _ = draft(c, dict(brief, **result.json()), "memo")
    assert "S28" in manuscript["text"] and "争点 #" in manuscript["text"]
    assert "反向材料" in manuscript["text"]


def test_case_scope_version_check_and_withdrawal(linked):
    c, db, link, item, brief = linked
    issue = options(c)
    ref = save(c, issue)
    assert resolve(c, ref, ref).status_code == 422
    assert resolve(c, dict(ref, version="a" * 64)).status_code == 409
    assert c.post(BASE, json=body(issue)).status_code == 409
    db.add(models.Case(title="另案", claimant="丙", employer="丁"))
    db.commit()
    other = BASE.replace("/1/", "/2/")
    assert c.get(other).json() == {"issues": [], "unavailable": 0}
    assert resolve(c, ref, path=other).status_code == 409
    assert c.post(other, json=body(issue)).status_code == 409
    assert c.post(link, json=decision(item, decision="rejected")).is_success
    assert resolve(c, ref).status_code == 409
    stale = options(c)
    assert stale["saved"]["stale"] and stale["saved"]["evidence_ids"] == []
    assert c.post(BASE, json=dict(body(issue), previous=ref["id"])).status_code == 409
    assert (
        c.post("/counsel/advice", json=dict(brief, template="memo", side="claimant")).status_code
        == 409
    )


def test_cannot_inject_or_mutate_a_member(linked):
    c, db, *_ = linked
    issue = options(c)
    request = body(issue)
    for change, code in [
        ({"evidence_ids": []}, 422),
        ({"evidence_ids": [999]}, 409),
        ({"evidence_ids": request["evidence_ids"] * 2}, 422),
        ({"include_research": True}, 409),
        ({"issue_id": True}, 422),
        ({"evidence_ids": [True]}, 422),
        ({"title": "自己提供的标题"}, 422),
        ({"basis": "0" * 64}, 409),
    ]:
        assert c.post(BASE, json=dict(request, **change)).status_code == code
    ref = save(c, issue)
    row = db.query(CounselIssueSet).one()
    row.snapshot = json.dumps(dict(json.loads(row.snapshot), members=[]))
    db.commit()
    assert options(c)["saved"]["stale"]
    assert resolve(c, ref).status_code == 409


def test_new_version_and_archive(linked):
    c, db, *_ = linked
    older = save(c, options(c))
    newer = save(c, options(c))
    assert older != newer and db.query(CounselIssueSet).count() == 2
    assert resolve(c, older).status_code == 409
    assert resolve(c, newer).is_success
    db.get(models.Case, 1).material_version += 1
    db.commit()
    assert resolve(c, newer).status_code == 409
    case = db.get(models.Case, 1)
    case.deleted_at = utc_now()
    db.commit()
    assert c.get(BASE).status_code == resolve(c, newer).status_code == 404
    lifecycle.permanently_delete_case(db, case, case.title)
    assert not db.query(CounselIssueSet).count()


def test_only_confirmed_associations(history_case):
    c, db, _, _, _ = setup(history_case)
    c.app.include_router(counsel_collections.router)
    issue = options(c)
    assert issue["choices"] == []
    choose_law(c)
    ref = save(c, options(c), True)
    assert resolve(c, ref).json()["selections"] == []
    db.get(models.CaseIssue, issue["issue_id"]).status = "已驳回"
    db.commit()
    assert c.get(BASE).json() == {"issues": [], "unavailable": 1}
    assert resolve(c, ref).status_code == 409


def test_no_truncation_on_transfer(linked, monkeypatch):
    c, _, *_ = linked
    issue = options(c)
    many = {**issue, "choices": [dict(issue["choices"][0], id=i + 1) for i in range(13)]}
    monkeypatch.setattr(sets, "_options", lambda db, case_id: {issue["issue_id"]: many})
    ref = save(c, many)
    result = resolve(c, ref)
    assert result.status_code == 422 and "12" in result.json()["detail"]
