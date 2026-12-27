"""旧劳动争议模板接口：用预置内容生成分析、文书和风险提示，仅限劳动类的标准案件。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..presenters import serialize_output
from ..services import case_evidence, legacy_labor_templates
from ..services.lookup import require_case

router = APIRouter()


@router.post("/cases/{case_id}/workflow/run-analysis", response_model=schemas.AIOutputOut)
def run_analysis(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    return serialize_output(legacy_labor_templates.run_analysis(db, case), db)


@router.post("/cases/{case_id}/workflow/run-draft", response_model=schemas.AIOutputOut)
def run_draft(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    return serialize_output(legacy_labor_templates.run_draft(db, case), db)


@router.post("/cases/{case_id}/workflow/run-risk", response_model=schemas.AIOutputOut)
def run_risk(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    return serialize_output(legacy_labor_templates.run_risk(db, case), db)


@router.post("/cases/{case_id}/workflow/run-demo")
def run_demo(case_id: int, db: Session = Depends(get_db)):
    case = require_case(db, case_id)
    legacy_labor_templates.require_legacy_labor_template(case)
    case_evidence.regenerate_evidences(db, case)
    analysis = run_analysis(case_id, db)
    draft = run_draft(case_id, db)
    risk = run_risk(case_id, db)
    return {"message": "演示工作流已完成", "analysis": analysis, "draft": draft, "risk": risk}
