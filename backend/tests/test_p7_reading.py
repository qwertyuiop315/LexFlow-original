"""Integrated reading contracts. The million-character run uses a deterministic transport."""

import hashlib
import json
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import models
from app.api import reading as api
from app.api import work_units
from app.clock import utc_now
from app.database import get_db
from app.services.cases import lifecycle
from app.services.facts import reading
from app.services.llm.gateway import LLMGateway, LLMGatewayError


def attach(db, case, copy, raw=None):
    raw = raw if raw is not None else copy
    doc = models.Document(
        case_id=case.id,
        filename="私人姓名.txt",
        file_type="txt",
        raw_text=raw,
        storage_provider="inline_text",
    )
    db.add(doc)
    db.flush()
    rec = models.RedactionRecord(
        case_id=case.id,
        document_id=doc.id,
        redacted_text=copy,
        status="confirmed",
        source_checksum=hashlib.sha256(raw.encode()).hexdigest(),
        source_material_version=case.material_version,
        confirmed_at=utc_now(),
    )
    db.add(rec)
    db.flush()
    return rec


def response(text, **overrides):
    quote = text.strip()[-40:]
    return {
        "case_summary": "",
        "parties": {"claimant": "", "employer": "", "other_parties": []},
        "key_facts": [{"category": "事件", "content": quote, "confidence": "中", "quote": quote}]
        if quote
        else [],
        "timeline": [],
        "pending_facts": [],
        "saturated": False,
        **overrides,
    }


@pytest.fixture
def env(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'reading.db'}")
    models.Base.metadata.create_all(engine)
    app = FastAPI()
    app.include_router(api.router)
    app.include_router(work_units.router)

    def session():
        with Session(engine, autoflush=False) as db:
            yield db

    app.dependency_overrides[get_db] = session
    sent = []

    def transport(self, **kw):
        assert "私人姓名" not in repr(kw) and "原始隐私" not in repr(kw)
        text = kw["messages"][1]["content"].split("\n", 2)[-1]
        sent.append(text)
        return json.dumps(response(text)), {"provider": "offline-test", "model": "test"}

    monkeypatch.setattr(LLMGateway, "generate", transport)
    monkeypatch.setenv("ALLOW_LOCAL_AI_FALLBACK", "false")
    with Session(engine) as db:
        case = models.Case(title="模拟", claimant="甲", employer="乙", workflow_mode="ai_case")
        db.add(case)
        db.flush()
        db.add(models.WorkUnit(case_id=case.id, code="fact_extraction", title="提取", sequence=1))
        db.commit()
    with TestClient(app) as client:
        yield client, engine, sent
    engine.dispose()


BASE = "/cases/1/work-units/1/reading"


