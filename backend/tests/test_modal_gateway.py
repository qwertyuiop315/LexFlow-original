"""Deployment boundary tests: no application import, database or model required."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import pytest

from app.deployment.modal_gateway import create_gateway


def reply(status=200, payload=None, *, body=None, headers=None):
    content = body if body is not None else json.dumps(payload).encode()
    return httpx.Response(
        status,
        stream=httpx.ByteStream(content),
        headers={"content-type": "application/json", **(headers or {})},
    )


@asynccontextmanager
async def running(handler, **kwargs):
    app = create_gateway(transport=httpx.MockTransport(handler), **kwargs)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://public.test"
        ) as client,
    ):
        yield app, client


def test_forwarding_keeps_paths_queries_credentials_and_disables_caches():
    async def scenario():
        seen = []

        async def handler(request):
            seen.append(request)
            assert request.url.raw_path == b"/files/a%20b?name=x%2Fy&n=1&n=2"
            assert request.headers["host"] == "127.0.0.1:8000"
            assert request.headers["x-lexflow-access"] == "user-secret"
            assert request.headers["x-admin-token"] == "admin-secret"
            assert request.headers["authorization"] == "Bearer user-value"
            for name in [
                "forwarded",
                "x-forwarded-for",
                "x-forwarded-host",
                "x-real-ip",
                "via",
                "x-remove-me",
                "if-none-match",
            ]:
                assert name not in request.headers
            assert request.headers["cache-control"] == "no-store"
            assert await request.aread() == b""
            return reply(
                payload={"ok": True},
                headers={
                    "etag": "private",
                    "connection": "x-remove-response",
                    "x-remove-response": "secret",
                },
            )

        async with running(handler) as (_, client):
            result = await client.get(
                "/api/files/a%20b?name=x%2Fy&n=1&n=2",
                headers={
                    "Host": "attacker.test",
                    "X-LexFlow-Access": "user-secret",
                    "X-Admin-Token": "admin-secret",
                    "Authorization": "Bearer user-value",
                    "Forwarded": "for=127.0.0.1",
                    "X-Forwarded-For": "127.0.0.1",
                    "X-Forwarded-Host": "attacker.test",
                    "X-Real-IP": "127.0.0.1",
                    "Via": "anything",
                    "Connection": "x-remove-me",
                    "X-Remove-Me": "secret",
                    "If-None-Match": "old",
                },
            )
            assert result.status_code == 200
            assert result.json() == {"ok": True}
            assert "no-store" in result.headers["cache-control"]
            assert result.headers["pragma"] == "no-cache"
            assert "etag" not in result.headers and "x-remove-response" not in result.headers
            assert len(seen) == 1

    asyncio.run(scenario())


def test_non_api_paths_are_rejected_and_anonymous_requests_are_not_granted_access():
    async def scenario():
        calls = []

        async def handler(request):
            calls.append(request)
            assert "x-lexflow-access" not in request.headers
            return reply(401, {"detail": "Access token required"})

        async with running(handler) as (_, client):
            for path in ["/", "/health", "/vision/status", "/api", "/apix/status"]:
                assert (await client.get(path)).status_code == 404
            result = await client.get("/api/health")
            assert result.status_code == 401
            assert len(calls) == 1

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "status,expected_commits", [(201, 1), (204, 1), (400, 0), (403, 0), (500, 0)]
)
def test_only_successful_mutations_are_persisted(status, expected_commits):
    async def scenario():
        committed = []

        async def handler(request):
            assert await request.aread() == b"payload"
            return reply(status, body=b"" if status == 204 else b"{}")

        async with running(handler, commit_volume=lambda: committed.append(True)) as (_, client):
            result = await client.post("/api/cases", content=b"payload")
            assert result.status_code == status
            assert len(committed) == expected_commits

    asyncio.run(scenario())


def test_failed_persistence_does_not_report_success(caplog):
    async def scenario():
        async def handler(request):
            return reply(201, {"id": 2})

        def fail():
            raise OSError("Volume is not writable")

        async with running(handler, commit_volume=fail) as (_, client):
            result = await client.post("/api/cases", content=b"{}")
            assert result.status_code == 503
            assert "not confirmed saved" in result.json()["detail"]

    asyncio.run(scenario())
    assert "Volume is not writable" in caplog.text


@pytest.mark.parametrize("fail_on,expected_status", [(1, 503), (2, 202)])
def test_accepted_task_persistence_errors_are_visible_and_background_still_runs(
    fail_on, expected_status, caplog
):
    async def scenario():
        saves = []

        async def handler(request):
            return reply(
                202 if request.method == "POST" else 200,
                {
                    "id": "run-123",
                    "state": "running" if request.method == "POST" else "complete",
                },
            )

        async def commit():
            saves.append(True)
            if len(saves) == fail_on:
                raise OSError("Snapshot failed")

        async with running(handler, commit_volume=commit, poll_interval=0) as (_, client):
            result = await client.post("/api/vision/forensics/runs", content=b"original")
            assert result.status_code == expected_status
            assert len(saves) == 2

    asyncio.run(scenario())
    assert "Snapshot failed" in caplog.text
    if fail_on == 2:
        assert "has not been durably saved at completion" in caplog.text


@pytest.mark.parametrize("base", ["/vision/forensics/runs", "/vision/comparisons/runs"])
def test_202_is_committed_before_send_and_keeps_asgi_input_alive_until_terminal(base):
    async def scenario():
        release = asyncio.Event()
        sent = asyncio.Event()
        events = []

        async def handler(request):
            assert request.headers["x-lexflow-access"] == "provided-token"
            if request.method == "POST":
                assert await request.aread() == b"original-video"
                events.append("original_received")
                return reply(202, {"id": "run-123", "state": "running"})
            assert request.url.path == base + "/run-123"
            events.append("poll")
            await release.wait()
            return reply(payload={"id": "run-123", "state": "complete"})

        async def commit():
            events.append("commit")

        async with running(handler, commit_volume=commit, poll_interval=0) as (app, _):
            body_sent = False
            messages = []

            async def receive():
                nonlocal body_sent
                if not body_sent:
                    body_sent = True
                    return {"type": "http.request", "body": b"original-video", "more_body": False}
                await asyncio.Event().wait()

            async def send(message):
                messages.append(message)
                if message["type"] == "http.response.body" and not message.get("more_body", False):
                    events.append("sent")
                    sent.set()

            scope = {
                "type": "http",
                "asgi": {"version": "3.0", "spec_version": "2.4"},
                "http_version": "1.1",
                "method": "POST",
                "scheme": "https",
                "path": "/api" + base,
                "raw_path": ("/api" + base).encode(),
                "query_string": b"",
                "root_path": "",
                "headers": [(b"x-lexflow-access", b"provided-token")],
                "client": ("203.0.113.2", 1234),
                "server": ("public.test", 443),
            }
            invocation = asyncio.create_task(app(scope, receive, send))
            await asyncio.wait_for(sent.wait(), timeout=2)
            assert not invocation.done(), "Inference must remain inside the live ASGI invocation"
            assert events[:3] == ["original_received", "commit", "sent"]
            assert messages[0]["status"] == 202
            assert json.loads(messages[1]["body"])["state"] == "running"
            release.set()
            await asyncio.wait_for(invocation, timeout=2)
            assert events[-1] == "commit"
            assert events.count("commit") == 2

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "state,commits", [("running", 0), ("complete", 1), ("failed", 1), ("cancelled", 1)]
)
def test_terminal_gets_are_persisted_before_return(state, commits):
    async def scenario():
        saved = []

        async def handler(request):
            return reply(payload={"id": "run-123", "state": state})

        async with running(handler, commit_volume=lambda: saved.append(state)) as (_, client):
            result = await client.get("/api/vision/forensics/runs/run-123")
            assert result.status_code == 200
            assert result.json()["state"] == state
            assert len(saved) == commits

    asyncio.run(scenario())


def test_body_limit_handles_content_length_and_chunked_uploads_without_buffering():
    async def scenario():
        calls = []

        async def handler(request):
            calls.append(request)
            await request.aread()
            return reply(201, {})

        async with running(handler, max_request_bytes=5) as (_, client):
            assert (await client.post("/api/upload", content=b"123456")).status_code == 413
            assert calls == []

            async def chunks():
                yield b"123"
                yield b"456"

            assert (await client.post("/api/upload", content=chunks())).status_code == 413
            # MockTransport drains the streamed body before invoking its handler.
            assert len(calls) == 0

    asyncio.run(scenario())


def test_lifecycle_supports_sync_and_async_callbacks_and_stops_after_start_failure():
    async def scenario():
        events = []

        def start():
            events.append("start")

        async def stop():
            events.append("stop")

        async with running(lambda _: reply(payload={}), start_backend=start, stop_backend=stop):
            assert events == ["start"]
        assert events == ["start", "stop"]

        def fail_start():
            raise RuntimeError("Startup failed")

        app = create_gateway(start_backend=fail_start, stop_backend=stop)
        with pytest.raises(RuntimeError, match="Startup failed"):
            async with app.router.lifespan_context(app):
                pytest.fail("Failed startup cannot yield an application")
        assert events[-1] == "stop"

    asyncio.run(scenario())


def test_gateway_rejects_non_loopback_upstreams():
    with pytest.raises(ValueError, match="loopback"):
        create_gateway(upstream_url="https://external.test")
