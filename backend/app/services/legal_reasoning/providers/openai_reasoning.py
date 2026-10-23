from __future__ import annotations

from typing import Any

from .external_base import ExternalReasoningProvider, extract_openai_compatible_content
from .structured_output import CONTRACT_REASONING_JSON_SCHEMA
from .transport import JsonTransport


class OpenAIReasoningProvider(ExternalReasoningProvider):
    provider_code = "OPENAI_REASONING"

    def __init__(self, transport: JsonTransport, *, model_name: str) -> None:
        super().__init__(transport, model_name=model_name)

    def _request_payload(self, *, system_instruction: str, user_message: str) -> dict[str, Any]:
        return {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_message},
            ],
            "temperature": 0,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "contract_reasoning_candidate",
                    "strict": False,
                    "schema": CONTRACT_REASONING_JSON_SCHEMA,
                },
            },
        }

    def _extract_content(self, response: dict[str, Any]) -> str | dict[str, Any]:
        return extract_openai_compatible_content(response)
