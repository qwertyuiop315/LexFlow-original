"""案件证据接口：由材料生成证据表、修改证据、查看证明链与证据缺口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..services import case_evidence
from ..services.lookup import require_case, require_evidence

router = APIRouter()


@router.post("/cases/{case_id}/workflow/run-evidence", response_model=list[schemas.EvidenceOut])
def run_evidence(case_id: int, db: Session = Depends(get_db)):
    return case_evidence.regenerate_evidences(db, require_case(db, case_id))


@router.get("/cases/{case_id}/evidences", response_model=list[schemas.EvidenceOut])
def get_evidences(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return case_evidence.list_evidences(db, case_id)


@router.patch("/evidences/{evidence_id}", response_model=schemas.EvidenceOut)
def update_evidence(
    evidence_id: int, payload: schemas.EvidenceUpdate, db: Session = Depends(get_db)
):
    return case_evidence.update_evidence(db, require_evidence(db, evidence_id), payload)


@router.get("/cases/{case_id}/evidence-proof-chain", response_model=list[dict])
def get_evidence_proof_chain(case_id: int, db: Session = Depends(get_db)):
    """Build the three-layer chain: Evidence → Facts → Issues."""
    require_case(db, case_id)
    return case_evidence.build_proof_chain(db, case_id)


@router.get("/cases/{case_id}/evidence-gaps", response_model=list[dict])
def get_evidence_gaps(case_id: int, db: Session = Depends(get_db)):
    """Analyze evidence gaps by confirmed issue."""
    require_case(db, case_id)
    return case_evidence.find_evidence_gaps(db, case_id)
