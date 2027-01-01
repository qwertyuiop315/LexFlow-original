"""Cross-case permissions, leave-one-case-out gating and withdrawal races."""

import json

import pytest
from sqlalchemy.orm import Session
from test_p8_dossier import add_doc, ok
from test_p8_dossier import local as local
from test_p9_api import fake_model
from test_p9_api import provider as provider
from test_p10_api import Flow

from app import models
from app.clock import utc_now
from app.dossier_models import CaseDossier
from app.services import transfer_learning as tl

IDS = [4, 5, 6]


def allow(f, *, give=False, receive=False):
    scope = {"recipients": [3], "days": 30} if give else {}
    f.run("transfer/consent", contribute=give, receive=receive, confirmed=True, **scope)
    return f.state["transfer"]


def make_cases(client, engine):
    with Session(engine) as db:
        for i in IDS:
            db.add(models.Case(id=i, title=f"私有案名{i}", claimant="甲", employer="乙"))
        db.flush()
        for i in [3, *IDS]:
            for suffix in ("待确认。", "已签收。"):
                add_doc(db, i, f"TX90{i}{suffix}", raw=f"未脱敏标识{i}{suffix}")
        db.commit()
    return [Flow(client, f"/cases/{i}/dossier") for i in [3, *IDS]]


def mark(donors, reverse=False):
    for i, f in zip(IDS, donors, strict=True):
        f.consent()
        f.run("agents", query=f"TX90{i}")
        f.label(int(reverse), "reject")
        f.label(1 - int(reverse), "accept")
        allow(f, give=True)


@pytest.fixture
def cases(local):
    target, *donors = make_cases(*local)
    allow(target, receive=True)
    mark(donors)
    return target, donors


def train(target):
    target.run("transfer/train", donors=IDS)
    return target.state["transfer"]


def activate(target):
    info = train(target)
    assert info["status"] == "candidate" and info["metrics"]["passed"]
    target.run("transfer/promote", version=info["version"])


def test_double_consent_scope_and_input_validation(local):
    target, *donors = make_cases(*local)
    assert not target.state["transfer"]["receive"]
    assert target.request("transfer/train", donors=IDS).status_code == 403
    assert (
        target.request(
            "transfer/consent", contribute=True, receive=False, confirmed=True
        ).status_code
        == 403
    )
    assert (
        target.request(
            "transfer/consent", contribute=False, receive=True, confirmed=False
        ).status_code
        == 422
    )
    allow(target, receive=True)
    for ids in (
        [4, 5],
        [3, 4, 5],
        [4, 4, 5],
        [-1, 4, 5],
        [True, 4, 5],
        [2**32, 4, 5],
        list(range(4, 13)),
    ):
        assert target.request("transfer/train", donors=ids).status_code == 422
    for extra in ("weights", "metrics", "labels"):
        assert target.request("transfer/train", donors=IDS, **{extra: {}}).status_code == 422
    for d in donors:
        d.consent()
    denied = target.request("transfer/train", donors=IDS)
    missing = target.request("transfer/train", donors=[90, 91, 92])
    assert denied.status_code == missing.status_code == 409 and denied.json() == missing.json()
    for d in donors:
        allow(d, give=True)
    assert target.request("transfer/train", donors=IDS).status_code == 422


def test_transfer_lifecycle_and_minimization(cases, local):
    t, donors = cases
    _, engine = local
    info = train(t)
    assert info["metrics"]["baseline"] == 0 and info["metrics"]["candidate"] == 1
    assert info["metrics"]["train_pairs"] == info["metrics"]["test_pairs"] == 3
    assert t.request("transfer/train", donors=IDS).status_code == 409
    assert t.request("transfer/promote", version=2).status_code == 409
    t.run("agents", query="TX903")
    assert t.findings[0]["original_position"] == 1
    t.run("transfer/promote", version=1)
    t.run("agents", query="TX903")
    assert t.findings[0]["original_position"] == 2
    assert t.state["agent_reports"][-1]["transfer_version"] == 1
    assert ok(t.client.get(t.root)) == t.state
    with Session(engine) as db:
        payload = db.get(CaseDossier, 3).payload
        model = json.loads(payload)["transfer"]["model"]
        assert set(model) == {"version", "pin", "status", "metrics", "donors"}
        for d in IDS:
            donor = json.loads(db.get(CaseDossier, d).payload)
            for s in donor["learning"]["samples"].values():
                for term in [
                    *s["sources"],
                    s["question"],
                    f"TX90{d}",
                    "私有案名",
                    donor["transfer"]["grant"],
                ]:
                    assert term not in payload and term not in str(t.state)
    t.run("transfer/clear")
    assert t.state["transfer"]["status"] == "empty"
    t.run("agents", query="TX903")
    assert t.findings[0]["original_position"] == 1
    assert train(t)["version"] == 2
    assert t.request("transfer/promote", version=1).status_code == 409
    assert not allow(t)["donors"]


