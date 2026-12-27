from __future__ import annotations

import hashlib
import json
import logging
import socket
import ssl
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from email.message import Message
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from ..errors import (
    MCP_AUTHENTICATION_FAILED,
    MCP_INVALID_RESPONSE,
    MCP_PROTOCOL_ERROR,
    MCP_RATE_LIMITED,
    MCP_RESPONSE_TOO_LARGE,
    MCP_TIMEOUT,
    MCP_UNAVAILABLE,
    LegalResearchError,
)

logger = logging.getLogger(__name__)


class HttpResponse(Protocol):
    headers: Mapping[str, str] | Message
    status: int

    def read(self, amount: int | None = None) -> bytes: ...

    def close(self) -> None: ...


HttpSender = Callable[[Request, float, ssl.SSLContext], HttpResponse]


@dataclass(frozen=True)
class McpTransportConfig:
    url: str
    token: str = field(repr=False)
    timeout_seconds: float = 10.0
    verify_tls: bool = True
    max_response_bytes: int = 2 * 1024 * 1024
    max_retry_after_seconds: float = 5.0


def _default_sender(
    request: Request,
    timeout_seconds: float,
    context: ssl.SSLContext,
) -> HttpResponse:
    return urlopen(request, timeout=timeout_seconds, context=context)  # type: ignore[return-value]


