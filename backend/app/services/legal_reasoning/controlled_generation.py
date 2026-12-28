from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .frameworks.base import LegalFrameworkDefinition
from .providers.base import ReasoningProviderRequest
from .schemas import (
    CaseClassificationCandidate,
    ClaimType,
    ContractReasoningCandidate,
    ElementAssessment,
    FactRelationType,
    FactStatus,
    IssueNodeType,
    ReasoningClaimCandidate,
    ReasoningElementCandidate,
    ReasoningFactLinkCandidate,
    ReasoningIssueNodeCandidate,
)


class ControlledElementAssessmentDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    fact_status: FactStatus = "unknown"
    assessment: ElementAssessment = "uncertain"
    reasoning: str | None = Field(default=None, max_length=4000)
    evidence_need: str | None = Field(default=None, max_length=2000)
    research_question: str | None = Field(default=None, max_length=2000)


class ControlledClaimDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_type: ClaimType
    claim_reasoning: str | None = Field(default=None, max_length=2000)
    element_assessments: tuple[ControlledElementAssessmentDraft, ...] = Field(
        min_length=1,
        max_length=24,
    )


class ControlledFactLinkIntent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_index: int = Field(ge=0)
    element_index: int = Field(ge=0)
    fact_id: int = Field(gt=0)
    relation_type: FactRelationType
    confidence: float | None = Field(default=None, ge=0, le=1)
    rationale: str | None = Field(default=None, max_length=2000)


class ControlledIssueIntent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_index: int = Field(ge=0)
    element_index: int | None = Field(default=None, ge=0)
    parent_issue_index: int | None = Field(default=None, ge=0)
    node_type: IssueNodeType
    title: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    issue_type: str = Field(min_length=1, max_length=80)
    importance: Literal["高", "中", "低"] = "中"


class ControlledReasoningDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    claims: tuple[ControlledClaimDraft, ...] = Field(min_length=1, max_length=12)
    fact_links: tuple[ControlledFactLinkIntent, ...] = Field(default=(), max_length=240)
    issue_nodes: tuple[ControlledIssueIntent, ...] = Field(min_length=1, max_length=120)


