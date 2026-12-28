from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from ... import models
from ...utils import from_json, to_json
from ..legal_reasoning.context_builder import (
    LegalReasoningContextBuilder,
    reasoning_context_for_external,
)
from ..legal_reasoning.errors import LegalReasoningRuntimeError
from ..redaction_gateway import (
    confirmed_redacted_material,
    redact_derived_text_for_external_llm,
    redacted_facts_for_external_llm,
    redacted_issue_for_external_llm,
)
from .errors import ISSUE_NOT_PUBLISHED, REASONING_CONTEXT_INVALID, LegalResearchError
from .privacy import guarded_payload
from .schemas import LegalSearchRequest

DATE_PATTERNS = (re.compile(r"\b(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})日?\b"),)
AMOUNT_PATTERN = re.compile(r"(?:人民币)?\s*\d+(?:\.\d+)?\s*(?:元|万元|亿元)")
RELATIONSHIP_TERMS = (
    "建设工程施工合同",
    "劳动合同",
    "买卖合同",
    "借款合同",
    "租赁合同",
    "承揽合同",
    "服务合同",
    "侵权责任",
)

# 中华人民共和国民法典是中国民事法律关系的总依据。无论争点是劳动、合同还是
# 侵权，检索都应同时覆盖民法典及其司法解释；不能只因案件落点在劳动/合同领域
# 就把范围收窄到部门法单行规则。
ALWAYS_APPLIED_BASE_TERMS = (
    "中华人民共和国民法典",
    "民法典合同编",
    "民法典",
    "民法典总则编",
    "合同法",
    "司法解释",
)


@dataclass(frozen=True)
class BuiltLegalQuery:
    issue_id: int
    issue_title_snapshot: str
    issue_description_snapshot: str
    issue_type: str
    elements: list[str]
    burden_of_proof: list[str]
    analysis_goal: str
    issue_version: int
    request: LegalSearchRequest
    base_terms: list[str]
    redaction_references: list[dict[str, object]]

    @property
    def query_hash(self) -> str:
        return canonical_hash(guarded_payload(self.request))


