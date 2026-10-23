from __future__ import annotations

import json
from dataclasses import dataclass

from ..providers.base import ReasoningProviderRequest
from .contract_reasoning_v1 import PromptRegistry


@dataclass(frozen=True)
class ControlledPromptDefinition:
    version: str
    framework_code: str
    system_instruction: str

    def render_user_message(self, request: ReasoningProviderRequest) -> str:
        payload = {
            "framework_code": request.framework_code,
            "methodology_version": request.methodology_version,
            "case_context": request.context.model_dump(mode="json"),
            "claim_options": [
                {
                    "claim_type": template.code,
                    "label": template.label,
                    "applicability_signals": list(template.applicability_signals),
                    "exclusion_signals": list(template.exclusion_signals),
                    "compatible_reliefs": list(template.compatible_reliefs),
                    "required_element_assessment_count": len(template.elements),
                    "required_element_indices": list(range(len(template.elements))),
                    "elements": [
                        {
                            "element_index": index,
                            "name": element.name,
                            "legal_question": element.legal_question,
                        }
                        for index, element in enumerate(template.elements)
                    ],
                }
                for template in request.claim_templates
            ],
            "supported_defenses": list(request.supported_defenses),
        }
        return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


CONTROLLED_REASONING_PROMPT_V1 = ControlledPromptDefinition(
    version="contract-reasoning.controlled.prompt.v1.1",
    framework_code="contract.breach_liability.v1",
    system_instruction=(
        "你是受控合同法律推理引擎。只返回符合指定 ControlledReasoningDraft JSON Schema 的 JSON 对象。"
        "从 claim_options 中选择 claim_type；不得输出 claim_key。每个 claim 的 element_assessments 必须与所选"
        " claim option 的 elements 数量和顺序完全一致。required_element_assessment_count 是该请求权必须输出的"
        " element_assessments 精确数量，required_element_indices 是必须逐项覆盖且按相同顺序排列的完整索引集合。"
        "不得省略、合并、筛选或重排任何 element；不得只输出有事实支持或你认为关键的 element。即使缺少事实或"
        "无法判断，也必须为对应索引输出一个完整 assessment，并使用 fact_status=unknown、assessment=uncertain。"
        "返回前必须逐个 claim 核对 element_assessments 数组长度等于 required_element_assessment_count，并确保数组"
        "位置与 element_index 一一对应；不要在 assessment 对象中输出 element_index。你只判断 fact_status、"
        "assessment、reasoning、"
        "evidence_need、research_question，不得输出 element_key、template_version、element_type、name、"
        "legal_question 或 burden_party。fact_links 使用 claim_index、element_index 和 fact_id 表达关联意图。"
        "issue_nodes 使用 claim_index、可选 element_index、可选 parent_issue_index 以及争点内容；不得输出"
        " node_key、claim_key、element_key 或 parent_node_key。禁止生成任何 Schema 未定义字段。"
        "不要返回 Markdown、Schema、分析过程或 JSON 之外的文字。"
    ),
)

DEFAULT_CONTROLLED_PROMPT_REGISTRY = PromptRegistry((CONTROLLED_REASONING_PROMPT_V1,))

__all__ = [
    "CONTROLLED_REASONING_PROMPT_V1",
    "ControlledPromptDefinition",
    "DEFAULT_CONTROLLED_PROMPT_REGISTRY",
]
