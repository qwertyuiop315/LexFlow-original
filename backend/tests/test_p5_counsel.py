"""S28 moves from an isolated index to selected case materials and reviewed documents."""

import json

import pytest
from test_p3_counsel import package, ready
from test_p4_evolution import MOVED
from test_p5_evidence import decision, make_history
from test_p5_evidence import history_case as history_case
from test_p21_counsel import draft, edited, release, review
from test_software_comparison import client_db as client_db

from app import models
from app.api import case_evidence, counsel, software_research
from app.services import counsel_facts

CASE = "/counsel/cases/1"
GAPS = "/cases/1/evidence-gaps"
RESEARCH = "/cases/1/software-research"
OBSERVATION = "已复核版本 2 份，已定位对应区间 1 段。"


def setup(history_case, direction=None):
    client, db, base, freeze = history_case
    for mod in (case_evidence, counsel, software_research):
        client.app.include_router(mod.router)
    issue = models.CaseIssue(case_id=1, title="软件版本实现关系", status="人工确认")
    db.add(issue)
    db.commit()
    result = client.post(base, json=freeze)
    assert result.is_success, result.text
    item = result.json()
    assert not client.get(CASE).json()["records"]
    (current,) = client.get(base).json()["issues"]
    link = base + "/" + str(item["id"]) + "/reviews"
    if direction:
        data = {"issue_id": current["id"], "issue_key": current["key"], "direction": direction}
    else:
        data = {}
    response = client.post(link, json=decision(item, **data))
    assert response.is_success, response.text
    (row,) = client.get(CASE).json()["records"]
    assert row["history_evidence"]["direction"] == (direction or "unlinked")
    brief = {
        "case_id": 1,
        "client": "演练甲",
        "opponent": "演练乙",
        "facts": "双方均提交了软件交付记录。",
        "goal": "核实双方各自的开发记录。",
        "trace_software": True,
        "selections": [{k: row[k] for k in ("id", "review_id", "version")}],
    }
    return client, db, link, response.json(), brief


@pytest.mark.parametrize("template", ["claim", "defense", "letter", "memo"])
def test_scope_numbers_and_external_isolation(history_case, template):
    client, _, _, item, brief = setup(history_case, "refutes")
    body, plan = draft(client, brief, template)
    (fact,) = plan["facts"]
    assert fact["card_id"] == "S28" and fact["observation"] == OBSERVATION
    assert [m["unit"] for m in fact["metrics"]] == ["份", "段"]
    assert [loc["label"] for loc in fact["locations"]] == ["initial", "release"]
    assert [loc["side"] for loc in fact["locations"]] == ["A", "A"]
    scope = fact["history_evidence"]["scope"]
    assert OBSERVATION + "\n" + scope in body["text"]
    assert "反向材料" in scope and "上游材料缺失" in scope
    assert "不能证明全覆盖" in scope
    assert "复核人甲" not in json.dumps(plan, ensure_ascii=False)
    assert review(client, body)["checks"]["technical"] == "exact"
    body = edited(body)
    result = review(client, body, export=True)
    assert result["external"]["ready"], result
    internal = package(result)
    response = release(client, body, result["external"])
    assert response.status_code == 200, response.text
    external = package(response.json())
    for value in (scope, OBSERVATION):
        assert value in internal and value in external
    for value in (
        "技术事实索引",
        "S28",
        "软件版本实现关系",
        "private/fees.py:",
        "secret/invoice.py:",
        "initial",
        "release",
        item["digest"],
        item["report"]["anchor"]["digest"],
    ):
        assert value in internal and value not in external
    for value in ("内部交付单", "内部意见", "复核人甲", "版本演变 ·", "value = quantity"):
        assert value not in external
    assert not any(
        x in result["external"]["preview"] for x in ("判断边界", "附页", "S28", "证据 #")
    )


