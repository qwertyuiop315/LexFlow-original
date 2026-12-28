"""Legacy labor templates must not invent findings for other live case types."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models, schemas
from app.api import cases as cases_api
from app.api import legacy_labor_templates as templates_api
from app.api import work_units as work_units_api
from app.database import get_db


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    models.Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    app = FastAPI()
    app.add_api_route(
        "/cases", cases_api.create_case, methods=["POST"], response_model=schemas.CaseOut
    )
    for suffix, endpoint in [
        ("run-analysis", templates_api.run_analysis),
        ("run-draft", templates_api.run_draft),
        ("run-risk", templates_api.run_risk),
        ("run-demo", templates_api.run_demo),
        ("run-standard", work_units_api.run_standard_workflow),
    ]:
        app.add_api_route("/cases/{case_id}/workflow/" + suffix, endpoint, methods=["POST"])
    app.add_api_route(
        "/cases/{case_id}/work-units/{work_unit_id}/run",
        work_units_api.run_work_unit,
        methods=["POST"],
    )
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as browser:
        yield browser, db
    db.close()
    engine.dispose()


@pytest.mark.parametrize(
    "case_type,mode",
    [("AI声音人格权", "standard"), ("采购合同", "standard"), ("劳动仲裁", "ai_case")],
)
@pytest.mark.parametrize("action", ["run-analysis", "run-draft", "run-risk", "run-demo"])
def test_inapplicable_legacy_template_rejected_before_any_output(client, case_type, mode, action):
    browser, db = client
    case = models.Case(
        title="当前案件",
        claimant="申请人",
        employer="相对方",
        case_type=case_type,
        workflow_mode=mode,
        raw_facts="依据本次上传材料审查。",
    )
    db.add(case)
    db.flush()
    unit = models.WorkUnit(case_id=case.id, code="fact_structuring", title="旧事实模板", sequence=1)
    db.add(unit)
    db.commit()
    original_status = unit.status
    response = browser.post(f"/cases/{case.id}/workflow/{action}")
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "LEGACY_LABOR_TEMPLATE_NOT_APPLICABLE"
    assert db.query(models.AIOutput).count() == 0
    assert db.query(models.CaseFact).count() == 0
    assert db.query(models.Evidence).count() == 0
    db.refresh(unit)
    assert unit.status == original_status


@pytest.mark.parametrize("case_type", ["AI声音人格权", "采购合同"])
def test_other_case_work_unit_does_not_create_mock_facts(client, case_type):
    browser, db = client
    case = models.Case(
        title="当前案件",
        claimant="申请人",
        employer="相对方",
        case_type=case_type,
        workflow_mode="standard",
        raw_facts="审查本次材料。",
    )
    db.add(case)
    db.flush()
    unit = models.WorkUnit(case_id=case.id, code="fact_structuring", title="旧事实模板", sequence=1)
    db.add(unit)
    db.commit()
    original_status = unit.status
    response = browser.post(f"/cases/{case.id}/work-units/{unit.id}/run")
    assert response.status_code == 409, response.text
    assert db.query(models.CaseFact).count() == 0
    db.refresh(unit)
    assert unit.status == original_status


def test_explicit_labor_case_retains_old_template_and_other_case_standard_run_rejects(client):
    browser, db = client
    labor = models.Case(
        title="劳动争议",
        claimant="申请人",
        employer="公司",
        case_type="劳动仲裁",
        summary="解除劳动合同",
    )
    contract = models.Case(
        title="合同争议", claimant="买方", employer="卖方", case_type="采购合同", summary="货物交付"
    )
    db.add_all([labor, contract])
    db.commit()
    accepted = browser.post(f"/cases/{labor.id}/workflow/run-analysis")
    assert accepted.status_code == 200, accepted.text
    assert "劳动关系" in accepted.json()["content"]
    denied = browser.post(f"/cases/{contract.id}/workflow/run-standard")
    assert denied.status_code == 409
    assert db.query(models.WorkUnit).filter_by(case_id=contract.id).count() == 0
    assert db.query(models.AIOutput).filter_by(case_id=contract.id).count() == 0


@pytest.mark.parametrize("case_type", ["AI 著作权纠纷", "AI 声音权益纠纷"])
def test_empty_ai_intake_uses_controlled_workflow_without_invented_facts(client, case_type):
    browser, db = client
    response = browser.post(
        "/cases",
        json={
            "title": "尚待补充材料的事项",
            "claimant": "待识别",
            "employer": "待识别",
            "case_type": case_type,
            "workflow_mode": "ai_case",
        },
    )
    assert response.status_code == 200, response.text
    case_id = response.json()["id"]
    assert response.json()["workflow_mode"] == "ai_case"
    codes = {unit.code for unit in db.query(models.WorkUnit).filter_by(case_id=case_id)}
    assert "fact_extraction" in codes
    assert "fact_structuring" not in codes
    assert db.query(models.Document).filter_by(case_id=case_id).count() == 0
    assert db.query(models.CaseFact).filter_by(case_id=case_id).count() == 0
    denied = browser.post(f"/cases/{case_id}/workflow/run-analysis")
    assert denied.status_code == 409
    assert db.query(models.AIOutput).filter_by(case_id=case_id).count() == 0
