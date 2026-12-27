from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy.orm import Session

from ... import models
from ..secret_store import resolve_provider_secret


@dataclass(frozen=True)
class ProviderDefinition:
    code: str
    label: str
    key_env: str
    model_env: str
    default_model: str
    base_url_env: str
    default_base_url: str
    protocol: str = "openai"
    supports_json_schema: bool = False


LLM_PROVIDERS: dict[str, ProviderDefinition] = {
    "openai": ProviderDefinition(
        "openai",
        "OpenAI GPT",
        "OPENAI_API_KEY",
        "OPENAI_MODEL",
        "gpt-4o-mini",
        "OPENAI_BASE_URL",
        "https://api.openai.com/v1",
        supports_json_schema=True,
    ),
    "claude": ProviderDefinition(
        "claude",
        "Anthropic Claude",
        "ANTHROPIC_API_KEY",
        "CLAUDE_MODEL",
        "claude-sonnet-4-20250514",
        "ANTHROPIC_BASE_URL",
        "https://api.anthropic.com/v1",
        protocol="anthropic",
        supports_json_schema=True,
    ),
    "glm": ProviderDefinition(
        "glm",
        "智谱 GLM",
        "ZHIPU_API_KEY",
        "ZHIPU_MODEL",
        "glm-4-flash-250414",
        "ZHIPU_BASE_URL",
        "https://open.bigmodel.cn/api/paas/v4",
    ),
    "deepseek": ProviderDefinition(
        "deepseek",
        "DeepSeek",
        "DEEPSEEK_API_KEY",
        "DEEPSEEK_MODEL",
        "deepseek-chat",
        "DEEPSEEK_BASE_URL",
        "https://api.deepseek.com",
    ),
    "kimi": ProviderDefinition(
        "kimi",
        "Kimi / Moonshot",
        "MOONSHOT_API_KEY",
        "KIMI_MODEL",
        "moonshot-v1-8k",
        "MOONSHOT_BASE_URL",
        "https://api.moonshot.cn/v1",
    ),
    "qwen": ProviderDefinition(
        "qwen",
        "通义千问 / 阿里云百炼",
        "DASHSCOPE_API_KEY",
        "QWEN_MODEL",
        "qwen-plus",
        "DASHSCOPE_BASE_URL",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
    ),
    "doubao": ProviderDefinition(
        "doubao",
        "豆包 / 火山方舟",
        "ARK_API_KEY",
        "DOUBAO_MODEL",
        "doubao-seed-1-6-251015",
        "ARK_BASE_URL",
        "https://ark.cn-beijing.volces.com/api/v3",
    ),
    "gemini": ProviderDefinition(
        "gemini",
        "Google Gemini",
        "GEMINI_API_KEY",
        "GEMINI_MODEL",
        "gemini-3.6-flash",
        "GEMINI_BASE_URL",
        "https://generativelanguage.googleapis.com/v1beta/openai",
    ),
}

ALIASES = {
    "zhipu": "glm",
    "zhipuai": "glm",
    "moonshot": "kimi",
    "anthropic": "claude",
    "gpt": "openai",
    "dashscope": "qwen",
    "tongyi": "qwen",
    "ark": "doubao",
    "google": "gemini",
}


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    label: str
    api_key: str
    model: str
    base_url: str
    protocol: str
    supports_json_schema: bool
    source: str
    key_source: str = "environment"
    key_hint: str | None = None


def normalize_provider(value: str | None) -> str:
    code = (value or "glm").strip().lower()
    return ALIASES.get(code, code)


def get_active_provider(
    *, db: Session | None = None, environment: Mapping[str, str] | None = None
) -> ProviderConfig:
    values = environment if environment is not None else os.environ
    configured = None
    if db is not None:
        configured = (
            db.query(models.SystemSetting)
            .filter(models.SystemSetting.key == "llm.active_provider")
            .one_or_none()
        )
    code = normalize_provider(configured.value if configured else values.get("LLM_PROVIDER", "glm"))
    definition = LLM_PROVIDERS.get(code)
    if definition is None:
        raise ValueError(f"Unsupported LLM provider: {code}")
    selected_model = ""
    if db is not None:
        model_setting = (
            db.query(models.SystemSetting)
            .filter(models.SystemSetting.key == f"llm.model.{code}")
            .one_or_none()
        )
        selected_model = model_setting.value.strip() if model_setting else ""
    secret = resolve_provider_secret(
        db,
        provider=code,
        environment=values,
        environment_key=definition.key_env,
    )
    return ProviderConfig(
        name=code,
        label=definition.label,
        api_key=secret.value,
        model=selected_model
        or values.get("LLM_MODEL", "").strip()
        or values.get(definition.model_env, definition.default_model).strip(),
        base_url=values.get(definition.base_url_env, definition.default_base_url)
        .strip()
        .rstrip("/"),
        protocol=definition.protocol,
        supports_json_schema=definition.supports_json_schema,
        source="database" if configured else "environment",
        key_source=secret.source,
        key_hint=secret.hint,
    )


def get_runtime_provider(*, environment: Mapping[str, str] | None = None) -> ProviderConfig:
    """Resolve the online selection, falling back to env before migrations.

    Startup still enforces the Alembic revision. The fallback only keeps CLI
    configuration checks and isolated unit tests usable against an empty DB.
    """
    from sqlalchemy.exc import SQLAlchemyError

    from ...database import SessionLocal

    db = SessionLocal()
    try:
        return get_active_provider(db=db, environment=environment)
    except SQLAlchemyError:
        db.rollback()
        return get_active_provider(environment=environment)
    finally:
        db.close()


def save_active_provider(db: Session, *, provider: str, model: str | None = None) -> ProviderConfig:
    code = normalize_provider(provider)
    if code not in LLM_PROVIDERS:
        raise ValueError(f"Unsupported LLM provider: {code}")
    _upsert(db, "llm.active_provider", code)
    if model and model.strip():
        _upsert(db, f"llm.model.{code}", model.strip())
    db.commit()
    return get_active_provider(db=db)


def _upsert(db: Session, key: str, value: str) -> None:
    setting = db.query(models.SystemSetting).filter(models.SystemSetting.key == key).one_or_none()
    if setting is None:
        db.add(models.SystemSetting(key=key, value=value))
    else:
        setting.value = value
