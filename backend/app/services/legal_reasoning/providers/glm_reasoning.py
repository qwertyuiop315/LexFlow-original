from __future__ import annotations

import json
from typing import Any

from .controlled_external import ControlledExternalReasoningProvider
from .external_base import extract_openai_compatible_content


class GLMReasoningProvider(ControlledExternalReasoningProvider):
    provider_code = "GLM_REASONING"

    def _request_payload(self, *, system_instruction: str, user_message: str) -> dict[str, Any]:
        schema_instruction = json.dumps(
            self.output_schema,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return {
            "model": self.model_name,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        f"{system_instruction}\n"
                        "以下 JSON Schema 仅用于定义 ControlledReasoningDraft 答案结构，不是需要返回的数据。\n"
                        "<JSON_SCHEMA_REFERENCE>\n"
                        f"{schema_instruction}\n"
                        "</JSON_SCHEMA_REFERENCE>\n"
                        "严禁复制、复述或返回 JSON Schema 本身。答案根对象只能包含 claims、fact_links、issue_nodes。"
                        "答案中严禁出现 $defs、$schema、properties、required、type、title 等 Schema 关键字。"
                        "请根据用户消息中的案件上下文填写候选推理数据；第一个字符必须是 {，最后一个字符必须是 }。"
                    ),
                },
                {"role": "user", "content": user_message},
            ],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }

    def _extract_content(self, response: dict[str, Any]) -> str | dict[str, Any]:
        return extract_openai_compatible_content(response)
