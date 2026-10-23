from __future__ import annotations

import types

import pytest

from app.services.llm.gateway import classify_provider_error


@pytest.mark.parametrize(
    ("status_code", "expected_code", "retryable"),
    [
        (401, "llm_authentication_failed", False),
        (403, "llm_authentication_failed", False),
        (402, "llm_quota_exhausted", False),
        (429, "llm_rate_limited", True),
        (504, "llm_timeout", True),
        (400, "llm_request_rejected", False),
        (500, "llm_provider_unavailable", True),
    ],
)
def test_provider_http_failures_are_safe_and_actionable(
    status_code: int,
    expected_code: str,
    retryable: bool,
) -> None:
    error = RuntimeError("sensitive provider response")
    error.status_code = status_code  # type: ignore[attr-defined]

    code, message, actual_retryable = classify_provider_error(error, "DeepSeek")

    assert code == expected_code
    assert actual_retryable is retryable
    assert "DeepSeek" in message
    assert "sensitive provider response" not in message


def test_nested_response_status_is_classified() -> None:
    error = RuntimeError("raw response")
    error.response = types.SimpleNamespace(status_code=401)  # type: ignore[attr-defined]

    code, _message, retryable = classify_provider_error(error, "DeepSeek")

    assert code == "llm_authentication_failed"
    assert retryable is False


class ProviderTimeoutError(RuntimeError):
    pass


class APIConnectionError(RuntimeError):
    pass


def test_transport_failures_are_distinguished() -> None:
    timeout_code, _timeout_message, timeout_retryable = classify_provider_error(
        ProviderTimeoutError("timeout detail"),
        "DeepSeek",
    )
    connection_code, _connection_message, connection_retryable = classify_provider_error(
        APIConnectionError("connection detail"),
        "DeepSeek",
    )

    assert (timeout_code, timeout_retryable) == ("llm_timeout", True)
    assert (connection_code, connection_retryable) == ("llm_connection_failed", True)
