from __future__ import annotations

from statistics import fmean

from ..frameworks.contract_breach_v1 import CONTRACT_BREACH_FRAMEWORK_V1
from ..schemas import ContractReasoningCandidate
from .schemas import (
    BenchmarkAggregate,
    BenchmarkCase,
    BenchmarkClaimAggregate,
    BenchmarkScore,
    ProviderFailureCategory,
)


def _prf(expected: set[object], actual: set[object]) -> tuple[float, float, float]:
    matches = len(expected & actual)
    precision = matches / len(actual) if actual else (1.0 if not expected else 0.0)
    recall = matches / len(expected) if expected else (1.0 if not actual else 0.0)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def score_candidate(
    case: BenchmarkCase,
    candidate: ContractReasoningCandidate,
    *,
    provider: str,
    model: str | None,
    prompt_version: str | None,
    latency_ms: int,
) -> BenchmarkScore:
    expected_claims = set(case.expected_claim_types)
    actual_claims = {claim.claim_type for claim in candidate.claims}
    claim_precision, claim_recall, claim_f1 = _prf(expected_claims, actual_claims)

    claims_by_key = {claim.claim_key: claim for claim in candidate.claims}
    completeness_scores: list[float] = []
    completeness_by_claim: dict[str, float] = {}
    for claim_type in case.expected_claim_types:
        expected_elements = CONTRACT_BREACH_FRAMEWORK_V1.claim_definitions[
            claim_type
        ].required_element_keys
        matching_claim = next(
            (claim for claim in candidate.claims if claim.claim_type == claim_type), None
        )
        actual_elements = (
            {element.element_key for element in matching_claim.elements}
            if matching_claim
            else set()
        )
        claim_completeness = len(expected_elements & actual_elements) / len(expected_elements)
        completeness_scores.append(claim_completeness)
        completeness_by_claim[claim_type] = claim_completeness
    element_completeness = fmean(completeness_scores) if completeness_scores else 1.0

    expected_links = {
        (link.claim_type, link.element_key, link.fact_index + 1)
        for link in case.expected_fact_links
    }
    actual_links = {
        (claims_by_key[link.claim_key].claim_type, link.element_key, link.fact_id)
        for link in candidate.fact_links
        if link.claim_key in claims_by_key
    }
    fact_precision, fact_recall, fact_f1 = _prf(expected_links, actual_links)
    fact_f1_by_claim = {
        claim_type: _prf(
            {item for item in expected_links if item[0] == claim_type},
            {item for item in actual_links if item[0] == claim_type},
        )[2]
        for claim_type in case.expected_claim_types
    }

    issue_text = " ".join(
        f"{node.title} {node.description or ''}" for node in candidate.issue_nodes
    ).lower()
    issue_hits = sum(1 for concept in case.expected_issue_concepts if concept.lower() in issue_text)
    issue_quality = (
        issue_hits / len(case.expected_issue_concepts) if case.expected_issue_concepts else 1.0
    )
    modification_proxy = 1 - fmean((claim_f1, element_completeness, fact_f1, issue_quality))

    return BenchmarkScore(
        case_key=case.key,
        category=case.category,
        provider=provider,
        model=model,
        prompt_version=prompt_version,
        valid=True,
        expected_claim_types=tuple(sorted(expected_claims)),
        predicted_claim_types=tuple(sorted(actual_claims)),
        element_completeness_by_claim=completeness_by_claim,
        fact_match_f1_by_claim=fact_f1_by_claim,
        classification_accuracy=float(
            candidate.classification.classification_code == case.expected_classification
        ),
        claim_precision=claim_precision,
        claim_recall=claim_recall,
        claim_f1=claim_f1,
        element_completeness=element_completeness,
        fact_match_precision=fact_precision,
        fact_match_recall=fact_recall,
        fact_match_f1=fact_f1,
        issue_quality=issue_quality,
        lawyer_modification_rate_proxy=modification_proxy,
        latency_ms=latency_ms,
    )


def failed_score(
    case: BenchmarkCase,
    *,
    provider: str,
    model: str | None,
    prompt_version: str | None,
    error_code: str,
    failure_category: ProviderFailureCategory,
    error_details: dict[str, object] | None = None,
    latency_ms: int,
) -> BenchmarkScore:
    return BenchmarkScore(
        case_key=case.key,
        category=case.category,
        provider=provider,
        model=model,
        prompt_version=prompt_version,
        valid=False,
        error_code=error_code,
        failure_category=failure_category,
        error_details=error_details or {},
        expected_claim_types=tuple(sorted(case.expected_claim_types)),
        classification_accuracy=0,
        claim_precision=0,
        claim_recall=0,
        claim_f1=0,
        element_completeness=0,
        fact_match_precision=0,
        fact_match_recall=0,
        fact_match_f1=0,
        issue_quality=0,
        lawyer_modification_rate_proxy=1,
        latency_ms=latency_ms,
    )


def aggregate_scores(scores: tuple[BenchmarkScore, ...]) -> BenchmarkAggregate:
    def average(field: str) -> float:
        return fmean(float(getattr(score, field)) for score in scores) if scores else 0.0

    return BenchmarkAggregate(
        case_count=len(scores),
        valid_case_count=sum(score.valid for score in scores),
        classification_accuracy=average("classification_accuracy"),
        claim_f1=average("claim_f1"),
        element_completeness=average("element_completeness"),
        fact_match_f1=average("fact_match_f1"),
        issue_quality=average("issue_quality"),
        lawyer_modification_rate_proxy=average("lawyer_modification_rate_proxy"),
    )


def aggregate_claim_types(scores: tuple[BenchmarkScore, ...]) -> dict[str, BenchmarkClaimAggregate]:
    claim_types = sorted(
        {
            claim_type
            for score in scores
            for claim_type in (*score.expected_claim_types, *score.predicted_claim_types)
        }
    )
    result: dict[str, BenchmarkClaimAggregate] = {}
    for claim_type in claim_types:
        expected_scores = [score for score in scores if claim_type in score.expected_claim_types]
        predicted_scores = [score for score in scores if claim_type in score.predicted_claim_types]
        matched_count = sum(claim_type in score.predicted_claim_types for score in expected_scores)
        precision = matched_count / len(predicted_scores) if predicted_scores else 0.0
        recall = matched_count / len(expected_scores) if expected_scores else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        result[claim_type] = BenchmarkClaimAggregate(
            expected_case_count=len(expected_scores),
            predicted_case_count=len(predicted_scores),
            matched_case_count=matched_count,
            precision=precision,
            recall=recall,
            f1=f1,
            element_completeness=(
                fmean(
                    score.element_completeness_by_claim.get(claim_type, 0.0)
                    for score in expected_scores
                )
                if expected_scores
                else 0.0
            ),
            fact_match_f1=(
                fmean(
                    score.fact_match_f1_by_claim.get(claim_type, 0.0) for score in expected_scores
                )
                if expected_scores
                else 0.0
            ),
        )
    return result
