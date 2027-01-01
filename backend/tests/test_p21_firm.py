"""Firm mode with isolated database, synthetic accounts and no external services."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import models
from app.api import firm, studio, system
from app.clock import utc_now
from app.database import get_db

PASS = "测试用独立口令abcdefgh"
SETUP = "x" * 36


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LEXFLOW_FIRM_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("LEXFLOW_FIRM_SETUP", SETUP)
    engine = create_engine(f"sqlite:///{tmp_path / 'firm.db'}")
    models.Base.metadata.create_all(engine)
    app = FastAPI()
    for api in (firm, studio):
        app.include_router(api.router)
    app.include_router(system.router, dependencies=[Depends(firm.legacy_guard)])

    @app.get("/private", dependencies=[Depends(firm.legacy_guard)])
    def private():
        return True

    def session():
        with Session(engine, autoflush=False) as db:
            yield db

    app.dependency_overrides[get_db] = session
    with Session(engine) as db:
        firm.verify_configuration(db)
        for i in [1, 2]:
            db.add(models.Case(id=i, title="案件", claimant="甲", employer="乙"))
        db.commit()
    with TestClient(app) as c:
        c.engine = engine
        c.admin = login(c, "admin", SETUP)
        yield c
    engine.dispose()


def post(c, path, h=None, status=200, **payload):
    r = c.post(path, headers=h, json=payload)
    assert r.status_code == status, r.text
    return r.json()


def login(c, name, code=""):
    token = post(c, "/firm/login", name=name, password=PASS, code=code)["token"]
    return {"X-Firm-Session": token}


def manage(c, action, **payload):
    return post(c, "/firm/manage", c.admin, action=action, **payload)


def provision(c, role="viewer"):
    code = manage(c, "invite", name="用户")["code"]
    user = login(c, "用户", code)
    room = manage(c, "room", label="团队", case_id=1)["room"]
    manage(c, "grant", name="用户", role=role, room=room)
    return user, {**user, "X-Firm-Room": room}, room


def test_private_and_shared_boundaries(client):
    c = client
    assert c.get("/health").status_code == 200
    assert c.get("/private").status_code == 401
    assert c.get("/private", headers=c.admin).status_code == 200
    assert c.get("/studio", headers={"X-Studio-Key": "e" * 64}).status_code == 401
    user, team, room = provision(c)
    assert c.get("/private", headers=user).status_code == 403
    assert "members" not in c.get("/firm/status", headers=user).json()
    post(c, "/firm/manage", user, 403, action="invite", name="其他")
    assert c.get("/studio", headers=user).json()["spaces"] == {}
    assert c.get("/studio", headers=team).json()["spaces"]["team"]["case_id"] == 1
    post(
        c,
        "/studio/edit",
        user,
        403,
        action="create",
        payload={"name": "别案", "case_id": 2},
        revision=0,
    )
    post(
        c,
        "/studio/sources",
        team,
        403,
        space="team",
        history=True,
        other=2,
        authorized=True,
        revision=1,
    )
    data = {
        "space": "team",
        "title": "文件",
        "text": "内部保密内容",
        "reviewed": True,
        "purpose": "研究参考",
    }
    post(c, "/studio/edit", team, 403, action="file", revision=1, payload=data)
    post(c, "/studio/export", team, 403, template="plain", text="草稿", fields={}, revision=1)
    manage(c, "grant", name="用户", room=room, role="editor")
    post(c, "/studio/edit", team, action="file", revision=1, payload=data)
    post(c, "/studio/edit", team, 403, action="delete", revision=2, payload={"id": "team"})
    with Session(c.engine) as db:
        row = db.query(models.StudioVault).one()
        assert "内部保密内容" not in row.payload and "文件" not in row.payload
        assert "内部保密内容" not in str(c.get("/firm/status", headers=c.admin).json())
        assert db.get(models.FirmMember, "用户").invite == ""
        assert not db.get(models.FirmSession, user["X-Firm-Session"])
    manage(c, "revoke", name="用户", room=room)
    assert c.get("/studio", headers=team).status_code == 403
    assert c.get("/studio", headers=user).status_code == 200


def test_session_invalidation(client):
    c = client
    user, _, _ = provision(c)
    manage(c, "disable", name="用户")
    manage(c, "enable", name="用户")
    assert c.get("/studio", headers=user).status_code == 401
    other = login(c, "用户")
    code = manage(c, "reset", name="用户")["code"]
    assert c.get("/firm/status", headers=other).status_code == 401
    new = login(c, "用户", code)
    post(c, "/firm/login", status=401, name="用户", password=PASS, code=code)
    post(c, "/firm/password", new, current=PASS, password=PASS + "改")
    assert c.get("/studio", headers=new).status_code == 401
    post(c, "/firm/logout", c.admin)
    assert c.get("/studio", headers=c.admin).status_code == 401


def test_expiry_and_attempt_limits(client):
    c = client
    code = manage(c, "invite", name="乙")["code"]
    with Session(c.engine) as db:
        db.get(models.FirmMember, "乙").expires = utc_now() - timedelta(hours=1)
        db.commit()
    post(c, "/firm/login", status=401, name="乙", password=PASS, code=code)
    for _ in range(5):
        post(c, "/firm/login", status=401, name="admin", password="wrong")
    post(c, "/firm/login", status=401, name="admin", password=PASS)
    with Session(c.engine) as db:
        db.query(models.FirmSession).update({"expires": utc_now() - timedelta(hours=1)})
        db.commit()
    assert c.get("/studio", headers=c.admin).status_code == 401


def test_migrate_and_fail_closed(client, monkeypatch):
    c = client
    key = "5" * 64
    with Session(c.engine) as db:
        db.add(
            models.StudioVault(
                id=firm.fingerprint(key),
                revision=1,
                payload='{"files":{},"spaces":{},"learning":{},"templates":{},"history":[]}',
            )
        )
        db.commit()
    post(c, "/firm/adopt", {**c.admin, "X-Studio-Key": key})
    assert c.get("/studio", headers=c.admin).json()["revision"] == 1
    with Session(c.engine) as db:
        assert "history" not in db.query(models.StudioVault).one().payload
        monkeypatch.setenv("LEXFLOW_FIRM_KEY", Fernet.generate_key().decode())
        with pytest.raises(HTTPException):
            firm.verify_configuration(db)
        monkeypatch.delenv("LEXFLOW_FIRM_KEY")
        with pytest.raises(RuntimeError):
            firm.verify_configuration(db)


def test_revoked_during_generation(client, monkeypatch):
    c = client
    _, team, room = provision(c, "editor")
    monkeypatch.setattr(
        studio.dossier,
        "get_active_provider",
        lambda **kw: SimpleNamespace(
            label="模拟", model="offline", base_url="https://example.invalid", api_key="dummy"
        ),
    )
    task = {
        "space": "team",
        "revision": 1,
        "selected": [],
        "query": "列出待核要点",
        "online": True,
        "remember": True,
    }
    p = post(c, "/studio/preview", team, **task)

    def generate(self, **kw):
        manage(c, "revoke", name="用户", room=room)
        return "已撤权", {}

    monkeypatch.setattr(studio.LLMGateway, "generate", generate)
    post(c, "/studio/generate", team, 403, **task, ticket=p["ticket"], approved=True)
    assert c.get("/studio", headers={**c.admin, "X-Firm-Room": room}).json()["revision"] == 1


def test_rotation_recovery_and_atomic_failure(client, monkeypatch):
    from scripts.p21_firm import recover, rotate

    c = client
    user, team, room = provision(c)
    replacement = Fernet.generate_key().decode()
    with Session(c.engine) as db:
        row = db.get(models.StudioVault, firm.fingerprint("room:" + room))
        original = row.payload
        row.payload = "damaged"
        db.commit()
        with pytest.raises(HTTPException):
            rotate(db, replacement)
        db.rollback()
        firm.verify_configuration(db)
        row.payload = original
        db.commit()
        assert rotate(db, replacement) == 1
        monkeypatch.setenv("LEXFLOW_FIRM_KEY", replacement)
        firm.verify_configuration(db)
        assert db.get(models.StudioVault, row.id).payload != original
        assert c.get("/studio", headers=team).status_code == 401
        other = login(c, "用户")
        assert c.get("/studio", headers={**other, "X-Firm-Room": room}).json()["revision"] == 1
        recover(db, PASS + "新")
    post(c, "/firm/login", status=401, name="admin", password=PASS)
    post(c, "/firm/login", name="admin", password=PASS + "新")


def test_million_character_file_and_tail_query(client):
    c = client
    tail = "补充约定最终应付价款为七十万元。"
    raw = "附录。" * 333326 + tail
    data = {
        "space": "library",
        "title": "合同",
        "text": raw,
        "reviewed": True,
        "purpose": "研究参考",
    }
    post(c, "/studio/edit", c.admin, action="file", revision=0, payload=data)
    key = next(iter(post(c, "/studio/sources", c.admin, space="library", revision=1)["items"]))
    plan = post(
        c,
        "/studio/preview",
        c.admin,
        space="library",
        revision=1,
        retrieval="hybrid",
        selected=[key],
        query="最终应付价款",
    )
    assert tail in str(plan["messages"]) and plan["coverage"]["scanned"] == len(raw)
    assert plan["coverage"]["included"] <= 18000
