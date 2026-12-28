"""Tests for Claim Skill × Controlled Generation integration.

Verifies that running the Claim Analysis Skill can filter a ContractReasoningCandidate
such that inapplicable claim categories (notably the historical BREACH_DAMAGES
default) are dropped before CG validation.
"""

from __future__ import annotations

import pytest

from app.services.legal_reasoning.claim_integration import (
    CG_TO_BROAD_CATEGORY,
    filter_candidate_by_claims,
    run_claim_filter,
)


def _candidate(claims, nodes, links=None):
    from app.services.legal_reasoning.schemas import (
        CaseClassificationCandidate,
        ContractReasoningCandidate,
    )

    classification = CaseClassificationCandidate(
        classification_code="CONTRACT_BREACH_DISPUTE",
        confidence=0.9,
        rationale="合同纠纷",
    )
    return ContractReasoningCandidate(
        framework_code="contract.breach_liability.v1",
        methodology_version="contract-breach-v1",
        classification=classification,
        claims=claims,
        fact_links=links or [],
        issue_nodes=nodes,
    )


def test_claim_filter_drops_breach_damages_when_not_requested():
    """When request goal has no damages, Claim Skill marks breach inapplicable
    and the CG candidate's BREACH_DAMAGES claim is dropped."""
    from app.services.legal_reasoning.schemas import (
        ReasoningClaimCandidate,
        ReasoningElementCandidate,
        ReasoningIssueNodeCandidate,
    )

    claims = []
    nodes = []
    # Build claims: breach_damages + termination
    for key, ctype in [("c_breach", "BREACH_DAMAGES"), ("c_terminate", "TERMINATION_FOR_BREACH")]:
        elem = ReasoningElementCandidate(
            element_key=f"e_{key}",
            element_type="remedy",
            template_version="contract-elements-v1",
            name="要件",
            legal_question="?",
            burden_party="claimant",
            fact_status="supported",
            assessment="satisfied",
            reasoning="",
            evidence_need="",
            research_question="",
            review_status="pending",
            sort_order=0,
        )
        claims.append(
            ReasoningClaimCandidate(
                claim_key=key,
                claimant_role="claimant",
                respondent_role="respondent",
                claim_type=ctype,
                requested_relief="",
                priority="medium",
                review_status="pending",
                sort_order=0,
                elements=[elem],
            )
        )
        nodes.append(
            ReasoningIssueNodeCandidate(
                node_key=f"n_{key}",
                parent_node_key=None,
                claim_key=key,
                element_key=f"e_{key}",
                node_type="claim",
                title=ctype,
                description="",
                issue_type=ctype,
                importance="中",
                review_status="pending",
                sort_order=0,
            )
        )

    candidate = _candidate(claims, nodes)
    outcome = run_claim_filter(
        case_id=1,
        case_type="合同纠纷",
        request_goal="请求确认合同解除",  # no damages mentioned
        facts=["合同履行中存在逾期"],
        issues=["解除权"],
        candidate=candidate,
    )
    filtered = filter_candidate_by_claims(candidate, outcome.kept_claim_keys)

    remaining_types = {cl.claim_type for cl in filtered.claims}
    assert "BREACH_DAMAGES" not in remaining_types
    assert "TERMINATION_FOR_BREACH" in remaining_types


def test_claim_filter_keeps_damages_when_explicitly_requested():
    from app.services.legal_reasoning.schemas import (
        ReasoningClaimCandidate,
        ReasoningElementCandidate,
        ReasoningIssueNodeCandidate,
    )

    elem = ReasoningElementCandidate(
        element_key="e",
        element_type="remedy",
        template_version="contract-elements-v1",
        name="要件",
        legal_question="?",
        burden_party="claimant",
        fact_status="supported",
        assessment="satisfied",
        reasoning="",
        evidence_need="",
        research_question="",
        review_status="pending",
        sort_order=0,
    )
    claim = ReasoningClaimCandidate(
        claim_key="c_damages",
        claimant_role="claimant",
        respondent_role="respondent",
        claim_type="BREACH_DAMAGES",
        requested_relief="",
        priority="medium",
        review_status="pending",
        sort_order=0,
        elements=[elem],
    )
    node = ReasoningIssueNodeCandidate(
        node_key="n",
        parent_node_key=None,
        claim_key="c_damages",
        element_key="e",
        node_type="claim",
        title="违约赔偿争点",
        description="",
        issue_type="BREACH_DAMAGES",
        importance="中",
        review_status="pending",
        sort_order=0,
    )
    candidate = _candidate([claim], [node])
    outcome = run_claim_filter(
        case_id=1,
        case_type="合同纠纷",
        request_goal="请求支付违约金及赔偿损失",
        facts=["逾期交付"],
        issues=["违约赔偿"],
        candidate=candidate,
    )
    filtered = filter_candidate_by_claims(candidate, outcome.kept_claim_keys)
    assert any(cl.claim_type == "BREACH_DAMAGES" for cl in filtered.claims)


