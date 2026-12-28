from __future__ import annotations

import hashlib
import json
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..frameworks.base import LegalFrameworkDefinition
from ..schemas import ContractReasoningCandidate, ReasoningInputContext

PROVIDER_INTERFACE_VERSION = "reasoning-provider.v1"


class ProviderElementTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str
    template_version: str
    element_type: str
    name: str
    legal_question: str
    burden_party: str | None = None


class ProviderClaimTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    label: str
    applicability_signals: tuple[str, ...]
    exclusion_signals: tuple[str, ...]
    compatible_reliefs: tuple[str, ...]
    elements: tuple[ProviderElementTemplate, ...]


_CLAIM_PROVIDER_METADATA: dict[str, dict[str, tuple[str, ...]]] = {
    "PAYMENT_OBLIGATION": {
        "applicability_signals": (
            "明确请求支付价款、服务费或工程款",
            "付款义务已届期且尚未足额履行",
        ),
        "exclusion_signals": ("核心请求是非金钱履行", "付款尚未到期或履行条件未成就"),
        "compatible_reliefs": ("BREACH_DAMAGES", "LIQUIDATED_DAMAGES"),
    },
    "SPECIFIC_PERFORMANCE": {
        "applicability_signals": ("明确请求交付、修理或完成工作", "非金钱义务仍可继续履行"),
        "exclusion_signals": ("仅请求支付金钱", "履行不能或合同已经解除"),
        "compatible_reliefs": ("BREACH_DAMAGES", "LIQUIDATED_DAMAGES"),
    },
    "BREACH_DAMAGES": {
        "applicability_signals": ("明确主张实际损失", "事实支持违约、损失和因果关系"),
        "exclusion_signals": ("仅存在违约但没有损失请求", "仅请求付款、继续履行、解除或违约金"),
        "compatible_reliefs": (
            "PAYMENT_OBLIGATION",
            "SPECIFIC_PERFORMANCE",
            "TERMINATION_FOR_BREACH",
        ),
    },
    "LIQUIDATED_DAMAGES": {
        "applicability_signals": ("明确存在违约金条款", "请求按约定计算违约金"),
        "exclusion_signals": ("没有违约金约定事实", "仅主张一般实际损失"),
        "compatible_reliefs": (
            "PAYMENT_OBLIGATION",
            "SPECIFIC_PERFORMANCE",
            "TERMINATION_FOR_BREACH",
        ),
    },
    "TERMINATION_FOR_BREACH": {
        "applicability_signals": ("明确请求或通知解除合同", "存在约定或法定解除事由"),
        "exclusion_signals": ("合同仍要求继续履行且未主张解除", "仅一般迟延、索款或索赔"),
        "compatible_reliefs": (
            "RESTITUTION_AFTER_TERMINATION",
            "BREACH_DAMAGES",
            "LIQUIDATED_DAMAGES",
        ),
    },
    "RESTITUTION_AFTER_TERMINATION": {
        "applicability_signals": (
            "合同已经解除或同时请求解除",
            "明确请求返还、退款、恢复原状或清算",
        ),
        "exclusion_signals": ("合同继续履行", "没有解除基础或返还清算请求"),
        "compatible_reliefs": ("TERMINATION_FOR_BREACH", "BREACH_DAMAGES"),
    },
}


class ReasoningProviderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    interface_version: Literal["reasoning-provider.v1"] = PROVIDER_INTERFACE_VERSION
    framework_code: str
    methodology_version: str
    classification_code: str
    privacy_mode: Literal["LOCAL_CONFIRMED_FACTS", "REDACTED_EXTERNAL"]
    context: ReasoningInputContext
    claim_templates: tuple[ProviderClaimTemplate, ...]
    supported_defenses: tuple[str, ...]
    request_hash: str = Field(min_length=64, max_length=64)


class ReasoningProviderResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    interface_version: Literal["reasoning-provider.v1"] = PROVIDER_INTERFACE_VERSION
    provider_code: str = Field(min_length=1, max_length=80)
    provider_mode: Literal["FAKE", "EXTERNAL"]
    model_name: str | None = Field(default=None, max_length=120)
    prompt_version: str = Field(min_length=1, max_length=80)
    request_hash: str = Field(min_length=64, max_length=64)
    response_hash: str = Field(min_length=64, max_length=64)
    candidate: ContractReasoningCandidate

    @model_validator(mode="after")
    def validate_response_hash(self):
        expected = provider_payload_hash(self.candidate.model_dump(mode="json"))
        if self.response_hash != expected:
            raise ValueError("response_hash does not match the structured candidate")
        return self


@runtime_checkable
class ReasoningProvider(Protocol):
    provider_code: str
    privacy_mode: Literal["LOCAL_CONFIRMED_FACTS", "REDACTED_EXTERNAL"]

    def generate(self, request: ReasoningProviderRequest) -> ReasoningProviderResponse: ...


def provider_payload_hash(value: object) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_provider_request(
    context: ReasoningInputContext,
    framework: LegalFrameworkDefinition,
    *,
    privacy_mode: Literal["LOCAL_CONFIRMED_FACTS", "REDACTED_EXTERNAL"] = "LOCAL_CONFIRMED_FACTS",
) -> ReasoningProviderRequest:
    claim_templates = tuple(
        ProviderClaimTemplate(
            code=definition.code,
            label=definition.label,
            **_CLAIM_PROVIDER_METADATA[definition.code],
            elements=tuple(
                ProviderElementTemplate(
                    key=element.key,
                    template_version=framework.element_template_version,
                    element_type=element.element_type,
                    name=element.name,
                    legal_question=element.legal_question,
                    burden_party=element.burden_party,
                )
                for element in definition.elements
            ),
        )
        for _, definition in sorted(framework.claim_definitions.items())
    )
    payload = {
        "interface_version": PROVIDER_INTERFACE_VERSION,
        "framework_code": framework.code,
        "methodology_version": framework.methodology_version,
        "classification_code": framework.classification_code,
        "privacy_mode": privacy_mode,
        "context": context.model_dump(mode="json"),
        "claim_templates": [item.model_dump(mode="json") for item in claim_templates],
        "supported_defenses": sorted(framework.supported_defenses),
    }
    return ReasoningProviderRequest(
        **payload,
        request_hash=provider_payload_hash(payload),
    )
