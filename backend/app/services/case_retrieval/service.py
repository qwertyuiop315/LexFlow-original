from __future__ import annotations

import json
import os
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from ... import models
from ...clock import utc_now
from ...utils import from_json, to_json
from ..legal_research.service import LegalResearchService
from ..llm.gateway import LLMGateway
from ..versioning.common import lock_case
from .client import CaseRetrievalClient
from .errors import (
    IDEMPOTENCY_CONFLICT,
    INVALID_PROVIDER_RESULT,
    NO_ADOPTED_CASE,
    NO_RESULTS,
    PRIVACY_BOUNDARY_VIOLATION,
    PROVIDER_CONFIGURATION_ERROR,
    PROVIDER_FAILED,
    QUERY_INVALID,
    QUERY_NOT_CONFIRMED,
    RETRIEVAL_INPUT_NOT_READY,
    RETRIEVAL_STALE,
    CaseRetrievalError,
)
from .normalizer import normalize_records
from .privacy import guarded_payload
from .providers.factory import create_case_retrieval_provider
from .providers.fake import FakeCaseRetrievalProvider
from .query_builder import build_case_retrieval_input, canonical_hash
from .schemas import CaseSearchRequest
from .validator import validate_record


def _allow_fake_case_retrieval() -> bool:
    """Keep deterministic cases for isolated tests, never for production research."""
    value = os.getenv("CASE_RETRIEVAL_ALLOW_FAKE", "true").strip().lower()
    return value in {"1", "true", "yes", "on"}