def test_filter_keeps_related_nodes_and_drops_orphans():
    from app.services.legal_reasoning.schemas import (
        ReasoningClaimCandidate,
        ReasoningElementCandidate,
        ReasoningIssueNodeCandidate,
    )

    elem = ReasoningElementCandidate(
        element_key="e",
        element_type="remedy",
        template_version="contract-elements-v1",
        name="要件",
        legal_question="?",
        burden_party="claimant",
        fact_status="supported",
        assessment="satisfied",
        reasoning="",
        evidence_need="",
        research_question="",
        review_status="pending",
        sort_order=0,
    )
    keep_claim = ReasoningClaimCandidate(
        claim_key="keep",
        claimant_role="claimant",
        respondent_role="respondent",
        claim_type="TERMINATION_FOR_BREACH",
        requested_relief="",
        priority="medium",
        review_status="pending",
        sort_order=0,
        elements=[elem],
    )
    keep_node = ReasoningIssueNodeCandidate(
        node_key="n_keep",
        parent_node_key=None,
        claim_key="keep",
        element_key="e",
        node_type="claim",
        title="解除争点",
        description="",
        issue_type="TERMINATION_FOR_BREACH",
        importance="中",
        review_status="pending",
        sort_order=0,
    )
    candidate = _candidate([keep_claim], [keep_node])
    filtered = filter_candidate_by_claims(candidate, ["keep"])
    assert len(filtered.claims) == 1
    assert filtered.claims[0].claim_key == "keep"
    # orphan node dropped/re-keyed properly
    assert all(n.claim_key == "keep" for n in filtered.issue_nodes)


def test_category_mapping_covers_all_cg_claim_types():
    from app.services.legal_reasoning.schemas import ClaimType

    # Every CG claim type must map to a broad category
    for ctype in ClaimType.__args__:
        assert ctype in CG_TO_BROAD_CATEGORY


def test_filter_empty_kept_keys_raises_claim_filter_error_fail_closed():
    """When no claims survive the Claim Skill, filtering must raise an error
    (fail-closed) and never leak an un-constrained candidate."""
    from app.services.legal_reasoning.claim_integration import ClaimFilterError
    from app.services.legal_reasoning.schemas import (
        CaseClassificationCandidate,
        ContractReasoningCandidate,
        ReasoningClaimCandidate,
        ReasoningElementCandidate,
        ReasoningIssueNodeCandidate,
    )

    elem = ReasoningElementCandidate(
        element_key="e",
        element_type="remedy",
        template_version="contract-elements-v1",
        name="要件",
        legal_question="?",
        burden_party="claimant",
        fact_status="supported",
        assessment="satisfied",
        reasoning="",
        evidence_need="",
        research_question="",
        review_status="pending",
        sort_order=0,
    )
    claim = ReasoningClaimCandidate(
        claim_key="c_breach",
        claimant_role="claimant",
        respondent_role="respondent",
        claim_type="BREACH_DAMAGES",
        requested_relief="",
        priority="medium",
        review_status="pending",
        sort_order=0,
        elements=[elem],
    )
    node = ReasoningIssueNodeCandidate(
        node_key="n",
        parent_node_key=None,
        claim_key="c_breach",
        element_key="e",
        node_type="claim",
        title="违约赔偿",
        description="",
        issue_type="BREACH_DAMAGES",
        importance="中",
        review_status="pending",
        sort_order=0,
    )
    candidate = ContractReasoningCandidate(
        framework_code="contract.breach_liability.v1",
        methodology_version="contract-breach-v1",
        classification=CaseClassificationCandidate(
            classification_code="CONTRACT_BREACH_DISPUTE",
            confidence=0.9,
            rationale="合同",
        ),
        claims=[claim],
        fact_links=[],
        issue_nodes=[node],
    )
    with pytest.raises(ClaimFilterError):
        filter_candidate_by_claims(candidate, [])
