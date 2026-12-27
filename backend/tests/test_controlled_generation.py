from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.services.legal_reasoning.controlled_generation import (
    ControlledCandidateBuilder,
    ControlledClaimDraft,
    ControlledElementAssessmentDraft,
    ControlledFactLinkIntent,
    ControlledGenerationError,
    ControlledIssueIntent,
    ControlledReasoningDraft,
)
from app.services.legal_reasoning.frameworks.contract_breach_v1 import (
    CONTRACT_BREACH_FRAMEWORK_V1,
)
from app.services.legal_reasoning.hashing import fact_content_hash
from app.services.legal_reasoning.providers.base import build_provider_request
from app.services.legal_reasoning.schemas import (
    ContractReasoningCandidate,
    ReasoningFactReference,
    ReasoningInputContext,
    ReasoningInputFact,
)
from app.services.legal_reasoning.validator import validate_contract_reasoning


def _request():
    facts = [
        ReasoningInputFact(
            id=index,
            content=content,
            fact_version=3,
            content_hash=fact_content_hash(content),
        )
        for index, content in enumerate(
            (
                "双方签订虚构设备买卖合同。",
                "付款期限已经届满。",
                "买方尚未支付设备价款。",
            ),
            start=1,
        )
    ]
    context = ReasoningInputContext(
        case_id=8801,
        case_type="买卖合同纠纷",
        claims="请求支付价款并在解除后返还预付款",
        defenses="主张付款条件未成就",
        procedural_posture="一审审理中",
        facts=facts,
        fact_version=3,
    )
    return build_provider_request(context, CONTRACT_BREACH_FRAMEWORK_V1)


def _assessments(claim_type: str) -> tuple[ControlledElementAssessmentDraft, ...]:
    definition = CONTRACT_BREACH_FRAMEWORK_V1.claim_definitions[claim_type]
    return tuple(
        ControlledElementAssessmentDraft(
            fact_status="supported",
            assessment="satisfied",
            reasoning=f"已确认事实支持{element.name}，仍需律师复核。",
            evidence_need="复核相应合同材料。",
            research_question=f"{element.legal_question}",
        )
        for element in definition.elements
    )


def _claim(claim_type: str) -> ControlledClaimDraft:
    return ControlledClaimDraft(
        claim_type=claim_type,
        claim_reasoning="请求法院支持虚构合同请求。",
        element_assessments=_assessments(claim_type),
    )


def _single_claim_draft() -> ControlledReasoningDraft:
    return ControlledReasoningDraft(
        claims=(_claim("PAYMENT_OBLIGATION"),),
        fact_links=(
            ControlledFactLinkIntent(
                claim_index=0,
                element_index=2,
                fact_id=2,
                relation_type="supports",
                rationale="付款期限事实支持义务届期。",
            ),
        ),
        issue_nodes=(
            ControlledIssueIntent(
                claim_index=0,
                node_type="claim",
                title="支付合同价款请求权是否成立",
                issue_type="付款请求权",
                importance="高",
            ),
            ControlledIssueIntent(
                claim_index=0,
                element_index=2,
                parent_issue_index=0,
                node_type="element",
                title="设备价款付款义务是否已经届期",
                issue_type="付款期限争点",
            ),
        ),
    )


def _build(draft: ControlledReasoningDraft) -> ContractReasoningCandidate:
    return ControlledCandidateBuilder.build(
        draft,
        request=_request(),
        framework=CONTRACT_BREACH_FRAMEWORK_V1,
    )


def test_builds_single_claim_with_system_template_and_fact_lineage() -> None:
    request = _request()
    draft = _single_claim_draft()

    candidate = ControlledCandidateBuilder.build(
        draft,
        request=request,
        framework=CONTRACT_BREACH_FRAMEWORK_V1,
    )

    definition = CONTRACT_BREACH_FRAMEWORK_V1.claim_definitions["PAYMENT_OBLIGATION"]
    claim = candidate.claims[0]
    assert claim.claim_key == "claim-1-payment-obligation"
    assert [element.element_key for element in claim.elements] == [
        element.key for element in definition.elements
    ]
    assert all(
        element.template_version == CONTRACT_BREACH_FRAMEWORK_V1.element_template_version
        for element in claim.elements
    )
    assert claim.elements[2].reasoning == draft.claims[0].element_assessments[2].reasoning
    assert candidate.fact_links[0].claim_key == claim.claim_key
    assert candidate.fact_links[0].element_key == definition.elements[2].key
    assert candidate.fact_links[0].fact_version == request.context.facts[1].fact_version
    assert candidate.fact_links[0].fact_content_hash == request.context.facts[1].content_hash
    assert [node.node_key for node in candidate.issue_nodes] == ["issue-1", "issue-2"]
    assert candidate.issue_nodes[1].parent_node_key == "issue-1"


