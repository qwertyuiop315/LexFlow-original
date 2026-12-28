"""Tests for the case-stage and evidence endpoints added during release stabilization.

Covers the contract that CaseStatusBar / EvidenceManager rely on:
- /cases/{id}/stage  -> actionable workflow state, blockers, next_steps
- /cases/{id}/evidences -> case-scoped evidence list
- PATCH /evidences/{id} -> allowed field update + single event
- /cases/{id}/workflow/run-evidence -> regenerate without losing what the lawyer changed
- /cases/{id}/evidence-gaps -> empty / with-evidence / missing case
- /cases/{id}/evidence-proof-chain -> fact-evidence-issue linkage
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import main, models
from app.database import get_db
from app.utils import log_event


@pytest.fixture()
def db() -> Session:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db: Session):
    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    try:
        yield TestClient(main.app)
    finally:
        main.app.dependency_overrides.clear()


def _make_case(db: Session, *, case_type: str = "合同纠纷") -> models.Case:
    case = models.Case(
        title="测试案件",
        claimant="甲",
        employer="乙",
        case_type=case_type,
        raw_facts="2022年签订合同总价180万。甲方付款144万。对交付未验收发生争议。",
        claims="解除返还违约金",
        defenses="需求变更",
        workflow_mode="ai_case",
    )
    db.add(case)
    db.flush()
    return case


def _make_evidence(
    db: Session, case: models.Case, name: str = "合同", strength: str = "high"
) -> models.Evidence:
    ev = models.Evidence(
        case_id=case.id,
        name=name,
        category="合同订立",
        fact_to_prove="证明合同关系",
        source_document="材料.txt",
        strength=strength,
        notes="",
    )
    db.add(ev)
    db.flush()
    return ev


def test_stage_returns_workflow_state(client: TestClient, db: Session) -> None:
    case = _make_case(db)
    db.add(
        models.CaseFact(
            case_id=case.id,
            category="入职",
            ai_fact="2022年签订合同",
            status="待确认",
            fact_version=1,
            material_version=1,
        )
    )
    db.commit()

    r = client.get(f"/cases/{case.id}/stage")
    assert r.status_code == 200
    data = r.json()
    assert data["case_id"] == case.id
    assert "stage" in data and "stage_label" in data
    assert "progress_percent" in data
    assert "progress_detail" in data
    assert "blockers" in data and "next_steps" in data
    # next_step should surface a blocking action when blocked
    assert isinstance(data["next_steps"], list)


def test_stage_missing_case_404(client: TestClient) -> None:
    r = client.get("/cases/999999/stage")
    assert r.status_code == 404
    assert "案件" in r.json()["detail"] or "未找到" in r.json()["detail"]


def test_evidences_case_scoped(client: TestClient, db: Session) -> None:
    c1 = _make_case(db)
    c2 = _make_case(db)
    _make_evidence(db, c1, "甲合同")
    _make_evidence(db, c2, "乙合同")
    db.commit()

    r = client.get(f"/cases/{c1.id}/evidences")
    assert r.status_code == 200
    names = [e["name"] for e in r.json()]
    assert names == ["甲合同"]
    # case 2 must not leak into case 1
    assert "乙合同" not in names


def test_evidence_patch_updates_field_and_writes_single_event(
    client: TestClient, db: Session
) -> None:
    case = _make_case(db)
    ev = _make_evidence(db, case, "合同", "high")
    db.commit()

    r = client.patch(f"/evidences/{ev.id}", json={"strength": "low", "notes": "补强"})
    assert r.status_code == 200
    assert r.json()["strength"] == "low"
    assert r.json()["notes"] == "补强"
    # exactly one evidence_updated event
    evs = (
        db.query(models.WorkflowEvent)
        .filter(
            models.WorkflowEvent.case_id == case.id,
            models.WorkflowEvent.event_type == "evidence_updated",
        )
        .all()
    )
    assert len(evs) == 1


def test_evidence_patch_rejects_a_case_in_the_recycle_bin(client: TestClient, db: Session) -> None:
    case = _make_case(db)
    ev = _make_evidence(db, case, "合同", "high")
    db.commit()
    assert client.delete(f"/cases/{case.id}").status_code == 200

    assert client.patch(f"/evidences/{ev.id}", json={"strength": "low"}).status_code == 404
    db.refresh(ev)
    assert ev.strength == "high"


def test_regenerating_evidence_keeps_what_the_lawyer_changed(
    client: TestClient, db: Session
) -> None:
    case = _make_case(db)
    # 没有材料时系统只会生成一条「案件材料摘要」，和律师改过的这条同名。
    edited = _make_evidence(db, case, "案件材料摘要", "low")
    _make_evidence(db, case, "没有改过的旧条目", "low")
    db.commit()
    client.patch(f"/evidences/{edited.id}", json={"strength": "high", "notes": "原件在律师处"})

    response = client.post(f"/cases/{case.id}/workflow/run-evidence")
    assert response.status_code == 200
    assert [(row["id"], row["strength"], row["notes"]) for row in response.json()] == [
        (edited.id, "high", "原件在律师处")
    ]


def test_old_edit_record_does_not_protect_a_reused_evidence_id(
    client: TestClient, db: Session
) -> None:
    case = _make_case(db)
    # 旧版本重新生成时会删掉改过的条目，它的编号可能又给了后来生成的条目。
    log_event(db, case.id, "evidence_updated", "律师更新证据信息", {"evidence_id": 1})
    assert _make_evidence(db, case, "后来生成的条目").id == 1
    db.commit()

    rows = client.post(f"/cases/{case.id}/workflow/run-evidence").json()
    assert [row["name"] for row in rows] == ["案件材料摘要"]


def test_evidence_patch_missing_404(client: TestClient) -> None:
    r = client.patch("/evidences/999999", json={"strength": "low"})
    assert r.status_code == 404


def test_evidence_gaps_empty_and_with_evidence(client: TestClient, db: Session) -> None:
    # empty evidence -> still 200, gaps reflect missing proof
    c_empty = _make_case(db)
    db.add(
        models.CaseIssue(
            case_id=c_empty.id,
            title="合同解除权",
            description="逾期解除",
            issue_type="合同纠纷",
            status="人工确认",
            fact_version=1,
            issue_version=1,
        )
    )
    db.commit()
    r = client.get(f"/cases/{c_empty.id}/evidence-gaps")
    assert r.status_code == 200

    # with evidence -> 200 and suggestions present
    c_has = _make_case(db)
    _make_evidence(db, c_has, "合同", "high")
    db.add(
        models.CaseIssue(
            case_id=c_has.id,
            title="合同解除权",
            description="逾期解除",
            issue_type="合同纠纷",
            status="人工确认",
            fact_version=1,
            issue_version=1,
        )
    )
    db.commit()
    r2 = client.get(f"/cases/{c_has.id}/evidence-gaps")
    assert r2.status_code == 200
    for gap in r2.json():
        assert "suggestion" in gap


def test_evidence_gaps_missing_case(client: TestClient) -> None:
    assert client.get("/cases/999999/evidence-gaps").status_code == 404


def test_evidence_proof_chain_links_fact_to_evidence(client: TestClient, db: Session) -> None:
    case = _make_case(db)
    _make_evidence(db, case, "合同", "high")
    fact = models.CaseFact(
        case_id=case.id,
        category="合同",
        ai_fact="2022年签订合同",
        human_fact="2022年签订合同",
        status="已确认",
        fact_version=1,
        material_version=1,
    )
    db.add(fact)
    issue = models.CaseIssue(
        case_id=case.id,
        title="合同解除权",
        description="逾期解除",
        issue_type="合同纠纷",
        status="人工确认",
        fact_version=1,
        issue_version=1,
    )
    db.add(issue)
    db.commit()

    r = client.get(f"/cases/{case.id}/evidence-proof-chain")
    assert r.status_code == 200
    rows = r.json()
    assert any(row["fact_id"] == fact.id for row in rows)
    # at least one row should carry the contract evidence
    contracts = [
        row for row in rows if any(e["evidence_name"] == "合同" for e in row["supporting_evidence"])
    ]
    assert contracts, "expected fact to link to '合同' evidence"
    # three-layer linkage: the row that links the fact to evidence should also
    # surface the confirmed issue in linked_issues (fact.category in issue.title).
    linked = [row for row in rows if any(i["issue_id"] == issue.id for i in row["linked_issues"])]
    assert linked, "expected fact to link to the confirmed issue (three-layer chain)"


@pytest.mark.parametrize("field", ["related_fact_ids", "related_facts"])
def test_proof_chain_uses_the_links_the_lawyer_filled_in(
    client: TestClient, db: Session, field: str
) -> None:
    case = _make_case(db)
    fact = models.CaseFact(
        case_id=case.id,
        category="付款",
        # 引号在库里是转义过的，拿整串 JSON 直接比对会漏掉。
        ai_fact='甲方称"款项已经付清"',
        status="已确认",
        fact_version=case.fact_version,
    )
    db.add(fact)
    db.commit()
    value = str(fact.id) if field == "related_fact_ids" else fact.ai_fact
    issue = client.post(
        f"/cases/{case.id}/issues",
        json={"title": "违约责任", "reason": "律师补充", field: [value]},
    ).json()

    [row] = client.get(f"/cases/{case.id}/evidence-proof-chain").json()
    assert row["linked_issues"] == [{"issue_id": issue["id"], "issue_title": "违约责任"}]
