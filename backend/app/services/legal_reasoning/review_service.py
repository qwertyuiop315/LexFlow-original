from __future__ import annotations

from typing import Any, TypeVar

from sqlalchemy import func
from sqlalchemy.orm import Session

from ... import models
from ...clock import utc_now
from ...utils import from_json, join_tags, to_json
from ..versioning.common import lock_case
from ..versioning.issue import publish_issue_version
from .errors import (
    CASE_NOT_FOUND,
    EMPTY_REVISION,
    NO_PROJECTABLE_ISSUES,
    REVIEW_TARGET_NOT_FOUND,
    SNAPSHOT_NOT_FOUND,
    SNAPSHOT_NOT_REVIEWABLE,
    SNAPSHOT_STALE,
    LegalReasoningRuntimeError,
)
from .hashing import calculate_input_hash, canonical_hash
from .input_boundary import assemble_reasoning_input
from .router import classify_case_type, get_framework
from .schemas import (
    ReasoningAdoptionResultDTO,
    ReasoningClaimReviewPatch,
    ReasoningClaimWorkspaceDTO,
    ReasoningElementReviewPatch,
    ReasoningElementWorkspaceDTO,
    ReasoningIssueNodeReviewPatch,
    ReasoningIssueNodeWorkspaceDTO,
    ReasoningSnapshotDTO,
    ReasoningWorkspaceDTO,
)

REASONING_ADOPTED_EVENT = "LEGAL_REASONING_VERSION_ADOPTED"
_STORAGE_TO_CANONICAL_IMPORTANCE = {
    "高": "critical",
    "中": "major",
    "低": "minor",
    "critical": "critical",
    "major": "major",
    "minor": "minor",
}
_CANONICAL_TO_STORAGE_IMPORTANCE = {
    "critical": "高",
    "major": "中",
    "minor": "低",
}
_PROJECTABLE_IMPORTANCE = {"critical", "major"}

PatchT = TypeVar(
    "PatchT", ReasoningClaimReviewPatch, ReasoningElementReviewPatch, ReasoningIssueNodeReviewPatch
)


