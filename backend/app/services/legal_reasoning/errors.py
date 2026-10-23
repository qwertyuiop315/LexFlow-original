from __future__ import annotations

from typing import Any


INPUT_NOT_READY = "legal_reasoning_input_not_ready"
UNSUPPORTED_CASE_CLASSIFICATION = "legal_reasoning_unsupported_case_classification"
FRAMEWORK_NOT_AVAILABLE = "legal_reasoning_framework_not_available"
CANDIDATE_INVALID = "legal_reasoning_candidate_invalid"
SNAPSHOT_NOT_FOUND = "legal_reasoning_snapshot_not_found"
REVIEW_TARGET_NOT_FOUND = "legal_reasoning_review_target_not_found"
SNAPSHOT_NOT_REVIEWABLE = "legal_reasoning_snapshot_not_reviewable"
SNAPSHOT_STALE = "legal_reasoning_snapshot_stale"
NO_PROJECTABLE_ISSUES = "legal_reasoning_no_projectable_issues"
EMPTY_REVISION = "legal_reasoning_empty_revision"
CASE_NOT_FOUND = "legal_reasoning_case_not_found"
ADOPTED_REASONING_REQUIRED = "legal_reasoning_adopted_snapshot_required"
REASONING_CONTEXT_STALE = "legal_reasoning_context_stale"
REASONING_ISSUE_NOT_FOUND = "legal_reasoning_issue_not_found"
PROVIDER_CONFIGURATION_ERROR = "legal_reasoning_provider_configuration_error"
PROVIDER_PRIVACY_VIOLATION = "legal_reasoning_provider_privacy_violation"
PROVIDER_AUTHENTICATION_FAILED = "legal_reasoning_provider_authentication_failed"
PROVIDER_RATE_LIMITED = "legal_reasoning_provider_rate_limited"
PROVIDER_TIMEOUT = "legal_reasoning_provider_timeout"
PROVIDER_UNAVAILABLE = "legal_reasoning_provider_unavailable"
PROVIDER_INVALID_RESPONSE = "legal_reasoning_provider_invalid_response"
PROVIDER_RESPONSE_TOO_LARGE = "legal_reasoning_provider_response_too_large"


class LegalReasoningRuntimeError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}


class LegalReasoningValidationError(ValueError):
    """Raised when a reasoning candidate violates the server-owned framework."""

    code = "legal_reasoning_validation_failed"

    def __init__(self, message: str, *, details: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.details = details or []
