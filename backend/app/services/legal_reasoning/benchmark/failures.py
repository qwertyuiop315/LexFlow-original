from __future__ import annotations

from ..errors import (
    PROVIDER_AUTHENTICATION_FAILED,
    PROVIDER_CONFIGURATION_ERROR,
    PROVIDER_INVALID_RESPONSE,
    PROVIDER_RATE_LIMITED,
    PROVIDER_RESPONSE_TOO_LARGE,
    PROVIDER_TIMEOUT,
    PROVIDER_UNAVAILABLE,
)
from .schemas import BenchmarkScore, MeasurementStatus, ProviderFailureCategory


INFRASTRUCTURE_FAILURE_CATEGORIES = frozenset(
    {
        "configuration",
        "dns_resolution",
        "connection",
        "tls",
        "timeout",
        "authentication",
        "authorization",
        "rate_limit",
        "provider_5xx",
        "unknown_infrastructure",
    }
)


def classify_provider_failure(
    error_code: str,
    details: dict[str, object],
) -> ProviderFailureCategory:
    remote_status = details.get("remote_status")
    error_type = str(details.get("error_type") or "").lower()
    validation_stage = str(details.get("validation_stage") or "")
    if error_code == PROVIDER_CONFIGURATION_ERROR:
        return "configuration"
    if error_code == PROVIDER_TIMEOUT:
        return "timeout"
    if error_code == PROVIDER_AUTHENTICATION_FAILED:
        return "authorization" if remote_status == 403 else "authentication"
    if error_code == PROVIDER_RATE_LIMITED:
        return "rate_limit"
    if error_code == PROVIDER_RESPONSE_TOO_LARGE:
        return "response_size"
    if error_code == PROVIDER_UNAVAILABLE:
        if remote_status is not None and int(remote_status) >= 500:
            return "provider_5xx"
        if error_type in {"gaierror", "eai_again", "eai_noname"}:
            return "dns_resolution"
        if "ssl" in error_type or "certificate" in error_type:
            return "tls"
        if error_type in {"connectionrefusederror", "connectionreseterror", "brokenpipeerror"}:
            return "connection"
        return "unknown_infrastructure"
    if error_code == PROVIDER_INVALID_RESPONSE:
        if remote_status is not None:
            return "provider_http"
        if validation_stage in {"json_decode", "http_json_decode"} or error_type in {
            "jsondecodeerror",
            "unicodedecodeerror",
        }:
            return "response_decode"
        if validation_stage == "provider_reference":
            return "response_reference"
        if validation_stage in {"json_schema", "pydantic", "repair_claim_lock"}:
            return "response_schema"
        return "unknown_model_output"
    if error_code == "framework_validation_failed":
        return "framework_validation"
    return "unknown_model_output"


def measurement_statuses(
    scores: tuple[BenchmarkScore, ...],
) -> tuple[MeasurementStatus, MeasurementStatus, MeasurementStatus]:
    if not scores:
        return "not_measured", "not_measured", "not_measured"
    infrastructure = [
        score
        for score in scores
        if score.failure_category in INFRASTRUCTURE_FAILURE_CATEGORIES
    ]
    if len(infrastructure) == len(scores):
        return "infrastructure_failed", "infrastructure_failed", "infrastructure_failed"
    if infrastructure:
        return "not_measured", "not_measured", "not_measured"
    quality_status: MeasurementStatus = "measured" if any(score.valid for score in scores) else "not_measured"
    return "measured", "measured", quality_status
