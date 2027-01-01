"""Fixture sources are deliberately fictional. No network or LLM needed."""

import base64
import io
import json
import re
from hashlib import sha256
from zipfile import ZipFile

import pytest
from fastapi import HTTPException
from test_p0_counsel_facts import archived as archived
from test_p21_counsel import draft, release, review

from app import models
from app.api import counsel as api
from app.api import software_research
from app.services import case_evidence, counsel
from app.services.evidence_cards import digest


def source(kind="law", direction="supports"):
    excerpt = "演示摘录，须逐项核对。" if kind == "law" else "另一情形不得据此认定侵权。"
    text = "前文没有选入。" + excerpt + "未采纳尾注。"
    return {
        "id": kind + "-fixture",
        "kind": kind,
        "title": "样本规则" if kind == "law" else "样本裁判（示范案号）",
        "article": "第十七条" if kind == "law" else "",
        "authority": "样本发布机构",
        "version": "示范版本",
        "date": "2025-02-10",
        "url": "https://example.invalid/record",
        "text": text,
        "excerpt": excerpt,
        "start": text.index(excerpt),
        "end": text.index(excerpt) + len(excerpt),
        "sha256": sha256(text.encode()).hexdigest(),
        "review_id": 17,
        "direction": direction,
        "reviewer": "王某律师",
        "note": "仅供本案备查的内部批注",
    }


@pytest.fixture
def research(archived, monkeypatch):
    client, db, brief, _ = archived
    issue = {
        "issue_id": 5,
        "title": "内部标题甲",
        "version": "b" * 64,
        "facts": ["未公开事实甲"],
        "supports": ["底稿甲.png"],
        "refutes": ["反驳用收据"],
        "pending": ["补充底稿乙"],
        "gaps": [],
        "sources": [source(), source("case", "refutes")],
    }

    def selected(session, case_id, choices):
        assert session is db
        if case_id != 1 or len(choices) != 1 or choices[0].issue_id != 5:
            raise HTTPException(409, "本案未采纳")
        return [issue] if issue["sources"] is not None else []

    monkeypatch.setattr(api, "_selected_research", selected)
    brief.update(research=[{"issue_id": 5, "version": issue["version"]}], selections=[])
    return client, db, brief, issue


def ready(body):
    text = re.sub(r"【待[^】]+】", "（已核）", body["text"]).replace("（待核实）", "")
    return dict(body, text=text)


def package(result):
    with ZipFile(io.BytesIO(base64.b64decode(result["docx"]))) as doc:
        return "\n".join(
            doc.read(name).decode() for name in doc.namelist() if name.endswith(".xml")
        )


@pytest.mark.parametrize("template", counsel.FORMATS)
def test_legal_basis_only_and_both_packages(research, template):
    client, _, brief, issue = research
    body, plan = draft(client, brief, template)
    body = ready(body)
    (block,) = plan["research_blocks"]
    assert block["text"] in body["text"] and "内部批注" not in body["text"]
    assert "支持法条" in block["text"] and "相反案例" in block["text"] and block["warnings"]
    result = review(client, body, export=True)
    assert result["status"] == "PASS", result["research_findings"]
    assert result["checks"]["evidence"] == "none" and result["checks"]["research"] == "exact"
    (finding,) = result["research_findings"]
    assert finding["key"] == "issue:5" and "相反材料" in finding["message"]
    assert body["text"].splitlines()[finding["line"] - 1].startswith("争点 #5")
    preview = result["external"]
    assert preview["ready"], preview
    assert release(client, body, preview, confirmed=False).status_code == 422
    internal, public = package(result), package(release(client, body, preview).json())
    for item in (
        "第十七条",
        "《样本规则》",
        "演示摘录",
        "相反案例",
        "样本发布机构",
        "示范版本",
        "样本裁判",
        "另一情形不得据此认定侵权",
    ):
        assert item in internal and item in public
    for item in (
        "底稿甲.png",
        "争点 #5",
        "内部标题甲",
        "反驳用收据",
        "补充底稿乙",
        "王某律师",
        "内部批注",
        "未公开事实甲",
        "https://example.invalid",
        "〔出处",
        "律师意见",
        "争点研究与出处索引",
        issue["version"],
        issue["sources"][0]["sha256"],
    ):
        assert item in internal and item not in public and item not in preview["preview"]
    assert "未采纳尾注" not in public and "未采纳尾注" not in internal


