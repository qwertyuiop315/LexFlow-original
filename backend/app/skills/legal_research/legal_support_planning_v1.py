"""Legal Support Planning Skill v1.

The Skill converts one confirmed issue into a reviewable plan of normative
support slots. It does not search for law, cite sources, adopt citations or
make a final legal conclusion. When an LLM Gateway is provided, every model
call is audited by that gateway. Without a provider, the Skill returns a
deterministic, explicitly non-AI plan for tests and fake-provider demos.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from ..base import BaseSkill, SkillInputError, SkillMetadata, SkillOutputError
from ..runtime.policy import SkillExecutionPolicy

SUPPORT_REQUIREMENTS = {"required", "contextual", "not_required"}
SUPPORT_SLOT_TYPES = {
    "claim_basis",
    "element",
    "exception_defense",
    "procedure",
    "burden_of_proof",
    "remedy",
    "calculation",
}
_SLOT_KEY = re.compile(r"^[a-z][a-z0-9_]{2,59}$")


@dataclass
class LegalSupportPlanContext:
    case_id: int
    case_type: str
    issue_id: int
    issue_title: str
    issue_description: str = ""
    issue_type: str = "一般法律争点"
    elements: list[str] = field(default_factory=list)
    burden_of_proof: list[str] = field(default_factory=list)
    confirmed_facts: list[str] = field(default_factory=list)
    claim_types: list[str] = field(default_factory=list)
    analysis_goal: str = ""


@dataclass
class LegalSupportSlotDecision:
    slot_key: str
    type: str
    title: str
    required: bool
    question: str
    suggested_terms: list[str] = field(default_factory=list)
    rationale: str = ""
    evidence_requirement: str = ""
    burden_party: str = "待律师确认"
    proof_standard: str = "高度盖然性（具体标准待律师结合程序确认）"
    expected_evidence_terms: list[str] = field(default_factory=list)


@dataclass
class LegalSupportPlanResult:
    issue_id: int
    support_requirement: str
    support_slots: list[LegalSupportSlotDecision]
    reason: str
    methodology_note: str = "争点→法律问题→支撑槽位"
    execution_metadata: dict[str, Any] = field(default_factory=dict)


class LegalSupportPlanningSkillV1(BaseSkill[LegalSupportPlanContext, LegalSupportPlanResult]):
    metadata = SkillMetadata(
        name="legal_support_planning_skill_v1",
        category="legal_research",
        version="v1",
        description="将正式争点拆解为请求权、构成要件、程序、举证、责任与计算等法律支撑槽位。",
        methodology_source="争点分解与规范检索覆盖方法",
        prompt_version="legal-support-planning.v1",
        validator="legal_support_plan_structural_v1",
        domain="litigation",
        input_schema="LegalSupportPlanContext",
        output_schema="LegalSupportPlanResult",
        risk_level="high",
        execution_policy=SkillExecutionPolicy.review_only(),
    )

    def validate_input(self, context: LegalSupportPlanContext) -> None:
        if not context or context.case_id <= 0 or context.issue_id <= 0:
            raise SkillInputError("legal support planning requires valid case_id and issue_id")
        if not context.issue_title.strip():
            raise SkillInputError("legal support planning requires an issue title")
        if not context.confirmed_facts:
            raise SkillInputError("legal support planning requires confirmed facts")

    def run(self, context: LegalSupportPlanContext, *, provider=None) -> LegalSupportPlanResult:
        if provider is None:
            result = _deterministic_plan(context)
            result.execution_metadata = {
                "execution_mode": "deterministic",
                "provider_mode": "NON_AI_RULE_PLAN",
                "prompt_version": self.metadata.prompt_version,
            }
            return result

        content, meta = provider.generate(
            messages=self._messages(context),
            task_type="legal_support_planning",
            json_schema=_support_plan_schema(),
            prompt_version=self.metadata.prompt_version,
            skill_name="Legal Support Planning Skill",
        )
        payload = json.loads(content)
        result = self._from_payload(payload, context)
        result.execution_metadata = {
            **meta,
            "execution_mode": "llm",
            "provider_mode": "REAL_LLM",
            "prompt_version": self.metadata.prompt_version,
        }
        return result

    def validate_output(self, result: LegalSupportPlanResult) -> None:
        if result.support_requirement not in SUPPORT_REQUIREMENTS:
            raise SkillOutputError("unsupported support_requirement")
        if result.issue_id <= 0 or not result.reason.strip():
            raise SkillOutputError("support plan must identify its issue and reason")
        if result.support_requirement == "required" and not any(
            item.required for item in result.support_slots
        ):
            raise SkillOutputError("required plan must contain a required support slot")
        if result.support_requirement == "not_required" and any(
            item.required for item in result.support_slots
        ):
            raise SkillOutputError("not_required plan cannot contain required slots")
        if len(result.support_slots) > 8:
            raise SkillOutputError("support plan exceeds eight slots")
        seen: set[str] = set()
        for slot in result.support_slots:
            if slot.slot_key in seen or not _SLOT_KEY.fullmatch(slot.slot_key):
                raise SkillOutputError("support slot keys must be unique stable identifiers")
            if slot.type not in SUPPORT_SLOT_TYPES:
                raise SkillOutputError(f"unsupported support slot type: {slot.type}")
            if not slot.title.strip() or not slot.question.strip():
                raise SkillOutputError("support slot title and question are required")
            if (
                not slot.evidence_requirement.strip()
                or not slot.burden_party.strip()
                or not slot.proof_standard.strip()
            ):
                raise SkillOutputError("support slot evidence requirement is incomplete")
            if len(slot.suggested_terms) > 8 or any(
                not term.strip() or len(term) > 80 for term in slot.suggested_terms
            ):
                raise SkillOutputError("support slot suggested terms are invalid")
            seen.add(slot.slot_key)

    def _messages(self, context: LegalSupportPlanContext) -> list[dict[str, str]]:
        facts = "\n".join(f"- {item}" for item in context.confirmed_facts) or "- 无"
        elements = "\n".join(f"- {item}" for item in context.elements) or "- 未结构化"
        burdens = "\n".join(f"- {item}" for item in context.burden_of_proof) or "- 未结构化"
        claims = "、".join(context.claim_types) or "未提供"
        return [
            {
                "role": "system",
                "content": (
                    "你是法律研究规划助手。只规划需要检索的法律问题，不搜索、引用或编造任何法规。"
                    "把争点拆成最少且充分的法律支撑槽位。support_requirement 只能是 required、contextual、not_required。"
                    "not_required 仅用于主要依赖事实证据且不需要独立规范的争点。slot_key 必须是稳定英文标识。"
                ),
            },
            {
                "role": "user",
                "content": f"""案件类型：{context.case_type}
