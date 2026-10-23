from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ..services.case_map_updates import case_map_update_aggregator
from ..services.flagship_catalog import get_ai_case_map


router = APIRouter(prefix="/flagship", tags=["flagship"])


@router.get("/ai-case-map", response_model=dict)
def read_ai_case_map() -> dict:
    return get_ai_case_map()


@router.get("/ai-case-map/updates", response_model=dict)
def read_ai_case_map_updates(
    region: str | None = Query(default=None),
    after: str | None = Query(default=None, max_length=180),
    refresh: bool = Query(default=False),
) -> dict:
    try:
        return case_map_update_aggregator.read(
            region=region,
            after=after,
            force_refresh=refresh,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
