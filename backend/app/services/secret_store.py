from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from .. import models

_PROVIDER_SECRET_PREFIX = "secret.llm."


class SecretStoreError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class SecretResolution:
    value: str
    source: str
    hint: str | None
    configured: bool


def provider_secret_key(provider: str) -> str:
    normalized = provider.strip().lower()
    if not normalized or len(normalized) > 40 or not normalized.replace("_", "").isalnum():
        raise SecretStoreError("模型服务名称无效。", code="invalid_provider")
    return f"{_PROVIDER_SECRET_PREFIX}{normalized}"


def resolve_provider_secret(
    db: Session | None,
    *,
    provider: str,
    environment: Mapping[str, str],
    environment_key: str,
) -> SecretResolution:
    if db is not None:
        stored = (
            db.query(models.SystemSetting)
            .filter(models.SystemSetting.key == provider_secret_key(provider))
            .one_or_none()
        )
        if stored is not None:
            try:
                value = (
                    _fernet(environment)
                    .decrypt(stored.value.encode("ascii"))
                    .decode("utf-8")
                    .strip()
                )
            except (InvalidToken, UnicodeDecodeError, UnicodeEncodeError, SecretStoreError):
                return SecretResolution(value="", source="unavailable", hint=None, configured=False)
            if value:
                return SecretResolution(
                    value=value, source="database", hint=_key_hint(value), configured=True
                )
            return SecretResolution(value="", source="unavailable", hint=None, configured=False)

    environment_value = environment.get(environment_key, "").strip()
    if environment_value:
        return SecretResolution(
            value=environment_value,
            source="environment",
            hint=_key_hint(environment_value),
            configured=True,
        )
    return SecretResolution(value="", source="none", hint=None, configured=False)


def save_provider_secret(
    db: Session,
    *,
    provider: str,
    api_key: str,
    environment: Mapping[str, str],
) -> SecretResolution:
    value = api_key.strip()
    if len(value) < 8 or len(value) > 4096 or "\n" in value or "\r" in value:
        raise SecretStoreError("API Key 格式无效。", code="invalid_api_key")

    encrypted = _fernet(environment).encrypt(value.encode("utf-8")).decode("ascii")
    setting_key = provider_secret_key(provider)
    setting = (
        db.query(models.SystemSetting).filter(models.SystemSetting.key == setting_key).one_or_none()
    )
    if setting is None:
        db.add(models.SystemSetting(key=setting_key, value=encrypted))
    else:
        setting.value = encrypted
    db.commit()
    return SecretResolution(value=value, source="database", hint=_key_hint(value), configured=True)


def delete_provider_secret(db: Session, *, provider: str) -> None:
    setting = (
        db.query(models.SystemSetting)
        .filter(models.SystemSetting.key == provider_secret_key(provider))
        .one_or_none()
    )
    if setting is not None:
        db.delete(setting)
        db.commit()


def validate_encryption_secret(environment: Mapping[str, str]) -> None:
    _fernet(environment)


def _fernet(environment: Mapping[str, str]) -> Fernet:
    encryption_secret = environment.get("API_KEY_ENCRYPTION_SECRET", "").strip()
    if not encryption_secret:
        raise SecretStoreError(
            "密钥保险箱尚未初始化，请先配置 API_KEY_ENCRYPTION_SECRET。",
            code="secret_store_not_configured",
        )
    try:
        return Fernet(encryption_secret.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise SecretStoreError(
            "密钥保险箱配置无效，请管理员重新生成加密主密钥。",
            code="secret_store_invalid_key",
        ) from exc


def _key_hint(value: str) -> str:
    return f"••••{value[-4:]}"