class CaseRetrievalService:
    def __init__(self, db: Session, client: CaseRetrievalClient | None = None) -> None:
        self.db = db
        self._client = client or create_case_retrieval_provider()

    @property
    def client(self) -> CaseRetrievalClient:
        return self._client

    def generate_queries(
        self, case: models.Case, *, reason: str, operation_id: str, max_results: int = 10
    ) -> models.CaseRetrievalRun:
        replay = self._operation_resource(
            case.id, "CASE_RETRIEVAL_QUERIES_GENERATED", operation_id, "run_id"
        )
        if replay:
            return self._require_run(case.id, replay)
        lock_case(self.db, case.id)
        issues = self._current_issues(case)
        if not issues:
            raise CaseRetrievalError(
                RETRIEVAL_INPUT_NOT_READY, "没有当前正式争点。", status_code=409
            )
        built = [
            build_case_retrieval_input(self.db, case, issue, max_results=max_results)
            for issue in issues
        ]
        generation = (
            int(
                self.db.query(func.max(models.CaseRetrievalRun.generation_version))
                .filter_by(case_id=case.id)
                .scalar()
                or 0
            )
            + 1
        )
        self._stale_active_runs(case.id, "new_generation_created")
        work_unit = self._ensure_work_unit(case)
        run = models.CaseRetrievalRun(
            case_id=case.id,
            work_unit_id=work_unit.id,
            generation_version=generation,
            status="draft",
            phase="awaiting_review",
            material_version=case.material_version,
            fact_version=case.fact_version,
            issue_version=case.issue_version,
            redaction_digest=canonical_hash([item.redaction_references for item in built]),
            redaction_references_json=to_json([item.redaction_references for item in built]),
            legal_research_run_id=built[0].legal_research_run_id,
            legal_research_published_version=built[0].legal_research_published_version,
            legal_research_digest=built[0].legal_research_digest,
            input_hash=canonical_hash([item.model_dump(mode="json") for item in built]),
        )
        self.db.add(run)
        self.db.flush()
        for item, issue in zip(built, issues, strict=False):
            request = item.request
            self.db.add(
                models.CaseSearchQuery(
                    run_id=run.id,
                    case_id=case.id,
                    issue_id=issue.id,
                    revision=1,
                    jurisdiction=request.jurisdiction,
                    case_type=request.case_type,
                    cause_of_action=request.cause_of_action,
                    abstract_facts_json=to_json(request.abstract_facts),
                    legal_relationships_json=to_json(request.legal_relationships),
                    procedural_posture=request.procedural_posture,
                    court_levels_json=to_json(request.court_levels),
                    date_range_json=to_json(request.date_range),
                    legal_anchor_citation_ids_json=to_json(request.legal_anchor_citation_ids),
                    base_terms_json=to_json(request.base_terms),
                    ai_suggested_terms_json=to_json(request.ai_suggested_terms),
                    confirmed_terms_json=to_json(request.confirmed_terms),
                    query_hash=canonical_hash(request.model_dump(mode="json")),
                    status="draft",
                    result_status="pending",
                )
            )
        work_unit.status = "待人工复核"
        work_unit.input_json = to_json(
            {"case_retrieval_run_id": run.id, "legal_research_run_id": run.legal_research_run_id}
        )
        self._event(
            case.id,
            "CASE_RETRIEVAL_QUERIES_GENERATED",
            "已生成争点级类案检索请求，等待人工确认",
            {"run_id": run.id, "query_count": len(issues), "operation_id": operation_id},
        )
        self.db.flush()
        return run

    def revise_query(
        self,
        case: models.Case,
        query_id: int,
        *,
        changes: dict[str, Any],
        reason: str,
        operation_id: str,
    ) -> models.CaseSearchQuery:
        replay = self._operation_resource(
            case.id, "CASE_RETRIEVAL_QUERY_REVISED", operation_id, "query_id"
        )
        if replay:
            return self._require_query(case.id, replay)
        query = self._require_query(case.id, query_id)
        run = self._require_run(case.id, query.run_id)
        self._assert_run_current(case, run)
        target = query
        if query.status in {"confirmed", "executed"}:
            query.status = "stale"
            target = models.CaseSearchQuery(
                run_id=query.run_id,
                case_id=query.case_id,
                issue_id=query.issue_id,
                revision=query.revision + 1,
                parent_query_id=query.id,
                jurisdiction=query.jurisdiction,
                case_type=query.case_type,
                cause_of_action=query.cause_of_action,
                abstract_facts_json=query.abstract_facts_json,
                legal_relationships_json=query.legal_relationships_json,
                procedural_posture=query.procedural_posture,
                court_levels_json=query.court_levels_json,
                date_range_json=query.date_range_json,
                legal_anchor_citation_ids_json=query.legal_anchor_citation_ids_json,
                base_terms_json=query.base_terms_json,
                ai_suggested_terms_json=query.ai_suggested_terms_json,
                confirmed_terms_json=query.confirmed_terms_json,
                query_hash=query.query_hash,
                status="draft",
                result_status="pending",
            )
            self.db.add(target)
            self.db.flush()
        for field, value in changes.items():
            if field in {"raw_facts", "raw_text", "document_text"}:
                raise CaseRetrievalError(
                    PRIVACY_BOUNDARY_VIOLATION, "不能修改或提交原文字段。", status_code=422
                )
            column = {
                "abstract_facts": "abstract_facts_json",
                "legal_relationships": "legal_relationships_json",
                "court_levels": "court_levels_json",
                "date_range": "date_range_json",
                "legal_anchor_citation_ids": "legal_anchor_citation_ids_json",
                "base_terms": "base_terms_json",
                "ai_suggested_terms": "ai_suggested_terms_json",
                "confirmed_terms": "confirmed_terms_json",
            }.get(field, field)
            if hasattr(target, column):
                setattr(target, column, to_json(value) if column.endswith("_json") else value)
        request = self._request_from_query(target)
        guarded_payload(request)
        target.query_hash = canonical_hash(request.model_dump(mode="json"))
        target.status = "draft"
        target.result_status = "pending"
        run.status = "draft"
        run.phase = "awaiting_review"
        self._event(
            case.id,
            "CASE_RETRIEVAL_QUERY_REVISED",
            "已创建类案检索请求修订版本",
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
    ) -> models.CaseSearchQuery:
        replay = self._operation_resource(
            case.id, "CASE_RETRIEVAL_QUERY_CONFIRMED", operation_id, "query_id"
        )
        if replay:
            return self._require_query(case.id, replay)
        query = self._require_query(case.id, query_id)
        run = self._require_run(case.id, query.run_id)
        self._assert_run_current(case, run)
        if query.status not in {"draft", "confirmed"}:
            raise CaseRetrievalError(
                QUERY_INVALID, "该检索请求不能在当前状态确认。", status_code=409
            )
        request = self._request_from_query(query)
        guarded_payload(request)
        query.query_hash = canonical_hash(request.model_dump(mode="json"))
        query.status = "confirmed"
        run.status = "draft"
        self._event(
            case.id,
            "CASE_RETRIEVAL_QUERY_CONFIRMED",
            "类案检索请求已人工确认",
            {"run_id": run.id, "query_id": query.id, "operation_id": operation_id},
        )
        self.db.flush()
        return query

    def run_query(
        self, case: models.Case, query_id: int, *, operation_id: str
    ) -> models.CaseSearchQuery:
        replay = self._operation_resource(
            case.id, "CASE_RETRIEVAL_QUERY_EXECUTED", operation_id, "query_id"
        )
        if replay:
            return self._require_query(case.id, replay)
        query = self._require_query(case.id, query_id)
        run = self._require_run(case.id, query.run_id)
        self._assert_run_current(case, run)
        if query.status != "confirmed":
            raise CaseRetrievalError(
                QUERY_NOT_CONFIRMED, "类案检索请求尚未人工确认。", status_code=409
            )
        request = self._request_from_query(query)
        payload = guarded_payload(request)
        if canonical_hash(request.model_dump(mode="json")) != query.query_hash:
            raise CaseRetrievalError(
                RETRIEVAL_STALE, "类案检索请求内容已经变化，请重新确认。", status_code=409
            )
        try:
            raw = self.client.search_cases(request)
            if not raw:
                query.status = "executed"
                query.result_status = "no_results"
                query.result_count = 0
                query.no_results_confirmed_at = None
                self.db.flush()
                return query
            normalized = normalize_records(raw)
            for item in normalized:
                validation_status, messages = validate_record(item)
                source = (
                    self.db.query(models.JudicialCaseRecord)
                    .filter_by(
                        case_id=case.id,
                        source_identity_hash=item.source_identity_hash,
                        content_hash=item.content_hash,
                    )
                    .first()
                )
                if not source:
                    source = models.JudicialCaseRecord(
                        case_id=case.id,
                        provider=item.provider,
                        provider_record_id=item.provider_record_id,
                        case_name=item.case_name,
                        case_number=item.case_number,
                        court_name=item.court_name,
                        court_level=item.court_level,
                        jurisdiction=item.jurisdiction,
                        document_type=item.document_type,
                        cause_of_action=item.cause_of_action,
                        procedure=item.procedure,
                        judgment_date=item.judgment_date,
                        outcome=item.outcome,
                        provider_summary=item.provider_summary,
                        source_excerpt=item.source_excerpt,
                        content_kind=item.content_kind,
                        source_url=item.source_url,
                        validation_status=validation_status,
                        validation_messages_json=to_json(messages),
                        source_identity_hash=item.source_identity_hash,
                        content_hash=item.content_hash,
                        retrieved_at=utc_now(),
                    )
                    self.db.add(source)
                    self.db.flush()
                if (
                    not self.db.query(models.IssueCaseCitation)
                    .filter_by(query_id=query.id, source_record_id=source.id)
                    .first()
                ):
                    query.citations.append(
                        models.IssueCaseCitation(
                            case_id=case.id,
                            issue_id=query.issue_id,
                            source_record_id=source.id,
                            provider_rank=len(query.citations) + 1,
                        )
                    )
            query.status = "executed"
            query.result_status = "results_available"
            query.result_count = len(normalized)
            run.status = "completed"
            run.phase = "completed"
            self._event(
                case.id,
                "CASE_RETRIEVAL_QUERY_EXECUTED",
                "类案检索已执行并保存标准化案例",
                {
                    "run_id": run.id,
                    "query_id": query.id,
                    "provider": self.client.provider_name,
                    "result_count": len(normalized),
                    "request_hash": canonical_hash(payload),
                    "sent_field_names": sorted(payload),
                    "operation_id": operation_id,
                },
            )
            self.db.flush()
            return query
        except CaseRetrievalError:
            query.status = "failed"
            query.result_status = "failed"
            run.status = "failed"
            run.phase = "failed"
            raise
        except Exception as error:
            query.status = "failed"
            query.result_status = "failed"
            run.status = "failed"
            run.phase = "failed"
            raise CaseRetrievalError(
                PROVIDER_FAILED, "类案 Provider 执行失败。", status_code=502
            ) from error

    def rank_query_cases(
        self, case: models.Case, query_id: int, *, operation_id: str
    ) -> models.CaseSearchQuery:
        """Compare only cases returned by one confirmed query; never create a case."""
        replay = self._operation_resource(
            case.id, "CASE_RETRIEVAL_RESULTS_RANKED", operation_id, "query_id"
        )
        if replay:
            return self._require_query(case.id, replay)
        query = self._require_query(case.id, query_id)
        run = self._require_run(case.id, query.run_id)
        self._assert_run_current(case, run)
        if query.status != "executed" or not query.citations:
            raise CaseRetrievalError(
                QUERY_INVALID, "只有当前已执行且有结果的类案查询才能进行因素匹配。", status_code=409
            )

        citations = sorted(
            query.citations, key=lambda item: (item.provider_rank or 10_000, item.id)
        )
        candidates = [
            {
                "citation_id": citation.id,
                "case_name": citation.source.case_name or "",
                "case_number": citation.source.case_number or "",
                "court": citation.source.court_name or "",
                "cause_of_action": citation.source.cause_of_action or "",
                "summary": (
                    citation.source.provider_summary or citation.source.source_excerpt or ""
                )[:1200],
                "validation_status": citation.source.validation_status,
            }
            for citation in citations
        ]
        input_payload = {
            "case_id": case.id,
            "issue_id": query.issue_id,
            "query_id": query.id,
            "issue": query.cause_of_action,
            "abstract_facts": from_json(query.abstract_facts_json, []),
            "legal_relationships": from_json(query.legal_relationships_json, []),
            "candidates": candidates,
        }
        input_digest = canonical_hash(input_payload)

        if isinstance(self.client, FakeCaseRetrievalProvider):
            recommendations = [
                {
                    "citation_id": item["citation_id"],
                    "rank": index + 1,
                    "similar_facts": [],
                    "differences": [],
                    "deciding_reason": "内置类案资料按当前争点和来源顺序整理。",
                    "usable_points": "可用于因素比较与律师复核，正式引用前需回查原文。",
                    "risks": ["正式引用前需核验裁判文书原文", "需核验内容完整性与裁判时点"],
                    "support_value": "unassessed",
                }
                for index, item in enumerate(candidates)
            ]
            ranking_version = "deterministic-demo-order.v1"
            execution_mode = "deterministic"
        else:
            schema = {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "recommendations": {
                        "type": "array",
                        "minItems": len(candidates),
                        "maxItems": len(candidates),
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                "citation_id": {"type": "integer"},
                                "rank": {
                                    "type": "integer",
                                    "minimum": 1,
                                    "maximum": len(candidates),
                                },
                                "similar_facts": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "maxItems": 8,
                                },
                                "differences": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "maxItems": 8,
                                },
                                "deciding_reason": {"type": "string"},
                                "usable_points": {"type": "string"},
                                "risks": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "maxItems": 8,
                                },
                                "support_value": {
                                    "type": "string",
                                    "enum": [
                                        "supporting",
                                        "adverse",
                                        "distinguished",
                                        "neutral",
                                        "mixed",
                                        "unassessed",
                                    ],
                                },
                            },
                            "required": [
                                "citation_id",
                                "rank",
                                "similar_facts",
                                "differences",
                                "deciding_reason",
                                "usable_points",
                                "risks",
                                "support_value",
                            ],
                        },
                    },
                },
                "required": ["recommendations"],
            }
            try:
                recommendations = _generate_case_recommendations(
                    LLMGateway(db=self.db),
                    input_payload=input_payload,
                    schema=schema,
                    candidate_ids={int(item["citation_id"]) for item in candidates},
                )
            except Exception as error:
                raise CaseRetrievalError(
                    PROVIDER_FAILED, "类案因素 AI 排序失败，未生成替代推荐。", status_code=502
                ) from error
            ranking_version = "case-factor-ranking.v1"
            execution_mode = "llm"

        candidate_ids = {int(item["citation_id"]) for item in candidates}
        result_ids = [int(item.get("citation_id", 0)) for item in recommendations]
        ranks = [int(item.get("rank", 0)) for item in recommendations]
        if (
            set(result_ids) != candidate_ids
            or len(result_ids) != len(candidate_ids)
            or sorted(ranks) != list(range(1, len(candidates) + 1))
        ):
            raise CaseRetrievalError(
                INVALID_PROVIDER_RESULT, "类案排序输出包含缺失、重复或跨查询来源。", status_code=502
            )

        recommendation_by_id = {int(item["citation_id"]): item for item in recommendations}
        for citation in citations:
            recommendation = recommendation_by_id[citation.id]
            citation.provider_rank = int(recommendation["rank"])
            citation.ranking_model_version = ranking_version
            citation.ranking_features_json = to_json(
                {
                    "similar_facts": recommendation.get("similar_facts") or [],
                    "differences": recommendation.get("differences") or [],
                    "deciding_reason": recommendation.get("deciding_reason") or "",
                    "usable_points": recommendation.get("usable_points") or "",
                    "risks": recommendation.get("risks") or [],
                    "support_value": recommendation.get("support_value") or "unassessed",
                    "execution_mode": execution_mode,
                }
            )
            citation.ranking_digest = canonical_hash(
                {"input_digest": input_digest, "recommendation": recommendation}
            )
        self._event(
            case.id,
            "CASE_RETRIEVAL_RESULTS_RANKED",
            "候选类案已按当前争点完成因素匹配",
            {
                "run_id": run.id,
                "query_id": query.id,
                "citation_ids": sorted(candidate_ids),
                "ranking_version": ranking_version,
                "execution_mode": execution_mode,
                "input_digest": input_digest,
                "operation_id": operation_id,
            },
        )
        self.db.flush()
        return query

    def prepare_recommendation_draft(
        self,
        case: models.Case,
        *,
        reason: str,
        operation_id: str,
        max_results: int = 10,
        force: bool = False,
    ) -> models.CaseRetrievalRun:
        """Run query generation, MCP retrieval and factor ranking as one draft step."""
        replay = self._operation_resource(
            case.id, "CASE_RETRIEVAL_RECOMMENDATION_DRAFT_PREPARED", operation_id, "run_id"
        )
        if replay:
            return self._require_run(case.id, replay)
        run = (
            self.db.query(models.CaseRetrievalRun)
            .filter(
                models.CaseRetrievalRun.case_id == case.id,
                models.CaseRetrievalRun.status.in_(
                    {"draft", "awaiting_review", "running", "completed"}
                ),
                models.CaseRetrievalRun.material_version == case.material_version,
                models.CaseRetrievalRun.fact_version == case.fact_version,
                models.CaseRetrievalRun.issue_version == case.issue_version,
            )
            .order_by(models.CaseRetrievalRun.generation_version.desc())
            .first()
        )
        if force or run is None or self.run_stale_reason(case, run):
            run = self.generate_queries(
                case,
                reason=reason,
                operation_id=f"{operation_id}:generate",
                max_results=max_results,
            )

        queries = sorted(self._latest_queries(run.id).values(), key=lambda item: item.id)
        for query in queries:
            if query.status == "draft":
                request = self._request_from_query(query)
                guarded_payload(request)
                query.query_hash = canonical_hash(request.model_dump(mode="json"))
                query.status = "confirmed"
                self._event(
                    case.id,
                    "CASE_RETRIEVAL_QUERY_AUTO_VALIDATED",
                    "系统已校验类案检索条件并准备执行",
                    {
                        "run_id": run.id,
                        "query_id": query.id,
                        "request_hash": query.query_hash,
                        "operation_id": f"{operation_id}:validate:{query.id}",
                    },
                )
            if query.status == "confirmed":
                self.run_query(case, query.id, operation_id=f"{operation_id}:run:{query.id}")
            if (
                query.status == "executed"
                and query.citations
                and not all(item.ranking_model_version for item in query.citations)
            ):
                self.rank_query_cases(
                    case, query.id, operation_id=f"{operation_id}:rank:{query.id}"
                )

        if queries and all(item.status == "executed" for item in queries):
            run.status = "completed"
            run.phase = "completed"
        self._event(
            case.id,
            "CASE_RETRIEVAL_RECOMMENDATION_DRAFT_PREPARED",
            "类案检索和 AI 因素推荐草稿已准备，等待律师集中复核",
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
        legal_treatments: dict[int, str],
        reason: str,
        operation_id: str,
    ) -> tuple[models.CaseRetrievalRun, bool]:
        """Apply one consolidated lawyer review and publish the case-research version."""
        run = self._require_run(case.id, run_id)
        self._assert_run_current(case, run)
        queries = list(self._latest_queries(run.id).values())
        citations = [citation for query in queries for citation in query.citations]
        available_ids = {citation.id for citation in citations}
        adopted_ids = {int(item) for item in adopted_citation_ids}
        if adopted_ids - available_ids or set(legal_treatments) - available_ids:
            raise CaseRetrievalError(
                QUERY_INVALID, "推荐草稿包含不属于当前类案研究运行的来源。", status_code=422
            )

        for query in queries:
            if query.result_status == "no_results" and query.no_results_confirmed_at is None:
                self.confirm_no_results(
                    case,
                    query.id,
                    reason=reason,
                    operation_id=f"{operation_id}:no-results:{query.id}",
                )
            for citation in query.citations:
                selection = "adopted" if citation.id in adopted_ids else "rejected"
                ranking = from_json(citation.ranking_features_json, {})
                treatment = legal_treatments.get(citation.id) or str(
                    ranking.get("support_value") or "unknown"
                )
                if treatment not in {
                    "supporting",
                    "adverse",
                    "distinguished",
                    "neutral",
                    "mixed",
                    "unknown",
                }:
                    treatment = "unknown"
                self.decide_citation(
                    case,
                    citation.id,
                    selection_status=selection,
                    legal_treatment=treatment,
                    reason=reason
                    if selection == "adopted"
                    else "集中复核时未纳入正式类案研究版本。",
                    similarity_notes=None,
                    difference_notes=None,
                    applicability_limits=None,
                    operation_id=f"{operation_id}:citation:{citation.id}:{selection}",
                )
        return self.publish_run(case, run.id, reason=reason, operation_id=f"{operation_id}:publish")

    def decide_citation(
        self,
        case: models.Case,
        citation_id: int,
        *,
        selection_status: str,
        legal_treatment: str,
        reason: str,
        selected_excerpt: str | None = None,
        similarity_notes: str | None = None,
        difference_notes: str | None = None,
        applicability_limits: str | None = None,
        operation_id: str,
    ) -> models.IssueCaseCitation:
        replay = self._operation_resource(
            case.id, "CASE_RETRIEVAL_CITATION_DECIDED", operation_id, "citation_id"
        )
        if replay:
            return self._require_citation(case.id, replay)
        citation = self._require_citation(case.id, citation_id)
        if selection_status not in {"pending", "adopted", "rejected"} or legal_treatment not in {
            "supporting",
            "adverse",
            "distinguished",
            "neutral",
            "mixed",
            "unknown",
        }:
            raise CaseRetrievalError(QUERY_INVALID, "类案引用决定字段无效。", status_code=422)
        source = citation.source
        if selection_status == "adopted" and source.validation_status == "INVALID":
            raise CaseRetrievalError(
                INVALID_PROVIDER_RESULT, "INVALID 类案不能 adopted。", status_code=409
            )
        citation.selection_status = selection_status
        citation.legal_treatment = legal_treatment
        citation.decision_reason = reason
        citation.selected_excerpt = selected_excerpt
        citation.similarity_notes = similarity_notes
        citation.difference_notes = difference_notes
        citation.applicability_limits = applicability_limits
        self._event(
            case.id,
            "CASE_RETRIEVAL_CITATION_DECIDED",
            "已记录类案人工审核决定",
            {
                "run_id": citation.query.run_id,
                "citation_id": citation.id,
                "selection_status": selection_status,
                "legal_treatment": legal_treatment,
                "operation_id": operation_id,
            },
        )
        self.db.flush()
        return citation

    def confirm_no_results(
        self, case: models.Case, query_id: int, *, reason: str, operation_id: str
    ) -> models.CaseSearchQuery:
        query = self._require_query(case.id, query_id)
        if query.result_status != "no_results" or query.status != "executed":
            raise CaseRetrievalError(
                NO_RESULTS, "只有已执行且确认为无结果的请求才能确认。", status_code=409
            )
        query.no_results_confirmed_at = utc_now()
        self._event(
            case.id,
            "CASE_RETRIEVAL_NO_RESULTS_CONFIRMED",
            "已人工确认当前争点无类案结果",
            {"query_id": query.id, "reason": reason, "operation_id": operation_id},
        )
        self.db.flush()
        return query

    def publish_run(
        self, case: models.Case, run_id: int, *, reason: str, operation_id: str
    ) -> tuple[models.CaseRetrievalRun, bool]:
        replay = self._operation_payload(case.id, "CASE_RETRIEVAL_VERSION_PUBLISHED", operation_id)
        if replay:
            if int(replay.get("run_id", 0)) != run_id:
                raise CaseRetrievalError(
                    IDEMPOTENCY_CONFLICT, "operation_id 已用于其他类案检索版本。"
                )
            return self._require_run(case.id, run_id), True
        run = self._require_run(case.id, run_id)
        self._assert_run_current(case, run)
        if run.status not in {"draft", "completed"}:
            raise CaseRetrievalError(RETRIEVAL_STALE, "类案检索运行不可发布。", status_code=409)
        queries = self._latest_queries(run.id)
        issue_ids = {issue.id for issue in self._current_issues(case)}
        if issue_ids - set(queries):
            raise CaseRetrievalError(
                NO_ADOPTED_CASE, "部分正式争点没有当前类案查询。", status_code=409
            )
        adopted_exists = False
        uncovered_issue_ids: list[int] = []
        fake_sources: list[int] = []
        for issue_id in sorted(issue_ids):
            query = queries[issue_id]
            if query.status != "executed":
                raise CaseRetrievalError(
                    QUERY_NOT_CONFIRMED, "部分类案查询尚未执行。", status_code=409
                )
            if query.result_status == "no_results":
                if not query.no_results_confirmed_at:
                    raise CaseRetrievalError(
                        NO_RESULTS, "无结果查询必须人工确认。", status_code=409
                    )
            elif any(c.selection_status == "adopted" for c in query.citations):
                adopted_exists = True
                fake_sources.extend(
                    citation.id
                    for citation in query.citations
                    if citation.selection_status == "adopted"
                    and citation.source.provider == FakeCaseRetrievalProvider.provider_name
                )
            else:
                uncovered_issue_ids.append(issue_id)
        if not adopted_exists:
            raise CaseRetrievalError(
                NO_ADOPTED_CASE,
                "至少需要采用或确认一条类案，才能发布类案研究草稿。",
                status_code=409,
            )
        if fake_sources and not _allow_fake_case_retrieval():
            raise CaseRetrievalError(
                PROVIDER_CONFIGURATION_ERROR,
                "当前环境禁止将演示类案发布为正式版本。请配置可用的北大法宝类案 MCP 授权后重新检索。",
                status_code=503,
                details={"citation_ids": fake_sources, "required_provider": "PKULAW_CASE_MCP"},
            )
        version = (
            int(
                self.db.query(func.max(models.CaseRetrievalRun.published_version))
                .filter_by(case_id=case.id)
                .scalar()
                or 0
            )
            + 1
        )
        for previous in (
            self.db.query(models.CaseRetrievalRun)
            .filter_by(case_id=case.id, status="published")
            .all()
        ):
            self._stale_run(previous, "retrieval_version_superseded")
        digest = canonical_hash(
            {"run_id": run.id, "queries": [self._query_payload(item) for item in queries.values()]}
        )
        run.published_version = version
        run.retrieval_digest = digest
        run.status = "published"
        run.phase = "completed"
        run.published_at = utc_now()
        self._event(
            case.id,
            "CASE_RETRIEVAL_VERSION_PUBLISHED",
            f"类案检索版本已正式发布为 V{version}",
            {
                "run_id": run.id,
                "published_version": version,
                "retrieval_digest": digest,
                "uncovered_issue_ids": uncovered_issue_ids,
                "partial_coverage": bool(uncovered_issue_ids),
                "partial_coverage_note": "已发布类案研究中有争点未采用类案；律师可择期补充检索并发布新版本。",
                "operation_id": operation_id,
                "reason": reason,
            },
        )
        self.db.flush()
        return run, False

    def run_stale_reason(
        self, case: models.Case, run: models.CaseRetrievalRun | None
    ) -> str | None:
        if not run:
            return None
        if run.status == "stale":
            return run.stale_reason or "run_marked_stale"
        if run.material_version != case.material_version:
            return "material_version_changed"
        if run.fact_version != case.fact_version:
            return "fact_version_changed"
        if run.issue_version != case.issue_version:
            return "issue_version_changed"
        current = (
            self.db.query(models.LegalResearchRun)
            .filter_by(case_id=case.id, status="published")
            .order_by(models.LegalResearchRun.published_version.desc())
            .first()
        )
        if (
            not current
            or LegalResearchService(self.db).run_stale_reason(case, current)
            or current.id != run.legal_research_run_id
            or current.published_version != run.legal_research_published_version
            or current.query_set_digest != run.legal_research_digest
        ):
            return "legal_research_lineage_changed"
        return None

    def get_workspace(self, case: models.Case) -> dict[str, Any]:
        runs = (
            self.db.query(models.CaseRetrievalRun)
            .filter_by(case_id=case.id)
            .order_by(models.CaseRetrievalRun.generation_version.desc())
            .all()
        )
        for run in runs:
            reason = self.run_stale_reason(case, run)
            if reason and run.status not in {"stale", "published"}:
                self._stale_run(run, reason)
        active_run = runs[0] if runs else None
        published_run = next((run for run in runs if run.status == "published"), None)
        serialized_active = self.serialize_run(active_run) if active_run else None
        active_queries = self._latest_queries(active_run.id).values() if active_run else []
        active_citations = [citation for query in active_queries for citation in query.citations]
        stale_reason = self.run_stale_reason(case, active_run) if active_run else None
        return {
            "case_id": case.id,
            "runs": [self.serialize_run(run) for run in runs],
            "active_run": serialized_active,
            "current_published_run": self.serialize_run(published_run) if published_run else None,
            "queries": [
                self.serialize_query(query)
                for query in self._latest_queries(active_run.id).values()
            ]
            if active_run
            else [],
            "candidates": [self.serialize_source(citation.source) for citation in active_citations],
            "citation_decisions": [
                self.serialize_citation(citation) for citation in active_citations
            ],
            "published": bool(active_run and active_run.status == "published"),
            "stale": stale_reason is not None,
            "stale_reason": stale_reason,
        }

    def comparison_context(self, case: models.Case) -> list[dict[str, Any]]:
        """Return only human-adopted cases from the current published run.

        This is the narrow handoff for the future comparison/analysis stage. It
        deliberately excludes pending and rejected citations and does not
        generate or rewrite any case content.
        """
        run = (
            self.db.query(models.CaseRetrievalRun)
            .filter(
                models.CaseRetrievalRun.case_id == case.id,
                models.CaseRetrievalRun.status == "published",
                models.CaseRetrievalRun.published_version.isnot(None),
            )
            .order_by(models.CaseRetrievalRun.published_version.desc())
            .first()
        )
        if not run:
            return []
        reason = self.run_stale_reason(case, run)
        if reason:
            return []
        citations = (
            self.db.query(models.IssueCaseCitation)
            .join(models.CaseSearchQuery)
            .filter(
                models.CaseSearchQuery.run_id == run.id,
                models.IssueCaseCitation.case_id == case.id,
                models.IssueCaseCitation.selection_status == "adopted",
            )
            .order_by(models.IssueCaseCitation.issue_id, models.IssueCaseCitation.provider_rank)
            .all()
        )
        return [
            {
                "citation_id": citation.id,
                "issue_id": citation.issue_id,
                "query_id": citation.query_id,
                "source_record_id": citation.source_record_id,
                "legal_treatment": citation.legal_treatment,
                "decision_reason": citation.decision_reason,
                "selected_excerpt": citation.selected_excerpt,
                "similarity_notes": citation.similarity_notes,
                "difference_notes": citation.difference_notes,
                "applicability_limits": citation.applicability_limits,
                "source": {
                    "retrieval_run_id": run.id,
                    "retrieval_version": run.published_version,
                    "retrieval_digest": run.retrieval_digest,
                    "provider": citation.source.provider,
                    "provider_record_id": citation.source.provider_record_id,
                    "case_name": citation.source.case_name,
                    "case_number": citation.source.case_number,
                    "court_name": citation.source.court_name,
                    "court_level": citation.source.court_level,
                    "judgment_date": citation.source.judgment_date.isoformat()
                    if citation.source.judgment_date
                    else None,
                    "outcome": citation.source.outcome,
                    "source_excerpt": citation.source.source_excerpt,
                    "content_hash": citation.source.content_hash,
                    "validation_status": citation.source.validation_status,
                },
            }
            for citation in citations
        ]

    def _current_issues(self, case: models.Case) -> list[models.CaseIssue]:
        return (
            self.db.query(models.CaseIssue)
            .filter(
                models.CaseIssue.case_id == case.id,
                models.CaseIssue.fact_version == case.fact_version,
                models.CaseIssue.issue_version == case.issue_version,
                models.CaseIssue.status.in_({"人工确认", "分析中", "已完成"}),
            )
            .order_by(models.CaseIssue.id)
            .all()
        )

    def _ensure_work_unit(self, case: models.Case) -> models.WorkUnit:
        unit = (
            self.db.query(models.WorkUnit).filter_by(case_id=case.id, code="case_retrieval").first()
        )
        if unit:
            return unit
        unit = models.WorkUnit(
            case_id=case.id,
            code="case_retrieval",
            title="类案检索",
            sequence=4,
            status="待处理",
            version=1,
        )
        self.db.add(unit)
        self.db.flush()
        return unit

    def _assert_run_current(self, case: models.Case, run: models.CaseRetrievalRun) -> None:
        reason = self.run_stale_reason(case, run)
        if reason:
            self._stale_run(run, reason)
            raise CaseRetrievalError(
                RETRIEVAL_STALE,
                "类案检索运行已失效。",
                status_code=409,
                details={"stale_reason": reason},
            )

    def _stale_active_runs(self, case_id: int, reason: str) -> None:
        for run in (
            self.db.query(models.CaseRetrievalRun)
            .filter(
                models.CaseRetrievalRun.case_id == case_id,
                models.CaseRetrievalRun.status.in_({"draft", "completed", "published"}),
            )
            .all()
        ):
            self._stale_run(run, reason)

    def _stale_run(self, run: models.CaseRetrievalRun, reason: str) -> None:
        run.status = "stale"
        run.phase = "stale"
        run.stale_reason = reason
        for query in run.queries:
            if query.status not in {"failed", "cancelled"}:
                query.status = "stale"

    def _latest_queries(self, run_id: int) -> dict[int, models.CaseSearchQuery]:
        result: dict[int, models.CaseSearchQuery] = {}
        queries = (
            self.db.query(models.CaseSearchQuery)
            .filter_by(run_id=run_id)
            .order_by(models.CaseSearchQuery.revision, models.CaseSearchQuery.id)
            .all()
        )
        for query in queries:
            if query.status != "stale" or query.issue_id not in result:
                result[query.issue_id] = query
        return result

    def _query_payload(self, query: models.CaseSearchQuery) -> dict[str, Any]:
        return {
            "query_id": query.id,
            "issue_id": query.issue_id,
            "revision": query.revision,
            "query_hash": query.query_hash,
            "status": query.status,
            "result_status": query.result_status,
        }

    def _request_from_query(self, query: models.CaseSearchQuery) -> CaseSearchRequest:
        return CaseSearchRequest(
            jurisdiction=query.jurisdiction,
            case_type=query.case_type,
            cause_of_action=query.cause_of_action,
            abstract_facts=from_json(query.abstract_facts_json, []),
            legal_relationships=from_json(query.legal_relationships_json, []),
            procedural_posture=query.procedural_posture,
            court_levels=from_json(query.court_levels_json, []),
            date_range=from_json(query.date_range_json, {}),
            legal_anchor_citation_ids=from_json(query.legal_anchor_citation_ids_json, []),
            base_terms=from_json(query.base_terms_json, []),
            ai_suggested_terms=from_json(query.ai_suggested_terms_json, []),
            confirmed_terms=from_json(query.confirmed_terms_json, []),
        )

    def serialize_source(self, source: models.JudicialCaseRecord) -> dict[str, Any]:
        return {
            "id": source.id,
            "case_id": source.case_id,
            "provider": source.provider,
            "provider_record_id": source.provider_record_id,
            "case_name": source.case_name,
            "case_number": source.case_number,
            "court_name": source.court_name,
            "court_level": source.court_level,
            "jurisdiction": source.jurisdiction,
            "document_type": source.document_type,
            "cause_of_action": source.cause_of_action,
            "procedure": source.procedure,
            "judgment_date": source.judgment_date,
            "outcome": source.outcome,
            "provider_summary": source.provider_summary,
            "source_excerpt": source.source_excerpt,
            "content_kind": source.content_kind,
            "source_url": source.source_url,
            "validation_status": source.validation_status,
            "validation_messages": from_json(source.validation_messages_json, []),
            "source_identity_hash": source.source_identity_hash,
            "content_hash": source.content_hash,
            "created_at": source.created_at,
            "updated_at": source.updated_at,
            "retrieved_at": source.retrieved_at,
        }

    def serialize_citation(self, citation: models.IssueCaseCitation) -> dict[str, Any]:
        return {
            "id": citation.id,
            "case_id": citation.case_id,
            "query_id": citation.query_id,
            "issue_id": citation.issue_id,
            "source_record_id": citation.source_record_id,
            "provider_rank": citation.provider_rank,
            "ranking_model_version": citation.ranking_model_version,
            "ranking_features": from_json(citation.ranking_features_json, {}),
            "ranking_digest": citation.ranking_digest,
            "selection_status": citation.selection_status,
            "legal_treatment": citation.legal_treatment,
            "decision_reason": citation.decision_reason,
            "selected_excerpt": citation.selected_excerpt,
            "similarity_notes": citation.similarity_notes,
            "difference_notes": citation.difference_notes,
            "applicability_limits": citation.applicability_limits,
            "created_at": citation.created_at,
            "updated_at": citation.updated_at,
            "source": self.serialize_source(citation.source),
        }

    def serialize_query(self, query: models.CaseSearchQuery) -> dict[str, Any]:
        return {
            "id": query.id,
            "run_id": query.run_id,
            "case_id": query.case_id,
            "issue_id": query.issue_id,
            "revision": query.revision,
            "parent_query_id": query.parent_query_id,
            "jurisdiction": query.jurisdiction,
            "case_type": query.case_type,
            "cause_of_action": query.cause_of_action,
            "abstract_facts": from_json(query.abstract_facts_json, []),
            "legal_relationships": from_json(query.legal_relationships_json, []),
            "procedural_posture": query.procedural_posture,
            "court_levels": from_json(query.court_levels_json, []),
            "date_range": from_json(query.date_range_json, {}),
            "legal_anchor_citation_ids": from_json(query.legal_anchor_citation_ids_json, []),
            "base_terms": from_json(query.base_terms_json, []),
            "ai_suggested_terms": from_json(query.ai_suggested_terms_json, []),
            "confirmed_terms": from_json(query.confirmed_terms_json, []),
            "query_hash": query.query_hash,
            "status": query.status,
            "result_status": query.result_status,
            "result_count": query.result_count,
            "no_results_confirmed_at": query.no_results_confirmed_at,
            "created_at": query.created_at,
            "updated_at": query.updated_at,
            "citations": [self.serialize_citation(citation) for citation in query.citations],
        }

    def serialize_run(self, run: models.CaseRetrievalRun) -> dict[str, Any]:
        return {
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
            "redaction_digest": run.redaction_digest,
            "redaction_references": from_json(run.redaction_references_json, []),
            "legal_research_run_id": run.legal_research_run_id,
            "legal_research_published_version": run.legal_research_published_version,
            "legal_research_digest": run.legal_research_digest,
            "input_hash": run.input_hash,
            "query_set_digest": run.query_set_digest,
            "retrieval_digest": run.retrieval_digest,
            "stale_reason": self.run_stale_reason(run.case, run),
            "error_code": run.error_code,
            "error_message": run.error_message,
            "created_at": run.created_at,
            "updated_at": run.updated_at,
            "published_at": run.published_at,
            "queries": [
                self.serialize_query(query) for query in self._latest_queries(run.id).values()
            ],
        }

    def _require_run(self, case_id: int, run_id: int) -> models.CaseRetrievalRun:
        run = self.db.query(models.CaseRetrievalRun).filter_by(id=run_id, case_id=case_id).first()
        if not run:
            raise CaseRetrievalError(
                RETRIEVAL_INPUT_NOT_READY, "类案检索运行不存在。", status_code=404
            )
        return run

    def _require_query(self, case_id: int, query_id: int) -> models.CaseSearchQuery:
        query = (
            self.db.query(models.CaseSearchQuery).filter_by(id=query_id, case_id=case_id).first()
        )
        if not query:
            raise CaseRetrievalError(
                RETRIEVAL_INPUT_NOT_READY, "类案检索请求不存在。", status_code=404
            )
        return query

    def _require_citation(self, case_id: int, citation_id: int) -> models.IssueCaseCitation:
        citation = (
            self.db.query(models.IssueCaseCitation)
            .filter_by(id=citation_id, case_id=case_id)
            .first()
        )
        if not citation:
            raise CaseRetrievalError(RETRIEVAL_INPUT_NOT_READY, "类案引用不存在。", status_code=404)
        return citation

    def _operation_resource(
        self, case_id: int, event_type: str, operation_id: str, key: str
    ) -> int | None:
        payload = self._operation_payload(case_id, event_type, operation_id)
        if not payload:
            return None
        return int(payload[key]) if key in payload else None

    def _operation_payload(
        self, case_id: int, event_type: str, operation_id: str
    ) -> dict[str, Any] | None:
        for event in (
            self.db.query(models.WorkflowEvent)
            .filter_by(case_id=case_id, event_type=event_type)
            .order_by(models.WorkflowEvent.id.desc())
            .all()
        ):
            payload = from_json(event.payload_json, {})
            if payload.get("operation_id") == operation_id:
                return payload
        return None

    def _event(self, case_id: int, event_type: str, message: str, payload: dict[str, Any]) -> None:
        self.db.add(
            models.WorkflowEvent(
                case_id=case_id,
                event_type=event_type,
                message=message,
                payload_json=to_json(payload),
            )
        )