def build_case_queries(
    db: Session,
    case: models.Case,
    *,
    effective_at: date | None = None,
) -> tuple[list[BuiltLegalQuery], str]:
    if case.fact_version <= 0 or case.issue_version <= 0:
        raise LegalResearchError(
            ISSUE_NOT_PUBLISHED,
            "必须先正式发布事实和争点，才能生成法律检索请求。",
            entity_type="case",
            entity_ids=[case.id],
        )
    facts = (
        db.query(models.CaseFact)
        .filter(
            models.CaseFact.case_id == case.id,
            models.CaseFact.fact_version == case.fact_version,
            models.CaseFact.material_version == case.material_version,
            models.CaseFact.status == "已确认",
        )
        .order_by(models.CaseFact.id)
        .all()
    )
    issues = (
        db.query(models.CaseIssue)
        .filter(
            models.CaseIssue.case_id == case.id,
            models.CaseIssue.issue_version == case.issue_version,
            models.CaseIssue.fact_version == case.fact_version,
            models.CaseIssue.status.in_({"人工确认", "分析中", "已完成"}),
        )
        .order_by(models.CaseIssue.id)
        .all()
    )
    if not facts or not issues:
        raise LegalResearchError(
            ISSUE_NOT_PUBLISHED,
            "当前正式版本没有可用于检索的已确认事实或争点。",
            entity_type="case",
            entity_ids=[case.id],
        )

    redacted_input = confirmed_redacted_material(db, case)
    safe_facts = redacted_facts_for_external_llm(db, case, facts, redacted_input=redacted_input)
    fact_by_id = {item.id: item for item in safe_facts}
    built: list[BuiltLegalQuery] = []
    reasoning_lineage: list[dict[str, object]] = []
    for issue in issues:
        safe_issue = redacted_issue_for_external_llm(db, case, issue, redacted_input=redacted_input)
        safe_issue_details = from_json(
            redact_derived_text_for_external_llm(
                db,
                case,
                to_json(
                    {
                        "elements": from_json(issue.elements_json, []),
                        "burden_of_proof": from_json(issue.burden_of_proof_json, []),
                        "analysis_goal": issue.analysis_hint or "",
                    }
                ),
                redacted_input=redacted_input,
            ),
            {},
        )
        safe_elements = [str(item) for item in safe_issue_details.get("elements", [])]
        safe_burdens = [str(item) for item in safe_issue_details.get("burden_of_proof", [])]
        safe_analysis_goal = str(safe_issue_details.get("analysis_goal") or "")
        reasoning_payload: dict[str, object] | None = None
        if issue.source == "legal_reasoning":
            try:
                reasoning_context = LegalReasoningContextBuilder(db).build_for_issue(case, issue.id)
            except LegalReasoningRuntimeError as error:
                raise LegalResearchError(
                    REASONING_CONTEXT_INVALID,
                    "正式争点绑定的法律推理上下文不可用。",
                    entity_type="issue",
                    entity_ids=[issue.id],
                    details={"reasoning_code": error.code, **error.details},
                ) from error
            safe_reasoning_json = redact_derived_text_for_external_llm(
                db,
                case,
                to_json(reasoning_context_for_external(reasoning_context)),
                redacted_input=redacted_input,
            )
            reasoning_payload = from_json(safe_reasoning_json, {})
            reasoning_lineage.append(
                {
                    "issue_id": issue.id,
                    "snapshot_id": reasoning_context.snapshot_id,
                    "adopted_version": reasoning_context.adopted_version,
                    "context_digest": reasoning_context.context_digest,
                    "projection_digest": reasoning_context.projection_digest,
                }
            )
        related_ids = {
            int(value) for value in from_json(issue.related_fact_ids, []) if str(value).isdigit()
        }
        selected = [fact_by_id[fact_id] for fact_id in related_ids if fact_id in fact_by_id]
        if not selected:
            selected = safe_facts
        abstract_facts = _unique(
            [
                (item.human_fact or item.ai_fact).strip()[:500]
                for item in selected
                if (item.human_fact or item.ai_fact).strip()
            ]
        )[:20]
        reasoning_claim = reasoning_payload.get("claim", {}) if reasoning_payload else {}
        reasoning_elements = reasoning_payload.get("elements", []) if reasoning_payload else []
        reasoning_defenses = (
            str(reasoning_payload.get("defenses") or "") if reasoning_payload else ""
        )
        element_questions = [str(item.get("legal_question") or "") for item in reasoning_elements]
        burden_parties = [str(item.get("burden_party") or "") for item in reasoning_elements]
        combined = "\n".join(
            [
                safe_issue.title,
                safe_issue.description,
                issue.issue_type or "",
                *safe_elements,
                *safe_burdens,
                str(reasoning_claim.get("claim_type") or ""),
                str(reasoning_claim.get("contract_relationship") or ""),
                *element_questions,
                reasoning_defenses,
                *burden_parties,
                *abstract_facts,
            ]
        )
        relationship_candidates = [
            term for term in RELATIONSHIP_TERMS if term in combined or term in case.case_type
        ]
        contract_relationship = str(reasoning_claim.get("contract_relationship") or "")[:120]
        if contract_relationship:
            relationship_candidates.append(contract_relationship)
        relationships = _unique(relationship_candidates) or [case.case_type[:120]]
        dates = _extract_dates(combined)
        amounts = _unique(
            [match.group(0).replace(" ", "") for match in AMOUNT_PATTERN.finditer(combined)]
        )[:10]
        # 保留检索词预算时，先确保法源范围、请求权和抗辩事实不被大量
        # 构成要件或角色词挤掉。构成要件仍通过后续的法律问题字段和
        # abstract_facts 传给 MCP/排序器；这里的词序只决定短查询的优先级。
        base_terms = _unique(
            [
                *ALWAYS_APPLIED_BASE_TERMS,
                safe_issue.title[:80],
                case.case_type[:80],
                issue.issue_type[:80],
                str(reasoning_claim.get("claim_type") or "")[:80],
                reasoning_defenses[:80],
                *[item[:80] for item in element_questions],
                *[item[:80] for item in safe_elements],
                *[item[:80] for item in burden_parties],
                *[item[:80] for item in relationships],
            ]
        )[:12]
        request = LegalSearchRequest(
            jurisdiction="CN_MAINLAND",
            case_type=case.case_type[:120],
            issue_title=safe_issue.title[:255],
            abstract_facts=abstract_facts,
            legal_relationships=relationships,
            key_dates=dates,
            necessary_amounts=amounts,
            confirmed_terms=base_terms,
            document_types=["LAW", "ADMINISTRATIVE_REGULATION", "JUDICIAL_INTERPRETATION"],
            effective_at=effective_at,
        )
        built.append(
            BuiltLegalQuery(
                issue_id=issue.id,
                issue_title_snapshot=safe_issue.title,
                issue_description_snapshot=safe_issue.description,
                issue_type=issue.issue_type or "一般法律争点",
                elements=safe_elements,
                burden_of_proof=safe_burdens,
                analysis_goal=safe_analysis_goal,
                issue_version=case.issue_version,
                request=request,
                base_terms=base_terms,
                redaction_references=redacted_input.references,
            )
        )

    run_payload = {
        "case_type": case.case_type,
        "material_version": case.material_version,
        "fact_version": case.fact_version,
        "issue_version": case.issue_version,
        "effective_at": effective_at.isoformat() if effective_at else None,
        "reasoning_contexts": sorted(reasoning_lineage, key=lambda item: int(item["issue_id"])),
        "queries": [guarded_payload(item.request) for item in built],
    }
    return built, canonical_hash(run_payload)


def canonical_hash(value: object) -> str:
    canonical = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _extract_dates(value: str) -> list[str]:
    result: list[str] = []
    for pattern in DATE_PATTERNS:
        for match in pattern.finditer(value):
            try:
                normalized = date(
                    int(match.group(1)), int(match.group(2)), int(match.group(3))
                ).isoformat()
            except ValueError:
                continue
            if normalized not in result:
                result.append(normalized)
    return result[:20]


def _unique(values: list[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        normalized = " ".join(value.split()).strip()
        if normalized and normalized not in result:
            result.append(normalized)
    return result