def test_builds_multiple_claims_with_distinct_system_identities() -> None:
    draft = ControlledReasoningDraft(
        claims=(
            _claim("TERMINATION_FOR_BREACH"),
            _claim("RESTITUTION_AFTER_TERMINATION"),
        ),
        fact_links=(
            ControlledFactLinkIntent(
                claim_index=0, element_index=2, fact_id=2, relation_type="context"
            ),
            ControlledFactLinkIntent(
                claim_index=1, element_index=1, fact_id=3, relation_type="supports"
            ),
        ),
        issue_nodes=(
            ControlledIssueIntent(
                claim_index=0,
                node_type="claim",
                title="因违约解除合同请求是否成立",
                issue_type="解除请求权",
            ),
            ControlledIssueIntent(
                claim_index=1,
                node_type="claim",
                title="合同解除后的返还请求是否成立",
                issue_type="返还请求权",
            ),
        ),
    )

    candidate = _build(draft)

    assert [claim.claim_key for claim in candidate.claims] == [
        "claim-1-termination-for-breach",
        "claim-2-restitution-after-termination",
    ]
    assert candidate.fact_links[1].claim_key == candidate.claims[1].claim_key
    assert candidate.fact_links[1].element_key == "performance_received"


def test_rejects_wrong_element_assessment_count() -> None:
    claim = _claim("PAYMENT_OBLIGATION").model_copy(
        update={"element_assessments": _assessments("PAYMENT_OBLIGATION")[:-1]}
    )
    draft = _single_claim_draft().model_copy(update={"claims": (claim,)})

    with pytest.raises(ControlledGenerationError, match="exactly 4 items") as error:
        _build(draft)
    assert error.value.rule == "element_assessment_count_mismatch"
    assert error.value.path == "claims[0].element_assessments"
    assert error.value.details == {
        "claim_type": "PAYMENT_OBLIGATION",
        "expected_count": 4,
        "actual_count": 3,
    }


def test_rejects_unsupported_claim_type_and_extra_fields() -> None:
    with pytest.raises(ValidationError):
        ControlledClaimDraft.model_validate(
            {
                "claim_type": "INVENTED_CLAIM",
                "element_assessments": [{}],
            }
        )
    with pytest.raises(ValidationError):
        ControlledElementAssessmentDraft.model_validate(
            {"assessment": "uncertain", "element_key": "model-must-not-control-this"}
        )


def test_rejects_fact_outside_provider_request() -> None:
    draft = _single_claim_draft().model_copy(
        update={
            "fact_links": (
                ControlledFactLinkIntent(
                    claim_index=0,
                    element_index=0,
                    fact_id=999,
                    relation_type="supports",
                ),
            )
        }
    )

    with pytest.raises(ControlledGenerationError, match="allowed input fact") as error:
        _build(draft)
    assert error.value.rule == "fact_not_allowed"
    assert error.value.path == "fact_links[0].fact_id"
    assert error.value.details == {"fact_id": 999}


def test_output_passes_existing_framework_validator_and_schema() -> None:
    request = _request()
    candidate = ControlledCandidateBuilder.build(
        _single_claim_draft(),
        request=request,
        framework=CONTRACT_BREACH_FRAMEWORK_V1,
    )
    references = {
        fact.id: ReasoningFactReference(
            fact_id=fact.id,
            fact_version=fact.fact_version,
            fact_content_hash=fact.content_hash,
        )
        for fact in request.context.facts
    }

    canonical = ContractReasoningCandidate.model_validate(candidate.model_dump(mode="json"))
    result = validate_contract_reasoning(
        canonical,
        allowed_fact_ids=set(references),
        allowed_fact_references=references,
        framework=CONTRACT_BREACH_FRAMEWORK_V1,
    )

    assert result.valid is True
    assert result.errors == []
