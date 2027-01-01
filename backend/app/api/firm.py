"""One firm per deployment. Only explicitly assigned rooms are visible to staff."""

import base64
import hashlib
import hmac
import json
import os
import secrets
from datetime import timedelta
from typing import Literal

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..clock import utc_now
from ..database import get_db
from ..models import FirmAudit, FirmGrant, FirmMember, FirmRoom, FirmSession, StudioVault
from ..services.lookup import require_case
from .dossier import no_store

router = APIRouter(prefix="/firm", tags=["firm"], dependencies=[Depends(no_store)])
DENIED = "未获此操作的律所授权。"
INVALID = "账号、密码或激活码无效，连续失败后请稍后重试。"


def enabled():
    return "LEXFLOW_FIRM_KEY" in os.environ


def cipher():
    try:
        return Fernet(os.environ["LEXFLOW_FIRM_KEY"].strip().encode("ascii"))
    except (ValueError, KeyError, UnicodeError):
        raise HTTPException(503, "请检查律所数据密钥配置。") from None


def seal(context, value):
    return cipher().encrypt((context + "\n" + value).encode()).decode()


def unseal(context, value):
    try:
        prefix, data = cipher().decrypt(value.encode()).decode().split("\n", 1)
        if prefix == context:
            return data
    except (InvalidToken, ValueError, UnicodeError):
        pass
    raise HTTPException(503, "数据密钥或记录校验失败。")


def verify_configuration(db):
    admin = db.get(FirmMember, "admin")
    if admin and not enabled():
        raise RuntimeError("已有律所账号，不能以个人模式打开数据库。")
    if enabled():
        cipher()
        if admin:
            unseal("admin", admin.password)
        elif (
            len(os.getenv("LEXFLOW_FIRM_SETUP", "").strip()) < 32
            or os.getenv("LEXFLOW_FIRM_SETUP", "").strip()
            == os.getenv("LEXFLOW_FIRM_KEY", "").strip()
        ):
            raise RuntimeError("首次初始化需要独立的 LEXFLOW_FIRM_SETUP，至少 32 字符。")


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024 * 1024)


def password_hash(name, password):
    if len(password.strip()) < 12:
        raise HTTPException(422, "新密码至少 12 位。")
    salt = secrets.token_bytes(16)
    return seal(name, base64.b64encode(salt + derive(password, salt)).decode())


def audit(db, actor, action, target=""):
    db.add(FirmAudit(actor=actor, action=action, target=target))


def session_member(db, token):
    if not enabled():
        raise HTTPException(404, "未启用律所模式。")
    row = db.get(FirmSession, fingerprint(token), populate_existing=True) if token else None
    if row and row.expires > utc_now():
        member = db.get(FirmMember, row.member, populate_existing=True)
        if member and member.active and member.generation == row.generation:
            return member
    raise HTTPException(401, "请登录律所账号。")


def actor(db: Session = Depends(get_db), x_firm_session: str = Header("")):
    return session_member(db, x_firm_session)


def legacy_guard(request: Request, db: Session = Depends(get_db)):
    if not enabled() or request.scope["route"].path in {
        "/health",
        "/access/status",
        "/access/verify",
    }:
        return
    if not session_member(db, request.headers.get("x-firm-session")).admin:
        raise HTTPException(403, DENIED)


def room_role(db, member, room):
    if not room:
        return "private"
    r = db.get(FirmRoom, room, populate_existing=True)
    grant = db.get(FirmGrant, (room, member.name), populate_existing=True)
    if not r or (not member.admin and not grant):
        raise HTTPException(403, DENIED)
    if r.case_id:
        require_case(db, r.case_id)
    return "admin" if member.admin else grant.role


def identify(db, token, room):
    member = session_member(db, token)
    role = room_role(db, member, room)
    db.info["firm"] = (token, room, member.name, member.admin, role)
    return fingerprint("room:" + room if room else "member:" + member.name)


def verify(db, action="read", case_id=None):
    if not enabled():
        return
    token, room, _, admin, role = db.info["firm"]
    member = session_member(db, token)
    if room_role(db, member, room) != role:
        raise HTTPException(403, DENIED)
    if case_id and (
        (room and db.get(FirmRoom, room).case_id != case_id) or (not room and not admin)
    ):
        raise HTTPException(403, DENIED)
    if role == "viewer" and action != "read":
        raise HTTPException(403, DENIED)
    if role == "editor" and action in {
        "delete",
        "remove",
        "clear",
        "templates",
        "learning",
        "create",
    }:
        raise HTTPException(403, DENIED)
    if room and action in {"learning", "create", "delete"}:
        raise HTTPException(403, "共享空间不能执行此操作。")


