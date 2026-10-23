from __future__ import annotations

import sys
import types

import pytest

from app.services.llm import gateway
from app.services.llm.config import ProviderConfig


def provider_config(*, protocol: str = "openai") -> ProviderConfig:
    return ProviderConfig(
        name="test-provider",
        label="Test Provider",
        api_key="test-key",
        model="test-model",
        base_url="https://example.invalid/v1",
        protocol=protocol,
        supports_json_schema=False,
        source="test",
    )


@pytest.mark.parametrize(
    ("raw_value", "expected"),
    [
        ("", gateway.DEFAULT_LLM_TIMEOUT_SECONDS),
        ("invalid", gateway.DEFAULT_LLM_TIMEOUT_SECONDS),
        ("0.2", 1.0),
        ("12.5", 12.5),
        ("120", gateway.MAX_LLM_TIMEOUT_SECONDS),
    ],
)
def test_llm_timeout_is_configurable_and_bounded(
    raw_value: str,
    expected: float,
) -> None:
    assert gateway.llm_timeout_seconds(
        {"LLM_REQUEST_TIMEOUT_SECONDS": raw_value}
    ) == expected


def test_openai_compatible_client_uses_single_bounded_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    constructor: dict[str, object] = {}

    class Completions:
        @staticmethod
        def create(**_kwargs):
            message = types.SimpleNamespace(content="{}")
            return types.SimpleNamespace(
                choices=[types.SimpleNamespace(message=message)],
                usage=None,
            )

    class OpenAI:
        def __init__(self, **kwargs):
            constructor.update(kwargs)
            self.chat = types.SimpleNamespace(completions=Completions())

    monkeypatch.setenv("LLM_REQUEST_TIMEOUT_SECONDS", "14")
    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=OpenAI))

    gateway.LLMGateway._openai_compatible(
        provider_config(),
        [{"role": "user", "content": "test"}],
        None,
    )

    assert constructor["timeout"] == 14.0
    assert constructor["max_retries"] == 0


def test_anthropic_request_uses_same_bounded_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class Response:
        @staticmethod
        def raise_for_status() -> None:
            return None

        @staticmethod
        def json() -> dict[str, object]:
            return {
                "content": [{"type": "text", "text": "{}"}],
                "usage": {},
            }

    def post(*_args, **kwargs):
        captured.update(kwargs)
        return Response()

    monkeypatch.setenv("LLM_REQUEST_TIMEOUT_SECONDS", "16")
    monkeypatch.setitem(sys.modules, "httpx", types.SimpleNamespace(post=post))

    gateway.LLMGateway._anthropic(
        provider_config(protocol="anthropic"),
        [{"role": "user", "content": "test"}],
        None,
    )

    assert captured["timeout"] == 16.0
