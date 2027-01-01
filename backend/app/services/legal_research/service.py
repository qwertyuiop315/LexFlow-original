from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import date
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from ... import models
from ...clock import utc_now
from ...skills.legal_research import LegalSupportPlanContext
from ...skills.registry import get_default_registry
from ...utils import from_json, join_tags, to_json
from ..llm.gateway import LLMGateway
from ..redaction_gateway import (
    RedactionInputRequiredError,
    confirmed_redacted_material,
    redacted_facts_for_external_llm,
)
from ..versioning.common import lock_case
from .client import LegalResearchClient
from .errors import (
    CITATION_NOT_ADOPTED,
    IDEMPOTENCY_CONFLICT,
    MCP_NO_RESULTS,
    NO_SELECTED_SOURCE,
    NOT_PUBLISHED,
    PRIVACY_BOUNDARY_VIOLATION,
    QUERY_NOT_CONFIRMED,
    QUERY_STALE,
    RUN_STALE,
    SOURCE_NOT_EFFECTIVE,
    SOURCE_RANKING_FAILED,
    SOURCE_VALIDATION_FAILED,
    SUPPORT_PLAN_FAILED,
    SUPPORT_PLAN_NOT_CONFIRMED,
    LegalResearchError,
)
from .normalizer import normalize_sources
from .privacy import guarded_payload
from .providers.factory import create_legal_research_provider
from .query_builder import BuiltLegalQuery, build_case_queries, canonical_hash
from .schemas import LegalCitationContext, LegalSearchRequest, ProviderSource
from .validator import validate_source, validate_sources

logger = logging.getLogger(__name__)

RESEARCH_PUBLISHED_EVENT = "LEGAL_RESEARCH_VERSION_PUBLISHED"
_AUTO_PROVIDER = object()


