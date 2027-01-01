"""Dossier lifecycle and isolation at the HTTP boundary. No network or user database."""

import hashlib
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import models
from app.api.dossier import router
from app.clock import utc_now
from app.database import get_db
from app.dossier_models import CaseDossier
from app.services import dossier, dossier_analysis
from app.services.cases import lifecycle

URL = "/cases/1/dossier"
DOCS = (
    "原合同📄。甲方与乙方约定A项目交付日期为2026年3月10日。",
    "补充协议约定A项目交付日期顺延至2026年4月15日。",
    "乙方明确不同意A项目延期交付。",
)


def add_doc(db, case_id, text, raw=None):
    raw = raw or text
    doc = models.Document(
        case_id=case_id,
        filename="原件姓名.txt",
        file_type="txt",
        raw_text=raw,
        storage_provider="inline_text",
    )
    db.add(doc)
    db.flush()
    db.add(
        models.RedactionRecord(
            case_id=case_id,
            document_id=doc.id,
            status="confirmed",
            redacted_text=text,
            source_checksum=hashlib.sha256(raw.encode()).hexdigest(),
            source_material_version=0,
            confirmed_at=utc_now(),
        )
    )
    db.flush()


@pytest.fixture
def local(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'dossier.db'}")
    models.Base.metadata.create_all(engine)
    app = FastAPI()
    app.include_router(router)

    def session():
        with Session(engine, autoflush=False) as db:
            yield db

    app.dependency_overrides[get_db] = session
    with Session(engine) as db:
        for i in [1, 2, 3]:
            db.add(models.Case(id=i, title=f"案号{i}", claimant="A", employer="B"))
        db.flush()
        for text in DOCS:
            add_doc(db, 1, text, raw="未脱敏标识" + text)
        add_doc(db, 2, "另案海运提单涉及船舶保险。")
        db.commit()
    with TestClient(app) as client:
        yield client, engine
    engine.dispose()


def ok(response):
    assert response.status_code == 200, response.text[:500]
    assert response.headers["cache-control"] == "no-store"
    assert all(term not in response.text for term in ("未脱敏标识", "原件姓名", "律师手改正文"))
    return response.json()


def post(client, path, rev="empty", root=URL, **options):
    return client.post(root + "/" + path, json={"revision": rev, **options})


def test_lifecycle_recovery_and_versioned_citations(local):
    client, engine = local
    assert ok(client.get(URL))["status"] == "empty"
    with Session(engine) as db:
        assert not db.get(CaseDossier, 1)
    first = ok(post(client, "build"))
    assert first["characters"] == sum(map(len, DOCS))
    assert first["status"] == "ready" and first["documents"] == first["segments"] == 3
    assert len(first["conflicts"]) >= 2
    assert "A项目" in {x["name"] for x in first["entities"]}
    assert [e["date"] for e in first["events"]] == ["2026-03-10", "2026-04-15", ""]
    one = first["revision"]
    assert ok(post(client, "build", one)) == first
    asked = ok(post(client, "ask", one, query="A项目交付日期"))
    assert post(client, "clear", one).status_code == 409
    turn = asked["turns"][-1]
    assert "待核分歧" in turn["answer"] and len(turn["hits"]) >= 2
    assert "不同意" in turn["answer"]
    for entry in first["events"] + turn["hits"]:
        doc = DOCS[entry["document_id"] - 1]
        assert entry["quote"] == doc[entry["start"] : entry["end"]]
        source = ok(
            client.get(
                URL + f"/passages/{entry['passage_id']}", params={"revision": asked["revision"]}
            )
        )
        assert source["text"] == doc and not source["previous"] and not source["next"]
    assert client.get(URL + "/passages/2", params={"revision": one}).status_code == 409
    checked = ok(
        post(client, "review", asked["revision"], index=0, decision="reviewed", note="核查生效条件")
    )
    engine.dispose()
    assert ok(client.get(URL)) == checked
    again = ok(post(client, "ask", checked["revision"], query="还有其他依据吗？"))
    assert "沿用上轮" in again["turns"][-1]["answer"]
    assert again["conflicts"][0]["note"] == "核查生效条件"
    assert len(again["turns"]) == 2
    with Session(engine) as db:
        saved = db.get(CaseDossier, 1).payload
        assert all(t not in saved for t in (*DOCS, "未脱敏标识", "原件姓名"))
    assert ok(post(client, "clear", again["revision"]))["status"] == "empty"
    assert post(client, "ask", again["revision"], query="合同").status_code == 409
    with Session(engine) as db:
        assert not db.get(CaseDossier, 1)
        assert db.query(models.Document).filter_by(case_id=1).count() == 3


