"""启动检查：生产环境安全配置不全，或数据库结构版本不符时，拒绝启动。"""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import inspect, text

from ..database import engine
from .secret_store import SecretStoreError, validate_encryption_secret

EXPECTED_ALEMBIC_REVISION = "0030_case_ids"


def verify_runtime_configuration(environment: dict[str, str] | None = None) -> None:
    values = environment if environment is not None else os.environ
    runtime = values.get("LEXFLOW_ENV", "development").strip().lower()
    if runtime not in {"production", "prod"}:
        return
    required = (
        "LEXFLOW_ACCESS_TOKEN",
        "ADMIN_SETTINGS_TOKEN",
        "API_KEY_ENCRYPTION_SECRET",
    )
    missing = [name for name in required if not values.get(name, "").strip()]
    if missing:
        raise RuntimeError(f"生产环境缺少安全配置：{', '.join(missing)}")
    weak = [
        name
        for name in ("LEXFLOW_ACCESS_TOKEN", "ADMIN_SETTINGS_TOKEN")
        if len(values.get(name, "").strip()) < 24
    ]
    if weak:
        raise RuntimeError(f"生产环境安全口令长度不足：{', '.join(weak)}")
    try:
        validate_encryption_secret(values)
    except SecretStoreError as exc:
        raise RuntimeError("生产环境 API_KEY_ENCRYPTION_SECRET 无效") from exc
    storage_provider = values.get("STORAGE_PROVIDER", "local").strip().lower()
    ephemeral_allowed = values.get("ALLOW_EPHEMERAL_STORAGE", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    persistent_local = (
        values.get("ALLOW_PERSISTENT_LOCAL_STORAGE", "false").strip().lower() == "true"
    )
    if persistent_local:
        upload_path = Path(values.get("UPLOAD_DIR", ""))
        if not values.get("UPLOAD_DIR", "").strip() or not upload_path.is_absolute():
            raise RuntimeError("持久化本地存储要求绝对路径 UPLOAD_DIR 和挂载的数据卷")
    if storage_provider in {"local", "filesystem"} and not (ephemeral_allowed or persistent_local):
        raise RuntimeError("生产环境不得使用临时本地存储")
    storage_requirements = {
        "vercel_blob": ("BLOB_READ_WRITE_TOKEN",),
        "blob": ("BLOB_READ_WRITE_TOKEN",),
        "r2": ("S3_ENDPOINT_URL", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY", "S3_BUCKET_NAME"),
        "s3": ("S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY", "S3_BUCKET_NAME"),
    }
    if storage_provider not in {"local", "filesystem", *storage_requirements}:
        raise RuntimeError(f"生产环境存储 Provider 无效：{storage_provider}")
    storage_missing = [
        name
        for name in storage_requirements.get(storage_provider, ())
        if not values.get(name, "").strip()
    ]
    if storage_missing:
        raise RuntimeError(f"生产环境存储配置不完整：{', '.join(storage_missing)}")
    if values.get("LEXFLOW_SEED_DEMO", "false").strip().lower() in {"1", "true", "yes", "on"}:
        raise RuntimeError("生产环境不得启用 LEXFLOW_SEED_DEMO")
    if values.get("ALLOW_LOCAL_AI_FALLBACK", "false").strip().lower() in {"1", "true", "yes", "on"}:
        raise RuntimeError("生产环境不得启用 ALLOW_LOCAL_AI_FALLBACK")


def verify_database_revision(bind=engine) -> None:
    """Refuse startup on unversioned or partially upgraded schemas."""
    inspector = inspect(bind)
    if "alembic_version" not in inspector.get_table_names():
        raise RuntimeError("数据库尚未纳入 Alembic 管理，请先执行经审计的数据迁移方案")
    with bind.connect() as connection:
        revisions = (
            connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
        )
    if revisions != [EXPECTED_ALEMBIC_REVISION]:
        actual = ", ".join(revisions) or "<empty>"
        raise RuntimeError(
            f"数据库 Alembic revision 为 {actual}，应用要求 {EXPECTED_ALEMBIC_REVISION}；请先完成正式迁移"
        )

    if inspector.has_table("firm_members"):
        from sqlalchemy.orm import Session

        from ..api.firm import verify_configuration

        with Session(bind) as db:
            verify_configuration(db)
