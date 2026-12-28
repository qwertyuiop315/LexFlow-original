"""候选知识接口：从已批准的工作单元生成候选，由人工决定是否沉淀。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..presenters import serialize_memory
from ..services import memory
from ..services.lookup import require_memory, require_work_unit_and_case

router = APIRouter()


@router.post("/work-units/{work_unit_id}/memory-candidate", response_model=schemas.MemoryOut)
def create_memory_candidate(work_unit_id: int, db: Session = Depends(get_db)):
    unit, case = require_work_unit_and_case(db, work_unit_id)
    return serialize_memory(memory.create_memory_candidate(db, case, unit))


@router.post("/memory/{memory_id}/decision", response_model=schemas.MemoryOut)
def decide_memory(memory_id: int, payload: schemas.MemoryDecision, db: Session = Depends(get_db)):
    return serialize_memory(memory.decide_memory(db, require_memory(db, memory_id), payload))
