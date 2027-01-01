"""P6 regression. Two editors, actual .docx bytes and a live local S28 index."""

import base64
import io
from datetime import timedelta
from hashlib import sha256

import pytest
from docx import Document
from sqlalchemy.exc import OperationalError
from test_p3_counsel import ready
from test_p5_counsel import CASE, RESEARCH, choose_law, setup
from test_p5_evidence import decision
from test_p5_evidence import history_case as history_case
from test_p21_counsel import draft, edited, release, review
from test_software_comparison import client_db as client_db

from app import models
from app.services import counsel

HOLDS = CASE + "/holds"
LOG = CASE + "/releases"
A = "双方均提交了软件交付记录。"
B = "双方均提交了软件交付记录，另请核对书面签收材料。"
EVENT = {"operator": "测试经办人", "status": "sent", "note": "虚构的发送记录", "previous_id": 0}


def ok(response):
    assert response.status_code == 200, response.text[:200]
    return response.json()


def send(c, body):
    preview = review(c, body)["external"]
    assert preview["ready"], preview
    exported = ok(release(c, body, preview))
    return exported, LOG + "/" + str(exported["release"]["id"])


def hold_body(body, **kwargs):
    return {**{k: body[k] for k in ("text", "version", "brief")}, **kwargs}


@pytest.mark.parametrize("template", ["claim", "memo", "letter", "defense"])
def test_actual_public_output_and_old_draft_are_distinct(history_case, template):
    c, db, link, item, brief = setup(history_case, "supports")
    a = edited(draft(c, brief, template)[0])
    saved = ok(c.post("/counsel/drafts", json=a))
    b = dict(a, text=a["text"].replace(A, B))
    assert B in b["text"]
    preview = review(c, b, export=True)["external"]
    assert ok(c.get(LOG))["items"] == []
    result = ok(release(c, b, preview))
    data = base64.b64decode(result["docx"])
    doc = Document(io.BytesIO(data))
    checksum = sha256(data).hexdigest()
    assert B in "\n".join(p.text for p in doc.paragraphs)
    receipt = result["release"]
    assert receipt["docx_sha256"] == checksum
    url = LOG + "/" + str(receipt["id"])
    response = c.get(url)
    assert response.headers["cache-control"] == "no-store"
    entry = ok(response)
    assert entry["text"] == preview["preview"]
    assert entry["text_sha256"] == sha256(entry["text"].encode()).hexdigest()
    assert entry["preview_digest"] == preview["digest"]
    assert entry["plan_version"] == b["version"] and entry["status"] == "generated"
    assert "docx" not in entry and B in entry["text"] and not entry["affected"]
    assert entry["evidence"][0]["review_id"] == brief["selections"][0]["review_id"]
    assert entry["evidence"][0]["direct"] and entry["research"] == []
    history = CASE + "/drafts/" + str(saved["id"])
    assert ok(c.get(history + "/preview"))["text"] == a["text"]
    assert db.query(models.CounselDraft).count() == 1
    (row,) = ok(c.get(LOG, params={"docx_sha256": checksum.upper()}))["items"]
    assert row["id"] == entry["id"] and "text" not in row
    assert not ok(c.get(LOG, params={"docx_sha256": "b" * 64}))["items"]
    ok(c.post(link, json=decision(item, decision="rejected")))
    assert release(c, b, preview).status_code == 409
    assert db.query(models.CounselRelease).count() == 1
    previous = ok(c.get(url))
    assert previous["affected"] and previous["changes"] and previous["text"] == entry["text"]
    assert ok(c.get(LOG + "?affected=true"))["items"][0]["id"] == receipt["id"]
    assert not ok(c.get(LOG + "?affected=false"))["items"]