def log_use(db, action):
    if enabled():
        _, room, name, _, _ = db.info["firm"]
        audit(db, name, action, room or "private")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=False)


class Login(Input):
    name: str = Field(pattern=r"^[\w.-]{1,48}$")
    password: str = Field(min_length=1, max_length=256)
    code: str = Field("", max_length=256)


class Manage(Input):
    action: Literal["invite", "reset", "disable", "enable", "room", "grant", "revoke"]
    name: str = Field("user", pattern=r"^[\w.-]{1,48}$")
    label: str = Field("", max_length=80)
    case_id: int | None = Field(None, gt=0)
    room: str = Field("", max_length=32)
    role: Literal["viewer", "editor"] = "viewer"


class Change(Input):
    current: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=12, max_length=256)


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "记录已变化，请刷新。") from None


def check(member, password):
    raw = base64.b64decode(unseal(member.name, member.password))
    return hmac.compare_digest(raw[16:], derive(password, raw[:16]))


def reject(db, member):
    if member and member.active:
        member.failures += 1
        if member.failures >= 5:
            member.blocked = utc_now() + timedelta(minutes=10)
            member.failures = 0
        audit(db, member.name, "login_failed")
        db.commit()
    raise HTTPException(401, INVALID)


@router.post("/login")
def login(b: Login, db: Session = Depends(get_db)):
    if not enabled():
        raise HTTPException(404, DENIED)
    m = db.get(FirmMember, b.name, with_for_update=True)
    now = utc_now()
    if not m:
        setup = os.getenv("LEXFLOW_FIRM_SETUP", "").strip()
        if (
            b.name != "admin"
            or len(setup) < 32
            or not secrets.compare_digest(b.code.encode(), setup.encode())
        ):
            reject(db, None)
        m = FirmMember(
            name="admin", admin=True, password=password_hash("admin", b.password), generation=1
        )
        db.add(m)
        commit(db)
    elif not m.active or (m.blocked and m.blocked > now):
        raise HTTPException(401, INVALID)
    elif not m.password:
        if (
            not m.invite
            or not m.expires
            or m.expires <= now
            or not secrets.compare_digest(m.invite, fingerprint(b.code))
        ):
            reject(db, m)
        count = (
            db.query(FirmMember)
            .filter_by(name=m.name, invite=m.invite, active=True)
            .update({"password": password_hash(m.name, b.password), "invite": "", "expires": None})
        )
        if count != 1:
            raise HTTPException(409, INVALID)
    elif b.code or not check(m, b.password):
        reject(db, m)
    m.failures = 0
    m.blocked = None
    secret = secrets.token_hex(32)
    db.query(FirmSession).filter(FirmSession.expires <= now).delete()
    db.add(
        FirmSession(
            id=fingerprint(secret),
            member=m.name,
            generation=m.generation,
            expires=now + timedelta(hours=8),
        )
    )
    audit(db, m.name, "login")
    commit(db)
    return {"token": secret}


@router.post("/logout")
def logout(m=Depends(actor), db: Session = Depends(get_db), x_firm_session: str = Header("")):
    db.query(FirmSession).filter_by(id=fingerprint(x_firm_session)).delete()
    audit(db, m.name, "logout")
    commit(db)
    return {"ok": True}


@router.post("/password")
def password(b: Change, m=Depends(actor), db: Session = Depends(get_db)):
    if m.blocked and m.blocked > utc_now():
        raise HTTPException(401, INVALID)
    if not check(m, b.current):
        reject(db, m)
    m.password = password_hash(m.name, b.password)
    m.generation += 1
    m.failures = 0
    audit(db, m.name, "password")
    commit(db)
    return {"ok": True}


