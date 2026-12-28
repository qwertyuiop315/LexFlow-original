from __future__ import annotations

import logging

from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.orm import Session

from ... import models
from ...utils import to_json
from ..versioning.common import lock_case
from .claim_integration import ClaimFilterError, filter_candidate_by_claims, run_claim_filter
from .errors import CANDIDATE_INVALID, LegalReasoningRuntimeError, LegalReasoningValidationError
from .hashing import calculate_input_hash, calculate_intake_digest, calculate_output_digest
from .input_boundary import assemble_reasoning_input
from .providers.base import ReasoningProvider
from .router import classify_case_type, get_framework
from .schemas import ContractReasoningCandidate, ReasoningFactReference, ReasoningInputContext
from .validator import validate_contract_reasoning

logger = logging.getLogger(__name__)


ENGINE_CODE = "contract_dispute_agent_v1"
ENGINE_VERSION = "contract-agent-runtime-v1"
AI_OUTPUT_TYPE = "legal_reasoning_snapshot"


class LegalReasoningService:
    def __init__(self, db: Session, provider: ReasoningProvider | None = None) -> None:
        self.db = db
        self.provider = provider

    def generate_reasoning_snapshot(self, case_id: int) -> models.LegalReasoningSnapshot:
        """Generate and persist one reviewable snapshot in a service-owned transaction."""

        try:
            snapshot = self._generate(case_id)
            self.db.commit()
            self.db.refresh(snapshot)
            return snapshot
        except Exception:
            self.db.rollback()
            raise

    def _generate(self, case_id: int) -> models.LegalReasoningSnapshot:
        case = lock_case(self.db, case_id)
        context = assemble_reasoning_input(self.db, case)
        classification = classify_case_type(context.case_type)
        framework_adapter = get_framework(classification, provider=self.provider)
        framework = framework_adapter.definition

        raw_candidate = framework_adapter.analyze(context)
        provider_response = framework_adapter.last_response
        try:
            candidate = ContractReasoningCandidate.model_validate(raw_candidate)
        except ValidationError as error:
            raise LegalReasoningRuntimeError(
                CANDIDATE_INVALID,
                "Reasoning provider returned a structurally invalid candidate.",
                details={"validation_errors": error.errors(include_input=False)},
            ) from error
        fact_references = {
            fact.id: ReasoningFactReference(
                fact_id=fact.id,
                fact_version=fact.fact_version,
                fact_content_hash=fact.content_hash,
            )
            for fact in context.facts
        }
        # ---- Claim Decision Skill gating ----
        # Run the Claim Analysis Skill to drop CG claims in inapplicable
        # broad categories, avoiding GLM defaulting to BREACH_DAMAGES.
        claim_filter = None
        try:
            claim_filter = run_claim_filter(
                case_id=case.id,
                case_type=context.case_type,
                request_goal=context.claims or "",
                facts=[fact.content for fact in context.facts],
                issues=[],
                candidate=candidate,
                db=self.db,
            )
            candidate = filter_candidate_by_claims(candidate, claim_filter.kept_claim_keys)
        except ClaimFilterError:
            # Fail-closed: the Claim Skill decided no request form is
            # applicable. Do NOT proceed with an un-constrained candidate.
            raise LegalReasoningRuntimeError(
                ClaimFilterError.__name__,
                "请求权判断：当前案件没有任何可主张的请求权类别。受控推理无法生成，请复核请求目标。",
                details={"claim_kept": []},
            ) from None
        except Exception as gate_error:
            # Claim Decision is a mandatory precondition. Any infrastructure
            # failure must stop Controlled Generation; proceeding would restore
            # the historical unbounded/default-damages behavior.
            logger.warning("Claim gating failed closed: %s", type(gate_error).__name__)
            raise LegalReasoningRuntimeError(
                "claim_skill_unavailable",
                "请求权判断未完成，受控推理已停止，请检查模型配置或稍后重试。",
                details={"error": type(gate_error).__name__},
            ) from gate_error

        validation = validate_contract_reasoning(
            candidate,
            allowed_fact_ids=set(fact_references),
            allowed_fact_references=fact_references,
            framework=framework,
        )
        if not validation.valid:
            raise LegalReasoningValidationError(
                "Legal reasoning candidate failed framework validation.",
                details=[error.model_dump() for error in validation.errors],
            )

        input_hash = calculate_input_hash(context, framework)
        output_digest = calculate_output_digest(candidate)
        intake_digest = calculate_intake_digest(context)
        generation_version = (
            int(
                self.db.query(func.max(models.LegalReasoningSnapshot.generation_version))
                .filter(models.LegalReasoningSnapshot.case_id == case.id)
                .scalar()
                or 0
            )
            + 1
        )
        self._supersede_pending_snapshots(case.id)

        output = models.AIOutput(
            case_id=case.id,
            output_type=AI_OUTPUT_TYPE,
            title=f"合同违约责任推理快照 v{generation_version}",
            content=to_json(candidate.model_dump(mode="json")),
            meta_json=to_json(
                {
                    "engine_code": ENGINE_CODE,
                    "engine_version": ENGINE_VERSION,
                    "framework_code": framework.code,
                    "methodology_version": framework.methodology_version,
                    "provider": provider_response.provider_code
                    if provider_response
                    else framework_adapter.provider.provider_code,
                    "provider_mode": provider_response.provider_mode if provider_response else None,
                    "provider_model": provider_response.model_name if provider_response else None,
                    "prompt_version": provider_response.prompt_version
                    if provider_response
                    else None,
                    "claim_skill_version": ("claim_analysis_skill_v1" if claim_filter else None),
                    "claim_decisions": (
                        [
                            {"claim_type": c.claim_type, "applicable": c.applicable}
                            for c in claim_filter.claim_decisions.claims
                        ]
                        if claim_filter
                        else None
                    ),
                    "provider_request_hash": provider_response.request_hash
                    if provider_response
                    else None,
                    "provider_response_hash": provider_response.response_hash
                    if provider_response
                    else None,
                    "input_hash": input_hash,
                    "output_digest": output_digest,
                }
            ),
            work_unit_id=None,
            review_status="待复核",
            version=generation_version,
            material_version=case.material_version,
            fact_version=case.fact_version,
            issue_version=0,
            analysis_version=0,
            report_version=0,
            input_snapshot_json=to_json(
                self._input_snapshot(
                    context,
                    framework.code,
                    framework.methodology_version,
                    input_hash,
                )
            ),
        )
        self.db.add(output)
        self.db.flush()

        snapshot = models.LegalReasoningSnapshot(
            case_id=case.id,
            work_unit_id=None,
            ai_output_id=output.id,
            engine_code=ENGINE_CODE,
            framework_code=framework.code,
            classification_code=candidate.classification.classification_code,
            classification_confidence=candidate.classification.confidence,
            classification_json=to_json(candidate.classification.model_dump(mode="json")),
            generation_version=generation_version,
            adopted_version=None,
            status="awaiting_review",
            phase="awaiting_review",
            material_version=case.material_version,
            fact_version=case.fact_version,
            source_issue_version=0,
            material_digest=case.material_digest,
            redaction_digest=context.redaction_digest,
            redaction_references_json="[]",
            intake_digest=intake_digest,
            input_hash=input_hash,
            output_digest=output_digest,
            projection_digest=None,
            methodology_version=framework.methodology_version,
            prompt_version=provider_response.prompt_version if provider_response else None,
            engine_version=ENGINE_VERSION,
        )
        self.db.add(snapshot)
        self.db.flush()
        self._persist_candidate(case.id, snapshot, candidate)
        self.db.flush()
        return snapshot

    def _supersede_pending_snapshots(self, case_id: int) -> None:
        pending = (
            self.db.query(models.LegalReasoningSnapshot)
            .filter(
                models.LegalReasoningSnapshot.case_id == case_id,
                models.LegalReasoningSnapshot.status.in_({"draft", "awaiting_review"}),
            )
            .all()
        )
        for snapshot in pending:
            snapshot.status = "superseded"
            snapshot.phase = "stale"
            snapshot.stale_reason = "new_generation_created"
            if snapshot.ai_output is not None:
                snapshot.ai_output.review_status = "已失效"

    def _persist_candidate(
        self,
        case_id: int,
        snapshot: models.LegalReasoningSnapshot,
        candidate: ContractReasoningCandidate,
    ) -> None:
        claims_by_key: dict[str, models.ReasoningClaim] = {}
        elements_by_key: dict[tuple[str, str], models.ReasoningElement] = {}

        for claim in candidate.claims:
            claim_record = models.ReasoningClaim(
                snapshot_id=snapshot.id,
                case_id=case_id,
                claim_key=claim.claim_key,
                claimant_role=claim.claimant_role,
                respondent_role=claim.respondent_role,
                claim_type=claim.claim_type,
                relief_type=claim.relief_type,
                requested_relief=claim.requested_relief,
                amount_text=claim.amount_text,
                currency=claim.currency,
                contract_relationship=claim.contract_relationship,
                legal_basis_hypothesis=claim.legal_basis_hypothesis,
                source_intake_field=claim.source_intake_field,
                priority=claim.priority,
                review_status=claim.review_status,
                sort_order=claim.sort_order,
            )
            self.db.add(claim_record)
            self.db.flush()
            claims_by_key[claim.claim_key] = claim_record

            for element in claim.elements:
                element_record = models.ReasoningElement(
                    snapshot_id=snapshot.id,
                    case_id=case_id,
                    claim_id=claim_record.id,
                    element_key=element.element_key,
                    element_type=element.element_type,
                    template_version=element.template_version,
                    name=element.name,
                    legal_question=element.legal_question,
                    burden_party=element.burden_party,
                    fact_status=element.fact_status,
                    assessment=element.assessment,
                    reasoning=element.reasoning,
                    evidence_need=element.evidence_need,
                    research_question=element.research_question,
                    review_status=element.review_status,
                    sort_order=element.sort_order,
                )
                self.db.add(element_record)
                self.db.flush()
                elements_by_key[(claim.claim_key, element.element_key)] = element_record

        for link in candidate.fact_links:
            claim_record = claims_by_key[link.claim_key]
            element_record = elements_by_key[(link.claim_key, link.element_key)]
            self.db.add(
                models.ReasoningFactLink(
                    snapshot_id=snapshot.id,
                    case_id=case_id,
                    claim_id=claim_record.id,
                    element_id=element_record.id,
                    fact_id=link.fact_id,
                    fact_version=link.fact_version,
                    fact_content_hash=link.fact_content_hash,
                    relation_type=link.relation_type,
                    confidence=link.confidence,
                    rationale=link.rationale,
                )
            )

        nodes_by_key: dict[str, models.ReasoningIssueNode] = {}
        for node in candidate.issue_nodes:
            claim_record = claims_by_key[node.claim_key]
            element_record = (
                elements_by_key.get((node.claim_key, node.element_key))
                if node.element_key
                else None
            )
            node_record = models.ReasoningIssueNode(
                snapshot_id=snapshot.id,
                case_id=case_id,
                claim_id=claim_record.id,
                element_id=element_record.id if element_record else None,
                parent_node_id=None,
                node_key=node.node_key,
                node_type=node.node_type,
                title=node.title,
                description=node.description,
                issue_type=node.issue_type,
                importance=node.importance,
                review_status=node.review_status,
                sort_order=node.sort_order,
                projected_case_issue_id=None,
            )
            self.db.add(node_record)
            self.db.flush()
            nodes_by_key[node.node_key] = node_record

        for node in candidate.issue_nodes:
            if node.parent_node_key is not None:
                nodes_by_key[node.node_key].parent_node_id = nodes_by_key[node.parent_node_key].id

    @staticmethod
    def _input_snapshot(
        context: ReasoningInputContext,
        framework_code: str,
        methodology_version: str,
        input_hash: str,
    ) -> dict[str, object]:
        return {
            "case_id": context.case_id,
            "fact_version": context.fact_version,
            "facts": [
                {
                    "id": fact.id,
                    "fact_version": fact.fact_version,
                    "content_hash": fact.content_hash,
                }
                for fact in context.facts
            ],
            "redaction_digest": context.redaction_digest,
            "framework_code": framework_code,
            "methodology_version": methodology_version,
            "input_hash": input_hash,
        }