def test_hold_after_withdrawal_rebind_and_recheck_preserves_manual_text(history_case):
    c, db, link, item, brief = setup(history_case, "supports")
    a = edited(draft(c, brief)[0])
    saved = ok(c.post("/counsel/drafts", json=a))
    b = dict(a, text="\n" + a["text"].replace(A, B).replace("\n", "\r\n") + "\n")
    preview = review(c, b)["external"]
    rejected = ok(c.post(link, json=decision(item, decision="rejected")))
    assert c.post("/counsel/drafts", json=b).status_code == 409
    assert c.post("/counsel/review", json=dict(b, export=True)).status_code == 409
    assert release(c, b, preview).status_code == 409
    hold = ok(c.post(HOLDS, json=hold_body(b, source_id=saved["id"])))
    assert hold["text"] == b["text"] and hold["available"] == {"selections": [], "research": []}
    assert "approved" not in hold and "docx" not in hold
    assert c.post(HOLDS, json=b).status_code == 422
    assert ok(c.get(LOG))["items"] == []
    path = HOLDS + "/" + str(hold["id"])
    db.expire_all()
    assert ok(c.get(path)) == hold
    line = b["text"].split("\n")
    first = next(i for i, s in enumerate(line, 1) if "S28" in s)
    (impact,) = hold["impacts"]
    assert (
        impact["kind"] == "evidence" and first in impact["lines"] and first + 1 in impact["lines"]
    )
    assert c.post(path + "/rebind", json={"brief": b["brief"]}).status_code == 409
    unlinked = dict(b["brief"], selections=[])
    fresh = ok(c.post(path + "/rebind", json={"brief": unlinked}))
    assert B in fresh["text"] and "S28" not in fresh["suggested"]
    second = ok(
        c.post(
            HOLDS,
            json=hold_body(
                b, brief=unlinked, version=fresh["plan"]["version"], parent_id=hold["id"]
            ),
        )
    )
    (stale,) = ok(c.get(HOLDS + "/" + str(second["id"])))["impacts"]
    assert first in stale["lines"] and first + 1 in stale["lines"]
    assert "未选用" in stale["reason"]
    check = review(c, dict(b, brief=unlinked, version=fresh["plan"]["version"]))
    assert not check["external"]["ready"]
    ok(c.post(link, json=decision(rejected)))
    (next_ref,) = ok(c.get(CASE))["records"]
    next_brief = dict(
        b["brief"], selections=[{k: next_ref[k] for k in ("id", "version", "review_id")}]
    )
    result = ok(c.post(path + "/rebind", json={"brief": next_brief}))
    assert result["plan"]["version"] != b["version"] and B in result["text"]
    assert result["impacts"] and not ok(c.get(path))["available"]["selections"]
    updating = dict(b, version=result["plan"]["version"], brief=next_brief)
    assert release(c, updating, preview).status_code == 409
    old_scope = next(s.strip() for s in line if s.startswith("本项列为"))
    scope = result["plan"]["facts"][0]["history_evidence"]["scope"]
    patched = dict(updating, text=updating["text"].replace(old_scope, scope))
    hold2 = ok(c.post(HOLDS, json=hold_body(patched, parent_id=hold["id"])))
    assert hold2["parent_id"] == hold["id"] and not hold2["changes"]
    assert ok(c.get(path))["text"] == b["text"]
    ok(c.post("/counsel/drafts", json=patched))
    _, url = send(c, patched)
    assert B in ok(c.get(url))["text"]
    old = ok(c.post(CASE + "/drafts/" + str(saved["id"]) + "/hold"))
    assert old["changes"] and old["text"] == a["text"] and old["source_id"] == saved["id"]