class LegalResearchService:
    def __init__(
        self,
        db: Session,
        client: LegalResearchClient | None = None,
        *,
        intelligence_provider: Any = _AUTO_PROVIDER,
    ) -> None:
        self.db = db
        self._client = client
        self._intelligence_provider = intelligence_provider

    @property
    def client(self) -> LegalResearchClient:
        if self._client is None:
            self._client = create_legal_research_provider()
        return self._client

    @property
    def intelligence_provider(self):
        if self._intelligence_provider is not _AUTO_PROVIDER:
            return self._intelligence_provider
        # Fake MCP records are explicitly demo data. Use a deterministic,
        # non-AI plan/rank for them so tests and demos never spend tokens or
        # imply that fictional sources were assessed by a real model.
        if self.client.provider_name != "PKULAW_MCP":
            return None
        return LLMGateway(db=self.db)

    def generate_queries(
        self,
        case: models.Case,
        *,
        effective_at: date | None,
        reason: str,
        operation_id: str,
    ) -> models.LegalResearchRun:
        replay = self._operation_resource(
            case.id, "LEGAL_RESEARCH_QUERIES_GENERATED", operation_id, "run_id"
        )
        if replay is not None:
            run = self._run(case.id, replay)
            if run:
                return run
        if case.workflow_mode != "ai_case":
            raise LegalResearchError(
                "LEGAL_RESEARCH_UNSUPPORTED_WORKFLOW_MODE",
                "真实法律研究节点仅用于 AI 案件；标准模式继续保留旧 mock。",
                status_code=409,
            )
        try:
            built, input_hash = build_case_queries(self.db, case, effective_at=effective_at)
        except RedactionInputRequiredError as error:
            raise LegalResearchError(
                PRIVACY_BOUNDARY_VIOLATION,
                str(error),
                status_code=422,
                details={"redaction_code": error.code},
            ) from error
        # 先把各争点的检索计划都定下来再写库：中途失败时不留半轮研究，也不作废上一轮。
        planned = []
        for item in built:
            context = LegalSupportPlanContext(
                case_id=case.id,
                case_type=case.case_type,
                issue_id=item.issue_id,
                issue_title=item.issue_title_snapshot,
                issue_description=item.issue_description_snapshot,
                issue_type=item.issue_type,
                elements=item.elements,
                burden_of_proof=item.burden_of_proof,
                confirmed_facts=item.request.abstract_facts,
                claim_types=[term for term in item.base_terms if term and term != case.case_type][
                    :4
                ],
                analysis_goal=item.analysis_goal,
            )
            skill = get_default_registry().resolve("legal_research/legal_support_planning@v1")
            from ...skills.runtime import SkillExecutionContext, SkillRuntime

            execution = SkillRuntime().execute(
                skill,
                context,
                provider=self.intelligence_provider,
                runtime_context=SkillExecutionContext(case_id=case.id, db=self.db),
            )
            if not execution.success or execution.output is None:
                raise LegalResearchError(
                    SUPPORT_PLAN_FAILED,
                    "法律支撑计划生成失败，未创建检索请求。",
                    status_code=502,
                    retryable=True,
                    entity_type="issue",
                    entity_ids=[item.issue_id],
                    details={"skill_error": execution.invocation.error_code},
                )
            planned.append((item, context, skill, execution.output))
        unit = self._ensure_work_unit(case)
        generation = (
            int(
                self.db.query(func.max(models.LegalResearchRun.generation_version))
                .filter(models.LegalResearchRun.case_id == case.id)
                .scalar()
                or 0
            )
            + 1
        )
        for previous in (
            self.db.query(models.LegalResearchRun)
            .filter(
                models.LegalResearchRun.case_id == case.id,
                models.LegalResearchRun.status.in_(
                    {"draft", "awaiting_review", "running", "completed"}
                ),
            )
            .all()
        ):
            previous.status = "stale"
            previous.phase = "stale"
            previous.stale_reason = "new_generation_created"
        run = models.LegalResearchRun(
            case_id=case.id,
            work_unit_id=unit.id,
            generation_version=generation,
            status="awaiting_review",
            phase="awaiting_review",
            material_version=case.material_version,
            fact_version=case.fact_version,
            issue_version=case.issue_version,
            effective_at=effective_at,
            input_hash=input_hash,
        )
        self.db.add(run)
        self.db.flush()
        support_plan_ids: list[int] = []
        evidence_requirements: list[dict[str, Any]] = []
        query_count = 0
        for item, context, skill, result in planned:
            input_digest = canonical_hash(asdict(context))
            output_digest = canonical_hash(
                {
                    "issue_id": result.issue_id,
                    "support_requirement": result.support_requirement,
                    "support_slots": [asdict(slot) for slot in result.support_slots],
                    "reason": result.reason,
                }
            )
            generation_mode = (
                "llm"
                if result.execution_metadata.get("execution_mode") == "llm"
                else "deterministic"
            )
            plan = models.LegalSupportPlan(
                run_id=run.id,
                case_id=case.id,
                issue_id=item.issue_id,
                version=1,
                support_requirement=result.support_requirement,
                reason=result.reason,
                review_status="pending",
                skill_name=skill.metadata.name,
                skill_version=skill.metadata.version,
                prompt_version=skill.metadata.prompt_version,
                generation_mode=generation_mode,
                input_digest=input_digest,
                output_digest=output_digest,
            )
            self.db.add(plan)
            self.db.flush()
            support_plan_ids.append(plan.id)
            for index, slot_result in enumerate(result.support_slots):
                evidence_requirements.append(
                    {
                        "issue_id": item.issue_id,
                        "slot_key": slot_result.slot_key,
                        "evidence_requirement": slot_result.evidence_requirement,
                        "burden_party": slot_result.burden_party,
                        "proof_standard": slot_result.proof_standard,
                        "expected_evidence_terms": slot_result.expected_evidence_terms,
                    }
                )
                slot = models.LegalSupportSlot(
                    plan_id=plan.id,
                    case_id=case.id,
                    issue_id=item.issue_id,
                    slot_key=slot_result.slot_key,
                    slot_type=slot_result.type,
                    title=slot_result.title,
                    question=slot_result.question,
                    required=slot_result.required,
                    suggested_terms_json=to_json(slot_result.suggested_terms),
                    rationale=slot_result.rationale,
                    sort_order=index,
                )
                self.db.add(slot)
                self.db.flush()
                self._create_query_for_slot(run, item, slot)
                query_count += 1
        unit.status = "待人工复核"
        unit.input_json = to_json(
            {
                "legal_research_run_id": run.id,
                "support_plan_ids": support_plan_ids,
                "material_version": case.material_version,
                "fact_version": case.fact_version,
                "issue_version": case.issue_version,
                "redaction_versions": built[0].redaction_references if built else [],
                "evidence_requirements": evidence_requirements,
            }
        )
        self._event(
            case.id,
            "LEGAL_RESEARCH_QUERIES_GENERATED",
            "已生成争点级法律检索请求，等待人工确认",
            {
                "run_id": run.id,
                "support_plan_ids": support_plan_ids,
                "query_count": query_count,
                "evidence_requirement_count": len(evidence_requirements),
                "evidence_requirements": evidence_requirements,
                "reason": reason,
                "operation_id": operation_id,
            },
        )
        self.db.flush()
        return run

    def _create_query_for_slot(
        self,
        run: models.LegalResearchRun,
        item: BuiltLegalQuery,
        slot: models.LegalSupportSlot,
    ) -> models.LegalSearchQuery:
        suggested_terms = from_json(slot.suggested_terms_json, [])
        # The provider should receive the legal question represented by this
        # support slot, not the full case issue or case narrative. The issue
        # and slot lineage remain persisted separately on the query.
        query_title = slot.question.strip()[:255]
        provider_terms = list(
            dict.fromkeys(
                [
                    *suggested_terms,
                    slot.title,
                    *item.request.legal_relationships,
                ]
            )
        )[:12]
        request = item.request.model_copy(
            update={
                "issue_title": query_title,
                "confirmed_terms": list(
                    dict.fromkeys(
                        [
                            *item.base_terms,
                            *provider_terms,
                        ]
                    )
                )[:12],
            }
        )
        query = models.LegalSearchQuery(
            run_id=run.id,
            case_id=run.case_id,
            issue_id=item.issue_id,
            issue_key=f"{item.issue_id}:{slot.slot_key}",
            issue_title_snapshot=query_title,
            issue_version=item.issue_version,
            revision=1,
            support_slot_id=slot.id,
            support_slot_key_snapshot=slot.slot_key,
            support_slot_title_snapshot=slot.title,
            jurisdiction=request.jurisdiction,
            case_type=request.case_type,
            abstract_facts_json=to_json(request.abstract_facts),
            key_dates_json=to_json(request.key_dates),
            necessary_amounts_json=to_json(request.necessary_amounts),
            legal_relationships_json=to_json(request.legal_relationships),
            base_terms_json=to_json(item.base_terms),
            llm_suggested_terms_json=to_json(provider_terms),
            confirmed_terms_json="[]",
            document_types_json=to_json(request.document_types),
            effective_at=request.effective_at,
            query_hash=canonical_hash(guarded_payload(request)),
            status="draft",
            phase="awaiting_review",
        )
        self.db.add(query)
        self.db.flush()
        return query

    def ensure_work_unit(self, case: models.Case) -> models.WorkUnit:
        return self._ensure_work_unit(case)

    def review_support_plan(
        self,
        case: models.Case,
        plan_id: int,
        *,
        support_requirement: str | None,
        reason: str | None,
        slots: list[dict[str, Any]] | None,
        review_reason: str,
        reviewer: str,
        operation_id: str,
    ) -> models.LegalSupportPlan:
        replay = self._operation_resource(
            case.id, "LEGAL_SUPPORT_PLAN_REVIEWED", operation_id, "plan_id"
        )
        if replay is not None:
            return self._require_support_plan(case.id, replay)
        plan = self._require_support_plan(case.id, plan_id)
        run = self._require_run(case.id, plan.run_id)
        self._assert_run_current(case, run)
        latest_version = int(
            self.db.query(func.max(models.LegalSupportPlan.version))
            .filter(
                models.LegalSupportPlan.run_id == run.id,
                models.LegalSupportPlan.issue_id == plan.issue_id,
            )
            .scalar()
            or 0
        )
        if plan.version != latest_version or plan.review_status == "stale":
            raise LegalResearchError(
                SUPPORT_PLAN_NOT_CONFIRMED,
                "该法律支撑计划已不是当前版本。",
                entity_type="support_plan",
                entity_ids=[plan.id],
            )

        modified = support_requirement is not None or reason is not None or slots is not None
        target = plan
        before = self.serialize_support_plan(plan)
        if modified:
            next_requirement = support_requirement or plan.support_requirement
            next_reason = reason or plan.reason
            next_slots = (
                slots if slots is not None else [self._slot_payload(item) for item in plan.slots]
            )
            self._validate_human_support_plan(next_requirement, next_slots)
            plan.review_status = "stale"
            for query in run.queries:
                if query.issue_id == plan.issue_id and query.status != "cancelled":
                    query.status = "stale"
                    query.phase = "stale"
            target = models.LegalSupportPlan(
                run_id=run.id,
                case_id=case.id,
                issue_id=plan.issue_id,
                version=plan.version + 1,
                support_requirement=next_requirement,
                reason=next_reason,
                review_status="modified",
                review_reason=review_reason,
                reviewed_by=reviewer,
                skill_name=plan.skill_name,
                skill_version=plan.skill_version,
                prompt_version=plan.prompt_version,
                generation_mode=plan.generation_mode,
                input_digest=plan.input_digest,
                output_digest=canonical_hash(
                    {
                        "support_requirement": next_requirement,
                        "reason": next_reason,
                        "slots": next_slots,
                    }
                ),
                confirmed_at=utc_now(),
            )
            self.db.add(target)
            self.db.flush()
            for index, item in enumerate(next_slots):
                slot = models.LegalSupportSlot(
                    plan_id=target.id,
                    case_id=case.id,
                    issue_id=plan.issue_id,
                    slot_key=item["slot_key"],
                    slot_type=item["type"],
                    title=item["title"],
                    question=item["question"],
                    required=bool(item["required"]),
                    suggested_terms_json=to_json(item.get("suggested_terms") or []),
                    rationale=item.get("rationale") or "",
                    waived=bool(item.get("waived", False)),
                    waiver_reason=item.get("waiver_reason"),
                    sort_order=index,
                )
                self.db.add(slot)
                self.db.flush()
            built, _ = build_case_queries(self.db, case, effective_at=run.effective_at)
            built_item = next((item for item in built if item.issue_id == plan.issue_id), None)
            if not built_item:
                raise LegalResearchError(SUPPORT_PLAN_FAILED, "无法为修改后的支撑计划重建查询。")
            for slot in sorted(target.slots, key=lambda item: (item.sort_order, item.id)):
                if not slot.waived:
                    self._create_query_for_slot(run, built_item, slot)
        else:
            target.review_status = "confirmed"
            target.review_reason = review_reason
            target.reviewed_by = reviewer
            target.confirmed_at = utc_now()

        run.status = "awaiting_review"
        run.phase = "awaiting_review"
        run.query_set_digest = None
        self._trace(
            case.id,
            run.work_unit_id,
            "确认法律支撑计划" if not modified else "修改法律支撑计划",
            "法律支撑计划",
            target.id,
            to_json(before),
            to_json(self.serialize_support_plan(target)),
            review_reason,
        )
        self._event(
            case.id,
            "LEGAL_SUPPORT_PLAN_REVIEWED",
            "律师已确认法律支撑计划",
            {
                "run_id": run.id,
                "plan_id": target.id,
                "previous_plan_id": plan.id if modified else None,
                "issue_id": target.issue_id,
                "review_status": target.review_status,
                "operation_id": operation_id,
            },
        )
        self.db.flush()
        return target

    @staticmethod
    def _validate_human_support_plan(requirement: str, slots: list[dict[str, Any]]) -> None:
        if requirement not in {"required", "contextual", "not_required"}:
            raise LegalResearchError(SUPPORT_PLAN_FAILED, "法律支撑要求无效。", status_code=422)
        required_slots = [item for item in slots if item.get("required")]
        if requirement == "required" and not required_slots:
            raise LegalResearchError(
                SUPPORT_PLAN_FAILED, "required 计划必须保留至少一个必需槽位。", status_code=422
            )
        if requirement == "not_required" and required_slots:
            raise LegalResearchError(
                SUPPORT_PLAN_FAILED, "not_required 计划不能包含必需槽位。", status_code=422
            )
        keys = [str(item.get("slot_key") or "") for item in slots]
        if len(keys) != len(set(keys)):
            raise LegalResearchError(
                SUPPORT_PLAN_FAILED, "法律支撑槽位标识不能重复。", status_code=422
            )
        for item in slots:
            if item.get("required") and item.get("waived"):
                raise LegalResearchError(
                    SUPPORT_PLAN_FAILED, "必需法律支撑槽位不能豁免。", status_code=422
                )
            if item.get("waived") and not str(item.get("waiver_reason") or "").strip():
                raise LegalResearchError(
                    SUPPORT_PLAN_FAILED, "豁免可选槽位必须填写原因。", status_code=422
                )

    def get_workspace(self, case: models.Case) -> dict[str, Any]:
        runs = (
            self.db.query(models.LegalResearchRun)
            .filter(models.LegalResearchRun.case_id == case.id)
            .order_by(models.LegalResearchRun.generation_version.desc())
            .all()
        )
        current = next(
            (
                run
                for run in runs
                if run.status == "published" and self.run_stale_reason(case, run) is None
            ),
            None,
        )
        active = (
            next(
                (
                    run
                    for run in runs
                    if run.status in {"draft", "awaiting_review", "running", "completed"}
                ),
                None,
            )
            or current
        )
        return {
            "case_id": case.id,
            "active_run": self.serialize_run(active) if active else None,
            "current_published_run": self.serialize_run(current) if current else None,
            "runs": [self.serialize_run(run, include_children=False) for run in runs],
            "source_count": self.db.query(models.LegalSourceRecord)
            .filter(models.LegalSourceRecord.case_id == case.id)
            .count(),
            "warning_count": self.db.query(models.LegalSourceRecord)
            .filter(
                models.LegalSourceRecord.case_id == case.id,
                models.LegalSourceRecord.validation_status.in_({"VALID_WITH_WARNING", "UNKNOWN"}),
            )
            .count(),
            "stale": bool(active and self.run_stale_reason(case, active)),
            "stale_reason": self.run_stale_reason(case, active) if active else None,
        }

    def revise_query(
        self,
        case: models.Case,
        query_id: int,
        *,
        changes: dict[str, Any],
        reason: str,
        operation_id: str,
    ) -> models.LegalSearchQuery:
        replay = self._operation_resource(
            case.id, "LEGAL_RESEARCH_QUERY_REVISED", operation_id, "query_id"
        )
        if replay is not None:
            return self._require_query(case.id, replay)
        query = self._require_query(case.id, query_id)
        run = self._require_run(case.id, query.run_id)
        if run.status == "published":
            run = self.generate_queries(
                case,
                effective_at=run.effective_at,
                reason="正式研究修改后创建新的草稿运行。",
                operation_id=f"{operation_id}:draft",
            )
            query = (
                self.db.query(models.LegalSearchQuery)
                .filter(
                    models.LegalSearchQuery.run_id == run.id,
                    models.LegalSearchQuery.issue_id == query.issue_id,
                )
                .first()
            )
            if not query:
                raise LegalResearchError(QUERY_STALE, "正式争点已经变化，请重新生成检索请求。")
        self._assert_run_current(case, run)
        original = self._query_payload(query)
        target = query
        if query.status in {"confirmed", "executed", "failed"}:
            query.status = "stale"
            query.phase = "stale"
            target = models.LegalSearchQuery(
                run_id=query.run_id,
                case_id=query.case_id,
                issue_id=query.issue_id,
                issue_key=query.issue_key,
                issue_title_snapshot=query.issue_title_snapshot,
                issue_version=query.issue_version,
                revision=query.revision + 1,
                parent_query_id=query.id,
                support_slot_id=query.support_slot_id,
                support_slot_key_snapshot=query.support_slot_key_snapshot,
                support_slot_title_snapshot=query.support_slot_title_snapshot,
                jurisdiction=query.jurisdiction,
                case_type=query.case_type,
                abstract_facts_json=query.abstract_facts_json,
                key_dates_json=query.key_dates_json,
                necessary_amounts_json=query.necessary_amounts_json,
                legal_relationships_json=query.legal_relationships_json,
                base_terms_json=query.base_terms_json,
                llm_suggested_terms_json="[]",
                confirmed_terms_json=query.confirmed_terms_json,
                document_types_json=query.document_types_json,
                effective_at=query.effective_at,
                query_hash=query.query_hash,
                status="draft",
                phase="awaiting_review",
                ranking_status="not_run",
            )
            self.db.add(target)
            self.db.flush()
        self._apply_query_changes(target, changes)
        target.query_hash = canonical_hash(guarded_payload(self._request_from_query(target)))
        run.status = "awaiting_review"
        run.phase = "awaiting_review"
        run.query_set_digest = None
        self._trace(
            case.id,
            run.work_unit_id,
            "修改检索条件",
            "法律检索请求",
            target.id,
            to_json(original),
            to_json(self._query_payload(target)),
            reason,
        )
        self._event(
            case.id,
            "LEGAL_RESEARCH_QUERY_REVISED",
            "已修改法律检索请求",
            {
                "run_id": run.id,
                "query_id": target.id,
                "parent_query_id": target.parent_query_id,
                "operation_id": operation_id,
            },
        )
        self.db.flush()
        return target

    def confirm_query(
        self, case: models.Case, query_id: int, *, reason: str, operation_id: str
    ) -> models.LegalSearchQuery:
        replay = self._operation_resource(
            case.id, "LEGAL_RESEARCH_QUERY_CONFIRMED", operation_id, "query_id"
        )
        if replay is not None:
            return self._require_query(case.id, replay)
        query = self._require_query(case.id, query_id)
        run = self._require_run(case.id, query.run_id)
        self._assert_run_current(case, run)
        if query.support_slot_id:
            plan = query.support_slot.plan
            if plan.review_status not in {"confirmed", "modified"}:
                raise LegalResearchError(
                    SUPPORT_PLAN_NOT_CONFIRMED,
                    "请先确认当前争点的法律支撑计划。",
                    entity_type="support_plan",
                    entity_ids=[plan.id],
                )
        if query.status not in {"draft", "confirmed"}:
            raise LegalResearchError(
                QUERY_STALE,
                "该检索请求不能在当前状态确认。",
                entity_type="query",
                entity_ids=[query.id],
            )
        request = self._request_from_query(query)
        guarded_payload(request)
        query.query_hash = canonical_hash(guarded_payload(request))
        query.status = "confirmed"
        query.phase = "pending"
        query.confirmed_at = utc_now()
        self._trace(
            case.id,
            run.work_unit_id,
            "确认检索条件",
            "法律检索请求",
            query.id,
            "系统生成的检索条件",
            to_json(self._query_payload(query)),
            reason,
        )
        self._event(
            case.id,
            "LEGAL_RESEARCH_QUERY_CONFIRMED",
            "法律检索请求已人工确认",
            {
                "run_id": run.id,
                "query_id": query.id,
                "operation_id": operation_id,
            },
        )
        self.db.flush()
        return query

    def run_query(
        self, case: models.Case, query_id: int, *, operation_id: str
    ) -> models.LegalSearchQuery:
        replay = self._operation_resource(
            case.id, "LEGAL_RESEARCH_QUERY_EXECUTED", operation_id, "query_id"
        )
        if replay is not None:
            return self._require_query(case.id, replay)
        query = self._require_query(case.id, query_id)
        run = self._require_run(case.id, query.run_id)
        self._assert_run_current(case, run)
        if run.status == "published":
            raise LegalResearchError(
                RUN_STALE,
                "这一版法律依据已经发布，需要补充检索请重新准备推荐。",
                entity_type="run",
                entity_ids=[run.id],
            )
        # 没成功的检索早已确认过条件，可以直接重跑。
        if query.status not in {"confirmed", "failed"}:
            raise LegalResearchError(
                QUERY_NOT_CONFIRMED,
                "检索条件尚未人工确认。",
                entity_type="query",
                entity_ids=[query.id],
            )
        request = self._request_from_query(query)
        payload = guarded_payload(request)
        if canonical_hash(payload) != query.query_hash:
            raise LegalResearchError(
                QUERY_STALE,
                "检索请求内容已变化，请重新确认。",
                entity_type="query",
                entity_ids=[query.id],
            )
        query.phase = "searching"
        run.status = "running"
        run.phase = "searching"
        self.db.flush()
        logger.info(
            "Legal research request: case_id=%s issue_id=%s query_id=%s provider=%s operation=%s request_hash=%s sent_field_names=%s",
            case.id,
            query.issue_id,
            query.id,
            self.client.provider_name,
            "search_laws",
            query.query_hash,
            sorted(payload),
        )
        try:
            raw_sources = self.client.search_laws(request)
            query.phase = "validating"
            run.phase = "validating"
            normalized = normalize_sources(raw_sources)
            if not normalized:
                raise LegalResearchError(
                    MCP_NO_RESULTS,
                    "法律数据服务未返回符合当前查询和支持文种的来源。",
                    status_code=404,
                    retryable=False,
                )
            validated = validate_sources(normalized, request)
            for source_data, validation in validated:
                source = (
                    self.db.query(models.LegalSourceRecord)
                    .filter(
                        models.LegalSourceRecord.case_id == case.id,
                        models.LegalSourceRecord.source_identity_hash
                        == source_data.source_identity_hash,
                        models.LegalSourceRecord.content_hash == source_data.content_hash,
                    )
                    .first()
                )
                if not source:
                    source = models.LegalSourceRecord(
                        case_id=case.id,
                        provider=source_data.provider,
                        provider_record_id=source_data.provider_record_id,
                        title=source_data.title,
                        document_type=source_data.document_type,
                        issuing_authority=source_data.issuing_authority,
                        jurisdiction=source_data.jurisdiction,
                        article_number=source_data.article_number,
                        article_text=source_data.article_text,
                        provider_summary=source_data.provider_summary,
                        promulgation_date=source_data.promulgation_date,
                        effective_date=source_data.effective_date,
                        expiry_date=source_data.expiry_date,
                        status=source_data.status,
                        version_label=source_data.version_label,
                        source_url=source_data.source_url,
                        retrieved_at=source_data.retrieved_at,
                        source_identity_hash=source_data.source_identity_hash,
                        content_hash=source_data.content_hash,
                        raw_response_reference=source_data.raw_response_reference,
                        validation_status=validation.status,
                        validation_messages_json=to_json(validation.messages),
                        validated_at=validation.validated_at,
                    )
                    self.db.add(source)
                    self.db.flush()
                citation = (
                    self.db.query(models.IssueLegalCitation)
                    .filter(
                        models.IssueLegalCitation.query_id == query.id,
                        models.IssueLegalCitation.source_record_id == source.id,
                    )
                    .first()
                )
                if not citation:
                    citation = models.IssueLegalCitation(
                        case_id=case.id,
                        issue_id=query.issue_id,
                        source_record_id=source.id,
                        selection_status="pending",
                        citation_label=f"{source.title}{' ' + source.article_number if source.article_number else ''}",
                        source_content_hash_snapshot=source.content_hash,
                        validation_status_snapshot=source.validation_status,
                    )
                    query.citations.append(citation)
            query.status = "executed"
            query.phase = "completed"
            query.executed_at = utc_now()
            latest = self._latest_queries(run.id).values()
            if all(item.status == "executed" for item in latest):
                run.status = "completed"
                run.phase = "completed"
            else:
                run.status = "awaiting_review"
                run.phase = "awaiting_review"
            if not any(item.status == "failed" for item in latest):
                run.error_code = None
                run.error_message = None
            self._event(
                case.id,
                "LEGAL_RESEARCH_QUERY_EXECUTED",
                "法律检索已执行并保存标准化来源",
                {
                    "run_id": run.id,
                    "query_id": query.id,
                    "provider": self.client.provider_name,
                    "source_count": len(validated),
                    "request_hash": query.query_hash,
                    "sent_field_names": sorted(payload),
                    "operation_id": operation_id,
                },
            )
            # Ranking requires stable citation IDs. Existing drafts may already
            # contain persisted citations while the current MCP call appends new
            # records; flush before sorting so the collection never mixes ints
            # and None IDs.
            self.db.flush()
            try:
                self.rank_query_sources(case, query.id, operation_id=f"{operation_id}:rank")
            except LegalResearchError as ranking_error:
                query.ranking_status = "failed"
                self._event(
                    case.id,
                    "LEGAL_RESEARCH_SOURCE_RANKING_FAILED",
                    "法规来源 AI 排序失败，未生成替代推荐",
                    {
                        "run_id": run.id,
                        "query_id": query.id,
                        "error_code": ranking_error.code,
                        "operation_id": f"{operation_id}:rank",
                    },
                )
            self.db.flush()
            return query
        except LegalResearchError as error:
            # 只有这一条没成功：其余结果照常可审，这一条可以单独重跑。
            query.status = "failed"
            query.phase = "failed"
            run.status = "awaiting_review"
            run.phase = "awaiting_review"
            run.error_code = error.code
            run.error_message = str(error)[:500]
            self._event(
                case.id,
                "LEGAL_RESEARCH_QUERY_FAILED",
                "法律检索执行失败，未生成替代法条",
                {
                    "run_id": run.id,
                    "query_id": query.id,
                    "error_code": error.code,
                    "operation_id": operation_id,
                },
            )
            self.db.flush()
            raise

    def prepare_recommendation_draft(
        self,
        case: models.Case,
        *,
        reason: str,
        operation_id: str,
        force: bool = False,
    ) -> models.LegalResearchRun:
        """Prepare a review draft without recording any lawyer adoption decision.

        Query confirmation here is a technical validation boundary only. Support
        plans and citations remain pending until the lawyer submits the final
        recommendation draft.
        """
        replay = self._operation_resource(
            case.id, "LEGAL_RESEARCH_RECOMMENDATION_DRAFT_PREPARED", operation_id, "run_id"
        )
        if replay is not None:
            return self._require_run(case.id, replay)

        run = (
            self.db.query(models.LegalResearchRun)
            .filter(
                models.LegalResearchRun.case_id == case.id,
                models.LegalResearchRun.status.in_(
                    {"draft", "awaiting_review", "running", "completed"}
                ),
                models.LegalResearchRun.material_version == case.material_version,
                models.LegalResearchRun.fact_version == case.fact_version,
                models.LegalResearchRun.issue_version == case.issue_version,
            )
            .order_by(models.LegalResearchRun.generation_version.desc())
            .first()
        )
        if force or run is None or self.run_stale_reason(case, run):
            run = self.generate_queries(
                case,
                effective_at=None,
                reason=reason,
                operation_id=f"{operation_id}:generate",
            )

        queries = sorted(self._latest_queries(run.id).values(), key=lambda item: item.id)
        succeeded = 0
        failure: LegalResearchError | None = None
        for query in queries:
            if query.status == "draft":
                request = self._request_from_query(query)
                payload = guarded_payload(request)
                query.query_hash = canonical_hash(payload)
                query.status = "confirmed"
                query.phase = "pending"
                query.confirmed_at = utc_now()
                self._event(
                    case.id,
                    "LEGAL_RESEARCH_QUERY_AUTO_VALIDATED",
                    "系统已校验检索条件并准备执行",
                    {
                        "run_id": run.id,
                        "query_id": query.id,
                        "request_hash": query.query_hash,
                        "operation_id": f"{operation_id}:validate:{query.id}",
                    },
                )
            try:
                if query.status in {"confirmed", "failed"}:
                    self.run_query(case, query.id, operation_id=f"{operation_id}:run:{query.id}")
                elif query.status == "executed" and query.ranking_status not in {
                    "completed",
                    "deterministic",
                }:
                    self.rank_query_sources(
                        case, query.id, operation_id=f"{operation_id}:rank:{query.id}"
                    )
                else:
                    continue
                succeeded += 1
            except LegalResearchError as error:
                # 失败已经记在这一条上；其余照常检索，下次准备只补没成功的。
                failure = failure or error
        if failure and not succeeded:
            raise failure

        self._event(
            case.id,
            "LEGAL_RESEARCH_RECOMMENDATION_DRAFT_PREPARED",
            "法规检索和 AI 推荐草稿已准备，等待律师集中复核",
            {
                "run_id": run.id,
                "query_ids": [item.id for item in queries],
                "operation_id": operation_id,
                "reason": reason,
            },
        )
        self.db.flush()
        return run

    def confirm_recommendation_draft(
        self,
        case: models.Case,
        run_id: int,
        *,
        adopted_citation_ids: list[int],
        acknowledge_warning_citation_ids: list[int],
        reason: str,
        operation_id: str,
    ) -> tuple[models.LegalResearchRun, bool]:
        """Apply the lawyer's consolidated review and publish in one transaction."""
        run = self._require_run(case.id, run_id)
        self._assert_run_current(case, run)
        queries = list(self._latest_queries(run.id).values())
        citations = [citation for query in queries for citation in query.citations]
        available_ids = {citation.id for citation in citations}
        adopted_ids = {int(item) for item in adopted_citation_ids}
        warning_ids = {int(item) for item in acknowledge_warning_citation_ids}
        if adopted_ids - available_ids or warning_ids - adopted_ids:
            raise LegalResearchError(
                SOURCE_VALIDATION_FAILED,
                "推荐草稿包含不属于当前研究运行的来源，或警告确认范围无效。",
                status_code=422,
            )

        latest_plans: dict[int, models.LegalSupportPlan] = {}
        for plan in sorted(run.support_plans, key=lambda item: (item.version, item.id)):
            if plan.issue_id is not None and plan.review_status != "stale":
                latest_plans[plan.issue_id] = plan
        for plan in latest_plans.values():
            if plan.review_status == "pending":
                self.review_support_plan(
                    case,
                    plan.id,
                    support_requirement=None,
                    reason=None,
                    slots=None,
                    review_reason=reason,
                    reviewer="承办律师（集中确认）",
                    operation_id=f"{operation_id}:plan:{plan.id}",
                )

        for citation in citations:
            selection = "adopted" if citation.id in adopted_ids else "rejected"
            self.select_citation(
                case,
                citation.id,
                selection_status=selection,
                reason=reason if selection == "adopted" else "集中复核时未纳入正式研究版本。",
                selected_excerpt=citation.selected_excerpt,
                acknowledge_warning=citation.id in warning_ids,
                operation_id=f"{operation_id}:citation:{citation.id}:{selection}",
            )
        return self.publish_run(case, run.id, reason=reason, operation_id=f"{operation_id}:publish")

    def select_citation(
        self,
        case: models.Case,
        citation_id: int,
        *,
        selection_status: str,
        reason: str,
        selected_excerpt: str | None,
        acknowledge_warning: bool,
        operation_id: str,
    ) -> models.IssueLegalCitation:
        replay = self._operation_resource(
            case.id, "LEGAL_RESEARCH_CITATION_DECIDED", operation_id, "citation_id"
        )
        if replay is not None:
            return self._require_citation(case.id, replay)
        citation = self._require_citation(case.id, citation_id)
        source = citation.source
        if selection_status not in {"adopted", "rejected"}:
            raise LegalResearchError(
                SOURCE_VALIDATION_FAILED, "citation 只能采用或拒绝。", status_code=422
            )
        if selection_status == "adopted":
            if source.validation_status == "INVALID":
                raise LegalResearchError(
                    SOURCE_NOT_EFFECTIVE,
                    "校验为 INVALID 的来源不能采用。",
                    entity_type="source",
                    entity_ids=[source.id],
                )
            if source.validation_status in {"VALID_WITH_WARNING", "UNKNOWN"} and not (
                acknowledge_warning or citation.warning_acknowledged_at
            ):
                raise LegalResearchError(
                    SOURCE_VALIDATION_FAILED,
                    "该来源存在效力警告，必须先明确确认警告。",
                    entity_type="source",
                    entity_ids=[source.id],
                )
        if selected_excerpt and selected_excerpt not in (source.article_text or ""):
            raise LegalResearchError(
                SOURCE_VALIDATION_FAILED, "选取片段必须完整包含在法条正文中。", status_code=422
            )
        before = citation.selection_status
        excerpt_changed = (citation.selected_excerpt or "") != (selected_excerpt or "")
        citation.selection_status = selection_status
        citation.decision_reason = reason
        citation.selected_excerpt = selected_excerpt
        if acknowledge_warning:
            citation.warning_acknowledged_at = utc_now()
        citation.source_content_hash_snapshot = source.content_hash
        citation.validation_status_snapshot = source.validation_status
        run = citation.query.run
        if run.status == "published" and before != selection_status:
            self._stale_run(run, "citation_selection_changed")
        elif run.status == "published" and selection_status == "adopted" and excerpt_changed:
            self._stale_run(run, "citation_excerpt_changed")
        self._trace(
            case.id,
            run.work_unit_id,
            "采用法律来源" if selection_status == "adopted" else "拒绝法律来源",
            "法律来源引用",
            citation.id,
            before,
            selection_status,
            reason,
        )
        self._event(
            case.id,
            "LEGAL_RESEARCH_CITATION_DECIDED",
            "已记录法律来源采用决定",
            {
                "run_id": run.id,
                "citation_id": citation.id,
                "selection_status": selection_status,
                "operation_id": operation_id,
            },
        )
        self.db.flush()
        return citation

    def rank_query_sources(
        self,
        case: models.Case,
        query_id: int,
        *,
        operation_id: str,
    ) -> models.LegalSearchQuery:
        replay = self._operation_resource(
            case.id, "LEGAL_RESEARCH_SOURCES_RANKED", operation_id, "query_id"
        )
        if replay is not None:
            return self._require_query(case.id, replay)
        query = self._require_query(case.id, query_id)
        run = self._require_run(case.id, query.run_id)
        self._assert_run_current(case, run)
        if query.status != "executed" or not query.citations:
            raise LegalResearchError(
                SOURCE_RANKING_FAILED,
                "只有已执行且具有 MCP 返回来源的查询才能排序。",
                status_code=409,
                entity_type="query",
                entity_ids=[query.id],
            )

        facts = (
            self.db.query(models.CaseFact)
            .filter(
                models.CaseFact.case_id == case.id,
                models.CaseFact.fact_version == case.fact_version,
                models.CaseFact.material_version == case.material_version,
                models.CaseFact.status == "已确认",
            )
            .order_by(models.CaseFact.id)
            .all()
        )
        redacted_input = confirmed_redacted_material(self.db, case)
        safe_facts = redacted_facts_for_external_llm(
            self.db, case, facts, redacted_input=redacted_input
        )
        fact_items = [
            {"fact_id": item.id, "text": (item.human_fact or item.ai_fact).strip()[:500]}
            for item in safe_facts
            if (item.human_fact or item.ai_fact).strip()
        ]
        candidates = [
            {
                "citation_id": item.id,
                "title": item.source.title,
                "article_number": item.source.article_number,
                "document_type": item.source.document_type,
                "article_text": (item.source.article_text or "")[:1600],
                "provider_summary": (item.source.provider_summary or "")[:800],
                "validation_status": item.source.validation_status,
                "validation_messages": from_json(item.source.validation_messages_json, []),
            }
            for item in sorted(query.citations, key=lambda value: value.id)
        ]
        input_payload = {
            "case_id": case.id,
            "issue_id": query.issue_id,
            "query_id": query.id,
            "support_slot_id": query.support_slot_id,
            "support_slot": query.support_slot_title_snapshot,
            "support_question": query.support_slot.question
            if query.support_slot
            else query.issue_title_snapshot,
            "facts": fact_items,
            "citations": candidates,
        }
        input_digest = canonical_hash(input_payload)
        provider = self.intelligence_provider
        if provider is None:
            ordered = sorted(
                candidates,
                key=lambda item: (
                    {"VALID": 0, "VALID_WITH_WARNING": 1, "UNKNOWN": 2, "INVALID": 3}.get(
                        str(item["validation_status"]), 4
                    ),
                    int(item["citation_id"]),
                ),
            )
            recommendations = [
                {
                    "citation_id": int(item["citation_id"]),
                    "rank": index + 1,
                    "relevance": "unassessed",
                    "reasoning": "内置研究资料按效力状态和当前法律问题排列。",
                    "support_direction": "neutral",
                    "limitations": "正式引用前应核验现行规范原文、版本和适用时点。",
                    "related_fact_ids": [],
                }
                for index, item in enumerate(ordered)
            ]
            execution_mode = "deterministic"
            prompt_version = None
        else:
            try:
                recommendations = _generate_source_recommendations(
                    provider,
                    input_payload=input_payload,
                    candidates=candidates,
                    facts=fact_items,
                )
            except Exception as error:
                query.ranking_status = "failed"
                query.ranking_prompt_version = "legal-source-ranking.v1"
                query.ranking_input_digest = input_digest
                raise LegalResearchError(
                    SOURCE_RANKING_FAILED,
                    "法规来源 AI 排序失败，未生成替代推荐。",
                    status_code=502,
                    retryable=True,
                    entity_type="query",
                    entity_ids=[query.id],
                    details={"error_type": type(error).__name__},
                ) from error
            execution_mode = "llm"
            prompt_version = "legal-source-ranking.v1"

        ranking_version = (
            max((item.ai_recommendation_version or 0 for item in query.citations), default=0) + 1
        )
        output_digest = canonical_hash(recommendations)
        by_id = {item.id: item for item in query.citations}
        for recommendation in recommendations:
            citation = by_id[int(recommendation["citation_id"])]
            citation.ai_rank = int(recommendation["rank"])
            citation.ai_relevance = str(recommendation["relevance"])
            citation.ai_reasoning = str(recommendation["reasoning"])
            citation.ai_support_direction = str(recommendation["support_direction"])
            citation.ai_limitations = str(recommendation["limitations"])
            citation.ai_related_fact_ids_json = to_json(
                recommendation.get("related_fact_ids") or []
            )
            citation.ai_recommendation_version = ranking_version
            citation.ai_recommendation_digest = output_digest
        query.ranking_status = "completed" if execution_mode == "llm" else "deterministic"
        query.ranking_prompt_version = prompt_version
        query.ranking_input_digest = input_digest
        query.ranking_output_digest = output_digest
        self._event(
            case.id,
            "LEGAL_RESEARCH_SOURCES_RANKED",
            "已完成当前支撑槽位的法规来源排序",
            {
                "run_id": run.id,
                "query_id": query.id,
                "support_slot_id": query.support_slot_id,
                "recommendation_version": ranking_version,
                "execution_mode": execution_mode,
                "input_digest": input_digest,
                "output_digest": output_digest,
                "citation_ids": sorted(by_id),
                "operation_id": operation_id,
            },
        )
        self.db.flush()
        return query

    def acknowledge_warning(
        self, case: models.Case, citation_id: int, *, reason: str, operation_id: str
    ) -> models.IssueLegalCitation:
        replay = self._operation_resource(
            case.id, "LEGAL_RESEARCH_WARNING_ACKNOWLEDGED", operation_id, "citation_id"
        )
        if replay is not None:
            return self._require_citation(case.id, replay)
        citation = self._require_citation(case.id, citation_id)
        if citation.source.validation_status not in {"VALID_WITH_WARNING", "UNKNOWN"}:
            raise LegalResearchError(
                SOURCE_VALIDATION_FAILED, "该来源没有需要确认的效力警告。", status_code=422
            )
        citation.warning_acknowledged_at = utc_now()
        citation.decision_reason = reason
        self._trace(
            case.id,
            citation.query.run.work_unit_id,
            "确认效力警告",
            "法律来源引用",
            citation.id,
            citation.source.validation_status,
            "已人工确认警告",
            reason,
        )
        self._event(
            case.id,
            "LEGAL_RESEARCH_WARNING_ACKNOWLEDGED",
            "已人工确认法律来源效力警告",
            {
                "citation_id": citation.id,
                "operation_id": operation_id,
            },
        )
        self.db.flush()
        return citation

    def revalidate_source(
        self, case: models.Case, source_id: int, *, operation_id: str
    ) -> models.LegalSourceRecord:
        replay = self._operation_resource(
            case.id, "LEGAL_RESEARCH_SOURCE_REVALIDATED", operation_id, "source_id"
        )
        if replay is not None:
            return self._require_source(case.id, replay)
        source = self._require_source(case.id, source_id)
        citations = (
            self.db.query(models.IssueLegalCitation)
            .filter(
                models.IssueLegalCitation.case_id == case.id,
                models.IssueLegalCitation.source_record_id == source.id,
            )
            .all()
        )
        if not citations:
            raise LegalResearchError(
                SOURCE_VALIDATION_FAILED, "该来源尚未关联检索请求。", status_code=409
            )
        query = citations[0].query
        raw = self.client.get_law_version_status(
            source.provider_record_id,
            current_source=self._provider_source(source),
        )
        normalized = normalize_sources([raw])[0]
        validation = validate_source(normalized, self._request_from_query(query))
        content_changed = normalized.content_hash != source.content_hash
        result_source = source
        if content_changed:
            result_source = (
                self.db.query(models.LegalSourceRecord)
                .filter(
                    models.LegalSourceRecord.case_id == case.id,
                    models.LegalSourceRecord.source_identity_hash
                    == normalized.source_identity_hash,
                    models.LegalSourceRecord.content_hash == normalized.content_hash,
                )
                .first()
            )
            if not result_source:
                result_source = models.LegalSourceRecord(
                    case_id=case.id,
                    provider=normalized.provider,
                    provider_record_id=normalized.provider_record_id,
                    title=normalized.title,
                    document_type=normalized.document_type,
                    issuing_authority=normalized.issuing_authority,
                    jurisdiction=normalized.jurisdiction,
                    article_number=normalized.article_number,
                    article_text=normalized.article_text,
                    provider_summary=normalized.provider_summary,
                    promulgation_date=normalized.promulgation_date,
                    effective_date=normalized.effective_date,
                    expiry_date=normalized.expiry_date,
                    status=normalized.status,
                    version_label=normalized.version_label,
                    source_url=normalized.source_url,
                    retrieved_at=normalized.retrieved_at,
                    source_identity_hash=normalized.source_identity_hash,
                    content_hash=normalized.content_hash,
                    raw_response_reference=normalized.raw_response_reference,
                    validation_status=validation.status,
                    validation_messages_json=to_json(validation.messages),
                    validated_at=validation.validated_at,
                )
                self.db.add(result_source)
                self.db.flush()
        else:
            source.status = normalized.status
            source.validation_status = validation.status
            source.validation_messages_json = to_json(validation.messages)
            source.validated_at = validation.validated_at
        if content_changed or validation.status == "INVALID":
            for citation in citations:
                if citation.selection_status == "adopted":
                    self._stale_run(
                        citation.query.run,
                        "source_content_changed"
                        if content_changed
                        else "source_validation_invalid",
                    )
        self._event(
            case.id,
            "LEGAL_RESEARCH_SOURCE_REVALIDATED",
            "已重新校验法律来源版本和效力",
            {
                "source_id": result_source.id,
                "previous_source_id": source.id,
                "content_changed": content_changed,
                "validation_status": validation.status,
                "operation_id": operation_id,
            },
        )
        self.db.flush()
        return result_source

    def publish_run(
        self, case: models.Case, run_id: int, *, reason: str, operation_id: str
    ) -> tuple[models.LegalResearchRun, bool]:
        replay = self._operation_payload(case.id, RESEARCH_PUBLISHED_EVENT, operation_id)
        if replay:
            if int(replay.get("run_id", 0)) != run_id:
                raise LegalResearchError(
                    IDEMPOTENCY_CONFLICT, "operation_id 已用于其他法律研究版本。"
                )
            return self._require_run(case.id, run_id), True
        lock_case(self.db, case.id)
        run = self._require_run(case.id, run_id)
        self._assert_run_current(case, run)
        if run.status not in {"completed", "awaiting_review"}:
            raise LegalResearchError(
                RUN_STALE, "法律研究尚未完成全部检索。", entity_type="run", entity_ids=[run.id]
            )
        current_issue_ids = {
            issue.id
            for issue in self.db.query(models.CaseIssue)
            .filter(
                models.CaseIssue.case_id == case.id,
                models.CaseIssue.issue_version == case.issue_version,
                models.CaseIssue.fact_version == case.fact_version,
                models.CaseIssue.status.in_({"人工确认", "分析中", "已完成"}),
            )
            .all()
        }
        queries = self._latest_queries(run.id)
        queries_by_issue = self._latest_queries_by_issue(run.id)
        adopted: list[models.IssueLegalCitation] = []
        uncovered_slots: list[int] = []
        if run.support_plans:
            plans_by_issue: dict[int, models.LegalSupportPlan] = {}
            for plan in sorted(run.support_plans, key=lambda item: (item.version, item.id)):
                if plan.issue_id is not None and plan.review_status != "stale":
                    plans_by_issue[plan.issue_id] = plan
            missing_plans = current_issue_ids - set(plans_by_issue)
            if missing_plans:
                raise LegalResearchError(
                    SUPPORT_PLAN_NOT_CONFIRMED,
                    "部分正式争点没有当前法律支撑计划。",
                    entity_type="issue",
                    entity_ids=sorted(missing_plans),
                )
            for issue_id in sorted(current_issue_ids):
                plan = plans_by_issue[issue_id]
                if plan.review_status not in {"confirmed", "modified"}:
                    raise LegalResearchError(
                        SUPPORT_PLAN_NOT_CONFIRMED,
                        "部分法律支撑计划尚未由律师确认。",
                        entity_type="support_plan",
                        entity_ids=[plan.id],
                    )
                issue_queries = queries_by_issue.get(issue_id, [])
                by_slot = {
                    query.support_slot_id: query
                    for query in issue_queries
                    if query.support_slot_id is not None
                }
                missing_slot_ids: list[int] = []
                for slot in plan.slots:
                    if not slot.required or slot.waived:
                        continue
                    query = by_slot.get(slot.id)
                    if not query or query.status != "executed":
                        missing_slot_ids.append(slot.id)
                        continue
                    selected = [
                        item for item in query.citations if item.selection_status == "adopted"
                    ]
                    if not selected:
                        missing_slot_ids.append(slot.id)
                uncovered_slots.extend(missing_slot_ids)
        else:
            # Backward-compatible validation for research runs created before
            # support planning existed.
            missing = current_issue_ids - set(queries_by_issue)
            if missing:
                raise LegalResearchError(
                    NO_SELECTED_SOURCE,
                    "部分正式争点没有当前检索请求。",
                    entity_type="issue",
                    entity_ids=sorted(missing),
                )
            for issue_id in sorted(current_issue_ids):
                issue_queries = queries_by_issue[issue_id]
                if not all(query.status == "executed" for query in issue_queries):
                    raise LegalResearchError(
                        QUERY_NOT_CONFIRMED,
                        "部分争点尚未完成已确认查询。",
                        entity_type="query",
                        entity_ids=[query.id for query in issue_queries],
                    )

        for query in queries.values():
            for citation in [
                item for item in query.citations if item.selection_status == "adopted"
            ]:
                if citation.source.validation_status == "INVALID":
                    raise LegalResearchError(
                        SOURCE_NOT_EFFECTIVE,
                        "正式研究包含 INVALID 来源。",
                        entity_type="source",
                        entity_ids=[citation.source.id],
                    )
                if (
                    citation.source.validation_status in {"VALID_WITH_WARNING", "UNKNOWN"}
                    and not citation.warning_acknowledged_at
                ):
                    raise LegalResearchError(
                        SOURCE_VALIDATION_FAILED,
                        "正式研究包含尚未确认的效力警告。",
                        entity_type="citation",
                        entity_ids=[citation.id],
                    )
                if citation.source.content_hash != citation.source_content_hash_snapshot:
                    raise LegalResearchError(
                        RUN_STALE,
                        "来源正文 hash 已变化。",
                        entity_type="citation",
                        entity_ids=[citation.id],
                    )
                adopted.append(citation)
        if not adopted:
            raise LegalResearchError(
                NO_SELECTED_SOURCE,
                "至少需要采用一条有效来源，才能发布法律研究草稿。",
                entity_type="run",
                entity_ids=[run.id],
            )
        digest = research_digest(run, list(queries.values()), adopted)
        published_version = (
            int(
                self.db.query(func.max(models.LegalResearchRun.published_version))
                .filter(models.LegalResearchRun.case_id == case.id)
                .scalar()
                or 0
            )
            + 1
        )
        for previous in (
            self.db.query(models.LegalResearchRun)
            .filter(
                models.LegalResearchRun.case_id == case.id,
                models.LegalResearchRun.status == "published",
            )
            .all()
        ):
            self._stale_run(previous, "research_version_superseded")
        run.published_version = published_version
        run.query_set_digest = digest
        run.status = "published"
        run.phase = "completed"
        run.published_at = utc_now()
        if run.work_unit_id:
            unit = (
                self.db.query(models.WorkUnit)
                .filter(models.WorkUnit.id == run.work_unit_id)
                .first()
            )
            if unit:
                unit.status = "已完成"
                unit.version = published_version
                unit.output_json = to_json(
                    {
                        "legal_research_run_id": run.id,
                        "published_version": published_version,
                        "research_digest": digest,
                    }
                )
        self._event(
            case.id,
            RESEARCH_PUBLISHED_EVENT,
            f"法律研究版本已正式发布为 V{published_version}",
            {
                "run_id": run.id,
                "old_version": published_version - 1,
                "new_version": published_version,
                "published_version": published_version,
                "material_version": case.material_version,
                "fact_version": case.fact_version,
                "issue_version": case.issue_version,
                "research_digest": digest,
                "query_ids": sorted(query.id for query in queries.values()),
                "citation_ids": sorted(citation.id for citation in adopted),
                "uncovered_required_slot_ids": sorted(uncovered_slots),
                "partial_coverage": bool(uncovered_slots),
                "partial_coverage_note": "已发布法律研究中仍有必需法律支撑槽位未覆盖；律师可择期补充检索并发布新版本。",
                "reason": reason,
                "source": "legal_research_publish",
                "operation_id": operation_id,
            },
        )
        self.db.flush()
        return run, False

    def get_current_published_run(
        self, case: models.Case, *, required: bool = False
    ) -> models.LegalResearchRun | None:
        run = (
            self.db.query(models.LegalResearchRun)
            .filter(
                models.LegalResearchRun.case_id == case.id,
                models.LegalResearchRun.status == "published",
                models.LegalResearchRun.published_version.isnot(None),
            )
            .order_by(models.LegalResearchRun.published_version.desc())
            .first()
        )
        if not run:
            if required:
                raise LegalResearchError(NOT_PUBLISHED, "当前案件尚无正式发布的法律研究版本。")
            return None
        reason = self.run_stale_reason(case, run)
        if reason:
            if required:
                raise LegalResearchError(
                    RUN_STALE, "正式法律研究版本已失效。", details={"stale_reason": reason}
                )
            return None
        return run

    def analysis_context(
        self, case: models.Case, issue_id: int
    ) -> tuple[models.LegalResearchRun, list[LegalCitationContext]]:
        run = self.get_current_published_run(case, required=True)
        assert run is not None
        issue_queries = self._latest_queries_by_issue(run.id).get(issue_id, [])
        plan = next(
            (
                item
                for item in sorted(run.support_plans, key=lambda value: value.version, reverse=True)
                if item.issue_id == issue_id and item.review_status != "stale"
            ),
            None,
        )
        if not issue_queries and not (
            plan
            and plan.support_requirement == "not_required"
            and plan.review_status in {"confirmed", "modified"}
        ):
            raise LegalResearchError(
                CITATION_NOT_ADOPTED,
                "当前争点没有已执行的正式检索请求。",
                entity_type="issue",
                entity_ids=[issue_id],
            )
        contexts: list[LegalCitationContext] = []
        for query in issue_queries:
            if query.status != "executed":
                continue
            for citation in query.citations:
                if citation.selection_status != "adopted":
                    continue
                source = citation.source
                if source.validation_status == "INVALID" or not source.article_text:
                    raise LegalResearchError(
                        SOURCE_NOT_EFFECTIVE,
                        "已采用来源当前不可用于分析。",
                        entity_type="source",
                        entity_ids=[source.id],
                    )
                if (
                    source.validation_status in {"VALID_WITH_WARNING", "UNKNOWN"}
                    and not citation.warning_acknowledged_at
                ):
                    raise LegalResearchError(
                        SOURCE_VALIDATION_FAILED,
                        "已采用来源的效力警告尚未确认。",
                        entity_type="citation",
                        entity_ids=[citation.id],
                    )
                if source.content_hash != citation.source_content_hash_snapshot:
                    raise LegalResearchError(
                        RUN_STALE,
                        "已采用来源正文已变化。",
                        entity_type="citation",
                        entity_ids=[citation.id],
                    )
                contexts.append(
                    LegalCitationContext(
                        citation_id=citation.id,
                        query_id=query.id,
                        source_record_id=source.id,
                        support_slot_id=query.support_slot_id,
                        support_slot_title=query.support_slot_title_snapshot,
                        title=source.title,
                        article_number=source.article_number,
                        article_text=source.article_text,
                        version_label=source.version_label,
                        source_status=source.status,
                        validation_status=source.validation_status,
                        validation_messages=from_json(source.validation_messages_json, []),
                        provider=source.provider,
                        content_hash=source.content_hash,
                    )
                )
        required_slots = [
            slot for slot in (plan.slots if plan else []) if slot.required and not slot.waived
        ]
        if not contexts and required_slots:
            raise LegalResearchError(
                CITATION_NOT_ADOPTED,
                "当前争点没有 adopted citation。",
                entity_type="issue",
                entity_ids=[issue_id],
            )
        return run, contexts

    def run_stale_reason(
        self, case: models.Case, run: models.LegalResearchRun | None
    ) -> str | None:
        if not run:
            return None
        for field in ("material_version", "fact_version", "issue_version"):
            if getattr(run, field) != getattr(case, field):
                return f"{field}_changed"
        query = (
            self.db.query(models.LegalSearchQuery)
            .filter(models.LegalSearchQuery.run_id == run.id)
            .order_by(models.LegalSearchQuery.id)
            .first()
        )
        if query and query.case_type != case.case_type:
            return "case_type_changed"
        if any(item.issue_id is None for item in run.queries):
            return "published_issue_deleted"
        if run.status == "stale":
            return run.stale_reason or "run_marked_stale"
        run_issue_ids = {query.issue_id for query in run.queries if query.issue_id is not None}
        has_reasoning_issue = bool(
            run_issue_ids
            and self.db.query(models.CaseIssue.id)
            .filter(
                models.CaseIssue.case_id == case.id,
                models.CaseIssue.id.in_(run_issue_ids),
                models.CaseIssue.source == "legal_reasoning",
            )
            .first()
        )
        if has_reasoning_issue:
            try:
                _, current_input_hash = build_case_queries(
                    self.db,
                    case,
                    effective_at=run.effective_at,
                )
            except (LegalResearchError, RedactionInputRequiredError):
                return "legal_reasoning_context_changed"
            if current_input_hash != run.input_hash:
                return "legal_reasoning_context_changed"
        if run.status == "published":
            adopted = [
                citation
                for query in run.queries
                for citation in query.citations
                if citation.selection_status == "adopted"
            ]
            required_slots = [
                slot
                for plan in run.support_plans
                if plan.review_status != "stale"
                for slot in plan.slots
                if slot.required and not slot.waived
            ]
            if not adopted and required_slots:
                return "citation_selection_changed"
            if any(
                citation.source.content_hash != citation.source_content_hash_snapshot
                for citation in adopted
            ):
                return "source_content_changed"
            if any(citation.source.validation_status == "INVALID" for citation in adopted):
                return "source_validation_invalid"
            if (
                research_digest(run, list(self._latest_queries(run.id).values()), adopted)
                != run.query_set_digest
            ):
                return "research_digest_changed"
        return None

    def mark_stale(self, case_id: int, reason: str) -> None:
        for run in (
            self.db.query(models.LegalResearchRun)
            .filter(
                models.LegalResearchRun.case_id == case_id,
                models.LegalResearchRun.status.in_(
                    {"draft", "awaiting_review", "running", "completed", "published"}
                ),
            )
            .all()
        ):
            self._stale_run(run, reason)
        self.db.flush()

    def list_sources(
        self, case_id: int, *, offset: int = 0, limit: int = 100
    ) -> list[models.LegalSourceRecord]:
        return (
            self.db.query(models.LegalSourceRecord)
            .filter(models.LegalSourceRecord.case_id == case_id)
            .order_by(
                models.LegalSourceRecord.retrieved_at.desc(), models.LegalSourceRecord.id.desc()
            )
            .offset(offset)
            .limit(limit)
            .all()
        )

    def serialize_run(
        self, run: models.LegalResearchRun | None, *, include_children: bool = True
    ) -> dict[str, Any] | None:
        if not run:
            return None
        result = {
            "id": run.id,
            "case_id": run.case_id,
            "work_unit_id": run.work_unit_id,
            "generation_version": run.generation_version,
            "published_version": run.published_version,
            "status": run.status,
            "phase": run.phase,
            "material_version": run.material_version,
            "fact_version": run.fact_version,
            "issue_version": run.issue_version,
            "effective_at": run.effective_at,
            "input_hash": run.input_hash,
            "query_set_digest": run.query_set_digest,
            "stale_reason": run.stale_reason,
            "error_code": run.error_code,
            "error_message": run.error_message,
            "published_at": run.published_at,
            "created_at": run.created_at,
            "updated_at": run.updated_at,
        }
        if include_children:
            result["support_plans"] = [
                self.serialize_support_plan(plan)
                for plan in sorted(
                    run.support_plans, key=lambda item: (item.issue_id or 0, item.version, item.id)
                )
                if plan.review_status != "stale"
                or not any(
                    other.issue_id == plan.issue_id and other.version > plan.version
                    for other in run.support_plans
                )
            ]
            result["queries"] = [
                self.serialize_query(query)
                for query in sorted(
                    run.queries, key=lambda item: (item.issue_key, item.revision, item.id)
                )
            ]
        return result

    def serialize_support_plan(self, plan: models.LegalSupportPlan) -> dict[str, Any]:
        slots = [
            self.serialize_support_slot(item)
            for item in sorted(plan.slots, key=lambda value: (value.sort_order, value.id))
        ]
        required_slots = [item for item in slots if item["required"] and not item["waived"]]
        review_complete = plan.review_status in {"confirmed", "modified"}
        coverage_complete = review_complete and all(
            item["coverage_status"] == "covered" for item in required_slots
        )
        if plan.support_requirement == "not_required" and review_complete:
            coverage_complete = True
        covered_count = sum(item["coverage_status"] == "covered" for item in required_slots)
        return {
            "id": plan.id,
            "run_id": plan.run_id,
            "case_id": plan.case_id,
            "issue_id": plan.issue_id,
            "version": plan.version,
            "support_requirement": plan.support_requirement,
            "reason": plan.reason,
            "review_status": plan.review_status,
            "review_reason": plan.review_reason,
            "reviewed_by": plan.reviewed_by,
            "skill_name": plan.skill_name,
            "skill_version": plan.skill_version,
            "prompt_version": plan.prompt_version,
            "generation_mode": plan.generation_mode,
            "input_digest": plan.input_digest,
            "output_digest": plan.output_digest,
            "confirmed_at": plan.confirmed_at,
            "slots": slots,
            "coverage_complete": coverage_complete,
            "coverage_summary": (
                "律师已确认无需独立法规"
                if plan.support_requirement == "not_required" and review_complete
                else f"必需支撑 {covered_count}/{len(required_slots)}"
            ),
            "created_at": plan.created_at,
            "updated_at": plan.updated_at,
        }

    def serialize_support_slot(self, slot: models.LegalSupportSlot) -> dict[str, Any]:
        queries = [
            query
            for query in self._latest_queries(slot.plan.run_id).values()
            if query.support_slot_id == slot.id
        ]
        adopted = [
            citation
            for query in queries
            for citation in query.citations
            if citation.selection_status == "adopted"
            and citation.source.validation_status != "INVALID"
            and not (
                citation.source.validation_status in {"VALID_WITH_WARNING", "UNKNOWN"}
                and not citation.warning_acknowledged_at
            )
        ]
        if slot.waived:
            status = "waived"
        elif adopted:
            status = "covered"
        elif not queries:
            status = "missing_query"
        elif any(query.status == "failed" for query in queries):
            status = "query_failed"
        elif not all(query.status == "executed" for query in queries):
            status = "query_pending"
        else:
            status = "uncovered"
        return {
            "id": slot.id,
            "plan_id": slot.plan_id,
            "case_id": slot.case_id,
            "issue_id": slot.issue_id,
            "slot_key": slot.slot_key,
            "type": slot.slot_type,
            "title": slot.title,
            "question": slot.question,
            "required": slot.required,
            "suggested_terms": from_json(slot.suggested_terms_json, []),
            "rationale": slot.rationale,
            "waived": slot.waived,
            "waiver_reason": slot.waiver_reason,
            "sort_order": slot.sort_order,
            "coverage_status": status,
            "adopted_citation_count": len(adopted),
            "query_ids": [query.id for query in queries],
            "created_at": slot.created_at,
            "updated_at": slot.updated_at,
        }

    @staticmethod
    def _slot_payload(slot: models.LegalSupportSlot) -> dict[str, Any]:
        return {
            "slot_key": slot.slot_key,
            "type": slot.slot_type,
            "title": slot.title,
            "required": slot.required,
            "question": slot.question,
            "suggested_terms": from_json(slot.suggested_terms_json, []),
            "rationale": slot.rationale or "",
            "waived": slot.waived,
            "waiver_reason": slot.waiver_reason,
        }

    def serialize_query(self, query: models.LegalSearchQuery) -> dict[str, Any]:
        return {
            "id": query.id,
            "run_id": query.run_id,
            "case_id": query.case_id,
            "issue_id": query.issue_id,
            "issue_title_snapshot": query.issue_title_snapshot,
            "issue_version": query.issue_version,
            "revision": query.revision,
            "parent_query_id": query.parent_query_id,
            "support_slot_id": query.support_slot_id,
            "support_slot_key": query.support_slot_key_snapshot,
            "support_slot_title": query.support_slot_title_snapshot,
            **self._query_payload(query),
            "query_hash": query.query_hash,
            "status": query.status,
            "phase": query.phase,
            "ranking_status": query.ranking_status,
            "ranking_prompt_version": query.ranking_prompt_version,
            "ranking_input_digest": query.ranking_input_digest,
            "ranking_output_digest": query.ranking_output_digest,
            "confirmed_at": query.confirmed_at,
            "executed_at": query.executed_at,
            "created_at": query.created_at,
            "updated_at": query.updated_at,
            "citations": [
                self.serialize_citation(item)
                for item in sorted(query.citations, key=lambda item: item.id)
            ],
        }

    @staticmethod
    def serialize_source(source: models.LegalSourceRecord) -> dict[str, Any]:
        return {
            "id": source.id,
            "case_id": source.case_id,
            "provider": source.provider,
            "provider_record_id": source.provider_record_id,
            "title": source.title,
            "document_type": source.document_type,
            "issuing_authority": source.issuing_authority,
            "jurisdiction": source.jurisdiction,
            "article_number": source.article_number,
            "article_text": source.article_text,
            "provider_summary": source.provider_summary,
            "promulgation_date": source.promulgation_date,
            "effective_date": source.effective_date,
            "expiry_date": source.expiry_date,
            "status": source.status,
            "version_label": source.version_label,
            "source_url": source.source_url,
            "retrieved_at": source.retrieved_at,
            "source_identity_hash": source.source_identity_hash,
            "content_hash": source.content_hash,
            "raw_response_reference": source.raw_response_reference,
            "validation_status": source.validation_status,
            "validation_messages": from_json(source.validation_messages_json, []),
            "validated_at": source.validated_at,
            "created_at": source.created_at,
            "updated_at": source.updated_at,
        }

    @staticmethod
    def _provider_source(source: models.LegalSourceRecord) -> ProviderSource:
        article_text = (source.article_text or "").strip() or None
        provider_summary = (source.provider_summary or "").strip() or None
        return ProviderSource(
            provider=source.provider,
            provider_record_id=source.provider_record_id,
            title=source.title,
            document_type=source.document_type,
            issuing_authority=source.issuing_authority,
            jurisdiction=source.jurisdiction,
            article_number=source.article_number,
            article_text=article_text,
            provider_summary=provider_summary,
            promulgation_date=(
                source.promulgation_date.isoformat() if source.promulgation_date else None
            ),
            effective_date=(source.effective_date.isoformat() if source.effective_date else None),
            expiry_date=(source.expiry_date.isoformat() if source.expiry_date else None),
            status=source.status,
            version_label=source.version_label,
            source_url=source.source_url,
            raw_response_reference=source.raw_response_reference,
            content_kind="ARTICLE_TEXT" if article_text else "SUMMARY_ONLY",
        )

    def serialize_citation(self, citation: models.IssueLegalCitation) -> dict[str, Any]:
        return {
            "id": citation.id,
            "case_id": citation.case_id,
            "query_id": citation.query_id,
            "issue_id": citation.issue_id,
            "source_record_id": citation.source_record_id,
            "selection_status": citation.selection_status,
            "decision_reason": citation.decision_reason,
            "warning_acknowledged_at": citation.warning_acknowledged_at,
            "citation_label": citation.citation_label,
            "selected_excerpt": citation.selected_excerpt,
            "source_content_hash_snapshot": citation.source_content_hash_snapshot,
            "validation_status_snapshot": citation.validation_status_snapshot,
            "ai_rank": citation.ai_rank,
            "ai_relevance": citation.ai_relevance,
            "ai_reasoning": citation.ai_reasoning,
            "ai_support_direction": citation.ai_support_direction,
            "ai_limitations": citation.ai_limitations,
            "ai_related_fact_ids": from_json(citation.ai_related_fact_ids_json, []),
            "ai_recommendation_version": citation.ai_recommendation_version,
            "ai_recommendation_digest": citation.ai_recommendation_digest,
            "created_at": citation.created_at,
            "updated_at": citation.updated_at,
            "source": self.serialize_source(citation.source),
        }

    def _ensure_work_unit(self, case: models.Case) -> models.WorkUnit:
        unit = (
            self.db.query(models.WorkUnit)
            .filter(
                models.WorkUnit.case_id == case.id,
                models.WorkUnit.code == "legal_research",
            )
            .first()
        )
        if not unit:
            unit = models.WorkUnit(
                case_id=case.id,
                code="legal_research",
                title="法律研究",
                description="基于正式争点生成、校验并人工选择法律来源。",
                sequence=self.db.query(models.WorkUnit)
                .filter(models.WorkUnit.case_id == case.id)
                .count()
                + 1,
                status="待处理",
            )
            self.db.add(unit)
            self.db.flush()
        elif unit.status == "已失效":
            unit.status = "待处理"
        return unit

    def _assert_run_current(self, case: models.Case, run: models.LegalResearchRun) -> None:
        reason = self.run_stale_reason(case, run)
        if reason:
            raise LegalResearchError(
                RUN_STALE,
                "法律研究运行已失效。",
                entity_type="run",
                entity_ids=[run.id],
                details={"stale_reason": reason},
            )
        if run.status in {"stale", "cancelled"}:
            raise LegalResearchError(
                RUN_STALE, "法律研究运行不可继续使用。", entity_type="run", entity_ids=[run.id]
            )

    def _request_from_query(self, query: models.LegalSearchQuery) -> LegalSearchRequest:
        base_terms = from_json(query.base_terms_json, [])
        suggested = from_json(query.llm_suggested_terms_json, [])
        confirmed = from_json(query.confirmed_terms_json, [])
        terms = list(dict.fromkeys([*base_terms, *suggested, *confirmed]))[:12]
        return LegalSearchRequest(
            jurisdiction=query.jurisdiction,
            case_type=query.case_type,
            issue_title=query.issue_title_snapshot,
            abstract_facts=from_json(query.abstract_facts_json, []),
            legal_relationships=from_json(query.legal_relationships_json, []),
            key_dates=from_json(query.key_dates_json, []),
            necessary_amounts=from_json(query.necessary_amounts_json, []),
            confirmed_terms=terms,
            document_types=from_json(query.document_types_json, []),
            effective_at=query.effective_at,
        )

    def _apply_query_changes(self, query: models.LegalSearchQuery, changes: dict[str, Any]) -> None:
        mapping = {
            "jurisdiction": "jurisdiction",
            "case_type": "case_type",
            "issue_title": "issue_title_snapshot",
            "effective_at": "effective_at",
        }
        json_mapping = {
            "abstract_facts": "abstract_facts_json",
            "key_dates": "key_dates_json",
            "necessary_amounts": "necessary_amounts_json",
            "legal_relationships": "legal_relationships_json",
            "confirmed_terms": "confirmed_terms_json",
            "document_types": "document_types_json",
        }
        for key, field in mapping.items():
            if key in changes and changes[key] is not None:
                setattr(query, field, changes[key])
        for key, field in json_mapping.items():
            if key in changes and changes[key] is not None:
                setattr(query, field, to_json(changes[key]))
        self._request_from_query(query)

    def _query_payload(self, query: models.LegalSearchQuery) -> dict[str, Any]:
        return {
            "jurisdiction": query.jurisdiction,
            "case_type": query.case_type,
            "issue_title": query.issue_title_snapshot,
            "abstract_facts": from_json(query.abstract_facts_json, []),
            "key_dates": from_json(query.key_dates_json, []),
            "necessary_amounts": from_json(query.necessary_amounts_json, []),
            "legal_relationships": from_json(query.legal_relationships_json, []),
            "base_terms": from_json(query.base_terms_json, []),
            "llm_suggested_terms": from_json(query.llm_suggested_terms_json, []),
            "confirmed_terms": from_json(query.confirmed_terms_json, []),
            "document_types": from_json(query.document_types_json, []),
            "effective_at": query.effective_at,
        }

    def _latest_queries(self, run_id: int) -> dict[str, models.LegalSearchQuery]:
        result: dict[str, models.LegalSearchQuery] = {}
        queries = (
            self.db.query(models.LegalSearchQuery)
            .filter(
                models.LegalSearchQuery.run_id == run_id,
                models.LegalSearchQuery.issue_id.isnot(None),
            )
            .order_by(models.LegalSearchQuery.revision, models.LegalSearchQuery.id)
            .all()
        )
        for query in queries:
            key = query.issue_key
            if query.status != "stale" or key not in result:
                result[key] = query
        return result

    def _latest_queries_by_issue(self, run_id: int) -> dict[int, list[models.LegalSearchQuery]]:
        grouped: dict[int, list[models.LegalSearchQuery]] = {}
        for query in self._latest_queries(run_id).values():
            if query.issue_id is not None:
                grouped.setdefault(query.issue_id, []).append(query)
        for queries in grouped.values():
            queries.sort(
                key=lambda item: (item.support_slot_key_snapshot or item.issue_key, item.id)
            )
        return grouped

    def _stale_run(self, run: models.LegalResearchRun, reason: str) -> None:
        run.status = "stale"
        run.phase = "stale"
        run.stale_reason = reason
        for query in run.queries:
            if query.status not in {"cancelled", "failed"}:
                query.status = "stale"
                query.phase = "stale"
        if run.work_unit_id:
            unit = (
                self.db.query(models.WorkUnit)
                .filter(models.WorkUnit.id == run.work_unit_id)
                .first()
            )
            if unit:
                unit.status = "已失效"

    def _event(self, case_id: int, event_type: str, message: str, payload: dict[str, Any]) -> None:
        self.db.add(
            models.WorkflowEvent(
                case_id=case_id,
                event_type=event_type,
                message=message,
                payload_json=to_json(payload),
            )
        )

    def _trace(
        self,
        case_id: int,
        work_unit_id: int | None,
        action: str,
        object_type: str,
        object_id: int,
        ai: str,
        human: str,
        reason: str,
    ) -> None:
        self.db.add(
            models.DecisionTrace(
                case_id=case_id,
                work_unit_id=work_unit_id,
                action=action,
                object_type=object_type,
                object_id=object_id,
                ai_suggestion=ai or "无系统原始建议",
                human_revision=human or "未形成替代文本",
                revision_reason=reason,
                tags=join_tags(["法律研究", action]),
            )
        )

    def _operation_payload(
        self, case_id: int, event_type: str, operation_id: str
    ) -> dict[str, Any] | None:
        events = (
            self.db.query(models.WorkflowEvent)
            .filter(
                models.WorkflowEvent.case_id == case_id,
                models.WorkflowEvent.event_type == event_type,
            )
            .order_by(models.WorkflowEvent.id.desc())
            .all()
        )
        for event in events:
            payload = from_json(event.payload_json, {})
            if payload.get("operation_id") == operation_id:
                return payload
        return None

    def _operation_resource(
        self, case_id: int, event_type: str, operation_id: str, key: str
    ) -> int | None:
        payload = self._operation_payload(case_id, event_type, operation_id)
        return int(payload[key]) if payload and payload.get(key) is not None else None

    def _run(self, case_id: int, run_id: int) -> models.LegalResearchRun | None:
        return (
            self.db.query(models.LegalResearchRun)
            .filter(
                models.LegalResearchRun.case_id == case_id, models.LegalResearchRun.id == run_id
            )
            .first()
        )

    def _require_run(self, case_id: int, run_id: int) -> models.LegalResearchRun:
        run = self._run(case_id, run_id)
        if not run:
            raise LegalResearchError(
                "LEGAL_RESEARCH_RUN_NOT_FOUND", "未找到法律研究运行。", status_code=404
            )
        return run

    def _require_query(self, case_id: int, query_id: int) -> models.LegalSearchQuery:
        query = (
            self.db.query(models.LegalSearchQuery)
            .filter(
                models.LegalSearchQuery.case_id == case_id, models.LegalSearchQuery.id == query_id
            )
            .first()
        )
        if not query:
            raise LegalResearchError(
                "LEGAL_RESEARCH_QUERY_NOT_FOUND", "未找到法律检索请求。", status_code=404
            )
        return query

    def _require_support_plan(self, case_id: int, plan_id: int) -> models.LegalSupportPlan:
        plan = (
            self.db.query(models.LegalSupportPlan)
            .filter(
                models.LegalSupportPlan.case_id == case_id,
                models.LegalSupportPlan.id == plan_id,
            )
            .first()
        )
        if not plan:
            raise LegalResearchError(
                "LEGAL_RESEARCH_SUPPORT_PLAN_NOT_FOUND", "未找到法律支撑计划。", status_code=404
            )
        return plan

    def _require_source(self, case_id: int, source_id: int) -> models.LegalSourceRecord:
        source = (
            self.db.query(models.LegalSourceRecord)
            .filter(
                models.LegalSourceRecord.case_id == case_id,
                models.LegalSourceRecord.id == source_id,
            )
            .first()
        )
        if not source:
            raise LegalResearchError(
                "LEGAL_RESEARCH_SOURCE_NOT_FOUND", "未找到法律来源。", status_code=404
            )
        return source

    def _require_citation(self, case_id: int, citation_id: int) -> models.IssueLegalCitation:
        citation = (
            self.db.query(models.IssueLegalCitation)
            .filter(
                models.IssueLegalCitation.case_id == case_id,
                models.IssueLegalCitation.id == citation_id,
            )
            .first()
        )
        if not citation:
            raise LegalResearchError(
                "LEGAL_RESEARCH_CITATION_NOT_FOUND", "未找到法律来源引用。", status_code=404
            )
        return citation