def post(client, path, body=None):
    r = client.post(BASE + path, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def setup(env, *docs, limit=6000, **budgets):
    client, engine, _ = env
    with Session(engine) as db:
        case = db.get(models.Case, 1)
        for text in docs:
            attach(db, case, text)
        db.commit()
    plan = post(client, "/plan", {"limit": limit})
    args = {
        "limit": limit,
        "snapshot": plan["snapshot"],
        "max_calls": plan["estimated_calls"],
        "max_tokens": plan["estimated_tokens"],
        **budgets,
    }
    run = post(client, "/start", args)
    assert post(client, "/start", args)["id"] == run["id"]
    return run


def test_million_characters_restart_and_more_than_twelve(env):
    client, engine, sent = env
    text = "".join(f"第{i:06d}条款。\n" for i in range(100000))
    text = (text + "甲" * 1_000_000)[:999996] + "末尾证据"
    assert len(text) == 1_000_000
    run = setup(env, text, limit=10000)
    assert run["characters"] == len(text)
    for i in range(run["segments"]):
        if i == 3:
            paused = post(client, "/1/pause")
            assert paused["status"] == "paused" and paused["done"] == 3
            engine.dispose()
            assert client.get(BASE).json()["run"] == paused
            assert post(client, "/1/step") == paused and len(sent) == 3
            post(
                client,
                "/1/resume",
                {"max_calls": run["max_calls"], "max_tokens": run["max_tokens"]},
            )
        run = post(client, "/1/step")
    assert run["status"] == "completed" and run["covered"] == len(text)
    assert "".join(sent) == text and run["calls"] == run["segments"] == len(sent)
    assert run["tokens"] == run["estimated_tokens"] and run["facts"] > 12
    assert post(client, "/1/step") == run
    with Session(engine) as db:
        output = db.query(models.AIOutput).one()
        assert json.loads(output.input_snapshot_json)["reading"] == run
        assert db.query(models.CaseFact).count() == run["facts"]
        assert db.query(models.FactSource).count() == run["segments"]
        assert "末尾证据" in output.content
        assert all(
            text[s.start_offset : s.end_offset] == s.source_text
            for s in db.query(models.FactSource)
        )
        assert not db.query(models.CaseFact).filter(models.CaseFact.status != "待确认").count()


@pytest.mark.parametrize("budget", [{"max_calls": 1}, {"max_tokens": 12000}])
def test_budget_pause_and_resume(env, budget):
    client, engine, sent = env
    run = setup(env, "甲" * 512, "乙" * 512, limit=512, **budget)
    assert post(client, "/1/step")["done"] == 1
    assert post(client, "/1/step")["status"] == "budget"
    with Session(engine) as db:
        assert db.query(models.CaseFact).count() == 0
    assert len(sent) == 1
    post(client, "/1/resume", {"max_calls": 2, "max_tokens": run["estimated_tokens"]})
    assert post(client, "/1/step")["status"] == "completed"
    assert sent == ["甲" * 512, "乙" * 512]


def test_short_direct_blocked_for_long_and_unconfirmed(env):
    client, engine, sent = env
    with Session(engine) as db:
        rec = attach(db, db.get(models.Case, 1), "材料" * 8000)
        rec.status = "draft"
        db.commit()
    assert client.post(BASE + "/plan", json={}).status_code == 409
    with Session(engine) as db:
        db.get(models.RedactionRecord, 1).status = "confirmed"
        db.commit()
    r = client.post("/cases/1/work-units/1/run")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "LONG_READ_REQUIRED"
    assert not sent
    assert post(client, "/plan", {})["requires_reading"]


def test_no_original_offsets_or_filename_for_redacted_copy(env):
    client, engine, sent = env
    with Session(engine) as db:
        attach(db, db.get(models.Case, 1), "【甲】已交付", "原始隐私已交付")
        db.commit()
    setup(env, "【甲】已交付")
    post(client, "/1/step")
    end = post(client, "/1/step")
    assert end["facts"] == 1 and end["documents"] == 2
    with Session(engine) as db:
        fact = db.query(models.CaseFact).one()
        assert len(fact.sources) == 2
        assert "原始隐私" not in db.query(models.AIOutput).one().content
        source = db.query(models.FactSource).filter_by(document_id=1).one()
        assert source.start_offset is None and source.end_offset is None
    assert sent == ["【甲】已交付"] * 2


@pytest.mark.parametrize("mutation", ["cancel", "withdraw", "replace", "parallel", "pause"])
def test_fence_during_model_call(env, monkeypatch, mutation):
    client, engine, _ = env
    setup(env, "合同约定一月履行。")

    def during(self, **kw):
        with Session(engine) as db:
            if mutation in {"pause", "cancel"}:
                reading.control(db, 1, 1, 1, mutation)
            elif mutation == "parallel":
                from fastapi import HTTPException

                with pytest.raises(HTTPException) as e:
                    reading.step(db, 1, 1, 1)
                assert e.value.status_code == 409
            else:
                rec = db.get(models.RedactionRecord, 1)
                if mutation == "withdraw":
                    rec.status = "cancelled"
                else:
                    rec.redacted_text = "改过的文稿"
                db.commit()
        return json.dumps(response("合同约定一月履行。")), {}

    monkeypatch.setattr(LLMGateway, "generate", during)
    run = post(client, "/1/step")
    assert run["status"] == {"cancel": "cancelled", "pause": "paused", "parallel": "completed"}.get(
        mutation, "stale"
    )
    with Session(engine) as db:
        assert db.query(models.CaseFact).count() == int(mutation == "parallel")
        assert db.query(models.AIOutput).count() == int(mutation == "parallel")


@pytest.mark.parametrize("reason", ["flag", "segment_output_limit"])
def test_saturation_and_smaller_parts(env, monkeypatch, reason):
    client, engine, _ = env
    setup(env, "甲" * 400 + "乙" * 400, max_calls=3, max_tokens=90000)

    def dense(self, **kw):
        text = kw["messages"][1]["content"].split("\n", 2)[-1]
        if len(text) > 400 and reason == "segment_output_limit":
            raise LLMGatewayError("截断", code=reason)
        return json.dumps(response(text, saturated=len(text) > 400)), {}

    monkeypatch.setattr(LLMGateway, "generate", dense)
    first = post(client, "/1/step")
    assert first["done"] == first["covered"] == 0 and first["segments"] == 2
    assert post(client, "/1/step")["covered"] == 400
    assert post(client, "/1/step")["status"] == "completed"
    with Session(engine) as db:
        assert db.query(models.CaseFact).count() == 2


def test_invalid_quote_failure_and_retry(env, monkeypatch):
    client, _, sent = env
    setup(env, "甲" * 400, "乙方签收。", max_calls=3, max_tokens=90000)
    post(client, "/1/step")
    with monkeypatch.context() as m:
        m.setattr(
            LLMGateway, "generate", lambda *a, **kw: (json.dumps(response("不存在的证据")), {})
        )
        bad = post(client, "/1/step")
    assert bad["status"] == "failed" and bad["done"] == 1
    post(client, "/1/resume", {"max_calls": 3, "max_tokens": 90000})
    assert post(client, "/1/step")["status"] == "completed"
    assert sent == ["甲" * 400, "乙方签收。"]


def test_interrupted_lease_and_fallback(env, monkeypatch):
    client, engine, _ = env
    setup(env, "末端凭证。", max_calls=2, max_tokens=80000)
    with Session(engine) as db:
        run = db.get(models.ReadingRun, 1)
        run.status = "running"
        run.calls = 1
        run.lease_until = utc_now() - timedelta(seconds=30)
        db.commit()
    assert client.get(BASE).json()["run"]["status"] == "failed"

    def fail(*a, **k):
        raise LLMGatewayError("模拟串", code="llm_timeout")

    monkeypatch.setattr(LLMGateway, "generate", fail)
    monkeypatch.setenv("ALLOW_LOCAL_AI_FALLBACK", "true")
    result = post(client, "/1/step")
    assert result["status"] == "partial" and result["calls"] == 2 and result["fallback"] == 1
    with Session(engine) as db:
        assert "模拟串" not in db.query(models.AIOutput).one().content


def test_scope_and_lifecycle(env):
    client, engine, _ = env
    setup(env, "甲方已验收。")
    assert client.post(BASE.replace("cases/1", "cases/2") + "/1/step").status_code == 404
    assert client.post(BASE + "/2/cancel").status_code == 404
    assert client.post(BASE + "/plan", json={"limit": 200}).status_code == 422
    with Session(engine) as db:
        case = db.get(models.Case, 1)
        case.deleted_at = utc_now()
        db.commit()
        assert client.get(BASE).status_code == 404
        lifecycle.permanently_delete_case(db, case, case.title)
        assert not db.query(models.ReadingRun).count() and not db.query(models.ReadingPart).count()


def test_stale_plan_and_replan(env):
    client, engine, _ = env
    run = setup(env, "原版本。")
    with Session(engine) as db:
        db.get(models.RedactionRecord, 1).redacted_text = "修订版。"
        db.commit()
    assert client.get(BASE).json()["run"]["status"] == "stale"
    args = {"snapshot": run["snapshot"], "max_calls": 10, "max_tokens": 150000}
    assert client.post(BASE + "/start", json=args).status_code == 409
    args["snapshot"] = post(client, "/plan", {})["snapshot"]
    assert post(client, "/start", args)["id"] == 2
    assert post(client, "/1/step")["status"] == "stale"
    assert post(client, "/2/step")["status"] == "completed"


@pytest.mark.parametrize("finalized", [True, False])
def test_old_run_does_not_block_replacement_short_copy(env, monkeypatch, finalized):
    client, engine, sent = env
    setup(env, "原版。")
    if finalized:
        assert post(client, "/1/step")["status"] == "completed"
        assert client.get(BASE).json()["run"]["status"] == "completed"
    with Session(engine) as db:
        db.get(models.RedactionRecord, 1).redacted_text = "改版。"
        db.commit()
    assert client.get(BASE).json()["run"]["status"] == "stale"
    from app.services.facts import extraction

    def direct(case, text):
        assert "私人姓名" not in text and "改版" in text
        return response("改版。")

    monkeypatch.setattr(extraction, "fact_extraction", direct)
    assert client.post("/cases/1/work-units/1/run").status_code == 200
    with Session(engine) as db:
        assert db.get(models.ReadingRun, 1).active_unit is None
        assert db.query(models.CaseFact).one().ai_fact == "改版。"


def test_invalid_saved_range_cannot_replace_draft(env):
    client, engine, _ = env
    setup(env, "第一段", "第二段")
    assert post(client, "/1/step")["done"] == 1
    with Session(engine) as db:
        db.query(models.ReadingPart).filter_by(ordinal=0).one().begin_at = 1
        db.commit()
    assert post(client, "/1/step")["status"] == "failed"
    with Session(engine) as db:
        assert db.query(models.AIOutput).count() == 0


def test_repeated_quote_has_no_fabricated_position(env):
    client, engine, _ = env
    setup(env, "甲" * 500)
    post(client, "/1/step")
    with Session(engine) as db:
        row = db.query(models.CaseFact).one()
        assert "多处匹配" in row.source_document and row.sources[0].start_offset is None


def test_same_words_on_rerun_keep_separate_sources_for_reviewed_fact(env, monkeypatch):
    client, engine, _ = env
    setup(env, "签收记录。", "签收记录。")
    post(client, "/1/step")
    assert post(client, "/1/step")["facts"] == 1
    with Session(engine) as db:
        original = db.query(models.CaseFact).one()
        original.status = "已确认"
        original.human_fact = "已核对两份记录。"
        original_id = original.id
        db.commit()

    run = setup(env)
    assert run["id"] == 2
    post(client, "/2/step")
    monkeypatch.setattr(LLMGateway, "generate", lambda *a, **kw: (json.dumps(response("")), {}))
    assert post(client, "/2/step")["facts"] == 1
    with Session(engine) as db:
        outputs = db.query(models.AIOutput).order_by(models.AIOutput.id).all()
        before, after = [json.loads(o.meta_json)["structured"]["key_facts"][0] for o in outputs]
        assert before["source"] == after["source"] and before["content"] == after["content"]
        assert before["fact_id"] == original_id != after["fact_id"]
        assert db.get(models.CaseFact, original_id).human_fact == "已核对两份记录。"
        for item, count in [(before, 2), (after, 1)]:
            row = db.get(models.CaseFact, item["fact_id"])
            assert len(row.sources) == len(item["anchors"]) == count
