"""工作单元接口：列出、准备、运行和人工复核。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..presenters import serialize_work_unit
from ..services import legacy_labor_templates, work_unit_runner
from ..services.legal_research import LegalResearchError
from ..services.lookup import (
    require_case,
    require_case_work_unit,
    require_work_unit_and_case,
)
from ..services.work_units import provisioning, review
from .deps import legal_research_http_error

router = APIRouter()


@router.get("/cases/{case_id}/work-units", response_model=list[schemas.WorkUnitOut])
def list_work_units(case_id: int, db: Session = Depends(get_db)):
    with db.no_autoflush:
        require_case(db, case_id)
        return [serialize_work_unit(item) for item in provisioning.list_work_units(db, case_id)]


@router.post("/cases/{case_id}/analyses/prepare", response_model=list[schemas.WorkUnitOut])
def prepare_analysis_work_units(case_id: int, db: Session = Depends(get_db)):
    """Idempotently materialize one analysis task for every current issue.

    Older cases can have a published issue version without child analysis work
    units.  The browser cannot execute tasks that do not exist, so preparation
    is an explicit fast request and never calls the LLM itself.
    """
    units = provisioning.prepare_analysis_units(db, require_case(db, case_id))
    return [serialize_work_unit(item) for item in units]


@router.get("/work-units/{work_unit_id}", response_model=schemas.WorkUnitOut)
def get_work_unit(work_unit_id: int, db: Session = Depends(get_db)):
    unit, _ = require_work_unit_and_case(db, work_unit_id)
    return serialize_work_unit(unit)


@router.post("/cases/{case_id}/work-units/{work_unit_id}/run", response_model=schemas.WorkUnitOut)
def run_work_unit(case_id: int, work_unit_id: int, db: Session = Depends(get_db)):
    try:
        unit = work_unit_runner.run_work_unit(db, case_id, work_unit_id)
    except LegalResearchError as error:
        raise legal_research_http_error(error) from error
    return serialize_work_unit(unit)


@router.post("/cases/{case_id}/workflow/run-standard")
def run_standard_workflow(case_id: int, db: Session = Depends(get_db)):
    units = legacy_labor_templates.run_standard_workflow(db, require_case(db, case_id))
    return {
        "message": "P0 标准工作流已生成，等待人工复核",
        "work_units": [serialize_work_unit(item) for item in units],
    }


@router.post(
    "/cases/{case_id}/work-units/{work_unit_id}/review", response_model=schemas.WorkUnitOut
)
def review_work_unit(
    case_id: int, work_unit_id: int, payload: schemas.WorkUnitReview, db: Session = Depends(get_db)
):
    case = require_case(db, case_id)
    unit = require_case_work_unit(db, case_id, work_unit_id)
    return serialize_work_unit(review.review_work_unit(db, case, unit, payload))