class McpHttpTransport:
    def __init__(
        self,
        config: McpTransportConfig,
        *,
        provider_name: str,
        sender: HttpSender | None = None,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self.provider_name = provider_name
        self._sender = sender or _default_sender
        self._sleeper = sleeper
        self._request_sequence = 0
        self._ssl_context = (
            ssl.create_default_context() if config.verify_tls else ssl._create_unverified_context()
        )

    def call_tool(
        self,
        tool_name: str,
        arguments: Mapping[str, Any],
        *,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        payload_arguments = dict(arguments)
        request_hash = hashlib.sha256(
            json.dumps(
                payload_arguments,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        started = time.monotonic()
        status = "error"
        error_type: str | None = None
        try:
            result = self._call_with_bounded_retry(
                tool_name,
                payload_arguments,
                timeout_seconds=timeout_seconds or self.config.timeout_seconds,
            )
            status = "success"
            return result
        except LegalResearchError as error:
            error_type = error.code
            raise
        finally:
            logger.info(
                "legal_research_provider_call provider=%s tool=%s request_hash=%s "
                "sent_field_names=%s status=%s latency_ms=%d error_type=%s",
                self.provider_name,
                tool_name,
                request_hash,
                sorted(payload_arguments),
                status,
                int((time.monotonic() - started) * 1000),
                error_type,
            )

    def list_tools(self, *, timeout_seconds: float | None = None) -> list[dict[str, Any]]:
        """Return the server-advertised MCP tools without guessing their names."""
        result = self._call_jsonrpc(
            "tools/list",
            {},
            timeout_seconds=timeout_seconds or self.config.timeout_seconds,
        )
        tools = result.get("tools")
        if not isinstance(tools, list) or not all(isinstance(item, dict) for item in tools):
            raise LegalResearchError(
                MCP_INVALID_RESPONSE,
                "法律研究 MCP 响应缺少工具列表。",
                status_code=502,
            )
        return tools

    def _call_with_bounded_retry(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        connection_attempt = 0
        rate_limit_attempt = 0
        while True:
            try:
                return self._call_once(
                    tool_name,
                    arguments,
                    timeout_seconds=timeout_seconds,
                )
            except _ConnectionFailure as error:
                if connection_attempt >= 1:
                    raise LegalResearchError(
                        MCP_UNAVAILABLE,
                        "法律研究 MCP 连接失败。",
                        status_code=503,
                        retryable=True,
                        details={"error_type": type(error.original).__name__},
                    ) from error.original
                connection_attempt += 1
            except _RateLimited as error:
                retry_after = error.retry_after_seconds
                can_retry = (
                    rate_limit_attempt < 1
                    and retry_after is not None
                    and 0 <= retry_after <= self.config.max_retry_after_seconds
                )
                if not can_retry:
                    raise LegalResearchError(
                        MCP_RATE_LIMITED,
                        "法律研究 MCP 请求受到速率限制。",
                        status_code=429,
                        retryable=True,
                        details={"retry_after_seconds": retry_after},
                    ) from error
                rate_limit_attempt += 1
                self._sleeper(retry_after)

    def _call_once(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        return self._call_jsonrpc(
            "tools/call",
            {
                "name": tool_name,
                "arguments": arguments,
                "_meta": {"progressToken": self._request_sequence + 1},
            },
            timeout_seconds=timeout_seconds,
        )

    def _call_jsonrpc(
        self,
        method: str,
        params: dict[str, Any],
        *,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        self._request_sequence += 1
        request_payload = {
            "jsonrpc": "2.0",
            "id": self._request_sequence,
            "method": method,
            "params": params,
        }
        request = Request(
            self.config.url,
            data=json.dumps(request_payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.config.token}",
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
            method="POST",
        )
        response: HttpResponse | None = None
        try:
            response = self._sender(request, timeout_seconds, self._ssl_context)
            status_code = int(getattr(response, "status", 200))
            if status_code >= 400:
                self._raise_http_status(status_code, response.headers)
            body = self._read_bounded(response)
        except HTTPError as error:
            try:
                self._raise_http_status(error.code, error.headers)
            finally:
                error.close()
            raise AssertionError("unreachable") from error
        except TimeoutError as error:
            raise LegalResearchError(
                MCP_TIMEOUT,
                "法律研究 MCP 请求超时。",
                status_code=504,
                retryable=True,
            ) from error
        except (URLError, ConnectionError, OSError) as error:
            if isinstance(error, URLError) and isinstance(
                error.reason, (socket.timeout, TimeoutError)
            ):
                raise LegalResearchError(
                    MCP_TIMEOUT,
                    "法律研究 MCP 请求超时。",
                    status_code=504,
                    retryable=True,
                ) from error
            raise _ConnectionFailure(error) from error
        finally:
            if response is not None:
                response.close()
        return self._parse_jsonrpc(body)

    def _read_bounded(self, response: HttpResponse) -> bytes:
        content_length = response.headers.get("Content-Length")
        if content_length:
            try:
                if int(content_length) > self.config.max_response_bytes:
                    raise self._too_large()
            except ValueError:
                pass
        body = response.read(self.config.max_response_bytes + 1)
        if len(body) > self.config.max_response_bytes:
            raise self._too_large()
        return body

    def _parse_jsonrpc(self, body: bytes) -> dict[str, Any]:
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError as error:
            raise LegalResearchError(
                MCP_INVALID_RESPONSE,
                "法律研究 MCP 返回了非 JSON 响应。",
                status_code=502,
                details={"error_type": type(error).__name__},
            ) from error
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as json_error:
            payload = _parse_sse_payload(text)
            if payload is None:
                raise LegalResearchError(
                    MCP_INVALID_RESPONSE,
                    "法律研究 MCP 返回了非 JSON/SSE 响应。",
                    status_code=502,
                    details={"error_type": type(json_error).__name__},
                ) from json_error
        if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0":
            raise LegalResearchError(
                MCP_PROTOCOL_ERROR,
                "法律研究 MCP 返回了无效 JSON-RPC 响应。",
                status_code=502,
            )
        remote_error = payload.get("error")
        if remote_error is not None:
            remote_code = remote_error.get("code") if isinstance(remote_error, dict) else None
            raise LegalResearchError(
                MCP_PROTOCOL_ERROR,
                "法律研究 MCP 返回协议错误。",
                status_code=502,
                details={"remote_code": remote_code},
            )
        result = payload.get("result")
        if not isinstance(result, dict):
            raise LegalResearchError(
                MCP_INVALID_RESPONSE,
                "法律研究 MCP 响应缺少结构化 result。",
                status_code=502,
            )
        if result.get("isError") is True:
            raise LegalResearchError(
                MCP_PROTOCOL_ERROR,
                "法律研究 MCP 工具执行失败。",
                status_code=502,
            )
        return result

    def _raise_http_status(
        self,
        status_code: int,
        headers: Mapping[str, str] | Message,
    ) -> None:
        if status_code in {401, 403}:
            raise LegalResearchError(
                MCP_AUTHENTICATION_FAILED,
                "法律研究 MCP 身份认证或授权失败。",
                status_code=status_code,
                retryable=False,
                details={"remote_status": status_code},
            )
        if status_code == 429:
            raise _RateLimited(_parse_retry_after(headers.get("Retry-After")))
        if status_code >= 500:
            raise LegalResearchError(
                MCP_UNAVAILABLE,
                "法律研究 MCP 服务暂时不可用。",
                status_code=503,
                retryable=True,
                details={"remote_status": status_code},
            )
        raise LegalResearchError(
            MCP_PROTOCOL_ERROR,
            "法律研究 MCP 返回不支持的 HTTP 状态。",
            status_code=502,
            retryable=False,
            details={"remote_status": status_code},
        )

    @staticmethod
    def _too_large() -> LegalResearchError:
        return LegalResearchError(
            MCP_RESPONSE_TOO_LARGE,
            "法律研究 MCP 响应超过允许大小。",
            status_code=502,
            retryable=False,
        )


class _ConnectionFailure(Exception):
    def __init__(self, original: BaseException) -> None:
        super().__init__(type(original).__name__)
        self.original = original


class _RateLimited(Exception):
    def __init__(self, retry_after_seconds: float | None) -> None:
        super().__init__("rate_limited")
        self.retry_after_seconds = retry_after_seconds


def _parse_retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value.strip())
    except (TypeError, ValueError):
        return None


def _parse_sse_payload(value: str) -> dict[str, Any] | None:
    data_lines: list[str] = []
    for line in value.splitlines():
        if not line.strip():
            parsed = _parse_sse_data(data_lines)
            if parsed is not None:
                return parsed
            data_lines = []
            continue
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
    return _parse_sse_data(data_lines)


def _parse_sse_data(lines: list[str]) -> dict[str, Any] | None:
    if not lines:
        return None
    try:
        value = json.loads("\n".join(lines))
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None
