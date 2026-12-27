from __future__ import annotations

import json
from abc import ABC, abstractmethod
from typing import Any, Literal

from ..errors import (
    PROVIDER_INVALID_RESPONSE,
    PROVIDER_PRIVACY_VIOLATION,
    LegalReasoningRuntimeError,
)
from ..prompts import DEFAULT_REASONING_PROMPT_REGISTRY, PromptRegistry
from .base import (
    ReasoningProviderRequest,
    ReasoningProviderResponse,
    provider_payload_hash,
)
from .structured_output import validate_structured_candidate
from .transport import JsonTransport


class ExternalReasoningProvider(ABC):
    privacy_mode: Literal["REDACTED_EXTERNAL"] = "REDACTED_EXTERNAL"
    provider_mode: Literal["EXTERNAL"] = "EXTERNAL"

    def __init__(
        self,
        transport: JsonTransport,
        *,
        model_name: str,
        prompt_registry: PromptRegistry = DEFAULT_REASONING_PROMPT_REGISTRY,
    ) -> None:
        self.transport = transport
        self.model_name = model_name
        self.prompt_registry = prompt_registry

    def generate(self, request: ReasoningProviderRequest) -> ReasoningProviderResponse:
        self._assert_external_boundary(request)
        try:
            prompt = self.prompt_registry.resolve(request.framework_code)
        except KeyError as error:
            raise LegalReasoningRuntimeError(
                PROVIDER_INVALID_RESPONSE,
                "No prompt version is registered for the selected reasoning framework.",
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
        raw_content = self._extract_content(raw_response)
        try:
            candidate = self._validate_provider_candidate(raw_content, request)
        except LegalReasoningRuntimeError as error:
            if not self._is_repairable(error):
                raise
            original_payload = _decoded_object(raw_content)
            locked_claims = _claim_signature(original_payload)
            if not locked_claims:
                raise
            repair_response = self.transport.post_json(
                self._request_payload(
                    system_instruction=(
                        f"{prompt.system_instruction}\n"
                        "你正在执行一次且仅一次结构修复。只能修复缺失必填字段、Schema 不合规或无效引用。"
                        "不得新增、删除、替换、重排请求权，不得改变 claim_key 或 claim_type。"
                        "修复后的 JSON 仍须通过原始严格 Schema 和引用检查。只返回修复后的 JSON 对象。"
                    ),
                    user_message=_repair_user_message(
                        request=request,
                        original_payload=original_payload,
                        locked_claims=locked_claims,
                        error=error,
                    ),
                ),
                request_hash=request.request_hash,
                extra_headers=self._extra_headers(),
            )
            candidate = self._validate_provider_candidate(
                self._extract_content(repair_response), request
            )
            if _candidate_claim_signature(candidate) != locked_claims:
                raise LegalReasoningRuntimeError(
                    PROVIDER_INVALID_RESPONSE,
                    "Repair response changed the provider's original claim selection.",
                    details={
                        "validation_stage": "repair_claim_lock",
                        "rule": "claim_selection_changed",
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

    @staticmethod
    def _validate_provider_candidate(
        value: str | dict[str, Any],
        request: ReasoningProviderRequest,
    ):
        candidate = validate_structured_candidate(value)
        request_elements = {
            template.code: {element.key for element in template.elements}
            for template in request.claim_templates
        }
        for claim in candidate.claims:
            if claim.claim_type not in request_elements:
                raise _invalid_reference("claims.claim_type", "unknown_claim_template")
            candidate_element_keys = {element.element_key for element in claim.elements}
            if not candidate_element_keys.issubset(request_elements[claim.claim_type]):
                raise _invalid_reference("claims.elements.element_key", "unknown_element_reference")
        claim_elements = {
            claim.claim_key: {element.element_key for element in claim.elements}
            for claim in candidate.claims
        }
        allowed_facts = {
            (fact.id, fact.fact_version, fact.content_hash) for fact in request.context.facts
        }
        for link in candidate.fact_links:
            if (link.fact_id, link.fact_version, link.fact_content_hash) not in allowed_facts:
                raise _invalid_reference("fact_links", "unknown_fact_reference")
            if link.claim_key not in claim_elements:
                raise _invalid_reference("fact_links.claim_key", "unknown_claim_reference")
            if link.element_key not in claim_elements[link.claim_key]:
                raise _invalid_reference("fact_links.element_key", "unknown_element_reference")
        node_keys = {node.node_key for node in candidate.issue_nodes}
        for node in candidate.issue_nodes:
            if node.claim_key not in claim_elements:
                raise _invalid_reference("issue_nodes.claim_key", "unknown_claim_reference")
            if (
                node.element_key is not None
                and node.element_key not in claim_elements[node.claim_key]
            ):
                raise _invalid_reference("issue_nodes.element_key", "unknown_element_reference")
            if node.parent_node_key is not None and node.parent_node_key not in node_keys:
                raise _invalid_reference("issue_nodes.parent_node_key", "unknown_parent_reference")
        return candidate

    @staticmethod
    def _is_repairable(error: LegalReasoningRuntimeError) -> bool:
        if error.code != PROVIDER_INVALID_RESPONSE:
            return False
        stage = error.details.get("validation_stage")
        rule = error.details.get("rule")
        return stage in {"json_schema", "pydantic", "provider_reference"} and (
            stage != "json_schema"
            or rule
            in {
                "required",
                "additionalProperties",
                "type:object",
                "type:array",
                "type:string",
                "type:integer",
                "type:number",
                "type:boolean",
                "enum",
                "const",
                "anyOf",
                "minItems",
                "minLength",
            }
        )

    @staticmethod
    def _assert_external_boundary(request: ReasoningProviderRequest) -> None:
        if request.privacy_mode != "REDACTED_EXTERNAL":
            raise LegalReasoningRuntimeError(
                PROVIDER_PRIVACY_VIOLATION,
                "External reasoning providers require the redacted external input boundary.",
            )
        if not request.context.redaction_digest:
            raise LegalReasoningRuntimeError(
                PROVIDER_PRIVACY_VIOLATION,
                "External reasoning providers require a confirmed redaction digest.",
            )

    def _extra_headers(self) -> dict[str, str]:
        return {}

    @abstractmethod
    def _request_payload(self, *, system_instruction: str, user_message: str) -> dict[str, Any]: ...

    @abstractmethod
    def _extract_content(self, response: dict[str, Any]) -> str | dict[str, Any]: ...

    @property
    @abstractmethod
    def provider_code(self) -> str: ...


def extract_openai_compatible_content(response: dict[str, Any]) -> str | dict[str, Any]:
    try:
        content = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        raise LegalReasoningRuntimeError(
            PROVIDER_INVALID_RESPONSE,
            "Reasoning provider response did not contain a structured assistant message.",
        ) from error
    if not isinstance(content, (str, dict)):
        raise LegalReasoningRuntimeError(
            PROVIDER_INVALID_RESPONSE,
            "Reasoning provider assistant message had an unsupported content type.",
        )
    return content


def _decoded_object(value: str | dict[str, Any]) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return value
    try:
        payload = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _claim_signature(payload: dict[str, Any] | None) -> tuple[tuple[str, str], ...]:
    if not payload or not isinstance(payload.get("claims"), list):
        return ()
    signature: list[tuple[str, str]] = []
    for claim in payload["claims"]:
        if (
            not isinstance(claim, dict)
            or not isinstance(claim.get("claim_key"), str)
            or not isinstance(claim.get("claim_type"), str)
        ):
            return ()
        signature.append((claim["claim_key"], claim["claim_type"]))
    return tuple(signature)


def _candidate_claim_signature(candidate) -> tuple[tuple[str, str], ...]:
    return tuple((claim.claim_key, claim.claim_type) for claim in candidate.claims)


def _invalid_reference(path: str, rule: str) -> LegalReasoningRuntimeError:
    return LegalReasoningRuntimeError(
        PROVIDER_INVALID_RESPONSE,
        "Reasoning provider output contains an invalid reference.",
        details={"validation_stage": "provider_reference", "path": path, "rule": rule},
    )


def _repair_user_message(
    *,
    request: ReasoningProviderRequest,
    original_payload: dict[str, Any] | None,
    locked_claims: tuple[tuple[str, str], ...],
    error: LegalReasoningRuntimeError,
) -> str:
    allowed_claim_elements = {
        claim_key: [element.key for element in template.elements]
        for claim_key, claim_type in locked_claims
        for template in request.claim_templates
        if template.code == claim_type
    }
    payload = {
        "repair_task": {
            "validation_stage": error.details.get("validation_stage"),
            "path": error.details.get("path"),
            "rule": error.details.get("rule"),
        },
        "locked_claims_in_required_order": [
            {"claim_key": claim_key, "claim_type": claim_type}
            for claim_key, claim_type in locked_claims
        ],
        "allowed_claim_elements": allowed_claim_elements,
        "allowed_facts": [
            {
                "fact_id": fact.id,
                "fact_version": fact.fact_version,
                "fact_content_hash": fact.content_hash,
            }
            for fact in request.context.facts
        ],
        "original_output": original_payload,
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