@pytest.mark.parametrize("event", ["revoke", "relabel", "p10", "clear", "stale", "deleted"])
def test_invalidated_on_donor_change(cases, local, event):
    t, ds = cases
    activate(t)
    d = ds[0]
    if event == "revoke":
        allow(d)
        allow(d, give=True)
    elif event == "relabel":
        d.label(0, "correct")
    elif event == "p10":
        d.consent(False)
        assert not d.state["transfer"]["contribute"]
    elif event == "clear":
        d.run("clear")
    else:
        with Session(local[1]) as db:
            c = db.get(models.Case, 4)
            if event == "deleted":
                c.deleted_at = utc_now()
            else:
                c.fact_version += 1
            db.commit()
        if event == "stale":
            assert ok(d.client.get(d.root))["transfer"]["contribute"]
            assert (
                d.request(
                    "transfer/consent", contribute=True, receive=True, confirmed=True
                ).status_code
                == 409
            )
            assert not allow(d)["contribute"]
    view = ok(t.client.get(t.root))["transfer"]
    assert view["status"] == "invalid" and view["metrics"] is None
    t.run("agents", query="TX903")
    assert t.findings[0]["original_position"] == 1
    assert "transfer_version" not in t.state["agent_reports"][-1]


def test_no_gain_rejected(local):
    t, *ds = make_cases(*local)
    allow(t, receive=True)
    mark(ds, reverse=True)
    assert train(t)["status"] == "failed"
    assert t.request("transfer/promote", version=1).status_code == 409


@pytest.mark.parametrize("stage", ["evaluate", "fit"])
def test_withdrawal_during_compute(cases, monkeypatch, stage):
    t, ds = cases
    if stage == "fit":
        activate(t)
    original = getattr(tl, stage)

    def withdraw(folds):
        allow(ds[0])
        return original(folds)

    monkeypatch.setattr(tl, stage, withdraw)
    result = (
        t.request("agents", query="TX903")
        if stage == "fit"
        else t.request("transfer/train", donors=IDS)
    )
    assert result.status_code == 409
    assert ok(t.client.get(t.root))["revision"] == t.state["revision"]


def test_no_transfer_in_provider_mode(cases, provider, monkeypatch):
    t, _ = cases
    activate(t)
    calls = fake_model(monkeypatch)
    t.run("agents", query="TX903", mode="model")
    assert calls[0]["groups"][0]["quotes"] == ["TX903待确认。"]
    assert "transfer_version" not in t.state["agent_reports"][-1]


def test_shared_citation_is_not_independent():
    samples = [
        {"question": "q", "sources": [str(i)], "x": [0] * 17, "positive": bool(i), "hard": False}
        for i in range(2)
    ]
    with pytest.raises(tl.HTTPException, match="重复引文"):
        tl.prepare([samples, samples])


def test_conditional_installment_search_keeps_exact_amount_and_topic():
    from app.services.dossier_analysis import search

    choices = [
        "第三期款 36,000元以交付完成为前提。",
        "第三笔3600元以验收为条件。",
        "第三期36000元。补充协议以交付为条件。",
        "第三笔发票金额为36000元。",
    ]
    parts = [{"id": i, "text": s} for i, s in enumerate(choices, 1)]
    assert [row["passage_id"] for row in search(parts, "支付3.6万元")] == [1]
    assert not search(parts, "支付违约金3.6万元")


def test_postgres_transfer_end_to_end():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from test_postgres_migrations import run_alembic, temporary_postgres_database

    from app.api.dossier import router
    from app.database import get_db

    with temporary_postgres_database() as url:
        run_alembic(url, "upgrade", "head")
        engine = create_engine(url)
        app = FastAPI()
        app.include_router(router)

        def session():
            with Session(engine, autoflush=False) as db:
                yield db

        app.dependency_overrides[get_db] = session
        try:
            with Session(engine) as db:
                db.add(models.Case(id=3, title="接收案", claimant="甲", employer="乙"))
                db.commit()
            with TestClient(app) as client:
                t, *ds = make_cases(client, engine)
                allow(t, receive=True)
                mark(ds)
                activate(t)
                t.run("agents", query="TX903")
                assert t.findings[0]["original_position"] == 2
                allow(ds[1])
                t.run("agents", query="TX903")
                assert t.state["transfer"]["status"] == "invalid"
                assert t.findings[0]["original_position"] == 1
        finally:
            engine.dispose()


