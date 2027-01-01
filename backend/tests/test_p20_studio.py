import base64
import hashlib
import io
from types import SimpleNamespace

import pytest
from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import models
from app.api import studio
from app.clock import utc_now
from app.database import get_db


@pytest.fixture
def client(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'studio.db'}")
    models.Base.metadata.create_all(engine)
    app = FastAPI()
    app.include_router(studio.router)

    def session():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = session
    with Session(engine) as db:
        for i in (1, 2):
            db.add(models.Case(id=i, title="案件", claimant="A", employer="B"))
        db.flush()
        doc = models.Document(
            case_id=1,
            filename="private.txt",
            file_type="txt",
            raw_text="private",
            storage_provider="inline_text",
        )
        db.add(doc)
        db.flush()
        db.add(
            models.RedactionRecord(
                case_id=1,
                document_id=doc.id,
                status="confirmed",
                redacted_text="书面合同约定分期交货。",
                source_checksum=hashlib.sha256(b"private").hexdigest(),
                source_material_version=0,
                confirmed_at=utc_now(),
            )
        )
        db.commit()
    with TestClient(app, headers={"X-Studio-Key": "a" * 64}) as c:
        c.engine = engine
        yield c
    engine.dispose()


def post(c, path, code=200, **kwargs):
    r = c.post("/studio/" + path, json=kwargs)
    assert r.status_code == code, r.text
    return r.json()


def change(c, rev, operation, **p):
    return post(c, "edit", revision=rev, action=operation, payload=p)


def test_isolation_scope_and_history(client):
    c = client
    space = change(c, 0, "create", name="甲")["created"]
    assert not c.get("/studio", headers={"X-Studio-Key": "b" * 64}).json()["spaces"]
    assert c.get("/studio", headers={"X-Studio-Key": "bad"}).status_code == 422
    post(c, "edit", 409, revision=0, action="create", payload={"name": "乙"})
    for i, (purpose, ok) in enumerate(
        [("研究参考", True), ("仅本地", True), ("本案材料", False), ("写作风格", True)]
    ):
        change(
            c,
            i + 1,
            "file",
            space=space,
            title="内部文件名",
            text="私有原文" + str(i),
            purpose=purpose,
            reviewed=ok,
        )
    scope = {"revision": 5, "space": space}
    a, b, d, e = post(c, "sources", **scope)["items"]
    for bad in (b, d, "missing"):
        post(c, "preview", 409, **scope, selected=[bad], query="测试")
    post(c, "preview", 409, revision=5, space="library", selected=[a], query="测试")
    task = dict(**scope, selected=[a, e], query="测试", remember=True)
    plan = post(c, "preview", **task)
    assert (
        "私有原文0" in str(plan) and "内部文件名" not in str(plan) and "私有原文3" not in str(plan)
    )
    post(c, "generate", 409, **task, ticket=plan["ticket"])
    post(c, "generate", 409, **{**task, "query": "changed"}, ticket=plan["ticket"], approved=True)
    post(c, "generate", **task, ticket=plan["ticket"], approved=True)
    assert len(post(c, "sources", revision=6, space=space)["items"]) == 4
    assert len(post(c, "sources", revision=6, space=space, history=True)["items"]) == 5
    change(c, 6, "remove", id=a)
    assert len(post(c, "sources", revision=7, space=space, history=True)["items"]) == 3


def test_live_case_and_withdrawal(client, monkeypatch):
    c = client
    space = change(c, 0, "create", name="甲", case_id=1)["created"]
    scope = {"revision": 1, "space": space, "history": True}
    post(c, "sources", 403, **scope, other=2)
    assert "private" not in str(post(c, "sources", **scope, other=2, authorized=True))
    task = dict(**scope, selected=["doc-1"], query="列出待核材料", online=True, remember=True)
    monkeypatch.setattr(
        studio.dossier,
        "get_active_provider",
        lambda **kw: SimpleNamespace(
            label="模拟", model="offline", base_url="https://example.invalid", api_key="dummy"
        ),
    )
    post(c, "preview", 422, **{**task, "query": "联系电话 13800138000"})
    plan = post(c, "preview", **task)

    def generate(self, **kw):
        assert kw["messages"] == plan["messages"] and "private" not in str(kw)
        with Session(c.engine) as db:
            db.query(models.RedactionRecord).delete()
            db.commit()
        return "不应保留", {}

    monkeypatch.setattr(studio.LLMGateway, "generate", generate)
    post(c, "generate", 409, **task, ticket=plan["ticket"], approved=True)
    assert not post(c, "sources", **scope)["items"]


