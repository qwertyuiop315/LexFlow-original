from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from ..providers.base import ReasoningProviderRequest


@dataclass(frozen=True)
class PromptDefinition:
    version: str
    framework_code: str
    system_instruction: str

    def render_user_message(self, request: ReasoningProviderRequest) -> str:
        payload = {
            "framework_code": request.framework_code,
            "methodology_version": request.methodology_version,
            "classification_code": request.classification_code,
            "case_context": request.context.model_dump(mode="json"),
            "claim_templates": [item.model_dump(mode="json") for item in request.claim_templates],
            "supported_defenses": list(request.supported_defenses),
        }
        return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class PromptRegistry:
    def __init__(self, definitions: tuple[PromptDefinition, ...]) -> None:
        by_framework: dict[str, PromptDefinition] = {}
        versions: set[str] = set()
        for definition in definitions:
            if definition.framework_code in by_framework:
                raise ValueError(f"Duplicate prompt framework: {definition.framework_code}")
            if definition.version in versions:
                raise ValueError(f"Duplicate prompt version: {definition.version}")
            by_framework[definition.framework_code] = definition
            versions.add(definition.version)
        self._by_framework: Mapping[str, PromptDefinition] = MappingProxyType(by_framework)

    def resolve(self, framework_code: str) -> PromptDefinition:
        try:
            return self._by_framework[framework_code]
        except KeyError as error:
            raise KeyError(f"No reasoning prompt registered for {framework_code}") from error


CONTRACT_REASONING_PROMPT_V1 = PromptDefinition(
    version="contract-reasoning.prompt.v1",
    framework_code="contract.breach_liability.v1",
    system_instruction=(
        "你是合同违约责任法律推理结构化引擎。服务端已经选择请求权框架，你不得改用其他法律领域或框架。"
        "只能使用输入中的已确认脱敏事实，不得补充当事人、合同、法院、金额、日期、证据或法条。"
        "请求权必须从 claim_templates 选择；每个请求权必须原样包含对应的全部服务端要件。"
        "fact_links 只能引用输入中给出的事实 ID、版本和内容哈希。"
        "争点标题应当指出具体请求权、要件、抗辩或救济问题，不得使用泛化标题。"
        "不确定时使用 unknown、uncertain 或 missing，不得用猜测补齐。"
        "本输出不是裁判预测、胜诉概率或自动法律意见，仍须律师审阅。"
        "只返回符合指定 JSON Schema 的 JSON 对象，不要返回 Markdown 或解释文字。"
    ),
)