class LegalReasoningReviewService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_workspace(self, case_id: int, snapshot_id: int | None = None) -> dict[str, Any]:
        case = self._require_case(case_id)
        snapshots = (
            self.db.query(models.LegalReasoningSnapshot)
            .filter(models.LegalReasoningSnapshot.case_id == case.id)
            .order_by(models.LegalReasoningSnapshot.generation_version.desc())
            .all()
        )
        active = (
            self._require_snapshot(case.id, snapshot_id)
            if snapshot_id is not None
            else (snapshots[0] if snapshots else None)
        )
        payload = {
            "case_id": case.id,
            "active_snapshot": self._serialize_snapshot(case, active) if active else None,
            "snapshots": [
                self._serialize_snapshot(case, snapshot, include_children=False)
                for snapshot in snapshots
            ],
            "claims": self.get_claims(case.id, active.id) if active else [],
            "elements": self.get_elements(case.id, active.id) if active else [],
            "issue_nodes": self.get_issue_nodes(case.id, active.id) if active else [],
        }
        return ReasoningWorkspaceDTO.model_validate(payload).model_dump(mode="python")

    def get_snapshot(self, case_id: int, snapshot_id: int) -> dict[str, Any]:
        case = self._require_case(case_id)
        payload = self._serialize_snapshot(case, self._require_snapshot(case.id, snapshot_id))
        return ReasoningSnapshotDTO.model_validate(payload).model_dump(mode="python")

    def get_claims(self, case_id: int, snapshot_id: int) -> list[dict[str, Any]]:
        self._require_snapshot(case_id, snapshot_id)
        claims = (
            self.db.query(models.ReasoningClaim)
            .filter(
                models.ReasoningClaim.case_id == case_id,
                models.ReasoningClaim.snapshot_id == snapshot_id,
            )
            .order_by(models.ReasoningClaim.sort_order.asc(), models.ReasoningClaim.id.asc())
            .all()
        )
        return [
            ReasoningClaimWorkspaceDTO.model_validate(self._serialize_claim(claim)).model_dump(
                mode="python"
            )
            for claim in claims
        ]

    def get_elements(self, case_id: int, snapshot_id: int) -> list[dict[str, Any]]:
        self._require_snapshot(case_id, snapshot_id)
        elements = (
            self.db.query(models.ReasoningElement)
            .filter(
                models.ReasoningElement.case_id == case_id,
                models.ReasoningElement.snapshot_id == snapshot_id,
            )
            .order_by(
                models.ReasoningElement.claim_id.asc(),
                models.ReasoningElement.sort_order.asc(),
                models.ReasoningElement.id.asc(),
            )
            .all()
        )
        return [
            ReasoningElementWorkspaceDTO.model_validate(
                self._serialize_element(element)
            ).model_dump(mode="python")
            for element in elements
        ]

    def get_issue_nodes(self, case_id: int, snapshot_id: int) -> list[dict[str, Any]]:
        self._require_snapshot(case_id, snapshot_id)
        nodes = (
            self.db.query(models.ReasoningIssueNode)
            .filter(
                models.ReasoningIssueNode.case_id == case_id,
                models.ReasoningIssueNode.snapshot_id == snapshot_id,
            )
            .order_by(
                models.ReasoningIssueNode.sort_order.asc(), models.ReasoningIssueNode.id.asc()
            )
            .all()
        )
        return [
            ReasoningIssueNodeWorkspaceDTO.model_validate(
                self._serialize_issue_node(node)
            ).model_dump(mode="python")
            for node in nodes
        ]

    def revise_claim(
        self,
        case_id: int,
        snapshot_id: int,
        claim_id: int,
        patch: ReasoningClaimReviewPatch,
        *,
        reason: str,
    ) -> dict[str, Any]:
        return self._run_revision(
            case_id,
            snapshot_id,
            models.ReasoningClaim,
            claim_id,
            patch,
            reason=reason,
            object_type="reasoning_claim",
            serializer=self._serialize_claim,
        )

    def revise_element(
        self,
        case_id: int,
        snapshot_id: int,
        element_id: int,
        patch: ReasoningElementReviewPatch,
        *,
        reason: str,
    ) -> dict[str, Any]:
        return self._run_revision(
            case_id,
            snapshot_id,
            models.ReasoningElement,
            element_id,
            patch,
            reason=reason,
            object_type="reasoning_element",
            serializer=self._serialize_element,
        )

    def revise_issue_node(
        self,
        case_id: int,
        snapshot_id: int,
        node_id: int,
        patch: ReasoningIssueNodeReviewPatch,
        *,
        reason: str,
    ) -> dict[str, Any]:
        return self._run_revision(
            case_id,
            snapshot_id,
            models.ReasoningIssueNode,
            node_id,
            patch,
            reason=reason,
            object_type="reasoning_issue_node",
            serializer=self._serialize_issue_node,
        )

    def adopt_snapshot(
        self,
        case_id: int,
        snapshot_id: int,
        *,
        reason: str,
        reviewer: str | None = None,
    ) -> dict[str, Any]:
        try:
            result = self._adopt_snapshot(case_id, snapshot_id, reason=reason, reviewer=reviewer)
            self.db.commit()
            return ReasoningAdoptionResultDTO.model_validate(result).model_dump(mode="python")
        except Exception:
            self.db.rollback()
            raise

    def snapshot_stale_reason(
        self,
        case: models.Case,
        snapshot: models.LegalReasoningSnapshot,
    ) -> str | None:
        if snapshot.status in {"stale", "superseded"}:
            return snapshot.stale_reason or snapshot.status
        if snapshot.material_version != case.material_version:
            return "material_version_changed"
        if snapshot.fact_version != case.fact_version:
            return "fact_version_changed"
        try:
            context = assemble_reasoning_input(self.db, case)
            classification = classify_case_type(context.case_type)
            framework = get_framework(classification).definition
        except LegalReasoningRuntimeError as error:
            return error.code
        if (
            framework.code != snapshot.framework_code
            or framework.methodology_version != snapshot.methodology_version
        ):
            return "framework_changed"
        if calculate_input_hash(context, framework) != snapshot.input_hash:
            return "reasoning_input_changed"
        return None

    def _run_revision(
        self,
        case_id: int,
        snapshot_id: int,
        model: type[models.Base],
        object_id: int,
        patch: PatchT,
        *,
        reason: str,
        object_type: str,
        serializer,
    ) -> dict[str, Any]:
        try:
            case = lock_case(self.db, case_id)
            snapshot = self._require_snapshot(case.id, snapshot_id, for_update=True)
            self._assert_reviewable(case, snapshot)
            if not reason.strip():
                raise LegalReasoningRuntimeError(EMPTY_REVISION, "A review reason is required.")
            record = (
                self.db.query(model)
                .filter(
                    model.id == object_id,
                    model.case_id == case.id,
                    model.snapshot_id == snapshot.id,
                )
                .with_for_update()
                .one_or_none()
            )
            if record is None:
                raise LegalReasoningRuntimeError(
                    REVIEW_TARGET_NOT_FOUND, "The requested reasoning review target does not exist."
                )
            original = serializer(record)["ai_original"]
            previous = self._latest_human_revision(case.id, object_type, record.id)
            effective = {**original, **(previous or {})}
            changes = patch.model_dump(exclude_unset=True, mode="json")
            effective.update(changes)
            if hasattr(record, "human_revision"):
                record.human_revision = to_json(effective)
            record.review_status = changes.get("review_status") or "modified"
            self._add_trace(
                snapshot,
                action="人工修订",
                object_type=object_type,
                object_id=record.id,
                ai_suggestion=original,
                human_revision=effective,
                reason=reason.strip(),
            )
            self.db.flush()
            self.db.commit()
            return serializer(record)
        except Exception:
            self.db.rollback()
            raise

    def _adopt_snapshot(
        self,
        case_id: int,
        snapshot_id: int,
        *,
        reason: str,
        reviewer: str | None,
    ) -> dict[str, Any]:
        case = lock_case(self.db, case_id)
        snapshot = self._require_snapshot(case.id, snapshot_id, for_update=True)
        self._assert_reviewable(case, snapshot)
        if not reason.strip():
            raise LegalReasoningRuntimeError(EMPTY_REVISION, "An adoption reason is required.")

        effective_nodes = [
            item
            for item in self.get_issue_nodes(case.id, snapshot.id)
            if item["effective"]["review_status"] != "rejected"
            and item["effective"]["importance"] in _PROJECTABLE_IMPORTANCE
        ]
        if not effective_nodes:
            raise LegalReasoningRuntimeError(
                NO_PROJECTABLE_ISSUES,
                "The snapshot contains no critical or major issue nodes eligible for projection.",
            )

        version_result = publish_issue_version(self.db, case.id)
        projected_issues = self._project_issues(
            case,
            snapshot,
            effective_nodes,
            issue_version=version_result.new_version,
        )
        adopted_version = (
            int(
                self.db.query(func.max(models.LegalReasoningSnapshot.adopted_version))
                .filter(models.LegalReasoningSnapshot.case_id == case.id)
                .scalar()
                or 0
            )
            + 1
        )
        projection_payload = [
            {
                "node_id": node.id,
                "case_issue_id": issue.id,
                "title": issue.title,
                "importance": issue.importance,
                "issue_version": issue.issue_version,
            }
            for node, issue in projected_issues
        ]
        snapshot.status = "adopted"
        snapshot.phase = "adopted"
        snapshot.adopted_version = adopted_version
        snapshot.adopted_at = utc_now()
        snapshot.projection_digest = canonical_hash(projection_payload)
        snapshot.stale_reason = None
        if snapshot.ai_output is not None:
            snapshot.ai_output.review_status = "已接受"
        for claim in snapshot.claims:
            if claim.review_status != "rejected":
                claim.review_status = "adopted"
        for element in snapshot.elements:
            if element.review_status != "rejected":
                element.review_status = "adopted"
        for node in snapshot.issue_nodes:
            if node.review_status != "rejected":
                node.review_status = "adopted"

        event_payload = {
            "snapshot_id": snapshot.id,
            "generation_version": snapshot.generation_version,
            "adopted_version": adopted_version,
            "old_issue_version": version_result.old_version,
            "new_issue_version": version_result.new_version,
            "case_issue_ids": [issue.id for _, issue in projected_issues],
            "projection_digest": snapshot.projection_digest,
            "reviewer": reviewer,
        }
        self.db.add(
            models.WorkflowEvent(
                case_id=case.id,
                event_type=REASONING_ADOPTED_EVENT,
                message=f"法律推理快照 V{snapshot.generation_version} 已采用并生成正式争点 V{version_result.new_version}",
                payload_json=to_json(event_payload),
            )
        )
        self._add_trace(
            snapshot,
            action="采用法律推理",
            object_type="legal_reasoning_snapshot",
            object_id=snapshot.id,
            ai_suggestion=from_json(snapshot.ai_output.content, {}) if snapshot.ai_output else {},
            human_revision=event_payload,
            reason=reason.strip(),
        )
        self.db.flush()
        return {
            **event_payload,
            "status": snapshot.status,
            "phase": snapshot.phase,
        }

    def _project_issues(
        self,
        case: models.Case,
        snapshot: models.LegalReasoningSnapshot,
        effective_nodes: list[dict[str, Any]],
        *,
        issue_version: int,
    ) -> list[tuple[models.ReasoningIssueNode, models.CaseIssue]]:
        result: list[tuple[models.ReasoningIssueNode, models.CaseIssue]] = []
        for item in effective_nodes:
            effective = item["effective"]
            node = self.db.get(models.ReasoningIssueNode, item["id"])
            element = node.element
            fact_query = self.db.query(models.ReasoningFactLink).filter(
                models.ReasoningFactLink.snapshot_id == snapshot.id,
                models.ReasoningFactLink.claim_id == node.claim_id,
            )
            if node.element_id is not None:
                fact_query = fact_query.filter(
                    models.ReasoningFactLink.element_id == node.element_id
                )
            fact_ids = sorted(
                {link.fact_id for link in fact_query.all() if link.fact_id is not None}
            )
            if element is not None:
                effective_element = self._serialize_element(element)["effective"]
                element_names = [effective_element["name"]]
                burden = (
                    [effective_element["burden_party"]]
                    if effective_element.get("burden_party")
                    else []
                )
                analysis_hint = (
                    effective_element.get("research_question")
                    or effective_element.get("reasoning")
                    or effective_element["legal_question"]
                )
            else:
                claim_elements = sorted(
                    node.claim.elements, key=lambda value: (value.sort_order, value.id)
                )
                effective_elements = [
                    self._serialize_element(value)["effective"] for value in claim_elements
                ]
                element_names = [value["name"] for value in effective_elements]
                burden = sorted(
                    {
                        value["burden_party"]
                        for value in effective_elements
                        if value.get("burden_party")
                    }
                )
                analysis_hint = effective.get("description") or "按请求权构成要件逐项审查。"
            issue = models.CaseIssue(
                case_id=case.id,
                work_unit_id=None,
                title=effective["title"],
                description=effective.get("description") or "",
                analysis_hint=analysis_hint,
                issue_type=effective["issue_type"],
                elements_json=to_json(element_names),
                burden_of_proof_json=to_json(burden),
                source="legal_reasoning",
                status="人工确认",
                importance=_CANONICAL_TO_STORAGE_IMPORTANCE[effective["importance"]],
                related_facts="[]",
                related_fact_ids=to_json(fact_ids),
                fact_version=case.fact_version,
                issue_version=issue_version,
            )
            self.db.add(issue)
            self.db.flush()
            node.projected_case_issue_id = issue.id
            result.append((node, issue))
        return result

    def _assert_reviewable(
        self,
        case: models.Case,
        snapshot: models.LegalReasoningSnapshot,
    ) -> None:
        if snapshot.status != "awaiting_review":
            raise LegalReasoningRuntimeError(
                SNAPSHOT_NOT_REVIEWABLE,
                "Only an awaiting_review reasoning snapshot can be changed or adopted.",
                details={"status": snapshot.status},
            )
        stale_reason = self.snapshot_stale_reason(case, snapshot)
        if stale_reason is not None:
            raise LegalReasoningRuntimeError(
                SNAPSHOT_STALE,
                "The reasoning snapshot no longer matches current case inputs.",
                details={"stale_reason": stale_reason},
            )

    def _require_snapshot(
        self,
        case_id: int,
        snapshot_id: int,
        *,
        for_update: bool = False,
    ) -> models.LegalReasoningSnapshot:
        query = self.db.query(models.LegalReasoningSnapshot).filter(
            models.LegalReasoningSnapshot.id == snapshot_id,
            models.LegalReasoningSnapshot.case_id == case_id,
        )
        if for_update:
            query = query.with_for_update()
        snapshot = query.one_or_none()
        if snapshot is None:
            raise LegalReasoningRuntimeError(
                SNAPSHOT_NOT_FOUND, "The requested reasoning snapshot does not exist."
            )
        return snapshot

    def _require_case(self, case_id: int) -> models.Case:
        case = (
            self.db.query(models.Case)
            .filter(models.Case.id == case_id, models.Case.deleted_at.is_(None))
            .one_or_none()
        )
        if case is None:
            raise LegalReasoningRuntimeError(CASE_NOT_FOUND, "The requested case does not exist.")
        return case

    def _latest_human_revision(
        self,
        case_id: int,
        object_type: str,
        object_id: int,
    ) -> dict[str, Any] | None:
        trace = (
            self.db.query(models.DecisionTrace)
            .filter(
                models.DecisionTrace.case_id == case_id,
                models.DecisionTrace.object_type == object_type,
                models.DecisionTrace.object_id == object_id,
                models.DecisionTrace.action == "人工修订",
            )
            .order_by(models.DecisionTrace.id.desc())
            .first()
        )
        value = from_json(trace.human_revision, None) if trace else None
        return value if isinstance(value, dict) else None

    def _add_trace(
        self,
        snapshot: models.LegalReasoningSnapshot,
        *,
        action: str,
        object_type: str,
        object_id: int,
        ai_suggestion: dict[str, Any],
        human_revision: dict[str, Any],
        reason: str,
    ) -> models.DecisionTrace:
        trace = models.DecisionTrace(
            case_id=snapshot.case_id,
            ai_output_id=snapshot.ai_output_id,
            work_unit_id=snapshot.work_unit_id,
            action=action,
            object_type=object_type,
            object_id=object_id,
            ai_suggestion=to_json(ai_suggestion),
            human_revision=to_json(human_revision),
            revision_reason=reason,
            tags=join_tags(["legal_reasoning", action]),
        )
        self.db.add(trace)
        return trace

    def _serialize_snapshot(
        self,
        case: models.Case,
        snapshot: models.LegalReasoningSnapshot,
        *,
        include_children: bool = True,
    ) -> dict[str, Any]:
        stale_reason = self.snapshot_stale_reason(case, snapshot)
        result = {
            "id": snapshot.id,
            "case_id": snapshot.case_id,
            "generation_version": snapshot.generation_version,
            "adopted_version": snapshot.adopted_version,
            "status": snapshot.status,
            "phase": snapshot.phase,
            "framework_code": snapshot.framework_code,
            "methodology_version": snapshot.methodology_version,
            "material_version": snapshot.material_version,
            "fact_version": snapshot.fact_version,
            "input_hash": snapshot.input_hash,
            "output_digest": snapshot.output_digest,
            "projection_digest": snapshot.projection_digest,
            "stale": stale_reason is not None,
            "stale_reason": stale_reason,
            "created_at": snapshot.created_at,
            "adopted_at": snapshot.adopted_at,
        }
        if include_children:
            result.update(
                {
                    "claim_count": len(snapshot.claims),
                    "element_count": len(snapshot.elements),
                    "issue_node_count": len(snapshot.issue_nodes),
                }
            )
        return result

    def _serialize_claim(self, claim: models.ReasoningClaim) -> dict[str, Any]:
        original = {
            "claim_key": claim.claim_key,
            "claimant_role": claim.claimant_role,
            "respondent_role": claim.respondent_role,
            "claim_type": claim.claim_type,
            "relief_type": claim.relief_type,
            "requested_relief": claim.requested_relief,
            "amount_text": claim.amount_text,
            "currency": claim.currency,
            "contract_relationship": claim.contract_relationship,
            "legal_basis_hypothesis": claim.legal_basis_hypothesis,
            "priority": claim.priority,
            "review_status": "pending",
        }
        revision = self._latest_human_revision(claim.case_id, "reasoning_claim", claim.id)
        return {
            "id": claim.id,
            "snapshot_id": claim.snapshot_id,
            "ai_original": original,
            "human_revision": revision,
            "effective": {**original, **(revision or {}), "review_status": claim.review_status},
        }

    def _serialize_element(self, element: models.ReasoningElement) -> dict[str, Any]:
        original = {
            "element_key": element.element_key,
            "element_type": element.element_type,
            "template_version": element.template_version,
            "name": element.name,
            "legal_question": element.legal_question,
            "burden_party": element.burden_party,
            "fact_status": element.fact_status,
            "assessment": element.assessment,
            "reasoning": element.reasoning,
            "evidence_need": element.evidence_need,
            "research_question": element.research_question,
            "review_status": "pending",
        }
        revision = self._latest_human_revision(element.case_id, "reasoning_element", element.id)
        return {
            "id": element.id,
            "snapshot_id": element.snapshot_id,
            "claim_id": element.claim_id,
            "ai_original": original,
            "human_revision": revision,
            "effective": {**original, **(revision or {}), "review_status": element.review_status},
        }

    def _serialize_issue_node(self, node: models.ReasoningIssueNode) -> dict[str, Any]:
        original = {
            "node_key": node.node_key,
            "node_type": node.node_type,
            "title": node.title,
            "description": node.description,
            "issue_type": node.issue_type,
            "importance": _STORAGE_TO_CANONICAL_IMPORTANCE[node.importance],
            "review_status": "pending",
        }
        revision = self._latest_human_revision(node.case_id, "reasoning_issue_node", node.id)
        return {
            "id": node.id,
            "snapshot_id": node.snapshot_id,
            "claim_id": node.claim_id,
            "element_id": node.element_id,
            "parent_node_id": node.parent_node_id,
            "projected_case_issue_id": node.projected_case_issue_id,
            "ai_original": original,
            "human_revision": revision,
            "effective": {**original, **(revision or {}), "review_status": node.review_status},
        }