def test_extract_word_in_order_without_repeating_merged_cells(client):
    from app.services.document_files import DOCX_MIME

    doc = Document()
    doc.add_paragraph("第一期付款条件")
    table = doc.add_table(rows=3, cols=2)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "第一期金额12万元"
    table.cell(1, 0).merge(table.cell(2, 0)).text = "验收凭证"
    table.cell(1, 1).add_table(rows=1, cols=1).cell(0, 0).text = "须盖章确认"
    table.cell(2, 1).text = "付款暂缓"
    doc.add_paragraph("第二期付款条件")
    data = io.BytesIO()
    doc.save(data)
    r = client.post("/studio/extract", files={"file": ("合同.docx", data.getvalue(), DOCX_MIME)})
    assert r.status_code == 200, r.text
    assert r.json()["text"].split() == [
        "第一期付款条件",
        "第一期金额12万元",
        "验收凭证",
        "须盖章确认",
        "付款暂缓",
        "第二期付款条件",
    ]


def test_extract_export_and_preference(client):
    c = client
    r = c.post("/studio/extract", files={"file": ("合约.txt", "约定交付".encode(), "text/plain")})
    assert r.json()["text"] == "约定交付"
    assert c.post(
        "/studio/extract", files={"file": ("bad.txt", b"\xff", "text/plain")}
    ).status_code in (400, 422)
    change(c, 0, "templates", values={"personal": "言简意赅"}, action="prompts")
    for i, k in enumerate(["合同", "账单", "图纸"]):
        post(
            c,
            "edit",
            revision=i + 1,
            action="learning",
            payload={
                "action": "add",
                "before": f"核对{k}，补充说明。",
                "after": f"一、核对{k}。\n二、补充说明。",
                "split": "dev" if i == 2 else "train",
                "redacted": True,
                "authorized": True,
            },
        )
    for i, v in enumerate([{"action": "train"}, {"action": "activate", "id": 1}]):
        post(c, "edit", revision=i + 4, action="learning", payload=v)
    plan = post(
        c, "preview", revision=6, space="library", query="任务", selected=[], template="memo"
    )
    assert "言简意赅" in str(plan) and "写作风格偏好" in str(plan) and "账单" not in str(plan)
    raw = post(
        c,
        "export",
        revision=6,
        template="memo",
        fields={"经办人": "甲", "案由": "合同"},
        text="我的正文",
    )
    assert "我的正文" in [
        p.text for p in Document(io.BytesIO(base64.b64decode(raw["content"]))).paragraphs
    ]


def test_authorized_foreign_drafts_are_structure_only(client):
    from app.api import counsel

    with Session(client.engine) as db:
        brief = counsel.Brief(
            case_id=2,
            side="claimant",
            template="memo",
            client="甲",
            opponent="乙",
            facts="存在争议",
            goal="核对",
            selections=[],
        )
        plan = counsel.plan_for(brief, db)
        counsel.save(
            counsel.SaveDraft(
                brief=brief,
                approved=True,
                version=plan["version"],
                text="一、不得跨案出现的特定事实。",
            ),
            db,
        )
    space = change(client, 0, "create", name="甲", case_id=1)["created"]
    scope = {"revision": 1, "space": space, "history": True, "other": 2, "authorized": True}
    data = post(client, "sources", **scope)
    assert "特定事实" not in str(data) and "中文序号" in str(data)
    task = {**scope, "selected": ["cross-2-draft-1"], "query": "起草"}
    plan = post(client, "preview", **task)
    assert "特定事实" not in str(plan) and "中文序号" in str(plan)
    post(
        client,
        "generate",
        403,
        **{**task, "authorized": False},
        approved=True,
        ticket=plan["ticket"],
    )
    with Session(client.engine) as db:
        db.query(models.CounselDraft).update({"sha256": "x" * 64})
        db.commit()
    post(client, "generate", 409, **task, approved=True, ticket=plan["ticket"])


def test_clipping_and_review_reset(client):
    c = client
    change(
        c,
        0,
        "file",
        space="library",
        title="长文",
        purpose="研究参考",
        reviewed=True,
        text="字" * 6000 + "末尾",
    )
    key = next(iter(post(c, "sources", revision=1, space="library")["items"]))
    task = {"revision": 1, "space": "library", "query": "材料", "selected": [key]}
    plan = post(c, "preview", **task)
    assert "末尾" not in str(plan) and '"截断": true' in str(plan)
    change(
        c,
        1,
        "file",
        id=key,
        space="library",
        title="长文",
        purpose="研究参考",
        reviewed=False,
        text="新内容",
    )
    post(c, "generate", 409, **task, approved=True, ticket=plan["ticket"])
    post(c, "preview", 409, **{**task, "revision": 2})
