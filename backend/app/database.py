import os
from collections.abc import Mapping
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import ExceptionContext
from sqlalchemy.orm import declarative_base, sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"


def resolve_database_url(environment: Mapping[str, str] | None = None) -> str:
    """Resolve the database without writing to the deployed source tree.

    Vercel provides Neon through ``DATABASE_URL`` and its function filesystem
    is read-only outside ``/tmp``.  The local ``data`` directory is needed only
    for the SQLite development fallback, so create it only on that path.
    """

    values = environment if environment is not None else os.environ
    configured = values.get("DATABASE_URL", "").strip()
    if configured:
        if configured.startswith("postgres://"):
            return configured.replace("postgres://", "postgresql://", 1)
        return configured

    runtime = values.get("LEXFLOW_ENV", "development").strip().lower()
    is_vercel = bool(values.get("VERCEL", "").strip())
    if runtime in {"production", "prod"} or is_vercel:
        raise RuntimeError(
            "DATABASE_URL is required in production and on Vercel; "
            "refusing to start with ephemeral SQLite storage"
        )

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{DATA_DIR / 'lexflow.db'}"


DATABASE_URL = resolve_database_url()

# 报错会连同语句一起写进日志；语句里的值可能是案情、密文或令牌指纹，不能带出去。
engine_options = {"pool_pre_ping": True, "hide_parameters": True}
if DATABASE_URL.startswith("sqlite"):
    engine_options["connect_args"] = {"check_same_thread": False}

engine = create_engine(DATABASE_URL, **engine_options)


@event.listens_for(engine, "handle_error")
def drop_row_from_error(context: ExceptionContext) -> None:
    """PostgreSQL 还会在报错的 DETAIL 里列出出错那一行的内容，也要去掉。"""
    for error in (context.original_exception, context.sqlalchemy_exception):
        if error and "\nDETAIL:" in str(error):
            error.args = (str(error).split("\nDETAIL:")[0],)


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
