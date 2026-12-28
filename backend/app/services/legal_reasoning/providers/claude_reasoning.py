from __future__ import annotations

from typing import Any

from ..errors import PROVIDER_INVALID_RESPONSE, LegalReasoningRuntimeError
from .external_base import ExternalReasoningProvider
from .structured_output import CONTRACT_REASONING_JSON_SCHEMA


class ClaudeReasoningProvider(ExternalReasoningProvider):
    provider_code = "CLAUDE_REASONING"

    def _extra_headers(self) -> dict[str, str]:
        return {"anthropic-version": "2023-06-01"}

    def _request_payload(self, *, system_instruction: str, user_message: str) -> dict[str, Any]:
        return {
            "model": self.model_name,
            "max_tokens": 8192,
            "temperature": 0,
            "system": system_instruction,
            "messages": [{"role": "user", "content": user_message}],
            "output_config": {
                "format": {
                    "type": "json_schema",
                    "schema": CONTRACT_REASONING_JSON_SCHEMA,
                }
            },
        }

    def _extract_content(self, response: dict[str, Any]) -> str | dict[str, Any]:
        blocks = response.get("content")
        if not isinstance(blocks, list):
            raise LegalReasoningRuntimeError(
                PROVIDER_INVALID_RESPONSE,
                "Claude response did not contain content blocks.",
            )
        text_blocks = [
            block.get("text")
            for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        text_blocks = [value for value in text_blocks if isinstance(value, str)]
        if len(text_blocks) != 1:
            raise LegalReasoningRuntimeError(
                PROVIDER_INVALID_RESPONSE,
                "Claude response must contain exactly one structured text block.",
            )
        return text_blocks[0]
