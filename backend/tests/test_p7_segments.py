"""Offline contract checks for the long-material extraction boundary."""

import json

import pytest

from app.services.facts import segments
from app.services.llm.gateway import LLMGateway, LLMGatewayError, reading_budget


@pytest.mark.parametrize("limit", [512, 6000, 10000])
def test_million_characters_cover_every_codepoint(limit):
    text = ("第一条 明确交付范围。\r\n\r\n甲方\t支付\U0001f4c4共计500元！\n" * 40000)[
        :999998
    ] + "末尾"
    assert len(text) == 1_000_000
    spans = segments.plan(text, limit)
    assert spans[0][0] == 0
    assert spans[-1][1] == len(text)
    assert all(0 < end - start <= limit for start, end in spans)
    assert all(a[1] == b[0] for a, b in zip(spans, spans[1:], strict=False))
    assert "".join(text[i:j] for i, j in spans) == text
    assert not any(text[j - 1 : j + 1] == "\r\n" for _, j in spans)
    assert sum(segments.estimate(text[i:j]) for i, j in spans) == segments.estimate(text)


def test_edges_and_structure():
    assert segments.plan("") == []
    assert segments.plan(" " * 512, 512) == [(0, 512)]
    assert segments.plan("字" * 513, 512) == [(0, 257), (257, 513)]
    text = "甲" * 380 + "\n\n" + "乙" * 70 + "。" + "丙" * 512
    assert segments.plan(text, 512)[0] == (0, 382)
    assert segments.estimate("ABC甲💬") == 10


@pytest.mark.parametrize("limit", [511, 10001, True, 512.0])
def test_bad_limit(limit):
    with pytest.raises(ValueError):
        segments.plan("甲", limit)


def answer(quote="末笔付款", count=1):
    return {
        "case_summary": "",
        "parties": {"claimant": "", "employer": "", "other_parties": []},
        "key_facts": [
            {"category": "支付", "content": f"第{i}笔", "quote": quote, "confidence": "中"}
            for i in range(count)
        ],
        "timeline": [],
        "pending_facts": [],
        "saturated": False,
    }


def mock_model(monkeypatch, response):
    calls = []

    def generate(self, **kw):
        calls.append(kw)
        return json.dumps(response), {"model": "stub", "provider": "isolated"}

    monkeypatch.setattr(LLMGateway, "generate", generate)
    return calls


def test_structured_contract_allows_empty_and_checks_saturation(monkeypatch):
    text = "材料" * 4998 + "末笔付款"
    calls = mock_model(monkeypatch, answer(count=segments.MAX_FACTS))
    result = segments.extract("合同", text)
    assert result["saturated"] is True
    assert result["_llm"]["execution_mode"] == "llm"
    assert result["_llm"]["attempts"] == 1
    assert calls[0]["messages"][1]["content"].endswith(text)
    assert calls[0]["prompt_version"] == segments.PROMPT_VERSION
    schema = calls[0]["json_schema"]
    for definition in (schema, *schema["$defs"].values()):
        assert definition["additionalProperties"] is False
        assert set(definition["properties"]) == set(definition["required"])
    mock_model(monkeypatch, answer(count=0))
    empty = segments.extract("合同", "附录目录")
    assert empty["key_facts"] == [] and not empty["saturated"]


@pytest.mark.parametrize("quote", [" ", "另一段的引文", "末笔 付款"])
def test_unlocatable_quote_fails_whole_segment(monkeypatch, quote):
    mock_model(monkeypatch, answer(quote))
    with pytest.raises(LLMGatewayError) as caught:
        segments.extract("合同", " 末笔付款")
    assert caught.value.code == "segment_quote_mismatch"
    assert quote.strip() == "" or quote not in str(caught.value)


