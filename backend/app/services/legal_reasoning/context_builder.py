from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.orm import Session

from ... import models
from ...utils import from_json
from .errors import (
    ADOPTED_REASONING_REQUIRED,
    REASONING_CONTEXT_STALE,
    REASONING_ISSUE_NOT_FOUND,
    LegalReasoningRuntimeError,
)
from .hashing import canonical_hash
from .review_service import LegalReasoningReviewService
from .schemas import (
    AnalysisClaimContext,
    AnalysisContext,
    AnalysisElementContext,
    AnalysisFactLinkContext,
    AnalysisIssueNodeContext,
)


class LegalReasoningContextBuilder:
    """Build human-effective analysis context from an adopted snapshot only."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.review = LegalReasoningReviewService(db)

    def build_for_issue(self, case: models.Case, issue_id: int) -> AnalysisContext:
        node = (
            self.db.query(models.ReasoningIssueNode)
            .join(
                models.LegalReasoningSnapshot,
                models.LegalReasoningSnapshot.id == models.ReasoningIssueNode.snapshot_id,
            )
            .filter(
                models.ReasoningIssueNode.case_id == case.id,
                models.ReasoningIssueNode.projected_case_issue_id == issue_id,
                models.LegalReasoningSnapshot.status == "adopted",
                models.LegalReasoningSnapshot.adopted_version.isnot(None),
            )
            .order_by(models.LegalReasoningSnapshot.adopted_version.desc())
            .first()
        )
        if node is None:
            raise LegalReasoningRuntimeError(
                REASONING_ISSUE_NOT_FOUND,
                "The issue is not projected from an adopted reasoning snapshot.",
                details={"issue_id": issue_id},
            )
        snapshot = node.snapshot
        stale_reason = self.review.snapshot_stale_reason(case, snapshot)
        if stale_reason is not None:
            raise LegalReasoningRuntimeError(
                REASONING_CONTEXT_STALE,
                "The adopted reasoning snapshot no longer matches current case inputs.",
                details={"snapshot_id": snapshot.id, "stale_reason": stale_reason},
            )

        claims = {
            item["id"]: item
            for item in self.review.get_claims(case.id, snapshot.id)
            if item["effective"]["review_status"] == "adopted"
        }
        claim_item = claims.get(node.claim_id)
        if claim_item is None:
            raise LegalReasoningRuntimeError(
                ADOPTED_REASONING_REQUIRED,
                "The projected issue does not belong to an adopted reasoning claim.",
            )
        claim_effective = claim_item["effective"]

        element_items = [
            item
            for item in self.review.get_elements(case.id, snapshot.id)
            if item["claim_id"] == node.claim_id and item["effective"]["review_status"] == "adopted"
        ]
        node_items = [
            item
            for item in self.review.get_issue_nodes(case.id, snapshot.id)
            if item["claim_id"] == node.claim_id
            and item["projected_case_issue_id"] is not None
            and item["effective"]["review_status"] == "adopted"
            and item["effective"]["importance"] in {"critical", "major"}
        ]
        if not any(item["projected_case_issue_id"] == issue_id for item in node_items):
            raise LegalReasoningRuntimeError(
                ADOPTED_REASONING_REQUIRED,
                "The requested issue node was not adopted for formal analysis.",
            )

        elements_by_id = {
            item["id"]: item["effective"]
            for item in element_items
        }
        fact_links = (
            self.db.query(models.ReasoningFactLink)
            .filter(
                models.ReasoningFactLink.case_id == case.id,
                models.ReasoningFactLink.snapshot_id == snapshot.id,
                models.ReasoningFactLink.claim_id == node.claim_id,
            )
            .order_by(models.ReasoningFactLink.id.asc())
            .all()
        )

        payload: dict[str, Any] = {
            "case_id": case.id,
            "snapshot_id": snapshot.id,
            "adopted_version": snapshot.adopted_version,
            "framework_code": snapshot.framework_code,
            "methodology_version": snapshot.methodology_version,
            "input_hash": snapshot.input_hash,
            "output_digest": snapshot.output_digest,
            "projection_digest": snapshot.projection_digest,
            "claim": {
                "claim_id": claim_item["id"],
                "claim_key": claim_effective["claim_key"],
                "claim_type": claim_effective["claim_type"],
                "claimant_role": claim_effective.get("claimant_role"),
                "respondent_role": claim_effective.get("respondent_role"),
                "relief_type": claim_effective.get("relief_type"),
                "requested_relief": claim_effective.get("requested_relief"),
                "amount_text": claim_effective.get("amount_text"),
                "currency": claim_effective.get("currency"),
                "contract_relationship": claim_effective.get("contract_relationship"),
                "legal_basis_hypothesis": claim_effective.get("legal_basis_hypothesis"),
                "priority": claim_effective["priority"],
                "review_status": "adopted",
                "human_revision": claim_item["human_revision"],
            },
            "elements": [
                {
                    "element_id": item["id"],
                    "element_key": item["effective"]["element_key"],
                    "element_type": item["effective"]["element_type"],
                    "name": item["effective"]["name"],
                    "legal_question": item["effective"]["legal_question"],
                    "burden_party": item["effective"].get("burden_party"),
                    "fact_status": item["effective"]["fact_status"],
                    "assessment": item["effective"]["assessment"],
                    "reasoning": item["effective"].get("reasoning"),
                    "evidence_need": item["effective"].get("evidence_need"),
                    "research_question": item["effective"].get("research_question"),
                    "review_status": "adopted",
                    "human_revision": item["human_revision"],
                }
                for item in element_items
            ],
            "fact_links": [
                {
                    "link_id": link.id,
                    "fact_id": link.fact_id,
                    "fact_version": link.fact_version,
                    "fact_content_hash": link.fact_content_hash,
                    "element_key": elements_by_id[link.element_id]["element_key"],
                    "relation_type": link.relation_type,
                    "rationale": link.rationale,
                }
                for link in fact_links
                if link.fact_id is not None and link.element_id in elements_by_id
            ],
            "defenses": case.defenses or "",
            "adopted_issue_nodes": [
                {
                    "node_id": item["id"],
                    "projected_case_issue_id": item["projected_case_issue_id"],
                    "node_key": item["effective"]["node_key"],
                    "node_type": item["effective"]["node_type"],
                    "title": item["effective"]["title"],
                    "description": item["effective"].get("description"),
                    "issue_type": item["effective"]["issue_type"],
                    "importance": item["effective"]["importance"],
                    "review_status": "adopted",
                    "human_revision": item["human_revision"],
                }
                for item in node_items
            ],
        }
        payload["context_digest"] = canonical_hash(payload)
        return AnalysisContext.model_validate(payload)

    def current_context_digest(self, case: models.Case, issue_id: int) -> str:
        return self.build_for_issue(case, issue_id).context_digest


def analysis_reasoning_is_stale(
    db: Session,
    output: models.AIOutput,
    case: models.Case,
) -> bool:
    snapshot = from_json(output.input_snapshot_json, {})
    reasoning_snapshot_id = snapshot.get("legal_reasoning_snapshot_id")
    reasoning_digest = snapshot.get("legal_reasoning_context_digest")
    issue_id = snapshot.get("issue_id")
    if not reasoning_snapshot_id and not reasoning_digest:
        return False
    if not reasoning_snapshot_id or not reasoning_digest or not issue_id:
        return True
    reasoning_snapshot = (
        db.query(models.LegalReasoningSnapshot)
        .filter(
            models.LegalReasoningSnapshot.id == reasoning_snapshot_id,
            models.LegalReasoningSnapshot.case_id == case.id,
            models.LegalReasoningSnapshot.status == "adopted",
        )
        .first()
    )
    if reasoning_snapshot is None:
        return True
    try:
        current = LegalReasoningContextBuilder(db).build_for_issue(case, int(issue_id))
    except (LegalReasoningRuntimeError, TypeError, ValueError):
        return True
    return bool(
        current.snapshot_id != reasoning_snapshot.id
        or current.adopted_version != snapshot.get("legal_reasoning_adopted_version")
        or current.context_digest != reasoning_digest
        or current.projection_digest != snapshot.get("legal_reasoning_projection_digest")
    )


def reasoning_context_for_external(context: AnalysisContext) -> dict[str, Any]:
    """Remove local IDs and lineage hashes before the existing redaction gateway."""

    claim = context.claim.model_dump(mode="json", exclude={"claim_id"})
    elements = [
        element.model_dump(mode="json", exclude={"element_id"})
        for element in context.elements
    ]
    fact_links = [
        link.model_dump(
            mode="json",
            exclude={"link_id", "fact_content_hash"},
        )
        for link in context.fact_links
    ]
    issue_nodes = [
        node.model_dump(
            mode="json",
            exclude={"node_id", "projected_case_issue_id"},
        )
        for node in context.adopted_issue_nodes
    ]
    return {
        "framework_code": context.framework_code,
        "methodology_version": context.methodology_version,
        "claim": claim,
        "elements": elements,
        "fact_links": fact_links,
        "defenses": context.defenses,
        "adopted_issue_nodes": issue_nodes,
    }