@pytest.mark.parametrize("change", ["source", "evidence"])
def test_indirect_dependency_and_unrelated_document(history_case, change):
    c, _, link, item, brief = setup(history_case, "supports")
    direct = edited(draft(c, brief)[0])
    _, direct_url = send(c, direct)
    selection = choose_law(c)
    body = ready(draft(c, dict(brief, selections=[], research=selection))[0])
    _, url = send(c, body)
    detail = ok(c.get(url))
    assert not detail["affected"]
    (ref,) = detail["evidence"]
    (block,) = detail["research"]
    (law,) = block["sources"]
    assert ref["issue_ids"] == [block["issue_id"]] and not ref["direct"]
    assert law["sha256"] and law["review_id"] and law["version"] and law["start"] < law["end"]
    assert (
        len(
            ok(c.get(LOG, params={"evidence_id": ref["id"], "review_id": ref["review_id"]}))[
                "items"
            ]
        )
        == 2
    )
    query = {"issue_id": block["issue_id"], "source_id": law["id"]}
    assert len(ok(c.get(LOG, params={"issue_id": block["issue_id"]}))["items"]) == 2
    assert len(ok(c.get(LOG, params={**query, "source_review_id": law["review_id"]}))["items"]) == 1
    assert not ok(c.get(LOG, params={**query, "source_review_id": law["review_id"] + 1}))["items"]
    assert len(ok(c.get(LOG, params=query))["items"]) == 1
    assert not ok(c.get(LOG, params=dict(query, source_id="unrelated")))["items"]
    if change == "source":
        (issue,) = ok(c.get(RESEARCH))["issues"]
        ok(
            c.post(
                RESEARCH + f"/{issue['issue_id']}/reviews",
                json={
                    "basis": issue["basis"],
                    "source_id": law["id"],
                    "previous": law["review_id"],
                    "reviewer": "经办人",
                    "note": "测试撤回",
                    "direction": "withdrawn",
                },
            )
        )
        assert not ok(c.get(direct_url))["affected"]
    else:
        ok(c.post(link, json=decision(item, decision="rejected")))
        assert ok(c.get(direct_url))["affected"]
    assert ok(c.get(url))["affected"]
    result = ok(c.get(LOG, params=dict(query, affected=True)))
    assert result["items"][0]["id"] == detail["id"]
    hold = ok(c.post(HOLDS, json=hold_body(body)))
    (impact,) = hold["impacts"]
    assert impact["kind"] == "research" and not hold["available"]["research"]
    assert any("原文摘录" in body["text"].split("\n")[i - 1] for i in impact["lines"])


def test_events_cannot_skip_overwrite_or_reverse_delivery(history_case):
    c, _, _, _, brief = setup(history_case)
    body = edited(draft(c, brief)[0])
    _, url = send(c, body)
    replacement, _ = send(c, dict(body, text=body["text"].replace(A, B)))
    register = url + "/events"
    for wrong in ({"status": "generated"}, {"note": " "}, {"operator": " "}, {"replacement_id": 2}):
        assert c.post(register, json=dict(EVENT, **wrong)).status_code == 422
    one = ok(c.post(register, json=dict(EVENT, status="delivered")))
    assert one["status"] == "delivered" and one["events"][0]["operator"] == EVENT["operator"]
    assert c.post(register, json=EVENT).status_code == 409
    two = ok(c.post(register, json=dict(EVENT, previous_id=one["last_event_id"])))
    assert two["status"] == "delivered" and len(two["events"]) == 2
    cancel = dict(EVENT, previous_id=two["last_event_id"], status="void")
    assert c.post(register, json=dict(cancel, replacement_id=one["id"])).status_code == 422
    assert c.post(register, json=dict(cancel, replacement_id=10000)).status_code == 404
    new_id = replacement["release"]["id"]
    final = ok(c.post(register, json=dict(cancel, replacement_id=new_id)))
    assert final["events"][-1]["replacement_id"] == new_id and final["status"] == "void"
    assert c.post(register, json=dict(EVENT, previous_id=final["last_event_id"])).status_code == 409
    assert len(ok(c.get(url))["events"]) == 3
    assert (
        c.post(
            f"{LOG}/{new_id}/events", json=dict(EVENT, status="void", replacement_id=one["id"])
        ).status_code
        == 409
    )


@pytest.mark.parametrize("target", ["hold", "time", "public", "file", "event", "chain"])
def test_edited_storage_fails_closed(history_case, target):
    c, db, _, _, brief = setup(history_case)
    body = edited(draft(c, brief)[0])
    working = ok(c.post(HOLDS, json=hold_body(body)))
    _, url = send(c, body)
    ok(c.post(url + "/events", json=EVENT))
    row = db.query(models.CounselRelease).one()
    if target == "hold":
        db.query(models.CounselHold).one().snapshot = "null"
    elif target == "time":
        row.created_at += timedelta(microseconds=1)
    elif target == "public":
        row.snapshot = "{}"
    elif target == "file":
        row.docx_sha256 = "f" * 64
    elif target == "event":
        db.query(models.CounselReleaseEvent).one().snapshot = "[]"
    else:
        db.query(models.CounselReleaseEvent).one().previous_id = 5
    db.commit()
    if target == "hold":
        path = HOLDS + "/" + str(working["id"])
        assert c.get(path).status_code == 409
        assert c.post(path + "/rebind", json={"brief": body["brief"]}).status_code == 409
        assert "校验未通过" in ok(c.get(HOLDS))["items"][0]["title"]
        return
    assert c.get(url).status_code == 409
    assert c.post(url + "/events", json=EVENT).status_code == 409
    (entry,) = ok(c.get(LOG))["items"]
    assert entry["damaged"] and entry["affected"] and "text" not in entry