@pytest.mark.parametrize(
    "old,new",
    [
        ("第十七条", "第十六条"),
        ("《样本规则》", "《其他规范》"),
        ("演示摘录", "改写摘录"),
        ("示范版本", "其他版本"),
        ("支持法条", "相反法条"),
        ("相反案例", "支持案例"),
        ("争点 #5", "争点 #7"),
        ("law-fixture", "never-adopted"),
        ("样本裁判", "未选案例"),
        ("样本发布机构", "虚构机构"),
        ("原文摘录", ""),
        ("演示摘录", "演示摘录 另认定"),
        ("2025-02-10", "2010-09-09"),
    ],
)
def test_mutations_restore_and_detection(research, old, new):
    client, _, brief, _ = research
    body, plan = draft(client, brief)
    body = ready(body)
    block = plan["research_blocks"][0]["text"]
    mutated = block.replace(old, new, 1)
    altered = body["text"].replace(block, mutated)
    check = review(client, body, text=altered, export=True)
    assert check["checks"]["research"] == "conflict" and "docx" not in check
    assert check["research_findings"][0]["key"] == "issue:5" and not check["external"]["ready"]
    restored = altered.replace(mutated, block).replace("\n", "\r\n")
    assert review(client, body, text=restored)["external"]["ready"]


@pytest.mark.parametrize(
    "suffix",
    [
        "根据《虚构规定》第四十条，可以复用。",
        "第 １７ 条证明本案。",
        "法源 #42",
        "最高院认为应允许。",
        "计算机软件保护条例规定了另一种条件。",
        "被告应当承担损害赔偿责任。",
        "直接构成著作权侵权。",
        "本案依法适用其他判决。",
        "依据未选案例应予支持。",
        "被告应支付全部损害。",
        "民法典允许该做法。",
        "原文摘录  “不在记录中的文字”",
        "证据尚缺，依法可以倒置。",
        "复用属于合理使用。",
    ],
)
def test_unverified_legal_claims_after_correct_block(research, suffix):
    client, _, brief, _ = research
    body, _ = draft(client, brief, "letter")
    body = ready(body)
    text = body["text"] + "\n" + suffix
    check = review(client, body, text=text)
    assert check["status"] != "PASS" and not check["external"]["ready"]
    assert check["research_findings"][-1]["line"] == len(text.split("\n"))
    assert release(client, dict(body, text=text), check["external"]).status_code == 409


@pytest.mark.parametrize(
    "variant", ["no_source", "only_case", "only_refuting", "missing_article", "gap"]
)
def test_inadequate_support_blocks_release(research, variant):
    client, _, brief, issue = research
    if variant == "no_source":
        issue["sources"] = []
    if variant == "only_case":
        issue["sources"] = [source("case")]
    if variant == "only_refuting":
        issue["sources"] = [source("law", "refutes")]
    if variant == "missing_article":
        issue["sources"][0]["article"] = ""
    if variant == "gap":
        issue["gaps"] = ["补齐指定文件"]
    body, plan = draft(client, brief)
    assert plan["research_blocks"][0]["blocked"]
    result = review(client, ready(body), export=True)
    assert result["checks"]["research"] == "verify" and not result["external"]["ready"]
    assert "docx" in result


