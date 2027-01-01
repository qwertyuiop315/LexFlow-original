"""P9 HTTP, model boundary, audit and concurrency regression tests."""

import json
from dataclasses import replace

import pytest
from sqlalchemy.orm import Session
from test_p8_dossier import DOCS, URL, ok, post
from test_p8_dossier import local as local

from app import models
from app.dossier_models import CaseDossier
from app.services import agent_review, dossier
from app.services.llm.config import get_active_provider
from app.services.llm.gateway import LLMGateway


def review(client, rev, **kw):
    return post(client, "agents", rev, query="A项目交付日期", **kw)


def test_local_reopen_and_erase(local, monkeypatch):
    client, engine = local
    monkeypatch.setattr(dossier, "get_active_provider", lambda **kw: pytest.fail("provider lookup"))
    assert review(client, "empty").status_code == 409
    rev = ok(post(client, "build"))["revision"]
    for extra in ({"mode": "cloud"}, {"quotes": ["其他原文"]}, {"mode": True}):
        assert review(client, rev, **extra).status_code == 422
    for q in ("  ", "甲" * 501):
        assert post(client, "agents", rev, query=q).status_code == 422
    state = ok(review(client, rev))
    assert review(client, rev).status_code == 409
    report = state["agent_reports"][0]
    assert report["mode"] == "local" and report["coverage"]["passages"] == 3
    assert any(f["kind"] == "difference" for f in report["findings"])
    for f in report["findings"]:
        for ref in f["refs"]:
            assert ref["quote"] == DOCS[ref["document_id"] - 1][ref["start"] : ref["end"]]
    with Session(engine) as db:
        raw = json.loads(db.get(CaseDossier, 1).payload)["agent_reports"]
        assert '"quote"' not in json.dumps(raw)
    engine.dispose()
    assert ok(client.get(URL)) == state
    for i in range(5):
        state = ok(post(client, "agents", state["revision"], query=f"船舶保险{i}", mode="model"))
        assert not state["agent_reports"][-1]["findings"]
    assert [r["query"] for r in state["agent_reports"]] == [f"船舶保险{i}" for i in range(5)]
    state = ok(post(client, "review", state["revision"], index=0, decision="distinct"))
    assert state["agent_reports"] == []
    state = ok(review(client, state["revision"]))
    assert not ok(post(client, "clear", state["revision"]))["agent_reports"]
    assert not ok(client.get(URL))["agent_reports"]


