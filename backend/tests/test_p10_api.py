"""P10 authorization, lifecycle, ranking and revision fences at the HTTP boundary."""

import json

import pytest
from sqlalchemy.orm import Session
from test_p8_dossier import add_doc, ok, post
from test_p8_dossier import local as local
from test_p9_api import fake_model
from test_p9_api import provider as provider

from app import models
from app.dossier_models import CaseDossier
from app.services import case_learning, dossier, learning_ranker

ROOT = "/cases/3/dossier"


class Flow:
    def __init__(self, client, root=ROOT):
        self.client = client
        self.root = root
        self.state = ok(post(client, "build", root=root))

    def request(self, path, **body):
        return post(self.client, path, self.state["revision"], root=self.root, **body)

    def run(self, path, **body):
        self.state = ok(self.request(path, **body))
        return self.state["learning"]

    def consent(self, enabled=True):
        return self.run("learning/consent", enabled=enabled, confirmed=True)

    def label(self, index, value, report=None):
        if report is None:
            report = len(self.state["agent_reports"]) - 1
        return self.run("learning/label", report_index=report, finding_index=index, label=value)

    def mark(self, indices=range(3)):
        self.consent()
        for i in indices:
            self.run("agents", query=f"ZX10{i}")
            self.label(0, "correct")
            self.label(1, "accept")

    @property
    def findings(self):
        return self.state["agent_reports"][-1]["findings"]


@pytest.fixture
def flow(local):
    client, engine = local
    with Session(engine) as db:
        for i in range(7):
            for suffix in ("待确认。", "已签收。"):
                add_doc(db, 3, f"ZX10{i}{suffix}", raw=f"原件ZX10{i}{suffix}")
        db.commit()
    return Flow(client)


def test_p9_compatibility_no_implicit_learning_or_client_supplied_features(flow, local):
    _, engine = local
    assert not flow.state["learning"]["enabled"]
    flow.run("agents", query="ZX100")
    for path, body in [
        ("train", {}),
        ("label", {"report_index": 0, "finding_index": 0, "label": "accept"}),
        ("promote", {"version": 1}),
        ("rollback", {"version": 0}),
        ("forget", {"id": "a" * 64}),
    ]:
        assert flow.request("learning/" + path, **body).status_code == 403
    assert flow.request("learning/consent", confirmed=1, enabled=True).status_code == 422
    assert flow.request("learning/consent", confirmed=False, enabled=True).status_code == 422
    with Session(engine) as db:
        assert "learning" not in json.loads(db.get(CaseDossier, 3).payload)
    assert flow.consent()["positive"] == 0
    assert flow.request("learning/train", weights={}).status_code == 422
    assert flow.request("learning/train").status_code == 422
    assert (
        flow.request("learning/label", report_index=0, finding_index=2, label="accept").status_code
        == 404
    )
    for extra in ({"query": "ZX100"}, {"x": [1.0]}, {"hard": False}, {"positive": True}):
        assert (
            flow.request(
                "learning/label", report_index=0, finding_index=0, label="accept", **extra
            ).status_code
            == 422
        )
    rev = flow.state["revision"]
    flow.label(0, "reject")
    assert (
        post(flow.client, "learning/consent", rev, ROOT, enabled=False, confirmed=True).status_code
        == 409
    )
    assert flow.client.get(ROOT).json() == flow.state


def test_train_promote_reopen_rollback_and_correction(flow, local):
    _, engine = local
    flow.mark()
    info = flow.run("learning/train")
    assert (
        info["positive"] == info["negative"] == info["hard"] == info["topics"] == info["pairs"] == 3
    )
    assert info["active"] == 0 and info["versions"][0]["status"] == "candidate"
    assert "weights" not in info["versions"][0]
    assert flow.request("learning/rollback", version=1).status_code == 409
    flow.run("learning/promote", version=1)
    engine.dispose()
    assert ok(flow.client.get(ROOT)) == flow.state
    flow.run("agents", query="ZX103")
    assert [f["original_position"] for f in flow.findings] == [2, 1]
    assert flow.findings[0]["refs"][0]["quote"] == "ZX103已签收。"
    info = flow.run("learning/train")
    assert info["active"] == 1 and info["versions"][-1]["status"] == "rejected"
    assert flow.request("learning/promote", version=2).status_code == 409
    assert flow.request("learning/rollback", version=2).status_code == 409
    flow.run("learning/rollback", version=0)
    flow.run("agents", query="ZX103")
    assert [f["original_position"] for f in flow.findings] == [1, 2]
    assert flow.run("learning/rollback", version=1)["active"] == 1
    assert flow.label(1, "accept", report=0)["active"] == 1
    info = flow.label(1, "reject", report=0)
    assert info["active"] == 0 and not info["versions"]
    assert flow.request("learning/rollback", version=1).status_code == 409
    assert flow.label(1, None, report=0)["negative"] == 3