def test_cross_case_no_evidence_archive_and_delete(local):
    client, engine = local
    state = ok(post(client, "build"))
    other = "/cases/2/dossier"
    state2 = ok(post(client, "build", root=other))
    assert state["revision"] != state2["revision"]
    assert post(client, "ask", state["revision"], root=other, query="交付日期").status_code == 409
    assert (
        client.get(other + "/passages/1", params={"revision": state["revision"]}).status_code == 409
    )
    turn = ok(post(client, "ask", state["revision"], query="船舶保险"))["turns"][-1]
    assert not turn["hits"] and "足够相关" in turn["answer"]
    assert "海运提单" not in json.dumps(turn, ensure_ascii=False)
    assert post(client, "build", root="/cases/3/dossier").status_code == 409
    with Session(engine) as db:
        case = db.get(models.Case, 1)
        case.deleted_at = utc_now()
        db.commit()
        assert client.get(URL).status_code == 404
        lifecycle.permanently_delete_case(db, case, case.title)
        db.expire_all()
        assert not db.get(CaseDossier, 1) and db.get(CaseDossier, 2)
    assert ok(client.get(other)) == state2


@pytest.mark.parametrize(
    "change", ["text", "withdraw", "replace", "raw", "version", "fact", "damaged", "add"]
)
def test_stale_rejects_all_dependent_access_and_can_clear(local, change):
    client, engine = local
    first = ok(post(client, "build"))
    prior = ok(post(client, "ask", first["revision"], query="绝不可显示的旧问题"))
    rev = prior["revision"]
    with Session(engine) as db:
        rec = db.get(models.RedactionRecord, 1)
        if change == "text":
            rec.redacted_text += "新约定"
        elif change == "withdraw":
            rec.status = "cancelled"
        elif change == "replace":
            rec.version += 1
        elif change == "raw":
            db.get(models.Document, 1).raw_text = "真实文字变化"
        elif change == "version":
            db.get(models.Case, 1).material_version += 1
        elif change == "fact":
            db.add(models.CaseFact(case_id=1, status="已确认", ai_fact="复核"))
        elif change == "damaged":
            db.get(CaseDossier, 1).payload = "{}"
        else:
            add_doc(db, 1, "新材料")
        db.commit()
    hidden = ok(client.get(URL))
    assert hidden["status"] == "stale" and hidden["revision"] == rev
    assert not any(hidden[k] for k in ("turns", "events", "conflicts", "entities"))
    assert "旧问题" not in str(hidden)
    assert client.get(URL + "/passages/1", params={"revision": rev}).status_code == 409
    assert post(client, "review", rev, index=0, decision="distinct").status_code == 409
    assert post(client, "ask", rev, query="交付").status_code == 409
    if change in {"withdraw", "raw", "version"}:
        r = post(client, "build", rev)
        assert r.status_code == 409 and "原件姓名" not in r.text
    else:
        rebuilt = ok(post(client, "build", rev))
        assert not rebuilt["turns"] and rebuilt["revision"] != rev
        assert post(client, "clear", rev).status_code == 409
        rev = rebuilt["revision"]
    assert ok(post(client, "clear", rev))["status"] == "empty"


def test_revalidated_after_search_and_while_building(local, monkeypatch):
    client, engine = local
    prior = ok(post(client, "build"))
    original = dossier_analysis.search

    def change(*args, **kwargs):
        with Session(engine) as db:
            db.get(models.RedactionRecord, 1).status = "cancelled"
            db.commit()
        return original(*args, **kwargs)

    monkeypatch.setattr(dossier_analysis, "search", change)
    assert post(client, "ask", prior["revision"], query="交付").status_code == 409
    with Session(engine) as db:
        assert db.get(CaseDossier, 1).revision == prior["revision"]
        db.get(models.RedactionRecord, 1).status = "confirmed"
        db.commit()
    ok(post(client, "clear", prior["revision"]))
    analyze = dossier_analysis.analyze

    def changed_analyze(parts):
        with Session(engine) as db:
            db.get(models.RedactionRecord, 1).redacted_text += "新增内容"
            db.commit()
        return analyze(parts)

    monkeypatch.setattr(dossier_analysis, "analyze", changed_analyze)
    assert post(client, "build").status_code == 409
    assert ok(client.get(URL))["status"] == "empty"


def test_approved_fact_link_does_not_import_private_edits(local):
    client, engine = local
    with Session(engine) as db:
        f = models.CaseFact(case_id=1, ai_fact="草稿", human_fact="律师手改正文", status="已确认")
        f.sources.append(models.FactSource(document_id=2, source_text=DOCS[1]))
        db.add(f)
        db.add(models.CaseFact(case_id=1, ai_fact="秘密", status="待确认"))
        db.commit()
    state = ok(post(client, "build"))
    assert state["reviewed_facts"] == 1
    updated = ok(post(client, "ask", state["revision"], query="补充协议"))
    assert "已确认事实编号 1" in updated["turns"][0]["answer"]
    with Session(engine) as db:
        db.get(models.CaseFact, 1).human_fact = "修订"
        db.commit()
    assert ok(client.get(URL))["status"] == "stale"