def _generate_case_recommendations(
    gateway: LLMGateway,
    *,
    input_payload: dict[str, Any],
    schema: dict[str, Any],
    candidate_ids: set[int],
) -> list[dict[str, Any]]:
    """Return a complete, candidate-scoped case ranking with one repair attempt."""

    system_message = (
        "你是类案因素比较助手。只能分析输入中本 query 的 citation_id，不得创造案例、案号、裁判理由或事实。"
        "未在候选摘要中出现的信息必须标记为未知。逐一返回全部候选案例。"
    )
    feedback = ""
    last_error: Exception | None = None
    for attempt in range(2):
        messages = [
            {"role": "system", "content": system_message},
            {
                "role": "user",
                "content": "请围绕当前争点比较候选案例：\n"
                + json.dumps(input_payload, ensure_ascii=False),
            },
        ]
        if feedback:
            messages.append(
                {
                    "role": "system",
                    "content": (
                        f"上次输出未通过结构校验，只修复候选覆盖和 JSON 结构，不得添加案例。校验问题：{feedback}\n"
                        f"本次必须逐一输出 citation_id：{sorted(candidate_ids)}。"
                    ),
                }
            )
        try:
            content, _meta = gateway.generate(
                messages=messages,
                task_type="case_retrieval_recommendation",
                json_schema=schema,
                prompt_version="case-factor-ranking.v1",
                skill_name="Case Comparison Skill",
            )
            recommendations = list(json.loads(content).get("recommendations") or [])
            result_ids = [int(item.get("citation_id", 0)) for item in recommendations]
            ranks = [int(item.get("rank", 0)) for item in recommendations]
            if set(result_ids) != candidate_ids or len(result_ids) != len(candidate_ids):
                raise ValueError(
                    "ranking output must contain every current-query case exactly once"
                )
            if sorted(ranks) != list(range(1, len(candidate_ids) + 1)):
                raise ValueError("ranking output ranks must be a complete 1..N sequence")
            return recommendations
        except Exception as error:
            last_error = error
            feedback = f"{type(error).__name__}: {str(error)[:240]}"
            if attempt == 1:
                break
    assert last_error is not None
    raise last_error