争点ID：{context.issue_id}
争点：{context.issue_title}
说明：{context.issue_description}
争点类型：{context.issue_type}
分析目标：{context.analysis_goal or "形成可审查法律分析"}
请求权类型：{claims}

已确认事实：
{facts}

已知构成要件：
{elements}

已知举证提示：
{burdens}

输出法律支撑计划。每个槽位必须说明 type、title、required、question、suggested_terms、rationale、evidence_requirement、burden_party、proof_standard、expected_evidence_terms。
禁止输出法规名称、条号、条文或案例。""",
            },
        ]

    @staticmethod
    def _from_payload(
        payload: dict[str, Any], context: LegalSupportPlanContext
    ) -> LegalSupportPlanResult:
        slots: list[LegalSupportSlotDecision] = []
        for item in payload.get("support_slots") or []:
            slots.append(
                LegalSupportSlotDecision(
                    slot_key=str(item.get("slot_key") or "").strip(),
                    type=str(item.get("type") or "").strip(),
                    title=str(item.get("title") or "").strip(),
                    required=bool(item.get("required", False)),
                    question=str(item.get("question") or "").strip(),
                    suggested_terms=_unique_terms(item.get("suggested_terms") or []),
                    rationale=str(item.get("rationale") or "").strip(),
                    evidence_requirement=str(item.get("evidence_requirement") or "").strip(),
                    burden_party=str(item.get("burden_party") or "待律师确认").strip(),
                    proof_standard=str(
                        item.get("proof_standard") or "高度盖然性（具体标准待律师结合程序确认）"
                    ).strip(),
                    expected_evidence_terms=_unique_terms(
                        item.get("expected_evidence_terms") or []
                    ),
                )
            )
        _attach_evidence_requirements(context, slots)
        return LegalSupportPlanResult(
            issue_id=context.issue_id,
            support_requirement=str(payload.get("support_requirement") or "").strip(),
            support_slots=slots,
            reason=str(payload.get("reason") or "").strip(),
        )


def _support_plan_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "issue_id": {"type": "integer"},
            "support_requirement": {"type": "string", "enum": sorted(SUPPORT_REQUIREMENTS)},
            "support_slots": {
                "type": "array",
                "maxItems": 8,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "slot_key": {"type": "string"},
                        "type": {"type": "string", "enum": sorted(SUPPORT_SLOT_TYPES)},
                        "title": {"type": "string"},
                        "required": {"type": "boolean"},
                        "question": {"type": "string"},
                        "suggested_terms": {
                            "type": "array",
                            "items": {"type": "string"},
                            "maxItems": 8,
                        },
                        "rationale": {"type": "string"},
                        "evidence_requirement": {"type": "string"},
                        "burden_party": {"type": "string"},
                        "proof_standard": {"type": "string"},
                        "expected_evidence_terms": {
                            "type": "array",
                            "items": {"type": "string"},
                            "maxItems": 8,
                        },
                    },
                    "required": [
                        "slot_key",
                        "type",
                        "title",
                        "required",
                        "question",
                        "suggested_terms",
                        "rationale",
                        "evidence_requirement",
                        "burden_party",
                        "proof_standard",
                        "expected_evidence_terms",
                    ],
                },
            },
            "reason": {"type": "string"},
        },
        "required": ["issue_id", "support_requirement", "support_slots", "reason"],
    }


def _deterministic_plan(context: LegalSupportPlanContext) -> LegalSupportPlanResult:
    """Conservative non-AI plan used only when no LLM provider is supplied."""

    text = " ".join(
        [
            context.issue_title,
            context.issue_description,
            context.issue_type,
            *context.elements,
            *context.burden_of_proof,
        ]
    )
    factual_only = any(token in context.issue_type for token in ("事实", "证据")) and not any(
        token in text
        for token in ("法律关系", "责任", "请求", "效力", "解除", "赔偿", "违约", "时效", "程序")
    )
    if factual_only:
        result = LegalSupportPlanResult(
            issue_id=context.issue_id,
            support_requirement="contextual",
            support_slots=[
                LegalSupportSlotDecision(
                    slot_key="burden_of_proof",
                    type="burden_of_proof",
                    title="举证与证明规则",
                    required=False,
                    question=f"围绕“{context.issue_title}”的举证责任和证明标准如何分配？",
                    suggested_terms=[context.issue_title, "举证责任", "证明标准"],
                    rationale="该争点主要依赖事实证据，规范用于提供证明框架。",
                )
            ],
            reason="该争点主要依赖事实与证据判断，法律规则仅提供证明框架。",
        )
        _attach_evidence_requirements(context, result.support_slots)
        return result

    slots = [
        LegalSupportSlotDecision(
            slot_key="claim_basis",
            type="claim_basis",
            title="请求权或法律关系基础",
            required=True,
            question=f"处理“{context.issue_title}”所依据的请求权或法律关系规范是什么？",
            suggested_terms=_unique_terms(
                [context.issue_title, context.case_type, *context.claim_types]
            ),
            rationale="先确定法律关系与请求权基础，避免直接跳到责任结论。",
        )
    ]
    slots.append(
        LegalSupportSlotDecision(
            slot_key="elements",
            type="element",
            title="构成要件",
            required=True,
            question=f"“{context.issue_title}”成立需要满足哪些构成要件？",
            suggested_terms=_unique_terms([context.issue_title, "构成要件", *context.elements]),
            rationale="争点结论需要逐项对应规范构成要件。",
        )
    )
    if any(token in text for token in ("解除", "通知", "程序", "仲裁", "诉讼")):
        slots.append(
            LegalSupportSlotDecision(
                slot_key="procedure",
                type="procedure",
                title="程序与通知要求",
                required=True,
                question=f"围绕“{context.issue_title}”需要履行哪些程序或通知义务？",
                suggested_terms=_unique_terms([context.issue_title, "程序", "通知义务"]),
                rationale="实体条件满足不当然代表程序合法。",
            )
        )
    if any(
        token in text
        for token in (
            "赔偿",
            "补偿",
            "金额",
            "费用",
            "返修",
            "工资",
            "违约金",
            "损失",
            "价款",
            "工程款",
            "尾款",
        )
    ):
        slots.append(
            LegalSupportSlotDecision(
                slot_key="remedy_calculation",
                type="calculation",
                title="责任方式与计算规则",
                required=True,
                question=f"“{context.issue_title}”对应的责任方式和金额计算标准是什么？",
                suggested_terms=_unique_terms([context.issue_title, "责任方式", "计算标准"]),
                rationale="责任成立后仍需独立核验责任方式和金额算法。",
            )
        )
    if context.burden_of_proof:
        slots.append(
            LegalSupportSlotDecision(
                slot_key="burden_of_proof",
                type="burden_of_proof",
                title="举证责任",
                required=False,
                question=f"“{context.issue_title}”各要件由谁承担举证责任？",
                suggested_terms=_unique_terms(
                    [context.issue_title, "举证责任", *context.burden_of_proof]
                ),
                rationale="举证责任影响现有事实和证据的评价。",
            )
        )
    _attach_evidence_requirements(context, slots)
    return LegalSupportPlanResult(
        issue_id=context.issue_id,
        support_requirement="required",
        support_slots=slots[:8],
        reason="该争点包含法律关系、构成要件或责任判断，需要独立规范支撑。",
    )


def _unique_terms(values: list[Any]) -> list[str]:
    result: list[str] = []
    for value in values:
        normalized = " ".join(str(value).split()).strip()[:80]
        if normalized and normalized not in result:
            result.append(normalized)
    return result[:8]


def _attach_evidence_requirements(
    context: LegalSupportPlanContext,
    slots: list[LegalSupportSlotDecision],
) -> None:
    """Connect normative support slots to proof requirements.

    These are review requirements, not findings that evidence exists or that a
    burden allocation is legally final.
    """

    text = " ".join(
        (
            context.case_type,
            context.issue_title,
            context.issue_description,
            context.analysis_goal,
            *context.confirmed_facts,
        )
    )
    for slot in slots:
        defaults = _evidence_defaults(slot.type, text)
        slot.evidence_requirement = slot.evidence_requirement or defaults[0]
        slot.burden_party = slot.burden_party or defaults[1]
        slot.proof_standard = slot.proof_standard or defaults[2]
        slot.expected_evidence_terms = _unique_terms(
            [*(slot.expected_evidence_terms or defaults[3]), *_context_evidence_terms(text)]
        )


def _evidence_defaults(slot_type: str, text: str) -> tuple[str, str, str, list[str]]:
    common_standard = "高度盖然性（具体标准待律师结合程序确认）"
    if slot_type == "procedure":
        terms = ["书面通知", "送达记录", "程序履行记录"]
        if "劳动" in text:
            terms.extend(["工会程序材料", "规章制度公示记录"])
        if any(token in text for token in ("绩效", "不能胜任", "考核")):
            terms.extend(["绩效考核记录", "培训或调岗记录"])
        return (
            "证明通知、送达及法定或约定程序已经履行",
            "主张程序合法的一方",
            common_standard,
            terms,
        )
    if slot_type == "calculation":
        terms = ["付款凭证", "计算明细", "损失凭证"]
        if "工程" in text:
            terms.extend(["工程量确认单", "结算协议"])
        if "劳动" in text:
            terms.extend(["工资流水", "工资表", "考勤记录"])
        if any(token in text for token in ("损失", "差价", "替代交易")):
            terms.extend(["替代交易损失凭证", "损失计算明细"])
        return "证明金额基础、计算期间和计算方法", "主张金钱给付的一方", common_standard, terms
    if slot_type == "burden_of_proof":
        terms = ["证据目录", "原始载体", "取得方式说明"]
        if "工程" in text:
            terms.extend(["监理签章工程量确认单", "验收记录"])
        return (
            "明确各待证事实的举证主体及现有材料状态",
            "按具体待证事实分别确认",
            common_standard,
            terms,
        )
    if slot_type == "claim_basis":
        terms = ["合同或法律关系凭证", "主体身份材料"]
        if "劳动" in text:
            terms = ["劳动合同", "工资流水", "考勤记录", "工作安排记录"]
        elif "工程" in text:
            terms = ["施工合同", "招投标及主体资质材料", "工程范围文件"]
        return "证明请求权基础所依赖的法律关系和主体资格", "提出请求的一方", common_standard, terms
    if slot_type == "exception_defense":
        return (
            "证明例外、免责或抗辩事实",
            "提出例外或抗辩的一方",
            common_standard,
            ["抗辩事实材料", "免责事由记录"],
        )
    if slot_type == "remedy":
        return (
            "证明责任方式和救济条件已经满足",
            "提出救济请求的一方",
            common_standard,
            ["请求及通知记录", "损失或履行状态材料"],
        )
    terms = ["构成要件事实的直接材料", "相关沟通及履行记录"]
    if "解除" in text:
        terms.extend(["解除事由材料", "书面解除通知", "送达记录"])
    if "工程" in text:
        terms.extend(["监理签章工程量确认单", "验收记录", "结算协议"])
    if any(token in text for token in ("交付", "验收", "履行")):
        terms.extend(["交付记录", "验收记录"])
        if "第二阶段" in text:
            terms.append("第二阶段交付记录")
    if any(token in text for token in ("绩效", "不能胜任", "考核")):
        terms.extend(["绩效考核记录", "培训或调岗记录"])
    if any(token in text for token in ("损失", "差价", "替代交易")):
        terms.extend(["替代交易损失凭证", "损失计算明细"])
    return "逐项证明该法律问题的构成要件事实", "主张该要件成立的一方", common_standard, terms


def _context_evidence_terms(text: str) -> list[str]:
    """Return proof-material categories triggered by the legal task context."""

    rules = (
        (("尾款",), ("尾款计算明细", "付款及欠款计算明细")),
        (("价款", "付款"), ("付款及欠款计算明细",)),
        (("违约金",), ("违约金计算明细", "到货签收记录", "履行或到货时间记录")),
        (("工资",), ("工资表", "工资流水", "考勤记录")),
        (("社会保险", "社保"), ("社会保险缴费记录",)),
        (("工程量",), ("监理签章工程量确认单", "验收记录")),
        (("结算",), ("结算协议",)),
        (("质量", "渗漏", "返修"), ("验收记录", "质量鉴定意见", "返修费用清单")),
        (("替代交易", "差价"), ("替代交易损失凭证", "损失计算明细")),
        (("损害", "直接损失"), ("维修发票", "损失计算明细")),
        (("因果关系",), ("因果关系鉴定意见",)),
        (("设备所有权", "所有权归属"), ("设备发票", "设备交接清单")),
        (("保管", "占有"), ("保管关系记录", "设备交接清单")),
        (("解除",), ("书面解除通知", "送达记录")),
        (("工会",), ("工会程序材料",)),
        (("绩效", "不能胜任", "考核"), ("绩效考核记录", "培训或调岗记录")),
    )
    result: list[str] = []
    for triggers, terms in rules:
        if any(trigger in text for trigger in triggers):
            result.extend(terms)
    return result