@pytest.fixture
def provider(monkeypatch):
    config = get_active_provider(environment={"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "dummy"})
    monkeypatch.setattr(dossier, "get_active_provider", lambda **kw: config)
    return config


def fake_model(monkeypatch, change=None):
    calls = []

    def respond(config, messages, schema):
        assert schema["additionalProperties"] is False
        body = json.loads(messages[1]["content"])
        calls.append(body)
        votes = [
            {
                "group": g["group"],
                "relation": "可佐证" if len(calls) == 1 else "条件未明",
                "check": "生效条件",
                "compare": 0,
            }
            for g in body["groups"]
        ]
        if change:
            change(votes, len(calls))
        return json.dumps({"votes": votes[::-1]}), {"completion_tokens": 50}

    monkeypatch.setattr(LLMGateway, "_openai_compatible", staticmethod(respond))
    return calls


def test_model_uses_only_authorized_quotes_and_closed_votes(local, provider, monkeypatch):
    client, engine = local
    rev = ok(post(client, "build"))["revision"]
    rev = ok(post(client, "review", rev, index=0, decision="reviewed", note="私人核对记录"))[
        "revision"
    ]
    calls = fake_model(monkeypatch)
    state = ok(review(client, rev, mode="model"))
    r = state["agent_reports"][0]
    assert len(calls) == 3 and calls[0] == calls[1] and set(calls[0]) == {"question", "groups"}
    assert set(calls[2]["reviews"]) == {"basis", "challenge"}
    assert "私人核对记录" not in json.dumps(calls, ensure_ascii=False)
    assert len(r["steps"]) == 7 and "判断不一致" in r["summary"]
    for group, f in zip(calls[0]["groups"], r["findings"], strict=True):
        assert group["quotes"] == [ref["quote"] for ref in f["refs"]]
        assert all(any(q in doc for doc in DOCS) for q in group["quotes"])
        assert "意见不一致" in f["reason"]
    with Session(engine) as db:
        logs = db.query(models.AIExecutionLog).order_by(models.AIExecutionLog.id).all()
        assert [x.task_type for x in logs] == [
            "dossier_basis",
            "dossier_challenge",
            "dossier_reconcile",
        ]
        assert all(x.success and x.completion_tokens == 50 for x in logs)
    assert ok(client.get(URL)) == state


@pytest.mark.parametrize(
    "bad", ["group", "compare", "missing", "duplicate", "text", "timeout", "self"]
)
def test_bad_output_fails_closed(local, provider, monkeypatch, bad):
    client, _ = local
    initial = ok(review(client, ok(post(client, "build"))["revision"]))

    def change(votes, n):
        if n != 2:
            return
        if bad == "timeout":
            raise TimeoutError("私密错误")
        if bad == "missing":
            votes.pop()
        elif bad == "duplicate":
            votes.append(votes[0])
        elif bad == "self":
            votes[0]["compare"] = votes[0]["group"]
        else:
            votes[0][bad] = 999

    calls = fake_model(monkeypatch, change)
    result = review(client, initial["revision"], mode="model")
    assert result.status_code == 502 and "私密错误" not in result.text and len(calls) == 2
    assert ok(client.get(URL)) == initial


@pytest.mark.parametrize("stage", [1, 2, 3])
def test_revoked_during_model_run(local, provider, monkeypatch, stage):
    client, engine = local
    rev = ok(post(client, "build"))["revision"]

    def change(votes, n):
        if n == stage:
            with Session(engine) as db:
                db.query(models.RedactionRecord).filter_by(case_id=1).delete()
                db.commit()

    calls = fake_model(monkeypatch, change)
    assert review(client, rev, mode="model").status_code == 409
    assert len(calls) == stage
    stale = ok(client.get(URL))
    assert stale["status"] == "stale" and not stale["agent_reports"]


def test_provider_change_or_missing_key(local, provider, monkeypatch):
    client, _ = local
    rev = ok(post(client, "build"))["revision"]
    calls = fake_model(monkeypatch)
    providers = iter([replace(provider, api_key=""), provider, replace(provider, model="changed")])
    monkeypatch.setattr(dossier, "get_active_provider", lambda **kw: next(providers))
    assert review(client, rev, mode="model").status_code == 409 and not calls
    assert review(client, rev, mode="model").status_code == 409 and len(calls) == 1
    assert ok(client.get(URL))["revision"] == rev


def test_late_local_write_cannot_restore_cleared_memory(local, monkeypatch):
    client, engine = local
    rev = ok(post(client, "build"))["revision"]
    run = agent_review.run

    def clear(*args):
        with Session(engine) as db:
            dossier.clear(db, 1, rev)
        return run(*args)

    monkeypatch.setattr(agent_review, "run", clear)
    assert review(client, rev).status_code == 409
    assert ok(client.get(URL))["status"] == "empty"


def test_suppress_comparisons_overruled_by_human(local, provider, monkeypatch):
    client, _ = local
    state = ok(post(client, "build"))
    for i in range(len(state["conflicts"])):
        state = ok(post(client, "review", state["revision"], index=i, decision="distinct"))

    def suggest(votes, n):
        assert len(votes) >= 2
        votes[0]["compare"] = 2
        votes[1]["compare"] = 1

    calls = fake_model(monkeypatch, suggest)
    report = ok(review(client, state["revision"], mode="model"))["agent_reports"][0]
    assert all("建议与" not in f["reason"] for f in report["findings"])
    assert all(not v["compare"] for vs in calls[-1]["reviews"].values() for v in vs)


@pytest.mark.parametrize("protocol", ["openai", "anthropic"])
def test_local_http_transport(local, provider, monkeypatch, protocol):
    """Real SDK/HTTP loopback test with a scripted provider. No inference or external network."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    client, _ = local
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, body))
            context = json.loads(body["messages"][-1]["content"])
            output = json.dumps(
                {
                    "votes": [
                        {
                            "group": g["group"],
                            "relation": "条件未明",
                            "check": "时间先后",
                            "compare": 0,
                        }
                        for g in context["groups"]
                    ]
                }
            )
            if protocol == "anthropic":
                response = {
                    "content": [{"type": "text", "text": output}],
                    "stop_reason": "end_turn",
                }
            else:
                response = {
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": output},
                            "finish_reason": "stop",
                        }
                    ]
                }
            raw = json.dumps(response).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        config = replace(
            provider, protocol=protocol, base_url=f"http://127.0.0.1:{server.server_port}/v1"
        )
        monkeypatch.setattr(dossier, "get_active_provider", lambda **kw: config)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            rev = ok(post(client, "build"))["revision"]
            report = ok(review(client, rev, mode="model"))["agent_reports"][0]
        finally:
            server.shutdown()
            worker.join()
    path = "/v1/messages" if protocol == "anthropic" else "/v1/chat/completions"
    assert [p for p, _ in requests] == [path] * 3
    assert all(b["max_tokens"] == 1536 for _, b in requests)
    assert all("时间先后" in f["reason"] for f in report["findings"])
