from __future__ import annotations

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
    PROVIDER_AUTHENTICATION_FAILED,
    PROVIDER_INVALID_RESPONSE,
    PROVIDER_RATE_LIMITED,
    PROVIDER_RESPONSE_TOO_LARGE,
    PROVIDER_TIMEOUT,
    PROVIDER_UNAVAILABLE,
    LegalReasoningRuntimeError,
)

logger = logging.getLogger(__name__)


class HttpResponse(Protocol):
    headers: Mapping[str, str] | Message
    status: int

    def read(self, amount: int | None = None) -> bytes: ...
    def close(self) -> None: ...


HttpSender = Callable[[Request, float, ssl.SSLContext], HttpResponse]


class JsonTransport(Protocol):
    def post_json(
        self,
        payload: Mapping[str, Any],
        *,
        request_hash: str,
        extra_headers: Mapping[str, str] | None = None,
    ) -> dict[str, Any]: ...


@dataclass(frozen=True)
class ReasoningTransportConfig:
    url: str
    api_key: str = field(repr=False)
    provider_name: str
    timeout_seconds: float = 30.0
    max_response_bytes: int = 2 * 1024 * 1024
    auth_header: str = "Authorization"
    auth_scheme: str = "Bearer"
    verify_tls: bool = True
    model_name: str = "unknown"


def _default_sender(request: Request, timeout: float, context: ssl.SSLContext) -> HttpResponse:
    return urlopen(request, timeout=timeout, context=context)  # type: ignore[return-value]


class ReasoningHttpTransport:
    """Bounded JSON transport that never logs credentials, prompts, or responses."""

    def __init__(
        self, config: ReasoningTransportConfig, *, sender: HttpSender | None = None
    ) -> None:
        self.config = config
        self._sender = sender or _default_sender
        self._ssl_context = (
            ssl.create_default_context() if config.verify_tls else ssl._create_unverified_context()
        )

    def post_json(
        self,
        payload: Mapping[str, Any],
        *,
        request_hash: str,
        extra_headers: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        status = "error"
        error_type: str | None = None
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        auth_value = self.config.api_key
        if self.config.auth_scheme:
            auth_value = f"{self.config.auth_scheme} {auth_value}"
        headers[self.config.auth_header] = auth_value
        headers.update(extra_headers or {})
        request = Request(
            self.config.url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        response: HttpResponse | None = None
        try:
            response = self._sender(request, self.config.timeout_seconds, self._ssl_context)
            status_code = int(getattr(response, "status", 200))
            if status_code >= 400:
                self._raise_status(status_code)
            body = self._read_bounded(response)
            try:
                result = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise LegalReasoningRuntimeError(
                    PROVIDER_INVALID_RESPONSE,
                    "Reasoning provider returned a non-JSON HTTP response.",
                    details={"error_type": type(error).__name__},
                ) from error
            if not isinstance(result, dict):
                raise LegalReasoningRuntimeError(
                    PROVIDER_INVALID_RESPONSE,
                    "Reasoning provider response must be a JSON object.",
                )
            status = "success"
            return result
        except HTTPError as error:
            try:
                self._raise_status(error.code)
            except LegalReasoningRuntimeError as mapped:
                error_type = mapped.code
                raise
            finally:
                error.close()
        except TimeoutError as error:
            error_type = PROVIDER_TIMEOUT
            raise LegalReasoningRuntimeError(
                PROVIDER_TIMEOUT, "Reasoning provider request timed out."
            ) from error
        except URLError as error:
            if isinstance(error.reason, (socket.timeout, TimeoutError)):
                error_type = PROVIDER_TIMEOUT
                raise LegalReasoningRuntimeError(
                    PROVIDER_TIMEOUT, "Reasoning provider request timed out."
                ) from error
            error_type = PROVIDER_UNAVAILABLE
            raise LegalReasoningRuntimeError(
                PROVIDER_UNAVAILABLE,
                "Reasoning provider connection failed.",
                details={"error_type": type(error.reason).__name__},
            ) from error
        except (ConnectionError, OSError) as error:
            error_type = PROVIDER_UNAVAILABLE
            raise LegalReasoningRuntimeError(
                PROVIDER_UNAVAILABLE,
                "Reasoning provider connection failed.",
                details={"error_type": type(error).__name__},
            ) from error
        except LegalReasoningRuntimeError as error:
            error_type = error.code
            raise
        finally:
            if response is not None:
                response.close()
            logger.info(
                "legal_reasoning_provider_call provider=%s request_hash=%s sent_field_names=%s "
                "status=%s latency_ms=%d error_type=%s",
                self.config.provider_name,
                request_hash,
                sorted(payload),
                status,
                int((time.monotonic() - started) * 1000),
                error_type,
            )
            self._persist_audit(
                latency_ms=int((time.monotonic() - started) * 1000),
                success=status == "success",
                error_code=error_type,
            )

    def _persist_audit(self, *, latency_ms: int, success: bool, error_code: str | None) -> None:
        # Audit metadata is best-effort and intentionally contains no prompt,
        # response, credential, or case material.
        try:
            from .... import models
            from ....database import SessionLocal

            db = SessionLocal()
            try:
                db.add(
                    models.AIExecutionLog(
                        task_type="legal_reasoning",
                        provider=self.config.provider_name,
                        model=self.config.model_name,
                        latency_ms=latency_ms,
                        success=success,
                        error_code=error_code,
                    )
                )
                db.commit()
            finally:
                db.close()
        except Exception:
            logger.exception("Unable to persist legal reasoning AI audit metadata")

    def _read_bounded(self, response: HttpResponse) -> bytes:
        content_length = response.headers.get("Content-Length")
        if content_length:
            try:
                if int(content_length) > self.config.max_response_bytes:
                    raise LegalReasoningRuntimeError(
                        PROVIDER_RESPONSE_TOO_LARGE,
                        "Reasoning provider response exceeded the configured size limit.",
                    )
            except ValueError:
                pass
        body = response.read(self.config.max_response_bytes + 1)
        if len(body) > self.config.max_response_bytes:
            raise LegalReasoningRuntimeError(
                PROVIDER_RESPONSE_TOO_LARGE,
                "Reasoning provider response exceeded the configured size limit.",
            )
        return body

    @staticmethod
    def _raise_status(status_code: int) -> None:
        if status_code in {401, 403}:
            raise LegalReasoningRuntimeError(
                PROVIDER_AUTHENTICATION_FAILED,
                "Reasoning provider authentication or authorization failed.",
                details={"remote_status": status_code},
            )
        if status_code == 429:
            raise LegalReasoningRuntimeError(
                PROVIDER_RATE_LIMITED,
                "Reasoning provider rate limit was reached.",
                details={"remote_status": status_code},
            )
        if status_code >= 500:
            raise LegalReasoningRuntimeError(
                PROVIDER_UNAVAILABLE,
                "Reasoning provider is temporarily unavailable.",
                details={"remote_status": status_code},
            )
        raise LegalReasoningRuntimeError(
            PROVIDER_INVALID_RESPONSE,
            "Reasoning provider returned an unsupported HTTP status.",
            details={"remote_status": status_code},
        )
