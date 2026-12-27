"""Domain-specific request-form frameworks used by Claim Analysis Skill.

The registry separates legal request taxonomies from the Skill runtime. It
does not introduce a new workflow and it does not modify Controlled
Generation. Each framework declares whether, and how, its request codes may be
bridged into the existing contract-only Controlled Generation protocol.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType


@dataclass(frozen=True)
class ClaimDefinition:
    label: str
    description: str
    trigger_phrases: tuple[str, ...]


@dataclass(frozen=True)
class ClaimFramework:
    key: str
    domain: str
    case_type_terms: tuple[str, ...]
    definitions: Mapping[str, ClaimDefinition]
    controlled_generation_compatible: bool = False
    cg_category_map: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "definitions", MappingProxyType(dict(self.definitions)))
        object.__setattr__(self, "cg_category_map", MappingProxyType(dict(self.cg_category_map)))


class ClaimFrameworkRegistry:
    def __init__(self, frameworks: tuple[ClaimFramework, ...]) -> None:
        if not frameworks:
            raise ValueError("at least one claim framework is required")
        self._frameworks = MappingProxyType({item.key: item for item in frameworks})
        if len(self._frameworks) != len(frameworks):
            raise ValueError("claim framework keys must be unique")

    def resolve(self, case_type: str) -> ClaimFramework:
        normalized = (case_type or "").strip().lower()
        # Specific domains must be checked before generic contract terms;
        # 建设工程施工合同纠纷 contains “合同” but is not the contract default.
        for key in ("construction", "labor", "contract"):
            framework = self._frameworks[key]
            if any(term.lower() in normalized for term in framework.case_type_terms):
                return framework
        return self._frameworks["general"]

    def get(self, key: str) -> ClaimFramework:
        if key not in self._frameworks:
            raise KeyError(f"claim framework not registered: {key}")
        return self._frameworks[key]

    def list(self) -> tuple[ClaimFramework, ...]:
        return tuple(self._frameworks.values())


def _definition(label: str, description: str, *triggers: str) -> ClaimDefinition:
    return ClaimDefinition(label=label, description=description, trigger_phrases=tuple(triggers))


CONTRACT_CLAIMS = {
    "performance": _definition(
        "继续履行", "请求继续履行合同义务", "继续履行", "继续交付", "完成交付"
    ),
    "termination": _definition(
        "解除/终止",
        "请求确认或判令解除、终止合同",
        "请求解除",
        "确认解除",
        "合同解除",
        "解除合同",
        "终止合同",
    ),
    "breach_damages": _definition(
        "违约/损害赔偿",
        "请求赔偿违约损失或支付违约金",
        "请求赔偿",
        "要求赔偿",
        "赔偿损失",
        "赔偿请求",
        "赔偿",
        "支付违约金",
        "违约金",
        "主张损失",
        "损失",
    ),
    "restitution": _definition(
        "返还", "请求返还款项、财产或已交付物", "请求返还", "返还", "退还", "退款"
    ),
    "confirm_legal_relationship": _definition(
        "确认法律关系", "请求确认合同关系或合同效力", "确认合同效力", "确认合同关系", "确认法律关系"
    ),
    # Kept for backward compatibility with the existing Skill/CG DTO. In the
    # contract framework it means payment/fees, not labor remuneration only.
    "fees_labor": _definition(
        "价款/费用",
        "请求支付合同价款、服务费或报酬",
        "设备价款",
        "支付价款",
        "工程以外价款",
        "支付服务费",
        "支付报酬",
        "支付费用",
        "尾款",
    ),
}

LABOR_CLAIMS = {
    "labor_relationship": _definition(
        "确认劳动关系", "请求确认劳动关系成立或存续", "确认劳动关系", "劳动关系"
    ),
    "wage_payment": _definition(
        "工资与劳动报酬",
        "请求支付工资、加班费或二倍工资差额",
        "支付工资",
        "工资",
        "工资差额",
        "二倍工资",
        "加班费",
        "劳动报酬",
    ),
    "economic_compensation": _definition(
        "经济补偿", "请求支付解除或终止劳动关系的经济补偿", "经济补偿", "补偿金"
    ),
    "unlawful_termination_compensation": _definition(
        "违法解除赔偿", "请求支付违法解除或终止赔偿金", "违法解除", "赔偿金", "赔偿请求"
    ),
    "reinstatement": _definition(
        "恢复劳动关系", "请求继续履行劳动合同或恢复劳动关系", "恢复劳动关系", "继续履行劳动合同"
    ),
    "social_insurance": _definition(
        "社会保险待遇", "请求补缴社会保险或承担待遇损失", "补缴社保", "社会保险", "社保待遇"
    ),
}

CONSTRUCTION_CLAIMS = {
    "construction_payment": _definition(
        "工程价款", "请求支付进度款、结算款或欠付工程价款", "工程价款", "工程款", "进度款", "结算款"
    ),
    "quality_repair": _definition(
        "质量修复责任", "请求返修、修复或承担质量责任", "返修", "修复", "质量责任"
    ),
    "delay_liability": _definition(
        "工期责任",
        "请求承担逾期竣工、停工或工期延误责任",
        "工期违约",
        "逾期竣工",
        "延误损失",
        "工期责任",
    ),
    "construction_termination": _definition(
        "工程合同解除", "请求解除建设工程合同", "解除施工合同", "解除建设工程合同", "请求解除"
    ),
    "construction_settlement": _definition(
        "解除后清算", "请求返还、折价补偿或完成工程清算", "工程清算", "解除后清算", "返还工程款"
    ),
    "priority_payment_right": _definition(
        "工程价款优先受偿", "请求确认或行使建设工程价款优先受偿权", "优先受偿", "工程价款优先权"
    ),
}

GENERAL_CLAIMS = {
    "confirm_right": _definition(
        "确认权利", "请求确认权利、身份或法律关系", "请求确认", "确认权利", "确认法律关系"
    ),
    "performance": _definition(
        "履行义务", "请求履行非合同或一般民事义务", "请求履行", "停止侵害", "排除妨碍"
    ),
    "payment": _definition(
        "给付与返还", "请求支付、返还款项或特定物", "请求支付", "请求返还", "返还", "补偿"
    ),
    "damages": _definition(
        "损害赔偿", "请求赔偿明确主张的损失", "请求赔偿", "赔偿损失", "赔偿请求"
    ),
    "injunction": _definition(
        "行为保全或禁令", "请求停止、禁止或采取特定行为", "停止侵害", "禁止", "行为保全"
    ),
    "other_review_required": _definition(
        "其他请求", "无法安全归类、需要律师确认的请求", "其他请求"
    ),
}


DEFAULT_CLAIM_FRAMEWORK_REGISTRY = ClaimFrameworkRegistry(
    (
        ClaimFramework(
            key="contract",
            domain="contract",
            case_type_terms=("合同", "买卖", "技术服务"),
            definitions=CONTRACT_CLAIMS,
            controlled_generation_compatible=True,
            cg_category_map={key: key for key in CONTRACT_CLAIMS},
        ),
        ClaimFramework(
            key="labor",
            domain="labor",
            case_type_terms=("劳动", "劳务仲裁"),
            definitions=LABOR_CLAIMS,
            controlled_generation_compatible=True,
            cg_category_map={
                "labor_relationship": "confirm_legal_relationship",
                "wage_payment": "performance",
                "economic_compensation": "breach_damages",
                "unlawful_termination_compensation": "breach_damages",
                "reinstatement": "performance",
                "social_insurance": "performance",
            },
        ),
        ClaimFramework(
            key="construction",
            domain="construction",
            case_type_terms=("建设工程", "施工合同", "工程价款", "工程施工"),
            definitions=CONSTRUCTION_CLAIMS,
            controlled_generation_compatible=False,
        ),
        ClaimFramework(
            key="general",
            domain="general",
            case_type_terms=(),
            definitions=GENERAL_CLAIMS,
            controlled_generation_compatible=False,
        ),
    )
)
