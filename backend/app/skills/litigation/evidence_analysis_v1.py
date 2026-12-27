"""Evidence Analysis Skill v1.

Goal: Produce an Evidence Matrix from a case's facts, issues, and evidence list.
Each row links:
- a fact (what happened)
- proof purpose (what it establishes)
- supporting evidence
- strength
- gap (what is missing)

This feeds the existing EvidenceManager so the lawyer sees a structured view
rather than a flat list.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from ..base import BaseSkill, SkillInputError, SkillMetadata
from ..runtime.policy import SkillExecutionPolicy


@dataclass
class EvidenceContext:
    case_id: int
    facts: list[str]
    issues: list[str]
    evidences: list[str]
    claims: list[str] = field(default_factory=list)
    elements: list[str] = field(default_factory=list)
    evidence_requirements: list[EvidenceRequirement] = field(default_factory=list)
    support_slots: list[Any] = field(default_factory=list)


@dataclass
class EvidenceRequirement:
    requirement_id: str
    claim: str
    element: str
    evidence_requirement: str
    burden_party: str
    proof_standard: str
    expected_evidence_terms: list[str] = field(default_factory=list)
    issue_id: int | None = None
    support_slot_key: str = ""


EvidenceDirection = Literal["supporting", "opposing", "neutral", "uncertain"]
EvidenceState = Literal["original", "copy", "screenshot", "to_collect", "preservation_needed"]


@dataclass
class EvidenceReference:
    evidence_ref: str
    direction: EvidenceDirection = "uncertain"
    state: EvidenceState = "copy"
    probative_value: str = "unknown"
    authenticity_risk: str = "待核验"
    legality_risk: str = "待核验"
    relevance_risk: str = "待核验"


@dataclass
class EvidenceRow:
    fact_text: str
    proof_purpose: str
    supporting_evidence: list[str]
    strength: str = "unknown"
    gap: str = ""
    claim: str = ""
    element: str = ""
    burden: str = "待律师确认"
    evidence_requirement: str = ""
    burden_party: str = "待律师确认"
    proof_standard: str = "高度盖然性（具体标准待律师结合程序确认）"
    missing_reason: str = ""
    strengthening_action: str = ""
    requirement_id: str = ""
    support_slot_key: str = ""
    evidence_links: list[EvidenceReference] = field(default_factory=list)
    action: str = ""
    assessment: str = "初步证明风险，需律师结合原件、取得方式和上下文复核。"


@dataclass
class EvidenceMatrixResult:
    rows: list[EvidenceRow]
    summary: str = ""
    methodology_note: str = ""
    execution_metadata: dict[str, Any] = field(default_factory=dict)


class EvidenceAnalysisSkillV1(BaseSkill[EvidenceContext, EvidenceMatrixResult]):
    metadata = SkillMetadata(
        name="evidence_analysis_skill_v1",
        category="litigation",
        version="v1",
        description="从事实/争点/证据生成证据矩阵，标注证明目的、证明强度与缺口。",
        methodology_source="证据三性+证明链分析方法",
        prompt_version="v1",
        validator="structural",
        domain="litigation",
        input_schema="EvidenceContext",
        output_schema="EvidenceMatrixResult",
        risk_level="medium",
        execution_policy=SkillExecutionPolicy.review_only(),
    )

    def validate_input(self, context: EvidenceContext) -> None:
        if not context or context.case_id <= 0:
            raise SkillInputError("evidence_analysis requires a valid case_id")
        if not context.facts and not context.evidences:
            raise SkillInputError("evidence_analysis requires facts or evidences")

    def run(self, context: EvidenceContext, *, provider=None) -> EvidenceMatrixResult:
        try:
            from ...agents.llm_provider import generate_structured

            output_model = _evidence_output_model()
            raw = generate_structured(
                task="evidence_matrix",
                instructions=(
                    "把请求权、构成要件、待证事实、证明责任、证明标准与已有证据连接为证据链。"
                    "只能引用输入中的证据原文；缺失材料只能写入 gap/action 并标记 to_collect，不得作为已有证据。"
                    "必须填写 evidence_requirement、burden_party、proof_standard、missing_reason、strengthening_action。"
                    "只做真实性、合法性、关联性的初步风险提示，不得断言证据有效。"
                ),
                context=self._build_prompt(context),
                schema=_evidence_schema(),
                fallback=lambda: _fallback_evidence(context),
                output_model=output_model,
            )
            result = self._from_llm_output(raw, context)
            result.execution_metadata = raw.get("_llm", {}) if isinstance(raw, dict) else {}
            if not result.execution_metadata:
                result.execution_metadata = {
                    "execution_mode": "deterministic",
                    "review_status": "pending_review",
                }
            return result
        except Exception:
            result = _fallback_evidence(context)
            result.execution_metadata = {
                "execution_mode": "deterministic",
                "provider_mode": "DETERMINISTIC_REVIEW_ONLY",
                "review_status": "pending_review",
            }
            return result

    def _build_prompt(self, context: EvidenceContext) -> str:
        return "\n".join(
            [
                f"案件ID: {context.case_id}",
                "已确认事实:",
                *[f"- {f}" for f in context.facts],
                "争点:",
                *[f"- {i}" for i in context.issues],
                "请求权:",
                *[f"- {i}" for i in context.claims],
                "构成要件:",
                *[f"- {i}" for i in context.elements],
                "证明要求:",
                *[f"- {item}" for item in _requirement_prompt_items(context)],
                "已有证据:",
                *[f"- {e}" for e in context.evidences],
            ]
        )

    def validate_output(self, result: EvidenceMatrixResult) -> None:
        seen_rows = set()
        for row in result.rows:
            if not row.fact_text:
                raise Exception("evidence row missing fact_text")
            if not all((row.evidence_requirement, row.burden_party, row.proof_standard)):
                raise Exception("evidence row missing requirement, burden party or proof standard")
            row_key = (row.requirement_id or row.fact_text, row.element)
            if row_key in seen_rows:
                raise Exception(f"duplicate evidence row: {row_key}")
            unknown = set(row.supporting_evidence) - set(
                getattr(result, "allowed_evidence_refs", []) or []
            )
            if unknown:
                raise Exception(f"evidence row references unknown evidence: {sorted(unknown)}")
            if any(link.evidence_ref not in row.supporting_evidence for link in row.evidence_links):
                raise Exception("evidence link must reference an existing supporting_evidence item")
            seen_rows.add(row_key)

    def _from_llm_output(self, raw: Any, context: EvidenceContext) -> EvidenceMatrixResult:
        rows_data = (
            getattr(raw, "rows", None)
            or (raw if isinstance(raw, dict) else {}).get("rows", [])
            or []
        )
        rows = []
        for item in rows_data or []:
            links = [
                EvidenceReference(
                    evidence_ref=str(link.get("evidence_ref") or ""),
                    direction=str(link.get("direction") or "uncertain"),
                    state=str(link.get("state") or "copy"),
                    probative_value=str(link.get("probative_value") or "unknown"),
                    authenticity_risk=str(link.get("authenticity_risk") or "待核验"),
                    legality_risk=str(link.get("legality_risk") or "待核验"),
                    relevance_risk=str(link.get("relevance_risk") or "待核验"),
                )
                for link in item.get("evidence_links", []) or []
                if link.get("evidence_ref")
            ]
            supporting = item.get("supporting_evidence", []) or [
                link.evidence_ref for link in links
            ]
            rows.append(
                EvidenceRow(
                    fact_text=item.get("fact_text", ""),
                    proof_purpose=item.get("proof_purpose", ""),
                    supporting_evidence=supporting,
                    strength=item.get("strength", "unknown"),
                    gap=item.get("gap", ""),
                    claim=item.get("claim", ""),
                    element=item.get("element", ""),
                    burden=item.get("burden", "待律师确认"),
                    evidence_requirement=item.get("evidence_requirement", "")
                    or item.get("proof_purpose", "")
                    or item.get("fact_text", ""),
                    burden_party=item.get("burden_party", "")
                    or item.get("burden", "")
                    or "待律师确认",
                    proof_standard=item.get("proof_standard", "")
                    or "高度盖然性（具体标准待律师结合程序确认）",
                    missing_reason=item.get("missing_reason", "") or item.get("gap", ""),
                    strengthening_action=item.get("strengthening_action", "")
                    or item.get("action", ""),
                    requirement_id=item.get("requirement_id", ""),
                    support_slot_key=item.get("support_slot_key", ""),
                    evidence_links=links,
                    action=item.get("action", ""),
                    assessment=item.get("assessment", "初步证明风险，需律师复核。"),
                )
            )
        result = EvidenceMatrixResult(
            rows=rows,
            methodology_note="请求权→构成要件→待证事实→举证责任→证据→三性风险→缺口→补强行动",
        )
        result.allowed_evidence_refs = list(context.evidences)
        return result


def _evidence_output_model():
    from pydantic import BaseModel, Field

    class _Row(BaseModel):
        fact_text: str
        proof_purpose: str = ""
        supporting_evidence: list[str] = Field(default_factory=list)
        strength: str = "unknown"
        gap: str = ""
        claim: str = ""
        element: str = ""
        burden: str = "待律师确认"
        evidence_requirement: str = ""
        burden_party: str = "待律师确认"
        proof_standard: str = "高度盖然性（具体标准待律师结合程序确认）"
        missing_reason: str = ""
        strengthening_action: str = ""
        requirement_id: str = ""
        support_slot_key: str = ""
        evidence_links: list[dict] = Field(default_factory=list)
        action: str = ""
        assessment: str = "初步证明风险，需律师复核。"

    class _Output(BaseModel):
        rows: list[_Row] = Field(default_factory=list)
        summary: str = ""

    return _Output


def _evidence_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "rows": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "fact_text": {"type": "string"},
                        "proof_purpose": {"type": "string"},
                        "supporting_evidence": {"type": "array", "items": {"type": "string"}},
                        "strength": {"type": "string"},
                        "gap": {"type": "string"},
                        "claim": {"type": "string"},
                        "element": {"type": "string"},
                        "burden": {"type": "string"},
                        "evidence_requirement": {"type": "string"},
                        "burden_party": {"type": "string"},
                        "proof_standard": {"type": "string"},
                        "missing_reason": {"type": "string"},
                        "strengthening_action": {"type": "string"},
                        "requirement_id": {"type": "string"},
                        "support_slot_key": {"type": "string"},
                        "evidence_links": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "properties": {
                                    "evidence_ref": {"type": "string"},
                                    "direction": {
                                        "type": "string",
                                        "enum": ["supporting", "opposing", "neutral", "uncertain"],
                                    },
                                    "state": {
                                        "type": "string",
                                        "enum": [
                                            "original",
                                            "copy",
                                            "screenshot",
                                            "to_collect",
                                            "preservation_needed",
                                        ],
                                    },
                                    "probative_value": {"type": "string"},
                                    "authenticity_risk": {"type": "string"},
                                    "legality_risk": {"type": "string"},
                                    "relevance_risk": {"type": "string"},
                                },
                                "required": [
                                    "evidence_ref",
                                    "direction",
                                    "state",
                                    "probative_value",
                                    "authenticity_risk",
                                    "legality_risk",
                                    "relevance_risk",
                                ],
                            },
                        },
                        "action": {"type": "string"},
                        "assessment": {"type": "string"},
                    },
                    "required": [
                        "fact_text",
                        "evidence_requirement",
                        "burden_party",
                        "proof_standard",
                        "missing_reason",
                        "strengthening_action",
                    ],
                },
            },
            "summary": {"type": "string"},
        },
        "required": ["rows"],
    }


# Semantic keyword families used by the heuristic fallback to link evidence.
_SEMANTIC_EVIDENCE_KEYWORDS = {
    "合同": ["合同", "协议", "契约", "条款"],
    "付款/价款": ["付款", "转账", "价款", "价款支付", "流水", "收据", "发票", "付款凭证"],
    "解除": ["解除", "通知", "解除通知", "解除函"],
    "交付": ["交付", "验收", "交割", "货物", "系统", "版本"],
    "变更": ["变更", "需求变更", "变更单", "补充协议"],
    "劳动": ["劳动合同", "入职", "工资", "考勤", "工资流水"],
    "违约": ["违约", "逾期", "延期", "违约金"],
    "沟通": ["微信", "邮件", "聊天记录", "书面沟通", "通知"],
    "程序": ["工会", "程序", "公示", "征求意见", "通知程序"],
    "工程量": ["工程量", "监理签章", "签证单", "计量单", "工程量确认单"],
    "结算": ["结算", "结算协议", "结算书", "审价", "造价"],
    "损失": ["损失", "替代交易", "差价", "维修费", "发票", "费用清单"],
    "考核": ["绩效", "考核", "不能胜任", "培训", "调岗"],
    "社保": ["社保", "社会保险", "缴费记录"],
    "主体": ["营业执照", "身份证明", "资质", "授权委托"],
}


def _match_evidence(fact_text: str, evidences: list[str]) -> list[str]:
    matched = []
    fact_lower = fact_text.lower()
    for ev in evidences:
        ev_lower = ev.lower()
        # Direct substring overlap
        if len(fact_text) >= 2 and (fact_text in ev or ev in fact_text):
            matched.append(ev)
            continue
        # Semantic keyword match
        for _family, keywords in _SEMANTIC_EVIDENCE_KEYWORDS.items():
            if any(kw in fact_lower for kw in keywords) and any(kw in ev_lower for kw in keywords):
                matched.append(ev)
                break
    # Deduplicate preserving order
    seen = set()
    return [e for e in matched if not (e in seen or seen.add(e))]


def _fallback_evidence(context: EvidenceContext) -> EvidenceMatrixResult:
    """Deterministic fallback: map each fact to evidence via keyword families.

    Uses named-family overlap (contract / payment / termination / delivery /
    change / labor / breach / communication) rather than raw token matching so
    that Chinese phrases like "付款凭证" match "付款".
    """
    requirements = _collect_requirements(context)
    if requirements:
        rows = [_row_for_requirement(requirement, context) for requirement in requirements]
        result = EvidenceMatrixResult(
            rows=rows,
            methodology_note="请求权→构成要件→证明要求→举证主体→证明标准→证据→缺口→补强行动",
            execution_metadata={
                "execution_mode": "deterministic",
                "provider_mode": "DETERMINISTIC_REVIEW_ONLY",
                "review_status": "pending_review",
            },
        )
        result.allowed_evidence_refs = list(context.evidences)
        return result

    rows = []
    for fact in context.facts:
        matched = _match_evidence(fact, context.evidences)
        gap = "" if matched else "缺少直接支持证据"
        rows.append(
            EvidenceRow(
                fact_text=fact,
                proof_purpose=fact,
                supporting_evidence=matched,
                strength="中" if matched else "弱",
                gap=gap,
                claim=_first_related(context.claims, fact),
                element=_first_related(context.elements, fact),
                burden="待律师确认",
                evidence_requirement=f"证明：{fact}",
                burden_party="主张该事实的一方（待律师确认）",
                proof_standard="高度盖然性（具体标准待律师结合程序确认）",
                missing_reason=gap,
                strengthening_action="核验原件、取得方式及完整上下文"
                if matched
                else "补充能够直接证明该待证事实的材料",
                evidence_links=[
                    EvidenceReference(
                        evidence_ref=item,
                        direction="supporting",
                        state="copy",
                        probative_value="待复核",
                    )
                    for item in matched
                ],
                action="核验原件、取得方式及完整上下文"
                if matched
                else "补充能够直接证明该待证事实的材料",
            )
        )
    result = EvidenceMatrixResult(
        rows=rows,
        methodology_note="确定性初步证据整理（非法律结论，必须律师复核）",
        execution_metadata={
            "execution_mode": "deterministic",
            "provider_mode": "DETERMINISTIC_REVIEW_ONLY",
            "review_status": "pending_review",
        },
    )
    result.allowed_evidence_refs = list(context.evidences)
    return result


def _first_related(values: list[str], fact: str) -> str:
    for value in values:
        if any(token in value and token in fact for token in _SEMANTIC_EVIDENCE_KEYWORDS):
            return value
    return values[0] if len(values) == 1 else ""


def _collect_requirements(context: EvidenceContext) -> list[EvidenceRequirement]:
    result = list(context.evidence_requirements)
    for index, slot in enumerate(context.support_slots, start=1):
        getter = (
            slot.get
            if isinstance(slot, dict)
            else lambda name, default=None, slot=slot: getattr(slot, name, default)
        )
        requirement = str(getter("evidence_requirement", "") or "").strip()
        if not requirement:
            continue
        result.append(
            EvidenceRequirement(
                requirement_id=str(getter("requirement_id", "") or f"support-slot-{index}"),
                claim=str(getter("claim", "") or ""),
                element=str(getter("title", "") or getter("element", "") or ""),
                evidence_requirement=requirement,
                burden_party=str(getter("burden_party", "") or "待律师确认"),
                proof_standard=str(
                    getter("proof_standard", "") or "高度盖然性（具体标准待律师结合程序确认）"
                ),
                expected_evidence_terms=[
                    str(item) for item in getter("expected_evidence_terms", []) or []
                ],
                issue_id=getter("issue_id", None),
                support_slot_key=str(
                    getter("slot_key", "") or getter("support_slot_key", "") or ""
                ),
            )
        )
    deduplicated: list[EvidenceRequirement] = []
    seen: set[tuple[str, str]] = set()
    for item in result:
        key = (item.support_slot_key, item.evidence_requirement)
        if key not in seen:
            seen.add(key)
            deduplicated.append(item)
    return deduplicated


def _row_for_requirement(requirement: EvidenceRequirement, context: EvidenceContext) -> EvidenceRow:
    expected_terms = list(dict.fromkeys(requirement.expected_evidence_terms))
    matched = [
        evidence
        for evidence in context.evidences
        if any(_evidence_matches_term(evidence, term) for term in expected_terms)
    ]
    missing_terms = [
        term
        for term in expected_terms
        if not any(_evidence_matches_term(evidence, term) for evidence in context.evidences)
    ]
    state_gaps: list[str] = []
    for term in expected_terms:
        matched_for_term = [
            evidence for evidence in context.evidences if _evidence_matches_term(evidence, term)
        ]
        if matched_for_term and all(
            _infer_evidence_state(item) in {"copy", "screenshot"} for item in matched_for_term
        ):
            state_gaps.append(f"{term}已有复制件或截图，原件或原始载体尚待核验")

    missing_parts: list[str] = []
    strengthening_parts: list[str] = []
    if missing_terms:
        missing_parts.append("缺少：" + "、".join(missing_terms))
        strengthening_parts.append("补充或调取：" + "、".join(missing_terms))
    if state_gaps:
        missing_parts.append("；".join(state_gaps))
        strengthening_parts.append("核验并保全对应原件或原始载体")
    elif not matched:
        missing_parts.append("尚未识别到与该证明要求直接对应的材料")
        strengthening_parts.append("按证明要求补充直接证据，并记录无法取得的原因")
    missing_reason = "；".join(missing_parts)
    strengthening_action = (
        "；".join(strengthening_parts) or "核验已有材料的原件、完整性、取得方式和关联事实"
    )
    related_fact = next(
        (
            fact
            for fact in context.facts
            if _text_related(fact, requirement.evidence_requirement, expected_terms)
        ),
        requirement.evidence_requirement,
    )
    return EvidenceRow(
        fact_text=related_fact,
        proof_purpose=requirement.evidence_requirement,
        supporting_evidence=matched,
        strength="中" if matched and not missing_terms else "弱",
        gap=missing_reason,
        claim=requirement.claim,
        element=requirement.element,
        burden=requirement.burden_party,
        evidence_requirement=requirement.evidence_requirement,
        burden_party=requirement.burden_party,
        proof_standard=requirement.proof_standard,
        missing_reason=missing_reason,
        strengthening_action=strengthening_action,
        requirement_id=requirement.requirement_id,
        support_slot_key=requirement.support_slot_key,
        evidence_links=[
            EvidenceReference(
                evidence_ref=item,
                direction="supporting",
                state=_infer_evidence_state(item),
                probative_value="待复核",
            )
            for item in matched
        ],
        action=strengthening_action,
    )


def _evidence_matches_term(evidence: str, term: str) -> bool:
    normalized_evidence = evidence.lower()
    normalized_term = term.lower()
    strict_groups = {
        "书面解除通知": (("书面", "解除"),),
        "第二阶段交付记录": (("第二阶段", "交付"), ("第二阶段", "验收")),
        "书面通知": (("书面", "通知"),),
        "送达记录": (("送达",), ("签收",), ("发送记录",)),
        "工会程序材料": (("工会",),),
        "规章制度公示记录": (("制度", "公示"), ("员工手册", "签收")),
        "绩效考核记录": (("绩效", "考核"),),
        "培训或调岗记录": (("培训",), ("调岗",)),
        "监理签章工程量确认单": (("监理", "签章", "工程量"),),
        "工程量确认单": (("工程量", "确认"), ("工程量", "签章")),
        "验收记录": (("验收",),),
        "结算协议": (("结算", "协议"), ("结算", "确认")),
        "替代交易损失凭证": (("替代交易",), ("差价", "凭证"), ("另行采购", "凭证")),
        "损失计算明细": (("损失", "明细"), ("费用", "清单")),
        "交付记录": (("交付", "记录"), ("签收",), ("验收",)),
        "社会保险缴费记录": (("社保",), ("社会保险",)),
        "付款及欠款计算明细": (("付款", "明细"), ("欠款", "明细"), ("对账",)),
        "尾款计算明细": (("尾款", "计算"), ("尾款", "明细")),
        "违约金计算明细": (("违约金", "计算"), ("违约金", "明细")),
        "履行或到货时间记录": (("到货", "记录"), ("签收", "日期"), ("交付", "日期")),
        "到货签收记录": (("到货", "签收"), ("签收", "记录")),
        "工资表": (("工资表",),),
        "质量鉴定意见": (("质量", "鉴定"),),
        "返修费用清单": (("返修", "费用"), ("维修", "清单")),
        "维修发票": (("维修", "发票"),),
        "因果关系鉴定意见": (("因果", "鉴定"),),
        "设备发票": (("设备", "发票"),),
        "设备交接清单": (("设备", "交接"),),
        "保管关系记录": (("保管", "记录"), ("保管", "协议")),
    }
    if normalized_term in strict_groups:
        return any(
            all(token in normalized_evidence for token in group)
            for group in strict_groups[normalized_term]
        )
    if normalized_term in normalized_evidence or normalized_evidence in normalized_term:
        return True
    return any(
        any(keyword in normalized_evidence for keyword in keywords)
        and any(keyword in normalized_term for keyword in keywords)
        for keywords in _SEMANTIC_EVIDENCE_KEYWORDS.values()
    )


def _infer_evidence_state(evidence: str) -> EvidenceState:
    if "截图" in evidence:
        return "screenshot"
    if any(token in evidence for token in ("复印件", "复制件", "扫描件")):
        return "copy"
    if any(token in evidence for token in ("原件", "原始载体")):
        return "original"
    return "copy"


def _text_related(text: str, requirement: str, expected_terms: list[str]) -> bool:
    return _evidence_matches_term(text, requirement) or any(
        _evidence_matches_term(text, term) for term in expected_terms
    )


def _requirement_prompt_items(context: EvidenceContext) -> list[dict[str, Any]]:
    return [
        {
            "requirement_id": item.requirement_id,
            "claim": item.claim,
            "element": item.element,
            "evidence_requirement": item.evidence_requirement,
            "burden_party": item.burden_party,
            "proof_standard": item.proof_standard,
            "expected_evidence_terms": item.expected_evidence_terms,
            "support_slot_key": item.support_slot_key,
        }
        for item in _collect_requirements(context)
    ]