def test_duplicate_labels_archive_and_invalidating_candidate(flow):
    flow.mark()
    flow.run("learning/train")
    flow.run("agents", query="ZX100")
    assert flow.findings[0]["label"] == "correct"
    assert flow.label(0, "correct")["negative"] == 3
    flow.run("agents", query="ZX103")
    assert not flow.label(0, "reject")["versions"]
    assert flow.request("learning/promote", version=1).status_code == 409
    for _ in range(5):
        info = flow.run("agents", query="ZX106")
    assert len(info["archive"]) == 7
    key = info["archive"][0]["id"]
    assert len(flow.run("learning/forget", id=key)["archive"]) == 6
    assert flow.request("learning/forget", id=key).status_code == 404


def test_revoke_after_material_withdrawal(flow, local):
    _, engine = local
    flow.mark()
    flow.run("learning/train")
    flow.run("learning/promote", version=1)
    with Session(engine) as db:
        row = db.get(CaseDossier, 3)
        stored = json.loads(row.payload)["learning"]
        assert stored["versions"][0]["weights"]["a"]
        assert "ZX10" not in json.dumps(stored, ensure_ascii=False)
        db.query(models.RedactionRecord).filter_by(case_id=3).delete()
        db.commit()
    stale = ok(flow.client.get(ROOT))
    assert stale["status"] == "stale" and stale["learning"]["enabled"]
    assert not stale["learning"]["versions"] and not stale["learning"]["positive"]
    assert flow.request("learning/train").status_code == 409
    assert flow.request("agents", query="ZX100").status_code == 409
    assert not flow.consent(False)["enabled"]
    with Session(engine) as db:
        assert "learning" not in json.loads(db.get(CaseDossier, 3).payload)


def test_concurrent_revocation_stops_late_training(flow, local, monkeypatch):
    _, engine = local
    flow.mark()
    rev = flow.state["revision"]
    fit = learning_ranker.train

    def delayed(*args):
        with Session(engine) as db:
            dossier._revoke_learning(db, 3, rev)
        return fit(*args)

    monkeypatch.setattr(learning_ranker, "train", delayed)
    assert flow.request("learning/train").status_code == 409
    assert not ok(flow.client.get(ROOT))["learning"]["enabled"]
    with Session(engine) as db:
        assert "learning" not in json.loads(db.get(CaseDossier, 3).payload)


def test_model_group_mapping_and_disagreement_priority(flow, provider, monkeypatch):
    flow.mark()
    flow.run("learning/train")
    flow.run("learning/promote", version=1)
    calls = fake_model(monkeypatch)
    flow.run("agents", query="ZX104", mode="model")
    assert calls[0]["groups"][0]["quotes"] == ["ZX104已签收。"]
    assert set(calls[0]) == {"question", "groups"}
    assert flow.findings[0]["priority"] == "模型意见分歧"
    assert flow.label(0, "accept")["hard"] == 4
    assert not flow.findings[0]["priority"]
    flow.run("agents", query="ZX104")
    assert flow.findings[0]["label"] == "accept"
    assert not flow.consent(False)["versions"]
    assert flow.findings[0]["label"] is None
    assert flow.state["agent_reports"][-1]["rank_version"] == 1
    flow.run("agents", query="ZX104")
    assert flow.findings[0]["original_position"] == 1


def test_difference_review_purges_labels_and_grant(local):
    client, _ = local
    f = Flow(client, "/cases/1/dossier")
    f.consent()
    f.run("agents", query="交付日期")
    assert f.findings[0]["priority"] == "差异待核对"
    assert f.label(0, "accept")["hard"] == 1
    info = f.run("review", index=0, decision="distinct")
    assert not info["enabled"] and not f.state["agent_reports"]


def test_sample_cap_and_overlapping_group_not_a_pair(flow, monkeypatch):
    monkeypatch.setattr(case_learning, "MAX_LABELS", 1)
    flow.consent()
    flow.run("agents", query="ZX100")
    flow.label(0, "accept")
    assert (
        flow.request("learning/label", report_index=0, finding_index=1, label="reject").status_code
        == 409
    )
    assert flow.label(0, "reject")["negative"] == 1
    store = {
        "versions": [],
        "samples": {
            i: {
                "topic": "topic",
                "question": "topic",
                "sources": ss,
                "positive": i == 0,
                "hard": False,
                "label": "accept",
                "created_at": "",
            }
            for i, ss in enumerate([["a", "b"], ["a"]])
        },
    }
    assert case_learning.overview(store)["pairs"] == 0


def test_similar_identifiers_are_isolated_but_cannot_create_leaking_pairs(local):
    client, engine = local
    with Session(engine) as db:
        for s in ("AB C", "A BC", "a bc"):
            add_doc(db, 3, "令牌记录 " + s + "。")
        db.commit()
    f = Flow(client)
    f.consent()
    f.run("agents", query="令牌记录")
    f.label(0, "accept")
    assert [item["label"] for item in f.findings] == ["accept", None, None]
    info = f.label(1, "reject")
    assert [item["label"] for item in f.findings] == ["accept", "reject", None]
    assert info["positive"] == info["negative"] == 1 and info["pairs"] == 0


def test_query_spelling_does_not_transfer_a_label(flow):
    flow.consent()
    flow.run("agents", query="ZX100")
    flow.label(0, "accept")
    flow.run("agents", query="zx100")
    assert flow.findings[0]["label"] is None
    info = flow.label(1, "reject")
    assert info["pairs"] == 0
