from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services.llm.config import get_active_provider
from app.services.secret_store import (
    SecretStoreError,
    delete_provider_secret,
    resolve_provider_secret,
    save_provider_secret,
)


@pytest.fixture()
def db() -> Session:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def environment(**extra: str) -> dict[str, str]:
    return {
        "API_KEY_ENCRYPTION_SECRET": Fernet.generate_key().decode("ascii"),
        "LLM_PROVIDER": "deepseek",
        "DEEPSEEK_MODEL": "deepseek-v4-flash",
        **extra,
    }


def test_provider_secret_is_encrypted_and_resolved_without_plaintext(db: Session) -> None:
    values = environment()
    raw_secret = "test-provider-key-123456"

    saved = save_provider_secret(
        db,
        provider="deepseek",
        api_key=raw_secret,
        environment=values,
    )
    stored = (
        db.query(models.SystemSetting)
        .filter(models.SystemSetting.key == "secret.llm.deepseek")
        .one()
    )
    resolved = resolve_provider_secret(
        db,
        provider="deepseek",
        environment=values,
        environment_key="DEEPSEEK_API_KEY",
    )

    assert raw_secret not in stored.value
    assert saved.hint == "••••3456"
    assert resolved.value == raw_secret
    assert resolved.source == "database"
    assert resolved.configured is True


def test_active_provider_prefers_encrypted_database_key(db: Session) -> None:
    values = environment(DEEPSEEK_API_KEY="environment-provider-key")
    save_provider_secret(
        db,
        provider="deepseek",
        api_key="database-provider-key",
        environment=values,
    )

    config = get_active_provider(db=db, environment=values)

    assert config.api_key == "database-provider-key"
    assert config.key_source == "database"
    assert config.key_hint == "••••-key"


def test_delete_reveals_environment_fallback_without_returning_database_key(db: Session) -> None:
    values = environment(DEEPSEEK_API_KEY="environment-provider-key")
    save_provider_secret(
        db,
        provider="deepseek",
        api_key="database-provider-key",
        environment=values,
    )

    delete_provider_secret(db, provider="deepseek")
    resolved = resolve_provider_secret(
        db,
        provider="deepseek",
        environment=values,
        environment_key="DEEPSEEK_API_KEY",
    )

    assert resolved.value == "environment-provider-key"
    assert resolved.source == "environment"
    assert resolved.hint == "••••-key"


def test_save_fails_closed_without_encryption_secret(db: Session) -> None:
    with pytest.raises(SecretStoreError) as error:
        save_provider_secret(
            db,
            provider="deepseek",
            api_key="test-provider-key",
            environment={},
        )

    assert error.value.code == "secret_store_not_configured"


def test_stored_secret_is_unavailable_with_the_wrong_master_key(db: Session) -> None:
    values = environment()
    save_provider_secret(
        db,
        provider="deepseek",
        api_key="database-provider-key",
        environment=values,
    )
    wrong_values = {**values, "API_KEY_ENCRYPTION_SECRET": Fernet.generate_key().decode("ascii")}

    resolved = resolve_provider_secret(
        db,
        provider="deepseek",
        environment=wrong_values,
        environment_key="DEEPSEEK_API_KEY",
    )

    assert resolved.configured is False
    assert resolved.source == "unavailable"
    assert resolved.value == ""