@pytest.mark.parametrize(
    "before,after",
    [
        ("2 份", "3 份"),
        ("2 份", "2.0 份"),
        ("2 份", "2 段"),
        ("1 段", "6 段"),
        ("1 段", "1 行"),
        ("2 份，已定位对应区间 1 段", "1 份，已定位对应区间 2 段"),
        ("S28", "S27"),
        ("反向材料", "支持材料"),
        ("不能证明全覆盖", "证明全覆盖"),
        ("上游材料缺失或不完整，不能排除共同来源。", ""),
    ],
)
def test_guard_edited_same_line_and_qualification(history_case, before, after):
    client, _, _, _, brief = setup(history_case, "refutes")
    body = edited(draft(client, brief, "letter")[0])
    assert before in body["text"]
    result = review(client, body, text=body["text"].replace(before, after), export=True)
    assert result["status"] == "NEEDS_BUSINESS_REVISION" and "docx" not in result
    assert not result["external"]["ready"]


def test_new_unattributed_claims_or_private_copies(history_case):
    client, _, _, _, brief = setup(history_case)
    body, plan = draft(client, brief)
    body = edited(body)
    assert review(client, body)["external"]["ready"]
    for line in (
        "已复核版本 9 份。",
        "该片段已完整覆盖。",
        "代码覆盖率为100%。",
        "本项证明双方同源。",
        "根据本记录确定复制方向。",
        "甲方复制了乙方的代码。",
        "甲方首次创作于2020年。",
        "作品权属为乙方。",
        "上游已经排除。",
        "本项系支持材料。",
        "本项证据支持原告。",
    ):
        checked = review(client, body, text=body["text"] + "\n" + line)
        assert checked["checks"]["technical"] == "verify", line
        assert not checked["external"]["ready"]
    for line in (
        "内部交付单 001",
        "内部意见，需要核对独立来源",
        "复核人甲",
        "private/fees.py",
        "initial",
        "交付轨迹",
    ):
        checked = review(client, body, text=body["text"] + "\n" + line)
        assert not checked["external"]["ready"], line
    scope = plan["facts"][0]["history_evidence"]["scope"]
    changed = review(client, body, text=body["text"].replace(scope, ""))
    assert changed["checks"]["technical"] == "conflict"


def test_unlinked_adoption_stays_out_of_research_and_opt_out(history_case):
    client, _, _, _, brief = setup(history_case)
    assert not client.get(GAPS).json()[0]["matches"]
    assert not client.get(RESEARCH).json()["issues"][0].get("history_refs")
    body, _ = draft(client, dict(brief, trace_software=False), "letter")
    assert "S28" not in body["text"] and OBSERVATION not in body["text"]
    result = review(client, edited(body), export=True)
    assert "secret/invoice.py" in package(result)
    assert OBSERVATION not in result["external"]["preview"]


def choose_law(client):
    (item,) = client.get(RESEARCH).json()["issues"]
    url = RESEARCH + "/" + str(item["issue_id"])
    query = {"query": "源程序和目标程序是否属于同一作品", "basis": item["basis"]}
    options = client.post(url + "/search", json=query).json()["items"]
    hit = next(row for row in options if row["kind"] == "law")
    choice = dict(
        query,
        source_id=hit["id"],
        version_key=hit["version_key"],
        confirmed=True,
        previous=0,
        reviewer="核实人乙",
        note="用以区分程序的不同表达",
        direction="supports",
    )
    response = client.post(url + "/reviews", json=choice)
    assert response.status_code == 200, response.text
    (current,) = client.get(RESEARCH).json()["issues"]
    assert current["selectable"]
    return [{"issue_id": item["issue_id"], "version": current["version"]}]


@pytest.mark.parametrize("direction", ["supports", "refutes"])
def test_real_research_scope_and_withdrawal(history_case, direction):
    client, _, link, item, brief = setup(history_case, direction)
    (gap,) = client.get(GAPS).json()
    (row,) = gap["matches"]
    assert row["card_id"] == "S28" and gap[direction] == 1
    assert gap["supports"] == int(direction == "supports")
    research = choose_law(client)
    linked = dict(brief, selections=[], research=research)
    body, plan = draft(client, linked, "claim")
    (block,) = plan["research_blocks"]
    assert block[direction] == [f"演变证据 #{item['id']} · 复核 #{row['review_id']}  {row['name']}"]
    assert block["history_refs"][0]["scope"] == row["scope"]
    assert block["blocked"] == (direction == "refutes")
    check = review(client, ready(body), export=True)
    assert "演变证据 #" in package(check)
    assert check["external"]["ready"] == (direction == "supports"), check
    if direction == "supports":
        public = package(release(client, ready(body), check["external"]).json())
        assert "演变证据" not in public and OBSERVATION not in public
        assert "交付轨迹" not in public and "S28" not in public
    combined, plan = draft(client, dict(brief, research=research), "letter")
    checked = review(client, ready(combined), export=True)
    assert checked["external"]["ready"], checked
    assert OBSERVATION in checked["external"]["preview"]
    assert row["scope"] in checked["external"]["preview"]
    response = client.post(link, json=decision(item, decision="needs_more"))
    assert response.is_success
    assert not client.get(GAPS).json()[0]["matches"]
    (updated,) = client.get(RESEARCH).json()["issues"]
    assert updated["stale"] and not updated["selectable"]
    assert client.post("/counsel/review", json=body).status_code == 409
    assert client.post("/counsel/review", json=combined).status_code == 409


