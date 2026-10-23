from __future__ import annotations

from .glm_reasoning import GLMReasoningProvider


class DeepSeekReasoningProvider(GLMReasoningProvider):
    provider_code = "DEEPSEEK_REASONING"


class KimiReasoningProvider(GLMReasoningProvider):
    provider_code = "KIMI_REASONING"