def research_digest(
    run: models.LegalResearchRun,
    queries: list[models.LegalSearchQuery],
    citations: list[models.IssueLegalCitation],
) -> str:
    payload = {
        "run_id": run.id,
        "input_hash": run.input_hash,
        "versions": {
            "material_version": run.material_version,
            "fact_version": run.fact_version,
            "issue_version": run.issue_version,
        },
        "support_plans": [
            {
                "id": plan.id,
                "issue_id": plan.issue_id,
                "version": plan.version,
                "requirement": plan.support_requirement,
                "output_digest": plan.output_digest,
                "review_status": plan.review_status,
                "slots": [
                    {
                        "id": slot.id,
                        "key": slot.slot_key,
                        "required": slot.required,
                        "waived": slot.waived,
                    }
                    for slot in sorted(plan.slots, key=lambda value: (value.sort_order, value.id))
                ],
            }
            for plan in sorted(
                run.support_plans, key=lambda value: (value.issue_id or 0, value.version, value.id)
            )
            if plan.review_status != "stale"
        ],
        "queries": [
            {
                "id": item.id,
                "issue_id": item.issue_id,
                "support_slot_id": item.support_slot_id,
                "query_hash": item.query_hash,
                "ranking_digest": item.ranking_output_digest,
            }
            for item in sorted(queries, key=lambda value: value.id)
        ],
        "citations": [
            {
                "id": item.id,
                "source_id": item.source_record_id,
                "content_hash": item.source.content_hash,
                # Leave the historical digest unchanged when the entire article is cited.
                **({"selected_excerpt": item.selected_excerpt} if item.selected_excerpt else {}),
                "validation_status": item.source.validation_status,
                "warning_acknowledged": bool(item.warning_acknowledged_at),
            }
            for item in sorted(citations, key=lambda value: value.id)
        ],
    }
    return canonical_hash(payload)


