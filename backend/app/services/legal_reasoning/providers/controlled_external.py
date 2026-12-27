from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from ..controlled_generation import (
    ControlledCandidateBuilder,
    ControlledGenerationError,
    ControlledReasoningDraft,
)
from ..errors import PROVIDER_INVALID_RESPONSE, LegalReasoningRuntimeError
from ..frameworks.contract_breach_v1 import CONTRACT_BREACH_FRAMEWORK_V1
from ..prompts import DEFAULT_CONTROLLED_PROMPT_REGISTRY
from .base import ReasoningProviderRequest, ReasoningProviderResponse, provider_payload_hash
from .external_base import ExternalReasoningProvider
from .transport import JsonTransport

CONTROLLED_REASONING_DRAFT_JSON_SCHEMA = ControlledReasoningDraft.model_json_schema()


class ControlledExternalReasoningProvider(ExternalReasoningProvider):
    """External adapter that builds the canonical candidate from a constrained draft."""

    output_schema = CONTROLLED_REASONING_DRAFT_JSON_SCHEMA

    def __init__(self, transport: JsonTransport, *, model_name: str) -> None:
        super().__init__(
            transport,
            model_name=model_name,
            prompt_registry=DEFAULT_CONTROLLED_PROMPT_REGISTRY,
        )

    def generate(self, request: ReasoningProviderRequest) -> ReasoningProviderResponse:
        self._assert_external_boundary(request)
        try:
            prompt = self.prompt_registry.resolve(request.framework_code)
        except KeyError as error:
            raise LegalReasoningRuntimeError(
                PROVIDER_INVALID_RESPONSE,
                "No controlled prompt is registered for the selected reasoning framework.",
                details={"framework_code": request.framework_code},
            ) from error
        raw_response = self.transport.post_json(
            self._request_payload(
                system_instruction=prompt.system_instruction,
                user_message=prompt.render_user_message(request),
            ),
            request_hash=request.request_hash,
            extra_headers=self._extra_headers(),
        )
        draft = validate_controlled_draft(self._extract_content(raw_response))
        try:
            candidate = ControlledCandidateBuilder.build(
                draft,
                request=request,
                framework=CONTRACT_BREACH_FRAMEWORK_V1,
            )
        except ControlledGenerationError as error:
            raise LegalReasoningRuntimeError(
                PROVIDER_INVALID_RESPONSE,
                "Controlled reasoning draft could not be assembled.",
                details={
                    "validation_stage": "controlled_builder",
                    "error_type": type(error).__name__,
                    "path": error.path,
                    "rule": error.rule,
                    "builder_details": error.details,
                },
            ) from error
        return ReasoningProviderResponse(
            provider_code=self.provider_code,
            provider_mode=self.provider_mode,
            model_name=self.model_name,
            prompt_version=prompt.version,
            request_hash=request.request_hash,
            response_hash=provider_payload_hash(candidate.model_dump(mode="json")),
            candidate=candidate,
        )


def validate_controlled_draft(value: str | bytes | dict[str, Any]) -> ControlledReasoningDraft:
    try:
        if isinstance(value, bytes):
            payload = json.loads(value.decode("utf-8"))
        elif isinstance(value, str):
            payload = json.loads(value)
        else:
            payload = value
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise LegalReasoningRuntimeError(
            PROVIDER_INVALID_RESPONSE,
            "Controlled reasoning provider returned non-JSON content.",
            details={
                "validation_stage": "controlled_json_decode",
                "error_type": type(error).__name__,
            },
        ) from error
    try:
        return ControlledReasoningDraft.model_validate(payload)
    except ValidationError as error:
        first = error.errors(include_url=False)[0] if error.errors() else {}
        location = first.get("loc", ())
        path = "$." + ".".join(str(part) for part in location) if location else "$"
        raise LegalReasoningRuntimeError(
            PROVIDER_INVALID_RESPONSE,
            "Controlled reasoning provider output failed draft validation.",
            details={
                "validation_stage": "controlled_draft",
                "path": path,
                "rule": first.get("type", "pydantic"),
                "error_count": error.error_count(),
            },
        ) from error


__all__ = [
    "CONTROLLED_REASONING_DRAFT_JSON_SCHEMA",
    "ControlledExternalReasoningProvider",
    "validate_controlled_draft",
]
