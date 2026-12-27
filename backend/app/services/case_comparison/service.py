from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from ... import models
from ...clock import utc_now
from ...utils import from_json, to_json
from ..case_retrieval.service import CaseRetrievalService
from ..llm.gateway import LLMGateway
from .errors import (
    COMPARISON_IDEMPOTENCY_CONFLICT,
    COMPARISON_INPUT_NOT_READY,
    COMPARISON_STALE,
    COMPARISON_VALIDATION_FAILED,
    CaseComparisonError,
)
from .prompts import DISCLAIMER, comparison_instructions
from .validator import validate_comparison


class CaseComparisonService:
    def __init__(
        self,
        db: Session,
        *,
        ai_generator: Callable[[list[dict[str, Any]]], dict[str, Any]] | None = None,
    ) -> None:
        self.db = db
        self.ai_generator = ai_generator

    def generate_comparison(
        self,
        case: models.Case,
        *,
        issue_ids: list[int] | None = None,
        reason: str = "生成类案比较",
        operation_id: str | None = None,
    ) -> models.AIOutput:
        requested_issue_ids = sorted(set(issue_ids)) if issue_ids is not None else None
        if operation_id:
            replay = self._operation_payload(case.id, operation_id)
            if replay:
                if replay.get("requested_issue_ids") != requested_issue_ids:
                    raise CaseComparisonError(
                        COMPARISON_IDEMPOTENCY_CONFLICT,
                        "operation_id 已用于其他类案比较输入。",
                        status_code=409,
                    )
                output = (
                    self.db.query(models.AIOutput)
                    .filter_by(
                        id=replay.get("output_id"),
                        case_id=case.id,
                        output_type="case_comparison",
                    )
                    .first()
                )
                if not output:
                    raise CaseComparisonError(
                        COMPARISON_IDEMPOTENCY_CONFLICT,
                        "operation_id 对应的类案比较输出不存在。",
                        status_code=409,
                    )
                return output
        latest_retrieval = (
            self.db.query(models.CaseRetrievalRun)
            .filter(
                models.CaseRetrievalRun.case_id == case.id,
                models.CaseRetrievalRun.published_version.isnot(None),
            )
            .order_by(models.CaseRetrievalRun.published_version.desc())
            .first()
        )
        if latest_retrieval:
            stale_reason = CaseRetrievalService(self.db).run_stale_reason(case, latest_retrieval)
            if latest_retrieval.status == "stale" or stale_reason:
                raise CaseComparisonError(
                    COMPARISON_STALE,
                    "类案检索版本已经失效。",
                    status_code=409,
                    details={
                        "stale_reason": stale_reason
                        or latest_retrieval.stale_reason
                        or "run_marked_stale"
                    },
                )
        context = CaseRetrievalService(self.db).comparison_context(case)
        if not context:
            raise CaseComparisonError(
                COMPARISON_INPUT_NOT_READY,
                "没有当前有效 retrieval run 的 adopted 案例。",
                status_code=409,
            )
        unverified = [
            int(item["source_record_id"])
            for item in context
            if item["source"].get("validation_status") not in {"VALID", "VALID_WITH_WARNING"}
        ]
        if unverified:
            raise CaseComparisonError(
                COMPARISON_INPUT_NOT_READY,
                "类案比较输入包含未验证案例。",
                status_code=409,
                details={"source_record_ids": unverified},
            )
        if issue_ids is not None:
            allowed_issues = set(issue_ids)
            context = [item for item in context if int(item["issue_id"]) in allowed_issues]
            if not context:
                raise CaseComparisonError(
                    COMPARISON_INPUT_NOT_READY, "指定争点没有 adopted 类案。", status_code=409
                )
        run_id = int(context[0]["source"]["retrieval_run_id"])
        run = (
            self.db.query(models.CaseRetrievalRun)
            .filter_by(id=run_id, case_id=case.id, status="published")
            .first()
        )
        if not run or CaseRetrievalService(self.db).run_stale_reason(case, run):
            raise CaseComparisonError(COMPARISON_STALE, "类案检索版本已经失效。", status_code=409)
        is_demo_source = all(
            item["source"].get("provider") == "FAKE_CASE_PROVIDER" for item in context
        )
        is_catalog_source = all(
            item["source"].get("provider") == "VERIFIED_CASE_CATALOG" for item in context
        )
        if self.ai_generator is not None:
            payload = self.ai_generator(context)
        elif is_demo_source:
            payload = self._fake_ai_response(context)
        elif is_catalog_source:
            payload = self._catalog_response(context)
        else:
            payload = self._llm_response(context)
        response = validate_comparison(payload, context)
        citation_ids = sorted(int(item["citation_id"]) for item in context)
        source_ids = sorted(int(item["source_record_id"]) for item in context)
        source_hashes = {
            str(item["source_record_id"]): item["source"]["content_hash"] for item in context
        }
        snapshot = {
            "retrieval_run_id": run.id,
            "retrieval_version": run.published_version,
            "retrieval_digest": run.retrieval_digest,
            "issue_ids": sorted({int(item["issue_id"]) for item in context}),
            "citation_ids": citation_ids,
            "source_record_ids": source_ids,
            "content_hash": _snapshot_hash(context),
            "validation_status": {
                str(item["source_record_id"]): item["source"].get("validation_status")
                for item in context
            },
            "source_content_hashes": source_hashes,
            "disclaimer": DISCLAIMER,
        }
        content = json.dumps(
            response.model_dump(mode="json", by_alias=True), ensure_ascii=False, indent=2
        )
        output = models.AIOutput(
            case_id=case.id,
            output_type="case_comparison",
            title="类案比较矩阵",
            content=content,
            meta_json=to_json(
                {
                    "task": "case_comparison",
                    "provider": (
                        "VERIFIED_CASE_RULES"
                        if is_catalog_source
                        else "FAKE_CASE_AI"
                        if is_demo_source
                        else "LLM_GATEWAY"
                    ),
                    "execution_mode": (
                        "deterministic" if is_demo_source or is_catalog_source else "llm"
                    ),
                    "instructions": comparison_instructions(),
                }
            ),
            work_unit_id=self._work_unit(case).id,
            review_status="待复核",
            version=int(
                self.db.query(func.max(models.AIOutput.version))
                .filter_by(case_id=case.id, output_type="case_comparison")
                .scalar()
                or 0
            )
            + 1,
            material_version=case.material_version,
            fact_version=case.fact_version,
            issue_version=case.issue_version,
            input_snapshot_json=to_json(snapshot),
            created_at=utc_now(),
        )
        self.db.add(output)
        self.db.flush()
        if operation_id:
            self.db.add(
                models.WorkflowEvent(
                    case_id=case.id,
                    event_type="CASE_COMPARISON_GENERATED",
                    message="已生成可审查类案比较矩阵",
                    payload_json=to_json(
                        {
                            "output_id": output.id,
                            "operation_id": operation_id,
                            "requested_issue_ids": requested_issue_ids,
                            "issue_ids": snapshot["issue_ids"],
                            "retrieval_run_id": run.id,
                            "reason": reason,
                        }
                    ),
                )
            )
            self.db.flush()
        return output

    def _llm_response(self, context: list[dict[str, Any]]) -> dict[str, Any]:
        """Generate comparison only from adopted, validated MCP candidates.

        The gateway is the sole model boundary.  The schema intentionally
        requires one output per adopted citation and the service validator
        below re-checks every immutable source field and citation relation.
        """
        schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "items": {
                    "type": "array",
                    "minItems": len(context),
                    "maxItems": len(context),
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "citation_id": {"type": "integer"},
                            "source_record_id": {"type": "integer"},
                            "issue_id": {"type": "integer"},
                            "case_name": {"type": ["string", "null"]},
                            "case_number": {"type": ["string", "null"]},
                            "court": {"type": ["string", "null"]},
                            "judgment_date": {"type": ["string", "null"]},
                            "similarity": self._comparison_section_schema(),
                            "difference": self._comparison_section_schema(),
                            "legal_value": {
                                "type": "string",
                                "enum": ["supporting", "adverse", "distinguished", "neutral"],
                            },
                            "risk": {
                                "type": "object",
                                "additionalProperties": False,
                                "properties": {
                                    "usage_risks": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                        "maxItems": 8,
                                    },
                                    "applicability_limits": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                        "maxItems": 8,
                                    },
                                },
                                "required": ["usage_risks", "applicability_limits"],
                            },
                        },
                        "required": [
                            "citation_id",
                            "source_record_id",
                            "issue_id",
                            "case_name",
                            "case_number",
                            "court",
                            "judgment_date",
                            "similarity",
                            "difference",
                            "legal_value",
                            "risk",
                        ],
                    },
                },
                "disclaimer": {"type": "string"},
                "_llm": {"type": "object"},
            },
            "required": ["items", "disclaimer"],
        }
        try:
            content, meta = LLMGateway(db=self.db).generate(
                messages=[
                    {
                        "role": "system",
                        "content": "你是类案因素比较助手。"
                        + comparison_instructions()
                        + "只返回结构化 JSON。",
                    },
                    {
                        "role": "user",
                        "content": "请比较以下已采用案例，不要补充来源没有提供的信息：\n"
                        + json.dumps(context, ensure_ascii=False),
                    },
                ],
                task_type="case_comparison",
                json_schema=schema,
                prompt_version="case-comparison.v1",
                skill_name="Case Comparison Skill",
            )
            parsed = json.loads(content)
        except Exception as error:
            raise CaseComparisonError(
                COMPARISON_VALIDATION_FAILED,
                "类案比较未能形成结构化结果，未生成替代内容。",
                status_code=502,
            ) from error
        if not isinstance(parsed, dict):
            raise CaseComparisonError(
                COMPARISON_VALIDATION_FAILED, "类案比较模型输出不是对象。", status_code=502
            )
        parsed["_llm"] = {**meta, "execution_mode": "llm", "provider_mode": "REAL_LLM"}
        return parsed

    @staticmethod
    def _comparison_section_schema() -> dict[str, Any]:
        fields = (
            "similar_facts",
            "similar_issues",
            "similar_legal_relationships",
            "key_fact_differences",
            "procedural_differences",
            "legal_application_differences",
        )
        return {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                field: {"type": "array", "items": {"type": "string"}, "maxItems": 8}
                for field in fields
            },
            "required": list(fields),
        }

    def output_stale_reason(self, case: models.Case, output: models.AIOutput) -> str | None:
        if output.case_id != case.id or output.output_type != "case_comparison":
            return "comparison_case_mismatch"
        snapshot = from_json(output.input_snapshot_json, {})
        run = (
            self.db.query(models.CaseRetrievalRun)
            .filter_by(
                id=snapshot.get("retrieval_run_id"),
                case_id=case.id,
            )
            .first()
        )
        if not run or CaseRetrievalService(self.db).run_stale_reason(case, run):
            return "retrieval_run_stale"
        if run.status != "published" or run.published_version != snapshot.get("retrieval_version"):
            return "retrieval_version_changed"
        if run.retrieval_digest != snapshot.get("retrieval_digest"):
            return "retrieval_digest_changed"
        citation_ids = {int(value) for value in snapshot.get("citation_ids", [])}
        citations = (
            self.db.query(models.IssueCaseCitation)
            .filter(
                models.IssueCaseCitation.case_id == case.id,
                models.IssueCaseCitation.id.in_(citation_ids),
            )
            .all()
            if citation_ids
            else []
        )
        if {item.id for item in citations} != citation_ids:
            return "citation_set_changed"
        hashes = snapshot.get("source_content_hashes", {})
        statuses = snapshot.get("validation_status", {})
        for citation in citations:
            if citation.selection_status != "adopted":
                return "citation_selection_changed"
            if hashes.get(str(citation.source_record_id)) != citation.source.content_hash:
                return "source_content_hash_changed"
            if statuses.get(str(citation.source_record_id)) != citation.source.validation_status:
                return "source_validation_changed"
            if citation.source.validation_status not in {"VALID", "VALID_WITH_WARNING"}:
                return "source_not_verified"
        snapshot_issue_ids = {int(value) for value in snapshot.get("issue_ids", [])}
        current_context = [
            item
            for item in CaseRetrievalService(self.db).comparison_context(case)
            if int(item["issue_id"]) in snapshot_issue_ids
        ]
        if {int(item["citation_id"]) for item in current_context} != citation_ids:
            return "citation_set_changed"
        if snapshot.get("content_hash") != _snapshot_hash(current_context):
            return "comparison_input_hash_changed"
        return None

    def _work_unit(self, case: models.Case) -> models.WorkUnit:
        unit = (
            self.db.query(models.WorkUnit)
            .filter_by(case_id=case.id, code="case_comparison")
            .first()
        )
        if unit:
            return unit
        unit = models.WorkUnit(
            case_id=case.id,
            code="case_comparison",
            title="类案比较",
            sequence=5,
            status="待复核",
            version=1,
        )
        self.db.add(unit)
        self.db.flush()
        return unit

    def _operation_payload(self, case_id: int, operation_id: str) -> dict[str, Any] | None:
        events = (
            self.db.query(models.WorkflowEvent)
            .filter_by(
                case_id=case_id,
                event_type="CASE_COMPARISON_GENERATED",
            )
            .order_by(models.WorkflowEvent.id.desc())
            .all()
        )
        for event in events:
            payload = from_json(event.payload_json, {})
            if payload.get("operation_id") == operation_id:
                return payload
        return None

    @staticmethod
    def _catalog_response(context):
        from ..ai_legal_workbench import reference_case

        items = []
        for entry in context:
            source = entry["source"]
            case = reference_case(source["provider_record_id"])
            differences = {
                "key_fact_differences": [
                    entry.get("difference_notes")
                    or "本案材料应与参考案例逐项对应，核对权属、授权及具体使用行为。"
                ],
                "procedural_differences": [
                    "核对本案程序阶段与参考案件审级、裁判日期；公开摘要未披露的项目保留为空。"
                ],
                "legal_application_differences": [case["applicability"]],
            }
            items.append(
                {
                    "citation_id": entry["citation_id"],
                    "source_record_id": entry["source_record_id"],
                    "issue_id": entry["issue_id"],
                    "case_name": source.get("case_name"),
                    "case_number": source.get("case_number"),
                    "court": source.get("court_name"),
                    "judgment_date": source.get("judgment_date"),
                    "similarity": {
                        "similar_facts": ["参考事实：" + fact for fact in case["facts"]],
                        "similar_issues": ["对照争点：" + issue for issue in case["issues"]],
                        "similar_legal_relationships": [case["topic"]],
                        **differences,
                    },
                    "difference": differences,
                    "legal_value": entry["legal_treatment"]
                    if entry["legal_treatment"]
                    in {"supporting", "adverse", "distinguished", "neutral"}
                    else "neutral",
                    "risk": {
                        "usage_risks": [
                            "所列事实与争点属于参考案例，本案相似点须由承办人结合材料核对。"
                        ],
                        "applicability_limits": [case["applicability"]],
                    },
                }
            )
        return {
            "items": items,
            "disclaimer": DISCLAIMER,
            "_llm": {"provider": "VERIFIED_CASE_RULES", "execution_mode": "deterministic"},
        }

    @staticmethod
    def _fake_ai_response(context: list[dict[str, Any]]) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        for entry in context:
            source = entry["source"]
            items.append(
                {
                    "citation_id": entry["citation_id"],
                    "source_record_id": entry["source_record_id"],
                    "issue_id": entry["issue_id"],
                    "case_name": source.get("case_name"),
                    "case_number": source.get("case_number"),
                    "court": source.get("court_name"),
                    "judgment_date": source.get("judgment_date"),
                    "similarity": {
                        "similar_facts": ["均涉及合同履行与价款争议。"],
                        "similar_issues": ["均需审查工程量或结算依据。"],
                        "similar_legal_relationships": ["均涉及建设工程合同关系。"],
                        "key_fact_differences": ["项目背景和证据范围不同。"],
                        "procedural_differences": ["审级和程序阶段可能不同。"],
                        "legal_application_differences": ["具体合同条款和证明标准需要单独核对。"],
                    },
                    "difference": {
                        "similar_facts": [],
                        "similar_issues": [],
                        "similar_legal_relationships": [],
                        "key_fact_differences": ["项目背景和证据范围不同。"],
                        "procedural_differences": ["审级和程序阶段可能不同。"],
                        "legal_application_differences": ["具体合同条款和证明标准需要单独核对。"],
                    },
                    "legal_value": entry["legal_treatment"]
                    if entry["legal_treatment"]
                    in {"supporting", "adverse", "distinguished", "neutral"}
                    else "neutral",
                    "risk": {
                        "usage_risks": ["类案事实不完全相同，不能直接替代本案证据。"],
                        "applicability_limits": [
                            "仅供人工比较审查，不构成裁判预测或自动法律意见。"
                        ],
                    },
                }
            )
        return {
            "items": items,
            "disclaimer": DISCLAIMER,
            "_llm": {"provider": "FAKE_CASE_AI", "execution_mode": "LOCAL_FALLBACK"},
        }


def _snapshot_hash(context: list[dict[str, Any]]) -> str:
    canonical = json.dumps(
        [
            {
                "citation_id": item["citation_id"],
                "source_record_id": item["source_record_id"],
                "content_hash": item["source"]["content_hash"],
            }
            for item in context
        ],
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