def _source_ranking_schema(candidate_count: int) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "recommendations": {
                "type": "array",
                "minItems": candidate_count,
                "maxItems": candidate_count,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "citation_id": {"type": "integer"},
                        "rank": {"type": "integer"},
                        "relevance": {
                            "type": "string",
                            "enum": ["direct", "indirect", "background", "not_relevant"],
                        },
                        "reasoning": {"type": "string"},
                        "support_direction": {
                            "type": "string",
                            "enum": ["supports_claim", "opposes_claim", "neutral", "mixed"],
                        },
                        "limitations": {"type": "string"},
                        "related_fact_ids": {"type": "array", "items": {"type": "integer"}},
                    },
                    "required": [
                        "citation_id",
                        "rank",
                        "relevance",
                        "reasoning",
                        "support_direction",
                        "limitations",
                        "related_fact_ids",
                    ],
                },
            },
        },
        "required": ["recommendations"],
    }


def _validate_source_recommendations(
    recommendations: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    facts: list[dict[str, Any]],
) -> None:
    candidate_ids = {int(item["citation_id"]) for item in candidates}
    result_ids = {int(item.get("citation_id", 0)) for item in recommendations}
    if result_ids != candidate_ids or len(recommendations) != len(candidate_ids):
        raise ValueError("ranking output must contain every current-query citation exactly once")
    ranks = [int(item.get("rank", 0)) for item in recommendations]
    if sorted(ranks) != list(range(1, len(candidate_ids) + 1)):
        raise ValueError("ranking output ranks must be a complete 1..N sequence")
    fact_ids = {int(item["fact_id"]) for item in facts}
    validation_by_id = {int(item["citation_id"]): item["validation_status"] for item in candidates}
    for item in recommendations:
        citation_id = int(item["citation_id"])
        if any(int(value) not in fact_ids for value in item.get("related_fact_ids") or []):
            raise ValueError("ranking output references a fact outside the supplied context")
        if validation_by_id[citation_id] == "INVALID" and item.get("relevance") != "not_relevant":
            raise ValueError("INVALID source must be ranked not_relevant")
        if not str(item.get("reasoning") or "").strip():
            raise ValueError("ranking reasoning is required")