def scoped(f, recipients, days=1, receive=False):
    return f.request(
        "transfer/consent",
        contribute=True,
        receive=receive,
        confirmed=True,
        recipients=recipients,
        days=days,
    )


def test_target_scope_and_grant_renewal(cases, local):
    t, ds = cases
    other = Flow(t.client, "/cases/2/dossier")
    allow(other, receive=True)
    assert other.request("transfer/train", donors=IDS).status_code == 409
    activate(t)
    for d in ds:
        d.state = ok(scoped(d, [3, 2]))
        assert d.state["transfer"]["recipients"] == [2, 3]
    assert ok(t.client.get(t.root))["transfer"]["status"] == "invalid"
    m = train(other)["metrics"]
    assert m["cases"] == 3 and m["min_delta"] == 1
    ds[0].state = ok(scoped(ds[0], [3]))
    assert other.request("transfer/promote", version=1).status_code == 409
    with Session(local[1]) as db:
        rows = (
            db.query(models.WorkflowEvent)
            .filter_by(case_id=2)
            .order_by(models.WorkflowEvent.id)
            .all()
        )
        assert [r.event_type for r in rows] == ["transfer_consent", "transfer_train"]
        assert json.loads(rows[-1].payload_json) == {
            "source_count": 3,
            "status": "candidate",
            "version": 1,
        }


def test_grant_expiry_boundary_and_preserve_deadline(cases, monkeypatch):
    from datetime import datetime, timedelta

    t, ds = cases
    d = ds[0]
    deadline = d.state["transfer"]["expires_at"]
    d.run("transfer/consent", contribute=True, receive=True, confirmed=True)
    assert d.state["transfer"]["expires_at"] == deadline
    activate(t)
    end = datetime.fromisoformat(deadline[:-1])
    monkeypatch.setattr(tl, "utc_now", lambda: end - timedelta(microseconds=1))
    assert ok(t.client.get(t.root))["transfer"]["status"] == "active"
    monkeypatch.setattr(tl, "utc_now", lambda: end)
    view = ok(d.client.get(d.root))["transfer"]
    assert view["expired"] and not view["contribute"] and view["receive"]
    t.run("agents", query="TX903")
    assert t.state["transfer"]["status"] == "invalid" and t.findings[0]["original_position"] == 1
    assert (
        d.request("transfer/consent", contribute=True, receive=True, confirmed=True).status_code
        == 422
    )
    assert not allow(d, receive=True)["expired"]


def test_legacy_broad_grant_disabled(cases, local):
    from app.services.dossier import _checksum
    from app.utils import to_json

    t, ds = cases
    with Session(local[1]) as db:
        row = db.get(CaseDossier, 4)
        data = json.loads(row.payload)
        data["transfer"] = {"grant": "old", "receive": True}
        row.payload = to_json(data)
        row.checksum = _checksum(row)
        db.commit()
    view = ok(ds[0].client.get(ds[0].root))["transfer"]
    assert view["expired"] and not view["contribute"] and not view["recipients"]
    assert t.request("transfer/train", donors=IDS).status_code == 409
    allow(ds[0], give=True)
    activate(t)


def test_creation_time_and_scope_validation(cases, local):
    from datetime import timedelta

    t, ds = cases
    for ids, days in (
        ([4], 3),
        ([3, 3], 1),
        ([3], 0),
        ([3], 366),
        ([3], True),
        ([3], None),
        ([False], 4),
        ([], 1),
        ([2**32], 2),
    ):
        assert scoped(ds[0], ids, days).status_code == 422
    assert scoped(ds[0], [9999]).status_code == 409
    with Session(local[1]) as db:
        db.get(models.Case, 3).created_at += timedelta(seconds=1)
        db.commit()
    assert t.request("transfer/train", donors=IDS).status_code == 409


@pytest.mark.parametrize(
    "residual",
    [
        "１３０ ００００ ００００",
        "130\u200b00000000",
        "test＠example．org",
        "银行账号 6222-3333-4444-5555",
    ],
)
def test_residual_block_without_echo(local, residual):
    with Session(local[1]) as db:
        add_doc(db, 3, "联系 " + residual)
        db.commit()
    f = Flow(local[0])
    f.consent()
    r = scoped(f, [2])
    assert r.status_code == 422 and residual not in r.text
    assert not ok(f.client.get(f.root))["transfer"]["contribute"]
    tl.check_copies(["联系人【手机号_001】；合同款 120000 元。"])


def test_unchanged_label_keeps_transfer_version_live(cases):
    target, donors = cases
    activate(target)
    donor = donors[0]
    donor.label(1, "accept")
    assert ok(target.client.get(target.root))["transfer"]["status"] == "active"
    donor.label(1, "reject")
    assert ok(target.client.get(target.root))["transfer"]["status"] == "invalid"