@router.get("/status")
def status(db: Session = Depends(get_db), x_firm_session: str = Header("")):
    if not enabled():
        return {"enabled": False}
    if not x_firm_session:
        return {"enabled": True, "setup": db.get(FirmMember, "admin") is None}
    m = session_member(db, x_firm_session)
    rooms = []
    for r in db.query(FirmRoom).order_by(FirmRoom.label):
        grant = db.get(FirmGrant, (r.id, m.name))
        if m.admin or grant:
            rooms.append(
                {
                    "id": r.id,
                    "label": r.label,
                    "role": "admin" if m.admin else grant.role,
                    "case_id": r.case_id,
                }
            )
    result = {"enabled": True, "name": m.name, "admin": m.admin, "rooms": rooms}
    if m.admin:
        result.update(
            members=[
                {"name": x.name, "active": x.active, "pending": not bool(x.password)}
                for x in db.query(FirmMember).filter_by(admin=False).order_by(FirmMember.name)
            ],
            grants=[
                {"room": x.room, "member": x.member, "role": x.role} for x in db.query(FirmGrant)
            ],
            events=[
                {
                    "actor": x.actor,
                    "action": x.action,
                    "target": x.target,
                    "at": x.at.isoformat() + "Z",
                }
                for x in db.query(FirmAudit).order_by(FirmAudit.id.desc()).limit(100)
            ],
        )
    return result


@router.post("/manage")
def manage(b: Manage, m=Depends(actor), db: Session = Depends(get_db)):
    if not m.admin:
        raise HTTPException(403, DENIED)
    result = {}
    target = b.name
    if b.action == "room":
        if not b.label.strip():
            raise HTTPException(422, "请填写团队空间名称。")
        if b.case_id:
            require_case(db, b.case_id)
        target = secrets.token_hex(16)
        db.add(FirmRoom(id=target, label=b.label, case_id=b.case_id))
        key = fingerprint("room:" + target)
        payload = {
            "files": {},
            "spaces": {"team": {"name": b.label, "case_id": b.case_id}},
            "history": [],
            "learning": {},
            "templates": {},
        }
        db.add(StudioVault(id=key, revision=1, payload=seal(key + ":1", json.dumps(payload))))
        result["room"] = target
    else:
        user = db.get(FirmMember, b.name, with_for_update=True)
        if user and user.admin:
            raise HTTPException(403, DENIED)
        if b.action == "invite":
            if user:
                raise HTTPException(409, "成员已存在。")
            user = FirmMember(name=b.name, generation=1)
            db.add(user)
        if not user:
            raise HTTPException(404, "成员不存在。")
        if b.action in ("invite", "reset"):
            code = secrets.token_urlsafe(24)
            result["code"] = code
            user.invite = fingerprint(code)
            user.password = ""
            user.expires = utc_now() + timedelta(hours=24)
            user.failures = 0
            user.blocked = None
            user.generation += 1
        elif b.action in ("disable", "enable"):
            user.active = b.action == "enable"
            user.generation += 1
        else:
            if not db.get(FirmRoom, b.room):
                raise HTTPException(404, "团队空间不存在。")
            grant = db.get(FirmGrant, (b.room, b.name))
            if b.action == "grant":
                if not grant:
                    grant = FirmGrant(room=b.room, member=b.name)
                    db.add(grant)
                grant.role = b.role
            elif grant:
                db.delete(grant)
            target += " / " + b.room
    audit(db, m.name, b.action + (("_" + b.role) if b.action == "grant" else ""), target)
    commit(db)
    return result


@router.post("/adopt")
def adopt(m=Depends(actor), db: Session = Depends(get_db), x_studio_key: str = Header("")):
    """Explicitly move the browser's legacy vault into an empty admin vault."""
    import re

    if not m.admin or not re.fullmatch("[a-f0-9]{64}", x_studio_key):
        raise HTTPException(403, DENIED)
    old = db.get(StudioVault, fingerprint(x_studio_key), with_for_update=True)
    if not old:
        raise HTTPException(404, "此浏览器没有可迁移的旧资料库。")
    key = fingerprint("member:" + m.name)
    if db.get(StudioVault, key):
        raise HTTPException(409, "目标资料库已有内容，禁止覆盖。")
    if not old.payload.startswith("{"):
        raise HTTPException(409, "旧资料库格式不符。")
    db.add(
        StudioVault(
            id=key, revision=old.revision, payload=seal(f"{key}:{old.revision}", old.payload)
        )
    )
    db.delete(old)
    audit(db, m.name, "adopt")
    commit(db)
    return {"ok": True}
