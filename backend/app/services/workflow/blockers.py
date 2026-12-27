from collections.abc import Iterable
from typing import Any

from ...schemas import BlockerSchema, WorkflowStepCode
from .constants import BLOCKER_ACTION_LABELS, BlockerCode


def make_blocker(
    code: BlockerCode,
    step: WorkflowStepCode,
    message: str,
    *,
    entity_type: str | None = None,
    entity_ids: Iterable[int] = (),
    resolution: str | None = None,
    details: dict[str, Any] | None = None,
) -> BlockerSchema:
    return BlockerSchema(
        code=code.value,
        step=step,
        severity="blocking",
        message=message,
        entity_type=entity_type,
        entity_ids=list(entity_ids),
        resolution=resolution or BLOCKER_ACTION_LABELS[code],
        details=details or {},
    )