class ControlledGenerationError(ValueError):
    def __init__(
        self,
        message: str,
        *,
        rule: str,
        path: str,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.rule = rule
        self.path = path
        self.details = details or {}


class ControlledCandidateBuilder:
    """Deterministically assemble a canonical candidate from an LLM draft."""

    @staticmethod
    def build(
        draft: ControlledReasoningDraft,
        *,
        request: ReasoningProviderRequest,
        framework: LegalFrameworkDefinition,
    ) -> ContractReasoningCandidate:
        _validate_request_framework(request, framework)
        claims: list[ReasoningClaimCandidate] = []
        claim_keys: list[str] = []
        element_keys_by_claim: list[tuple[str, ...]] = []

        for claim_index, claim_draft in enumerate(draft.claims):
            definition = framework.claim_definitions.get(claim_draft.claim_type)
            if definition is None:
                raise ControlledGenerationError(
                    f"claims[{claim_index}].claim_type is not supported by the selected framework",
                    rule="unsupported_claim_type",
                    path=f"claims[{claim_index}].claim_type",
                    details={"claim_type": claim_draft.claim_type},
                )
            if len(claim_draft.element_assessments) != len(definition.elements):
                raise ControlledGenerationError(
                    f"claims[{claim_index}].element_assessments must contain exactly "
                    f"{len(definition.elements)} items",
                    rule="element_assessment_count_mismatch",
                    path=f"claims[{claim_index}].element_assessments",
                    details={
                        "claim_type": claim_draft.claim_type,
                        "expected_count": len(definition.elements),
                        "actual_count": len(claim_draft.element_assessments),
                    },
                )

            claim_key = (
                f"claim-{claim_index + 1}-{claim_draft.claim_type.lower().replace('_', '-')}"
            )
            claim_keys.append(claim_key)
            element_keys_by_claim.append(tuple(element.key for element in definition.elements))
            elements = [
                ReasoningElementCandidate(
                    element_key=template.key,
                    template_version=framework.element_template_version,
                    element_type=template.element_type,
                    name=template.name,
                    legal_question=template.legal_question,
                    burden_party=template.burden_party,
                    fact_status=assessment.fact_status,
                    assessment=assessment.assessment,
                    reasoning=assessment.reasoning,
                    evidence_need=assessment.evidence_need,
                    research_question=assessment.research_question,
                    review_status="pending",
                    sort_order=element_index,
                )
                for element_index, (template, assessment) in enumerate(
                    zip(definition.elements, claim_draft.element_assessments, strict=False)
                )
            ]
            claims.append(
                ReasoningClaimCandidate(
                    claim_key=claim_key,
                    claim_type=claim_draft.claim_type,
                    legal_basis_hypothesis=claim_draft.claim_reasoning,
                    review_status="pending",
                    sort_order=claim_index,
                    elements=elements,
                )
            )

        facts_by_id = {fact.id: fact for fact in request.context.facts}
        fact_links: list[ReasoningFactLinkCandidate] = []
        for link_index, intent in enumerate(draft.fact_links):
            claim_key, element_key = _resolve_element_reference(
                intent.claim_index,
                intent.element_index,
                claim_keys,
                element_keys_by_claim,
                path=f"fact_links[{link_index}]",
            )
            fact = facts_by_id.get(intent.fact_id)
            if fact is None:
                raise ControlledGenerationError(
                    f"fact_links[{link_index}].fact_id does not reference an allowed input fact",
                    rule="fact_not_allowed",
                    path=f"fact_links[{link_index}].fact_id",
                    details={"fact_id": intent.fact_id},
                )
            fact_links.append(
                ReasoningFactLinkCandidate(
                    claim_key=claim_key,
                    element_key=element_key,
                    fact_id=fact.id,
                    fact_version=fact.fact_version,
                    fact_content_hash=fact.content_hash,
                    relation_type=intent.relation_type,
                    confidence=intent.confidence,
                    rationale=intent.rationale,
                )
            )

        issue_nodes: list[ReasoningIssueNodeCandidate] = []
        issue_keys = [f"issue-{index + 1}" for index in range(len(draft.issue_nodes))]
        for issue_index, intent in enumerate(draft.issue_nodes):
            claim_key = _resolve_claim_reference(
                intent.claim_index,
                claim_keys,
                path=f"issue_nodes[{issue_index}]",
            )
            element_key: str | None = None
            if intent.element_index is not None:
                _, element_key = _resolve_element_reference(
                    intent.claim_index,
                    intent.element_index,
                    claim_keys,
                    element_keys_by_claim,
                    path=f"issue_nodes[{issue_index}]",
                )
            parent_node_key: str | None = None
            if intent.parent_issue_index is not None:
                if intent.parent_issue_index >= issue_index:
                    raise ControlledGenerationError(
                        f"issue_nodes[{issue_index}].parent_issue_index must reference an earlier issue",
                        rule="parent_issue_not_earlier",
                        path=f"issue_nodes[{issue_index}].parent_issue_index",
                        details={
                            "issue_index": issue_index,
                            "parent_issue_index": intent.parent_issue_index,
                        },
                    )
                parent_node_key = issue_keys[intent.parent_issue_index]
            issue_nodes.append(
                ReasoningIssueNodeCandidate(
                    node_key=issue_keys[issue_index],
                    parent_node_key=parent_node_key,
                    claim_key=claim_key,
                    element_key=element_key,
                    node_type=intent.node_type,
                    title=intent.title,
                    description=intent.description,
                    issue_type=intent.issue_type,
                    importance=intent.importance,
                    review_status="pending",
                    sort_order=issue_index,
                )
            )

        return ContractReasoningCandidate(
            framework_code=framework.code,
            methodology_version=framework.methodology_version,
            classification=CaseClassificationCandidate(
                classification_code=framework.classification_code,
                confidence=None,
                rationale="The server selected the controlled contract reasoning framework.",
            ),
            claims=claims,
            fact_links=fact_links,
            issue_nodes=issue_nodes,
        )


def _validate_request_framework(
    request: ReasoningProviderRequest,
    framework: LegalFrameworkDefinition,
) -> None:
    if (
        request.framework_code != framework.code
        or request.methodology_version != framework.methodology_version
        or request.classification_code != framework.classification_code
    ):
        raise ControlledGenerationError(
            "provider request does not match the selected framework",
            rule="request_framework_mismatch",
            path="request.framework",
            details={
                "request_framework_code": request.framework_code,
                "framework_code": framework.code,
            },
        )
    request_templates = {template.code: template for template in request.claim_templates}
    if set(request_templates) != set(framework.claim_definitions):
        raise ControlledGenerationError(
            "provider request claim templates do not match the selected framework",
            rule="claim_template_set_mismatch",
            path="request.claim_templates",
            details={
                "expected_count": len(framework.claim_definitions),
                "actual_count": len(request_templates),
            },
        )
    for claim_type, definition in framework.claim_definitions.items():
        template = request_templates[claim_type]
        expected = tuple(element.key for element in definition.elements)
        if tuple(element.key for element in template.elements) != expected:
            raise ControlledGenerationError(
                f"provider request elements do not match framework claim type {claim_type}",
                rule="request_element_template_mismatch",
                path=f"request.claim_templates[{claim_type}].elements",
                details={
                    "claim_type": claim_type,
                    "expected_count": len(expected),
                    "actual_count": len(template.elements),
                },
            )


def _resolve_claim_reference(
    claim_index: int,
    claim_keys: list[str],
    *,
    path: str,
) -> str:
    if claim_index >= len(claim_keys):
        raise ControlledGenerationError(
            f"{path}.claim_index is out of range",
            rule="claim_index_out_of_range",
            path=f"{path}.claim_index",
            details={"actual_index": claim_index, "available_count": len(claim_keys)},
        )
    return claim_keys[claim_index]


def _resolve_element_reference(
    claim_index: int,
    element_index: int,
    claim_keys: list[str],
    element_keys_by_claim: list[tuple[str, ...]],
    *,
    path: str,
) -> tuple[str, str]:
    claim_key = _resolve_claim_reference(claim_index, claim_keys, path=path)
    elements = element_keys_by_claim[claim_index]
    if element_index >= len(elements):
        raise ControlledGenerationError(
            f"{path}.element_index is out of range",
            rule="element_index_out_of_range",
            path=f"{path}.element_index",
            details={"actual_index": element_index, "available_count": len(elements)},
        )
    return claim_key, elements[element_index]


__all__ = [
    "ControlledCandidateBuilder",
    "ControlledClaimDraft",
    "ControlledElementAssessmentDraft",
    "ControlledFactLinkIntent",
    "ControlledGenerationError",
    "ControlledIssueIntent",
    "ControlledReasoningDraft",
]
