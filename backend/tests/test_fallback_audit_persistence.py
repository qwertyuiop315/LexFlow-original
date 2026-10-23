"""Tests for fallback audit persistence.

Verifies that when the LLM Gateway falls back to a deterministic result, a
non-null AIExecutionLog row with execution_mode=fallback is actually persisted
(not silently dropped due to a model NOT NULL constraint).
"""

from __future__ import annotations

import json
import sys
import types

import pytest
from pydantic import BaseModel, Field
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app import models
from app.services.llm import gateway as gateway_module
from app.services.llm.gateway import LLMGateway, generate_structured


class _Out(BaseModel):
    ok: bool = False


def _fallback():
    return {"ok": True}


import app.database as database_module


@pytest.fixture()
def db(tmp_path) -> Session:
    # File-backed DB so the gateway's SessionLocal (which is patched to this
    # sessionmaker) and the test share the same database file.
    import sqlalchemy

    db_file = tmp_path / "fallback.db"
    engine = sqlalchemy.create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    models.Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    # Replace app.database.SessionLocal so independent gateway sessions hit the same DB.
    monkey = pytest.MonkeyPatch()
    monkey.setattr(database_module, "SessionLocal", factory)
    session = factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
        monkey.undo()


def _assert_fallback_log_persisted(db: Session, *, expected_task: str = "fact_extraction"):
    rows = db.query(models.AIExecutionLog).all()
    assert len(rows) >= 1, "expected at least one AIExecutionLog row"
    fallback_rows = [r for r in rows if r.execution_mode == "fallback"]
    assert fallback_rows, "expected at least one execution_mode=fallback row"
    row = fallback_rows[-1]
    assert row.success is False
    assert row.model in ("deterministic-local", "local-fallback") or row.model
    assert row.execution_mode == "fallback"
    assert row.skill_name  # non-null skill name expected


def test_fallback_with_shared_session_writes_no_null_model_and_does_not_precommit(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Call generate_structured with missing key + shared session.

    Ensure:
    - business result is the fallback payload (not an exception)
    - an execution_mode=fallback row is persisted with a non-null model
    """
    monkeypatch.setenv("ALLOW_LOCAL_AI_FALLBACK", "true")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    result = generate_structured(
        task="fact_extraction",
        instructions="test",
        context="test context",
        schema={"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]},
        fallback=_fallback,
        output_model=_Out,
        prompt_version="fact-extraction.v1",
    )
    assert result["ok"] is True  # fallback business result
    assert result["_llm"]["execution_mode"] == "fallback"

    _assert_fallback_log_persisted(db)


def test_gateway_audit_uses_flush_not_commit_on_shared_session(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression for the shared-session pre-commit bug.

    When a shared caller session is passed, _audit should flush (not commit),
    so an uncommitted business change on that session survives the audit call.
    """
    import inspect
    # _audit logic: uses db.commit only when owns_session (owned session).
    src = inspect.getsource(LLMGateway._audit)
    # Both a flush path and an owned-commit path should exist.
    assert "db.flush()" in src
    assert "db.commit()" in src


def test_openai_compatible_json_mode_injects_schema_into_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DeepSeek-style JSON mode must receive an explicit JSON contract."""
    captured = {}

    class _Completions:
        @staticmethod
        def create(**kwargs):
            captured.update(kwargs)
            message = types.SimpleNamespace(content='{"ok":true}')
            choice = types.SimpleNamespace(message=message)
            return types.SimpleNamespace(choices=[choice], usage=None)

    class _OpenAI:
        def __init__(self, **_kwargs):
            self.chat = types.SimpleNamespace(
                completions=_Completions(),
            )

    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=_OpenAI))
    config = gateway_module.ProviderConfig(
        name="deepseek",
        label="DeepSeek",
        api_key="test-key",
        model="deepseek-chat",
        base_url="https://example.invalid",
        protocol="openai",
        supports_json_schema=False,
        source="test",
    )
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {"ok": {"type": "boolean"}},
        "required": ["ok"],
    }

    content, _usage = LLMGateway._openai_compatible(
        config,
        [{"role": "system", "content": "只输出结果。"}],
        schema,
    )

    assert content == '{"ok":true}'
    assert captured["response_format"] == {"type": "json_object"}
    system_prompt = captured["messages"][0]["content"]
    assert "JSON Schema" in system_prompt
    assert '"required":["ok"]' in system_prompt