def test_schema_retry(monkeypatch):
    response = answer()
    del response["key_facts"][0]["quote"]
    calls = mock_model(monkeypatch, response)
    with pytest.raises(LLMGatewayError) as caught:
        segments.extract("合同", "末笔付款")
    assert caught.value.code == "schema_validation_failed"
    assert len(calls) == 2


def test_reserved_read_cannot_retry_without_a_new_budget(monkeypatch):
    calls = mock_model(monkeypatch, {})
    with reading_budget(2048), pytest.raises(LLMGatewayError) as caught:
        segments.extract("合同", "末笔付款")
    assert caught.value.code == "schema_validation_failed"
    assert caught.value.attempts == len(calls) == 1


def test_fallback_is_explicit_and_includes_tail(monkeypatch):
    def offline(self, **kw):
        raise LLMGatewayError("模拟离线", code="llm_not_configured")

    monkeypatch.setattr(LLMGateway, "generate", offline)
    monkeypatch.setenv("ALLOW_LOCAL_AI_FALLBACK", "true")
    text = "头部" + "a" * 9996 + "末尾"
    result = segments.extract("合同", text)
    assert result["_llm"]["execution_mode"] == "fallback"
    assert not result["saturated"]
    assert result["key_facts"][0]["quote"].startswith("头部")
    assert result["key_facts"][-1]["quote"].endswith("末尾")
    assert all(f["quote"] == f["content"] and f["quote"] in text for f in result["key_facts"])
    monkeypatch.setenv("ALLOW_LOCAL_AI_FALLBACK", "false")
    with pytest.raises(LLMGatewayError):
        segments.extract("合同", text)


def test_saturated_fallback_requests_subdivision():
    text = "".join(f"{i:04d}" + "甲" * 350 + "\n" for i in range(28))
    assert segments._fallback(text)["saturated"] is True


def test_outside_plan_does_not_call_gateway(monkeypatch):
    calls = mock_model(monkeypatch, answer())
    for text in ("", "甲" * 10001):
        with pytest.raises(ValueError):
            segments.extract("合同", text)
    assert calls == []


@pytest.mark.parametrize("stop", ["length", "max_tokens", "tokens_used"])
def test_truncated_valid_json_is_never_accepted_or_replaced_by_fallback(monkeypatch, stop):
    from types import SimpleNamespace

    import httpx
    import openai

    from app.services.llm import gateway
    from app.services.llm.config import ProviderConfig

    provider = ProviderConfig(
        name="stub",
        label="test",
        api_key="test",
        model="isolated",
        base_url="https://invalid.invalid",
        protocol="anthropic" if stop == "max_tokens" else "openai",
        supports_json_schema=False,
        source="test",
    )
    calls = []
    audit = []
    content = json.dumps(answer())

    def reply(**kw):
        calls.append(kw["max_tokens"])
        choice = SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=stop)
        usage = SimpleNamespace(completion_tokens=2048 if stop == "tokens_used" else 42)
        return SimpleNamespace(choices=[choice], usage=usage)

    def anthropic(url, **kw):
        calls.append(kw["json"]["max_tokens"])
        data = {"stop_reason": stop, "content": [{"type": "text", "text": content}]}
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: data)

    monkeypatch.setattr(httpx, "post", anthropic)
    monkeypatch.setattr(
        openai,
        "OpenAI",
        lambda **kw: SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=reply))
        ),
    )
    monkeypatch.setattr(gateway, "get_runtime_provider", lambda: pytest.fail("changed provider"))
    monkeypatch.setattr(LLMGateway, "_audit", lambda self, *args, **kw: audit.append(args))
    monkeypatch.setenv("ALLOW_LOCAL_AI_FALLBACK", "true")
    with reading_budget(2048, provider), pytest.raises(LLMGatewayError) as caught:
        segments.extract("合同", "末笔付款")
    assert caught.value.code == "segment_output_limit"
    assert calls == [2048] and len(audit) == 1
    assert audit[0][3] is False and audit[0][-1] == "segment_output_limit"
    assert gateway._reading_provider.get() is None