@pytest.mark.parametrize(
    "operation",
    ["withdraw", "new_version", "changed_review", "corrupt_text", "wrong_offset", "wrong_digest"],
)
def test_stale_version_keeps_only_historical_preview(research, operation):
    client, _, brief, issue = research
    body, _ = draft(client, brief, "defense")
    body = ready(body)
    preview = review(client, body)["external"]
    assert preview["ready"]
    saved = client.post("/counsel/drafts", json=body).json()
    url = "/counsel/cases/1/drafts/" + str(saved["id"])
    assert client.get(url).json()["brief"]["research"] == brief["research"]
    if operation == "withdraw":
        issue["sources"] = None
    if operation == "new_version":
        issue["version"] = "d" * 64
    if operation == "changed_review":
        issue["sources"][0]["review_id"] += 1
    if operation == "corrupt_text":
        issue["sources"][0]["text"] += "后加"
    if operation == "wrong_offset":
        issue["sources"][0]["start"] += 1
    if operation == "wrong_digest":
        issue["sources"][0]["sha256"] = "9" * 64
    assert client.get(url + "/preview").json()["text"] == body["text"]
    assert client.get(url).status_code == 409
    assert client.post("/counsel/drafts", json=body).status_code == 409
    assert client.post("/counsel/review", json=dict(body, export=True)).status_code == 409
    assert release(client, body, preview).status_code == 409


@pytest.mark.parametrize(
    "extra",
    ["仅供本案备查的内部批注", "律师王某律师", "反驳用收据", "未公开事实甲", "d:/internal/notes"],
)
def test_private_text_cannot_be_copied_back_into_public_body(research, extra):
    client, _, brief, _ = research
    body, _ = draft(client, brief)
    body = ready(body)
    result = review(client, body, text=body["text"] + "\n" + extra)
    assert not result["external"]["ready"] and "preview" not in result["external"]


def test_no_manual_source_payload_or_cross_case_and_no_lost_block(research):
    client, _, brief, _ = research
    for changed in [brief["research"] * 2, [dict(brief["research"][0], sources=[source()])]]:
        assert client.post("/counsel/advice", json=dict(brief, research=changed)).status_code == 422
    assert client.post("/counsel/advice", json=dict(brief, case_id=2)).status_code == 409
    body, plan = draft(client, brief)
    quote = plan["research_blocks"][0]["text"]
    for replacement in ("", quote + "\n" + quote):
        result = review(client, body, text=body["text"].replace(quote, replacement))
        assert result["checks"]["research"] == "conflict"


def test_legacy_snapshots_and_opt_out_do_not_change_digest(archived):
    client, db, brief, _ = archived
    body, plan = draft(client, brief, "claim")
    payload = {**body, "source_id": None}
    assert "research_blocks" not in plan
    assert "research" not in body["brief"]
    no_version = {k: v for k, v in plan.items() if k != "version"}
    assert plan["version"] == digest([body["brief"], no_version])
    old = models.CounselDraft(
        case_id=1, title=plan["title"], snapshot=json.dumps(payload), sha256=digest(payload)
    )
    db.add(old)
    db.commit()
    assert client.get("/counsel/cases/1/drafts/" + str(old.id)).json()["text"] == body["text"]
    assert (
        client.post("/counsel/advice", json=dict(brief, template="claim", research=[])).json()[
            "version"
        ]
        == plan["version"]
    )
    result = review(client, body, text=body["text"] + "\n据此适用《另行规定》第十二条。")
    assert result["checks"]["research"] == "verify" and not result["external"]["ready"]


