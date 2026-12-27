"""法律知识库接口：从决策留痕沉淀知识、列出已沉淀的知识、为案件推荐相近经验。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..presenters import serialize_memory
from ..services import memory
from ..services.lookup import require_case, require_trace_and_case

router = APIRouter()


@router.post("/memory/from-trace/{trace_id}", response_model=schemas.MemoryOut)
def create_memory_from_trace(trace_id: int, db: Session = Depends(get_db)):
    trace, case = require_trace_and_case(db, trace_id)
    return serialize_memory(memory.create_memory_from_trace(db, case, trace))


@router.get("/memory", response_model=list[schemas.MemoryOut])
def list_memory(db: Session = Depends(get_db)):
    return [serialize_memory(item) for item in memory.list_adopted_memories(db)]


@router.get("/cases/{case_id}/memory-recommendations")
def memory_recommendations(case_id: int, db: Session = Depends(get_db)):
    return memory.recommend_for_case(db, require_case(db, case_id))
