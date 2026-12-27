from app.services.llm.config import LLM_PROVIDERS, get_active_provider, normalize_provider


def test_provider_catalog_includes_multi_vendor_byok_options() -> None:
    assert set(LLM_PROVIDERS) == {
        "openai",
        "claude",
        "glm",
        "deepseek",
        "kimi",
        "qwen",
        "doubao",
        "gemini",
    }
    assert normalize_provider("dashscope") == "qwen"
    assert normalize_provider("ark") == "doubao"
    assert normalize_provider("google") == "gemini"


def test_new_providers_resolve_official_openai_compatible_endpoints() -> None:
    fixtures = {
        "qwen": (
            "DASHSCOPE_API_KEY",
            "qwen-plus",
            "https://dashscope.aliyuncs.com/compatible-mode/v1",
        ),
        "doubao": (
            "ARK_API_KEY",
            "doubao-seed-1-6-251015",
            "https://ark.cn-beijing.volces.com/api/v3",
        ),
        "gemini": (
            "GEMINI_API_KEY",
            "gemini-3.6-flash",
            "https://generativelanguage.googleapis.com/v1beta/openai",
        ),
    }
    for provider, (key_name, model, base_url) in fixtures.items():
        config = get_active_provider(
            environment={"LLM_PROVIDER": provider, key_name: "test-provider-key"}
        )
        assert config.name == provider
        assert config.api_key == "test-provider-key"
        assert config.model == model
        assert config.base_url == base_url
        assert config.protocol == "openai"
