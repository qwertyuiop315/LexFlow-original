"""Claim Decision Skill integration with Controlled Generation.

This module bridges the Claim Analysis Skill (six broad request categories)
with the Controlled Generation pipeline's contract ClaimType set. It filters
the raw candidate's claims so that claims deemed inapplicable by the Claim
Skill are excluded — critically solving the historical issue where the GLM
defaulted to BREACH_DAMAGES regardless of the case.

Design:
- Map CG ClaimType codes to the six broad request categories used by the
  Claim Analysis Skill.
- Before the candidate is assembled/validated, drop claims whose mapped
  category the Claim Skill marked as NOT applicable.
- This is fail-closed: a claim is only kept if the Claim Skill explicitly
  sets applicable=True for its category.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from ...skills.litigation.claim_analysis_v1 import (
    ClaimAnalysisContext,
    ClaimAnalysisSkillV1,
    ClaimAnalysisResult,
)
from ...skills.litigation.claim_frameworks import DEFAULT_CLAIM_FRAMEWORK_REGISTRY
from .frameworks.base import LegalFrameworkDefinition
from .schemas import ContractReasoningCandidate

# Map CG contract ClaimType → broad request category used by Claim Skill.
CG_TO_BROAD_CATEGORY: dict[str, str] = {
    "PAYMENT_OBLIGATION": "performance",
    "SPECIFIC_PERFORMANCE": "performance",
    "BREACH_DAMAGES": "breach_damages",
    "LIQUIDATED_DAMAGES": "breach_damages",
    "TERMINATION_FOR_BREACH": "termination",
    "RESTITUTION_AFTER_TERMINATION": "restitution",
}

# Reverse: broad category → allowed CG ClaimTypes (claims we may keep).
BROAD_TO_CG_CLAIMS: dict[str, list[str]] = {
    "performance": ["PAYMENT_OBLIGATION", "SPECIFIC_PERFORMANCE"],
    "breach_damages": ["BREACH_DAMAGES", "LIQUIDATED_DAMAGES"],
    "termination": ["TERMINATION_FOR_BREACH"],
    "restitution": ["RESTITUTION_AFTER_TERMINATION"],
    "confirm_legal_relationship": [],
    "fees_labor": [],
}


@dataclass
class ClaimFilterOutcome:
    """Result of applying Claim Skill decisions to the CG candidate."""

    kept_claim_keys: list[str]
    dropped_claim_keys: list[str]
    claim_decisions: ClaimAnalysisResult


def _build_claim_context(
    case_id: int,
    case_type: str,
    request_goal: str,
    facts: Iterable[str],
    issues: Iterable[str],
) -> ClaimAnalysisContext:
    return ClaimAnalysisContext(
        case_id=case_id,
        case_type=case_type,
        request_goal=request_goal,
        facts=list(facts),
        issues=list(issues),
    )


def run_claim_filter(
    *,
    case_id: int,
    case_type: str,
    request_goal: str,
    facts: Iterable[str],
    issues: Iterable[str],
    candidate: ContractReasoningCandidate,
    skill: ClaimAnalysisSkillV1 | None = None,
    db=None,
) -> ClaimFilterOutcome:
    """Run the Claim Skill and filter the CG candidate's claims.

    Returns both the filtered keys and the full claim decisions (for audit).
    """
    skill = skill or ClaimAnalysisSkillV1()
    context = _build_claim_context(
        case_id,
        case_type,
        request_goal,
        facts,
        issues,
    )
    from ...skills.runtime import SkillExecutionContext, SkillRuntime

    execution = SkillRuntime().execute(
        skill,
        context,
        runtime_context=SkillExecutionContext(case_id=case_id, db=db) if db is not None else None,
    )
    if not execution.success or execution.output is None:
        # Skill failed (LLM unavailable / validation error). Surface as a
        # fail-closed ClaimFilterError rather than silently proceeding with an
        # un-filtered candidate.
        err_code = execution.invocation.error_code or "unknown"
        raise ClaimFilterError(
            f"Claim Analysis Skill execution failed ({err_code}); Controlled "
            "Generation cannot proceed without an applicable request form."
        )
    claim_result = execution.output
    framework = DEFAULT_CLAIM_FRAMEWORK_REGISTRY.get(claim_result.framework_key)
    if not framework.controlled_generation_compatible:
        raise ClaimFilterError(
            f"domain_framework_not_cg_compatible:{framework.key}; "
            "the contract Controlled Generation framework cannot process this domain"
        )
    applicable_categories = {
        framework.cg_category_map[claim.claim_type]
        for claim in claim_result.claims
        if claim.applicable and claim.claim_type in framework.cg_category_map
    }

    kept = []
    dropped = []
    for claim in candidate.claims:
        category = CG_TO_BROAD_CATEGORY.get(claim.claim_type, "confirm_legal_relationship")
        if category in applicable_categories:
            kept.append(claim.claim_key)
        else:
            dropped.append(claim.claim_key)

    return ClaimFilterOutcome(
        kept_claim_keys=kept,
        dropped_claim_keys=dropped,
        claim_decisions=claim_result,
    )


def filter_candidate_by_claims(
    candidate: ContractReasoningCandidate,
    kept_claim_keys: list[str],
) -> ContractReasoningCandidate:
    """Return a new candidate containing only the kept claims and related nodes/links.

    Fail-closed: when no claim is deemed applicable, this raises
    ``ClaimFilterError`` so the caller cannot accidentally proceed with an
    un-constrained candidate (which could silently reintroduce BREACH_DAMAGES).
    """
    kept_keys = set(kept_claim_keys)
    filtered_claims = [claim for claim in candidate.claims if claim.claim_key in kept_keys]

    if not filtered_claims:
        raise ClaimFilterError(
            "Claim Skill marked every possible request form as inapplicable; "
            "no legal request survives Controlled Generation. Review-required."
        )

    kept_claim_key_set = {claim.claim_key for claim in filtered_claims}

    filtered_links = [
        link for link in candidate.fact_links if link.claim_key in kept_claim_key_set
    ]
    filtered_nodes = [
        node for node in candidate.issue_nodes if node.claim_key in kept_claim_key_set
    ]

    return ContractReasoningCandidate(
        framework_code=candidate.framework_code,
        methodology_version=candidate.methodology_version,
        classification=candidate.classification,
        claims=filtered_claims,
        fact_links=filtered_links,
        issue_nodes=filtered_nodes,
    )


class ClaimFilterError(ValueError):
    """Raised when domain gating cannot safely constrain Controlled Generation."""