@pytest.mark.parametrize("template", counsel.FORMATS)
def test_real_research_lifecycle(archived, template):
    """Exercise the local corpus, actual review service and all draft endpoints."""
    client, db, brief, _ = archived
    client.app.include_router(software_research.router)
    fact = models.CaseFact(case_id=1, ai_fact="保密事实原文", status="已确认")
    db.add(fact)
    db.flush()
    issue = models.CaseIssue(
        case_id=1,
        title="源程序与目标程序的关系",
        status="人工确认",
        related_fact_ids=json.dumps([fact.id]),
    )
    db.add(issue)
    for direction, label in (("supports", "私有底稿原件"), ("refutes", "内部异议清单")):
        item = models.Evidence(case_id=1, name=label, category="材料", fact_to_prove="委托开发约定")
        db.add(item)
        db.flush()
        db.add(
            models.IssueEvidencePosition(
                case_id=1,
                issue_id=issue.id,
                evidence_id=item.id,
                basis=case_evidence.relation_basis(issue, item),
                direction=direction,
                note="仅供审查",
            )
        )
    db.commit()
    root = "/cases/1/software-research"
    route = f"{root}/{issue.id}"
    (current,) = client.get(root).json()["issues"]
    query = {"query": "源程序目标程序是否属于同一作品", "basis": current["basis"]}
    hits = client.post(route + "/search", json=query).json()["items"]
    chosen = {}
    for direction, kind in [("supports", "law"), ("refutes", "case")]:
        hit = next(row for row in hits if row["kind"] == kind)
        choices = dict(
            query,
            source_id=hit["id"],
            version_key=hit["version_key"],
            confirmed=True,
            previous=0,
            reviewer="核实人乙",
            note="文书外的人工复核理由",
            direction=direction,
        )
        response = client.post(route + "/reviews", json=choices)
        assert response.status_code == 200, response.text
        chosen[direction] = (choices, response.json()["id"], hit)
    (current,) = client.get(root).json()["issues"]
    assert current["selectable"] and not current["gaps"]
    brief.update(selections=[], research=[{"issue_id": issue.id, "version": current["version"]}])
    body, plan = draft(client, brief, template)
    (block,) = plan["research_blocks"]
    assert block["facts"] == [f"事实 #{fact.id}  保密事实原文"]
    for heading in (
        "事实基础",
        "支持材料",
        "相反材料",
        "律师意见",
        "待补项",
        "支持法条",
        "相反案例",
    ):
        assert heading in block["text"]
    body = ready(body)
    checked = review(client, body, export=True)
    assert checked["external"]["ready"], (checked["external"], checked["research_findings"])
    inside = package(checked)
    outside = package(release(client, body, checked["external"]).json())
    for _, _, hit in chosen.values():
        assert (
            hit["article"] in outside and " ".join(hit["excerpt"].splitlines()).strip() in outside
        )
    for secret in (
        "内部研究",
        "保密事实原文",
        "私有底稿原件",
        "内部异议清单",
        "文书外的人工复核理由",
        "核实人乙",
        "〔出处",
        "研究版本",
    ):
        assert secret in inside and secret not in outside
    version = client.post("/counsel/drafts", json=body).json()
    url = f"/counsel/cases/1/drafts/{version['id']}"
    assert client.get(url).json()["text"] == body["text"]
    if template in ("memo", "defense"):
        choices, previous, _ = chosen["supports"]
        withdrawal = dict(choices, direction="withdrawn", previous=previous)
        result = client.post(route + "/reviews", json=withdrawal)
        assert result.status_code == 200
        assert client.get(url).status_code == 409
        # Re-adopting the very same words must not validate a former approval.
        repeated = client.post(route + "/reviews", json=dict(choices, previous=result.json()["id"]))
        assert repeated.status_code == 200
    else:
        fact.human_fact = "事实已经修改"
        db.commit()
    assert client.get(url + "/preview").json() == {"text": body["text"]}
    assert client.get(url).status_code == 409
    assert client.post("/counsel/review", json=dict(body, export=True)).status_code == 409
    assert release(client, body, checked["external"]).status_code == 409


def test_only_six_and_keep_research_notes_distinct(research):
    client, _, brief, issue = research
    too_many = [{"version": "a" * 64, "issue_id": i} for i in range(1, 8)]
    assert client.post("/counsel/advice", json=dict(brief, research=too_many)).status_code == 422
    issue.update(facts=[], supports=[], refutes=[], pending=[], gaps=["尚无人工关联的支持材料"])
    body, plan = draft(client, brief, "letter")
    assert plan["research_blocks"][0]["warnings"]
    result = review(client, ready(body))
    assert result["external"]["ready"]
    assert "〔内部研究〕" not in result["external"]["preview"]
    assert "不证明本案事实" in result["external"]["preview"]
    for template in ("claim", "defense"):
        body, _ = draft(client, brief, template)
        result = review(client, ready(body))
        assert not result["external"]["ready"]
        assert "缺少关联的支持材料" in result["research_findings"][0]["message"]
