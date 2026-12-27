from __future__ import annotations

from typing import Any

COMPARISON_INPUT_NOT_READY = "CASE_COMPARISON_INPUT_NOT_READY"
COMPARISON_STALE = "CASE_COMPARISON_STALE"
COMPARISON_VALIDATION_FAILED = "CASE_COMPARISON_VALIDATION_FAILED"
COMPARISON_PRIVACY_BOUNDARY = "CASE_COMPARISON_PRIVACY_BOUNDARY"
COMPARISON_IDEMPOTENCY_CONFLICT = "CASE_COMPARISON_IDEMPOTENCY_CONFLICT"


class CaseComparisonError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 409,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.details = details or {}
