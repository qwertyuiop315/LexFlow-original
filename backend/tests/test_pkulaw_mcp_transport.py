from __future__ import annotations

import json
import logging
import socket
import ssl
from collections.abc import Callable

import pytest

from app.services.legal_research.errors import (
    MCP_AUTHENTICATION_FAILED,
    MCP_INVALID_RESPONSE,
    MCP_PROTOCOL_ERROR,
    MCP_RATE_LIMITED,
    MCP_RESPONSE_TOO_LARGE,
    MCP_TIMEOUT,
    MCP_UNAVAILABLE,
    LegalResearchError,
)
from app.services.legal_research.providers.mcp_transport import (
    McpHttpTransport,
    McpTransportConfig,
)


class MockResponse:
    def __init__(
        self,
        body: bytes | dict,
        *,
        status: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.body = (
            json.dumps(body, ensure_ascii=False).encode("utf-8")
            if isinstance(body, dict)
            else body
        )
        self.status = status
        self.headers = headers or {}
        self.closed = False

    def read(self, amount: int | None = None) -> bytes:
        return self.body if amount is None else self.body[:amount]

    def close(self) -> None:
        self.closed = True


def success(result: dict | None = None) -> MockResponse:
    return MockResponse({"jsonrpc": "2.0", "id": 1, "result": result or {"items": []}})


def transport(
    sender: Callable,
    *,
    token: str = "secret-token-sentinel",
    sleeper: Callable[[float], None] = lambda _seconds: None,
    max_response_bytes: int = 2 * 1024 * 1024,
    verify_tls: bool = True,
) -> McpHttpTransport:
    return McpHttpTransport(
        McpTransportConfig(
            url="https://mcp.example.invalid/rpc",
            token=token,
            timeout_seconds=3.0,
            verify_tls=verify_tls,
            max_response_bytes=max_response_bytes,
        ),
        provider_name="PKULAW_MCP",
        sender=sender,
        sleeper=sleeper,
    )


def test_transport_sends_bearer_jsonrpc_and_returns_result() -> None:
    captured = {}

    def sender(request, timeout_seconds, ssl_context):
        captured["authorization"] = request.get_header("Authorization")
        captured["timeout"] = timeout_seconds
        captured["verify_mode"] = ssl_context.verify_mode
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return success({"items": [{"id": "public-law"}]})

    result = transport(sender).call_tool("verified.search", {"confirmed_terms": ["合同"]})

    assert result == {"items": [{"id": "public-law"}]}
    assert captured["authorization"] == "Bearer secret-token-sentinel"
    assert captured["payload"]["method"] == "tools/call"
    assert captured["timeout"] == 3.0
    assert captured["verify_mode"] == ssl.CERT_REQUIRED
    assert captured["payload"] == {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "verified.search",
            "arguments": {"confirmed_terms": ["合同"]},
            "_meta": {"progressToken": 1},
        },
    }


def test_transport_accepts_streamable_http_sse_response() -> None:
    body = (
        'event: message\n'
        'data: {"jsonrpc":"2.0","id":1,"result":{"content":'
        '[{"type":"text","text":"[]"}]}}\n\n'
    ).encode("utf-8")
    captured = {}

    def sender(request, *_args):
        captured["accept"] = request.get_header("Accept")
        return MockResponse(body, headers={"Content-Type": "text/event-stream"})

    result = transport(sender).call_tool("search_article", {"text": "公开关键词"})

    assert result == {"content": [{"type": "text", "text": "[]"}]}
    assert captured["accept"] == "application/json, text/event-stream"


def test_transport_rejects_malformed_sse_without_retry() -> None:
    with pytest.raises(LegalResearchError) as caught:
        transport(
            lambda *_args: MockResponse(
                b"event: message\ndata: not-json\n\n",
                headers={"Content-Type": "text/event-stream"},
            )
        ).call_tool("search_article", {"text": "公开关键词"})

    assert caught.value.code == MCP_INVALID_RESPONSE


@pytest.mark.parametrize("status", [401, 403])
def test_transport_rejects_auth_errors_without_retry(status: int) -> None:
    calls = 0

    def sender(*_args):
        nonlocal calls
        calls += 1
        return MockResponse(b"", status=status)

    with pytest.raises(LegalResearchError) as caught:
        transport(sender).call_tool("verified.search", {})

    assert caught.value.code == MCP_AUTHENTICATION_FAILED
    assert caught.value.status_code == status
    assert caught.value.retryable is False
    assert calls == 1