def _generate_source_recommendations(
    provider: Any,
    *,
    input_payload: dict[str, Any],
    candidates: list[dict[str, Any]],
    facts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Generate a complete candidate-scoped ranking with one repair attempt.

    The repair call receives only validation feedback and the same immutable
    MCP candidate set. It cannot add a source, change source text or become a
    deterministic fallback. Both calls remain visible in AIExecutionLog.
    """

    schema = _source_ranking_schema(len(candidates))
    system_message = (
        "你是法规相关性排序助手。你只能对输入中当前 query 的 citation_id 排序和解释，"
        "不得生成、补充、改写任何法规名称、条号或正文，不得跨争点引用。"
        "必须逐一返回全部 citation_id。INVALID 来源只能标记 not_relevant。"
    )
    user_message = "请根据支撑问题和已确认事实排序以下 MCP 返回来源：\n" + json.dumps(
        input_payload,
        ensure_ascii=False,
    )
    validation_feedback = ""
    last_error: Exception | None = None
    for attempt in range(2):
        messages = [
            {"role": "system", "content": system_message},
            {"role": "user", "content": user_message},
        ]
        if validation_feedback:
            messages.append(
                {
                    "role": "system",
                    "content": (
                        "上次输出未通过结构校验。请只修复 JSON 结构和候选覆盖，仍不得增加或改写来源。"
                        f"校验问题：{validation_feedback}\n"
                        f"本次必须逐一输出 citation_id：{[item['citation_id'] for item in candidates]}。"
                        f"related_fact_ids 只能使用：{[item['fact_id'] for item in facts]}；"
                        "没有关联事实时请输出空数组。"
                    ),
                }
            )
        try:
            content, _meta = provider.generate(
                messages=messages,
                task_type="legal_source_recommendation",
                json_schema=schema,
                prompt_version="legal-source-ranking.v1",
                skill_name="Legal Research Recommendation Skill",
            )
            payload = json.loads(content)
            recommendations = list(payload.get("recommendations") or [])
            _validate_source_recommendations(recommendations, candidates, facts)
            return recommendations
        except Exception as error:
            last_error = error
            validation_feedback = f"{type(error).__name__}: {str(error)[:240]}"
            if attempt == 1:
                break
    assert last_error is not None
    raise last_error


def analysis_research_is_stale(db: Session, output: models.AIOutput, case: models.Case) -> bool:
    snapshot = from_json(output.input_snapshot_json, {})
    run_id = snapshot.get("legal_research_run_id")
    if not run_id:
        return True
    service = LegalResearchService(db)
    run = (
        db.query(models.LegalResearchRun)
        .filter(
            models.LegalResearchRun.id == run_id,
            models.LegalResearchRun.case_id == case.id,
        )
        .first()
    )
    if not run or service.run_stale_reason(case, run):
        return True
    if run.status != "published" or run.published_version != snapshot.get(
        "legal_research_published_version"
    ):
        return True
    if run.query_set_digest != snapshot.get("legal_research_digest"):
        return True
    citation_ids = {int(value) for value in snapshot.get("citation_ids", [])}
    citations = (
        db.query(models.IssueLegalCitation)
        .filter(
            models.IssueLegalCitation.case_id == case.id,
            models.IssueLegalCitation.id.in_(citation_ids),
        )
        .all()
        if citation_ids
        else []
    )
    if {item.id for item in citations} != citation_ids:
        return True
    source_hashes = {
        str(key): value for key, value in snapshot.get("source_content_hashes", {}).items()
    }
    return any(
        item.selection_status != "adopted"
        or item.source.validation_status == "INVALID"
        or item.source.content_hash != source_hashes.get(str(item.source_record_id))
        for item in citations
    )