def test_no_release_without_durable_entry_or_if_evidence_changes_during_render(
    history_case, monkeypatch
):
    c, db, _, _, brief = setup(history_case)
    body = edited(draft(c, brief)[0])
    preview = review(c, body)["external"]
    assert not db.query(models.CounselRelease).count()

    def fail():
        raise OperationalError("write failed", None, None)

    with monkeypatch.context() as m:
        m.setattr(db, "commit", fail)
        result = release(c, body, preview)
        assert result.status_code == 503 and "docx" not in result.json()
    assert not db.query(models.CounselRelease).count()
    render = counsel.external_word

    def withdraw(title, text):
        db.query(models.EvidenceArtifact).update({"status": "pending_review"})
        db.commit()
        return render(title, text)

    monkeypatch.setattr(counsel, "external_word", withdraw)
    assert release(c, body, preview).status_code == 409
    assert not db.query(models.CounselRelease).count()


def test_case_isolation_and_recycled_case(history_case):
    c, db, _, _, brief = setup(history_case)
    db.add(models.Case(title="无关案件", claimant="丙", employer="丁"))
    db.commit()
    body = edited(draft(c, brief)[0])
    first = ok(c.post("/counsel/drafts", json=body))
    entry = ok(c.post(HOLDS, json=hold_body(body)))
    _, url = send(c, body)
    path = HOLDS + "/" + str(entry["id"])
    other = CASE.replace("/1", "/2")
    for route in (url, path):
        assert c.get(route.replace(CASE, other)).status_code == 404
    assert c.post(url.replace(CASE, other) + "/events", json=EVENT).status_code == 404
    assert ok(c.get(other + "/releases"))["items"] == []
    assert ok(c.get(other + "/holds"))["items"] == []
    fake = dict(body["brief"], case_id=2)
    assert c.post(other + "/holds", json=hold_body(body, brief=fake)).status_code == 409
    assert c.post(other + "/holds", json=hold_body(body, source_id=first["id"])).status_code == 404
    assert (
        c.post(
            other + "/holds", json=hold_body(body, parent_id=entry["id"], brief=fake)
        ).status_code
        == 404
    )
    assert c.post(path + "/rebind", json={"brief": fake}).status_code == 409
    other_kind = dict(body["brief"], template="letter")
    assert c.post(path + "/rebind", json={"brief": other_kind}).status_code == 409
    db.get(models.Case, 1).deleted_at = db.query(models.CounselRelease).one().created_at
    db.commit()
    for route in (LOG, HOLDS, url, path):
        assert c.get(route).status_code == 404
    assert c.post(url + "/events", json=EVENT).status_code == 404
    assert c.post(HOLDS, json=hold_body(body)).status_code == 404


def test_exact_review_survives_pagination_and_readoption(history_case):
    c, _, link, item, brief = setup(history_case)
    body = edited(draft(c, brief)[0])
    _, url = send(c, body)
    old = brief["selections"][0]
    ok(c.post(link, json=decision(item)))
    (record,) = ok(c.get(CASE))["records"]
    choice = {k: record[k] for k in ("id", "review_id", "version")}
    assert old["review_id"] != choice["review_id"] and old["version"] == choice["version"]
    current = edited(draft(c, dict(brief, selections=[choice]))[0])
    for _ in range(21):
        send(c, current)
        ok(c.post(HOLDS, json=hold_body(current)))
    for endpoint in (HOLDS, LOG):
        page = ok(c.get(endpoint))
        assert page["more"] and len(page["items"]) == 20
        after = ok(c.get(endpoint, params={"before": page["items"][-1]["id"]}))
        assert not after["more"] and len(after["items"]) == (1 if endpoint == HOLDS else 2)
        assert after["items"][0]["id"] < page["items"][-1]["id"]
    for filters in ({"review_id": old["review_id"]}, {"affected": True}):
        result = ok(c.get(LOG, params=filters))
        (entry,) = result["items"]
        assert not result["more"] and entry["affected"] and url.endswith("/" + str(entry["id"]))
    assert not ok(c.get(LOG, params={"affected": True, "review_id": choice["review_id"]}))["items"]