def test_transport_retries_reasonable_429_once() -> None:
    responses = [
        MockResponse(b"", status=429, headers={"Retry-After": "0.25"}),
        success({"items": []}),
    ]
    sleeps = []

    result = transport(
        lambda *_args: responses.pop(0),
        sleeper=sleeps.append,
    ).call_tool("verified.search", {})

    assert result == {"items": []}
    assert sleeps == [0.25]


@pytest.mark.parametrize("retry_after", [None, "30", "invalid"])
def test_transport_does_not_retry_unreasonable_429(retry_after: str | None) -> None:
    headers = {"Retry-After": retry_after} if retry_after is not None else {}
    calls = 0

    def sender(*_args):
        nonlocal calls
        calls += 1
        return MockResponse(b"", status=429, headers=headers)

    with pytest.raises(LegalResearchError) as caught:
        transport(sender).call_tool("verified.search", {})

    assert caught.value.code == MCP_RATE_LIMITED
    assert calls == 1


def test_transport_timeout_is_explicit_and_not_retried() -> None:
    calls = 0

    def sender(*_args):
        nonlocal calls
        calls += 1
        raise socket.timeout("timed out")

    with pytest.raises(LegalResearchError) as caught:
        transport(sender).call_tool("verified.search", {})

    assert caught.value.code == MCP_TIMEOUT
    assert calls == 1


def test_transport_retries_connection_error_once_then_succeeds() -> None:
    calls = 0

    def sender(*_args):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ConnectionError("offline")
        return success({"items": []})

    assert transport(sender).call_tool("verified.search", {}) == {"items": []}
    assert calls == 2


def test_transport_stops_after_second_connection_error() -> None:
    calls = 0

    def sender(*_args):
        nonlocal calls
        calls += 1
        raise ConnectionError("offline")

    with pytest.raises(LegalResearchError) as caught:
        transport(sender).call_tool("verified.search", {})

    assert caught.value.code == MCP_UNAVAILABLE
    assert calls == 2


@pytest.mark.parametrize("status", [500, 502, 503])
def test_transport_maps_5xx_without_fake_fallback(status: int) -> None:
    with pytest.raises(LegalResearchError) as caught:
        transport(lambda *_args: MockResponse(b"", status=status)).call_tool(
            "verified.search", {}
        )
    assert caught.value.code == MCP_UNAVAILABLE


@pytest.mark.parametrize(
    "body,code",
    [
        (b"not-json", MCP_INVALID_RESPONSE),
        ({"jsonrpc": "2.0", "id": 1, "error": {"code": -32001}}, MCP_PROTOCOL_ERROR),
        ({"jsonrpc": "2.0", "id": 1}, MCP_INVALID_RESPONSE),
        ({"jsonrpc": "2.0", "id": 1, "result": {"isError": True}}, MCP_PROTOCOL_ERROR),
    ],
)
def test_transport_rejects_non_json_mcp_error_and_missing_schema(body, code: str) -> None:
    with pytest.raises(LegalResearchError) as caught:
        transport(lambda *_args: MockResponse(body)).call_tool("verified.search", {})
    assert caught.value.code == code


def test_transport_rejects_oversized_response() -> None:
    body = b"{" + b"x" * 128 + b"}"
    with pytest.raises(LegalResearchError) as caught:
        transport(
            lambda *_args: MockResponse(body),
            max_response_bytes=64,
        ).call_tool("verified.search", {})
    assert caught.value.code == MCP_RESPONSE_TOO_LARGE


def test_transport_never_logs_token_or_arguments(
    caplog: pytest.LogCaptureFixture,
) -> None:
    token = "secret-token-never-log"
    sensitive_value = "sensitive-argument-never-log"
    caplog.set_level(
        logging.INFO,
        logger="app.services.legal_research.providers.mcp_transport",
    )

    transport(lambda *_args: success(), token=token).call_tool(
        "verified.search",
        {"abstract_facts": [sensitive_value], "max_results": 3},
    )

    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert token not in logged
    assert sensitive_value not in logged
    assert "PKULAW_MCP" in logged
    assert "verified.search" in logged
    assert "abstract_facts" in logged
    assert "max_results" in logged
