from .contract_reasoning_v1 import (
    CONTRACT_REASONING_PROMPT_V1,
    PromptDefinition,
    PromptRegistry,
)
from .contract_reasoning_v2 import CONTRACT_REASONING_PROMPT_V2
from .controlled_reasoning_v1 import (
    CONTROLLED_REASONING_PROMPT_V1,
    DEFAULT_CONTROLLED_PROMPT_REGISTRY,
    ControlledPromptDefinition,
)

DEFAULT_REASONING_PROMPT_REGISTRY = PromptRegistry((CONTRACT_REASONING_PROMPT_V2,))

__all__ = [
    "CONTRACT_REASONING_PROMPT_V1",
    "CONTRACT_REASONING_PROMPT_V2",
    "CONTROLLED_REASONING_PROMPT_V1",
    "ControlledPromptDefinition",
    "DEFAULT_CONTROLLED_PROMPT_REGISTRY",
    "DEFAULT_REASONING_PROMPT_REGISTRY",
    "PromptDefinition",
    "PromptRegistry",
]