@pytest.mark.parametrize(
    "change", ["withdraw", "reapprove", "issue", "original", "review", "metadata", "index"]
)
def test_stale_or_damaged_evidence_does_not_restore_or_release(history_case, change):
    client, db, link, item, brief = setup(history_case, "supports")
    body = edited(draft(client, brief, "claim")[0])
    approved = review(client, body)["external"]
    assert approved["ready"]
    saved = client.post("/counsel/drafts", json=body)
    url = CASE + "/drafts/" + str(saved.json()["id"])
    assert client.get(url).status_code == 200
    if change in ("withdraw", "reapprove"):
        rejected = client.post(link, json=decision(item, decision="rejected")).json()
        if change == "reapprove":
            assert client.post(link, json=decision(rejected)).is_success
    elif change == "issue":
        db.query(models.CaseIssue).one().title = "变更后的争点"
        db.commit()
    elif change == "original":
        db.query(models.RepositoryHistorySource).first().data = b"different"
        db.commit()
    elif change == "review":
        db.query(models.EvidenceReview).one().note = "变更掉的人工复核记录"
        db.commit()
    elif change == "metadata":
        artifact = db.query(models.EvidenceArtifact).one()
        artifact.payload = artifact.payload.replace("private/fees.py", "new/fees.py")
        db.commit()
    elif change == "index":
        url_index = "/software-comparisons/cases/1/indexes/" + item["report"]["index_id"]
        res = client.post(
            url_index + "/stage",
            data={"side": "A", "batch": "new", "paths": json.dumps(["a.py"])},
            files=[("files", ("a.py", MOVED))],
        )
        assert res.is_success, res.text
    if change != "reapprove":
        assert not client.get(CASE).json()["records"]
    assert not client.get(GAPS).json()[0]["matches"]
    assert client.get(url + "/preview").json()["text"] == body["text"]
    assert client.get(url).status_code == 409
    assert client.post("/counsel/advice", json=body["brief"]).status_code == 409
    assert client.post("/counsel/drafts", json=body).status_code == 409
    assert client.post("/counsel/review", json=dict(body, export=True)).status_code == 409
    assert release(client, body, approved).status_code == 409


def test_upstream_hits_and_gap_do_not_expand_reviewed_counts(client_db, monkeypatch, tmp_path):
    setup_data = make_history(
        client_db,
        monkeypatch,
        tmp_path,
        [
            ("approved", {"chosen.py": MOVED}, "B"),
            ("unselected", {"extra.py": MOVED}, "A"),
            ("common", {"common.py": MOVED, "outside.py": b"print('unavailable')"}, "U"),
        ],
    )
    setup_data[-1]["selected"] = setup_data[-1]["selected"][:1]
    client, _, _, _, brief = setup(setup_data, "supports")
    body, plan = draft(client, brief, "defense")
    (fact,) = plan["facts"]
    assert fact["observation"] == OBSERVATION
    scope = fact["history_evidence"]["scope"]
    assert "上游来源" in scope and "历史记录存在缺口" in scope
    result = review(client, edited(body))
    assert result["external"]["ready"] and scope in result["external"]["preview"]
    assert "extra.py" not in json.dumps(fact)


def test_pending_review_not_usable_as_support():
    with pytest.raises(ValueError, match="方向"):
        counsel_facts.history_scope({"repository_history": {}}, {"issue": {"direction": "pending"}})