def test_input_limits_and_turn_rotation(local):
    client, _ = local
    state = ok(post(client, "build"))
    rev = state["revision"]
    for q in ["   ", "x" * 501]:
        assert post(client, "ask", rev, query=q).status_code == 422
    assert post(client, "ask", rev, query="交付", case_id=2).status_code == 422
    assert post(client, "review", rev, index=-1, decision="open").status_code == 422
    assert post(client, "review", rev, index=888, decision="open").status_code == 404
    assert post(client, "review", rev, index=0, decision="adopt").status_code == 422
    assert client.get(URL + "/passages/0", params={"revision": rev}).status_code == 404
    for i in range(dossier.TURN_LIMIT + 1):
        state = ok(post(client, "ask", state["revision"], query=f"第{i}次核查"))
    assert len(state["turns"]) == 20 and state["turns"][0]["query"] == "第1次核查"


def test_million_characters_middle_tail_and_same_document_neighbors(local):
    client, engine = local
    marker = "中部特别条款规定归还光谱仪。"
    tail = "末尾备忘录提及海棠仓库移交。"
    text = ("序言。" + "示例。" * 200000)[:500000] + marker
    text += ("其他内容。" * 100000)[: 1000000 - len(text) - len(tail)] + tail
    with Session(engine) as db:
        add_doc(db, 3, text)
        db.commit()
    root = "/cases/3/dossier"
    current = ok(post(client, "build", root=root))
    assert current["characters"] == 1000000 and current["segments"] >= 1250
    for term in ("光谱仪", "海棠仓库"):
        current = ok(post(client, "ask", current["revision"], root=root, query=term))
        hit = current["turns"][-1]["hits"][0]
        assert term in hit["quote"] == text[hit["start"] : hit["end"]]
        src = ok(
            client.get(
                root + f"/passages/{hit['passage_id']}", params={"revision": current["revision"]}
            )
        )
        assert src["text"] == text[src["start"] : src["end"]]
        assert src["previous"] == text[src["start"] - 300 : src["start"]]
        assert src["next"] == text[src["end"] : src["end"] + 300]


@pytest.mark.parametrize(
    "first,second,query",
    [
        ("合同金额100元", "合同金额2万元", "合同金额20000元"),
        ("合同金额21元", "合同金额1元", "合同金额1元"),
        ("合同金额100元", "合同金额２万元", "合同金额20000元"),
        ("合同交付日期为2026年3月10日", "合同交付日期为2026年4月15日", "合同交付日期2026-04-15"),
    ],
)
def test_requested_measure_not_just_heading(local, first, second, query):
    client, engine = local
    text = first + "。" + "中间项。" * 135 + second + "。"
    with Session(engine) as db:
        add_doc(db, 3, text)
        db.commit()
    root = "/cases/3/dossier"
    state = ok(post(client, "build", root=root))
    asked = ok(post(client, "ask", state["revision"], root=root, query=query))
    hit = asked["turns"][-1]["hits"][0]
    assert second in hit["quote"] == text[hit["start"] : hit["end"]]
    assert first not in hit["quote"]


@pytest.mark.parametrize(
    "word,query", [("交付", "交付"), ("2万元", "20000元"), ("ABC321", "ABC321")]
)
def test_split_term_has_a_single_citable_window(local, word, query):
    client, engine = local
    text = "甲" * 799 + word + "乙" * 340
    with Session(engine) as db:
        add_doc(db, 3, text)
        db.commit()
    root = "/cases/3/dossier"
    state = ok(post(client, "build", root=root))
    assert state["characters"] == len(text) and state["segments"] == 2
    asked = ok(post(client, "ask", state["revision"], root=root, query=query))
    hit = asked["turns"][-1]["hits"][0]
    src = ok(
        client.get(root + f"/passages/{hit['passage_id']}", params={"revision": asked["revision"]})
    )
    assert word in hit["quote"] == text[hit["start"] : hit["end"]]
    assert src["start"] <= hit["start"] < hit["end"] <= src["end"]
    assert src["text"] == text[src["start"] : src["end"]]


def test_followup_prioritizes_dissent_and_never_joins_documents(local):
    client, engine = local
    state = ok(post(client, "build"))
    asked = ok(post(client, "ask", state["revision"], query="交付日期"))
    follow = ok(post(client, "ask", asked["revision"], query="还有反证吗？"))
    assert "不同意" in follow["turns"][-1]["hits"][0]["quote"]
    with Session(engine) as db:
        add_doc(db, 3, "甲方交")
        add_doc(db, 3, "付货物")
        db.commit()
    root = "/cases/3/dossier"
    state = ok(post(client, "build", root=root))
    asked = ok(post(client, "ask", state["revision"], root=root, query="交付"))
    assert not asked["turns"][-1]["hits"]
