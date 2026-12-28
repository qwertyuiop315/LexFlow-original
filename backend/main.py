"""Vercel Services entrypoint for the LexFlow FastAPI application.

Current Vercel Services rewrites preserve the original request path.  The
production entrypoint therefore mounts the existing application at ``/api``;
the core application remains unprefixed for ``uvicorn app.main:app`` and the
existing Render deployment.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI


def configure_vercel_preview_database() -> None:
    """Copy the fictional preview dataset into Vercel's writable /tmp volume."""
    if os.getenv("LEXFLOW_BOOTSTRAP_DATABASE", "false").strip().lower() not in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return
    template = Path(__file__).with_name("lexflow-template.db")
    target = Path("/tmp/lexflow.db")
    if not template.is_file():
        raise RuntimeError("Vercel preview database template is missing")
    if not target.exists():
        shutil.copy2(template, target)
    os.environ["DATABASE_URL"] = "sqlite:////tmp/lexflow.db"
    os.environ.setdefault("STORAGE_PROVIDER", "local")
    os.environ.setdefault("UPLOAD_DIR", "/tmp/lexflow-uploads")


configure_vercel_preview_database()

# app 在导入时就会读取 DATABASE_URL，所以必须先完成上面的设置再导入。
from app.main import app as core_app  # noqa: E402


def create_vercel_app(application: FastAPI) -> FastAPI:
    """Mount *application* under the public Services rewrite path.

    Starlette does not run a mounted sub-application's lifespan by itself.
    Delegating the wrapper lifespan keeps LexFlow's database revision guard and
    any future startup/shutdown hooks active in the Vercel runtime.
    """

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with application.router.lifespan_context(application):
            yield

    wrapper = FastAPI(
        title="LexFlow Vercel API",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    wrapper.mount("/api", application, name="api")
    return wrapper


app = create_vercel_app(core_app)

__all__ = ["app", "core_app", "create_vercel_app"]
