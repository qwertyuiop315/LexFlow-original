from __future__ import annotations

from ..frameworks.contract_breach_v1 import TEMPLATE_VERSION
from .base import (
    ReasoningProviderRequest,
    ReasoningProviderResponse,
    provider_payload_hash,
)
from ..schemas import (
    CaseClassificationCandidate,
    ContractReasoningCandidate,
    ReasoningClaimCandidate,
    ReasoningElementCandidate,
    ReasoningFactLinkCandidate,
    ReasoningIssueNodeCandidate,
)


class FakeReasoningProvider:
    """Deterministic provider used to verify the runtime data path."""

    provider_code = "FAKE_REASONING_PROVIDER"
    privacy_mode = "LOCAL_CONFIRMED_FACTS"
    prompt_version = "fake-reasoning.prompt.v1"

    def generate(self, request: ReasoningProviderRequest) -> ReasoningProviderResponse:
        context = request.context
        claim_type = "BREACH_DAMAGES"
        definition = next(item for item in request.claim_templates if item.code == claim_type)
        claim_key = "claim-breach-damages-1"
        elements = [
            ReasoningElementCandidate(
                element_key=element.key,
                element_type=element.element_type,
                template_version=element.template_version,
                name=element.name,
                legal_question=element.legal_question,
                burden_party=element.burden_party,
                fact_status="unknown",
                assessment="uncertain",
                reasoning="Fake provider placeholder; lawyer review is required.",
                review_status="pending",
                sort_order=index,
            )
            for index, element in enumerate(definition.elements)
        ]
        fact_links = [
            ReasoningFactLinkCandidate(
                claim_key=claim_key,
                element_key="breach",
                fact_id=fact.id,
                fact_version=fact.fact_version,
                fact_content_hash=fact.content_hash,
                relation_type="context",
                confidence=None,
                rationale="Fake provider links the adopted fact for later human assessment.",
            )
            for fact in context.facts
        ]
        root_key = "issue-claim-breach-damages"
        issue_nodes = [
            ReasoningIssueNodeCandidate(
                node_key=root_key,
                claim_key=claim_key,
                node_type="claim",
                title="违约损害赔偿请求权是否成立",
                issue_type="请求权基础",
                importance="高",
                sort_order=0,
            )
        ]
        issue_nodes.extend(
            ReasoningIssueNodeCandidate(
                node_key=f"issue-{element.key}",
                parent_node_key=root_key,
                claim_key=claim_key,
                element_key=element.key,
                node_type="element",
                title=element.legal_question,
                issue_type="构成要件",
                importance="中",
                sort_order=index + 1,
            )
            for index, element in enumerate(definition.elements)
        )
        candidate = ContractReasoningCandidate(
            framework_code=request.framework_code,
            methodology_version=request.methodology_version,
            classification=CaseClassificationCandidate(
                classification_code=request.classification_code,
                confidence=1.0,
                rationale="The server routed the case to the Contract Agent V1 framework.",
            ),
            claims=[
                ReasoningClaimCandidate(
                    claim_key=claim_key,
                    claimant_role="claimant",
                    respondent_role="respondent",
                    claim_type=claim_type,
                    relief_type="damages",
                    requested_relief=context.claims or None,
                    source_intake_field="claims",
                    priority="high",
                    review_status="pending",
                    sort_order=0,
                    elements=elements,
                )
            ],
            fact_links=fact_links,
            issue_nodes=issue_nodes,
        )
        return ReasoningProviderResponse(
            provider_code=self.provider_code,
            provider_mode="FAKE",
            model_name="deterministic-fixture-v1",
            prompt_version=self.prompt_version,
            request_hash=request.request_hash,
            response_hash=provider_payload_hash(candidate.model_dump(mode="json")),
            candidate=candidate,
        )
