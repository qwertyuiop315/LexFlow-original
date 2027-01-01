"""From a ZIP and an edited C source to a reviewed Word file and offline replay."""

import base64
import io
import zipfile

from docx import Document
from openpyxl import load_workbook
from test_p0_alignment import BASE, CHANGED
from test_software_comparison import URL, bundle
from test_software_comparison import client_db as client_db
from test_software_p2 import unpack, verify

from app.api import counsel, software_tools


def test_p0_archive_replay_and_draft(client_db, tmp_path):
    client, _ = client_db
    client.app.include_router(software_tools.router)
    client.app.include_router(counsel.router)
    files = {"left": ("source.zip", bundle({"src/fees.c": BASE[1]})), "right": CHANGED}
    posted = client.post(URL, files=files, data={"case_id": 1, "alignment": True})
    assert posted.status_code == 200, posted.text[:500]
    result = posted.json()
    artifact = result["artifact_id"]
    report = result["report"]
    exp = report["professional"]["expression"]
    assert exp["version"] == "ranges-v4" and not exp["pairs"]
    assert exp["alignment"]["matched_tokens"] == [27, 27]
    assert [4, "    trace(net);"] in result["preview"][-1]["right"]
    assert "trace(net)" not in str(report)
    unpack(client, report, tmp_path)
    replay = verify(tmp_path, files, report["sha256"])
    assert replay.returncode == 0, (replay.stdout, replay.stderr)
    explanation = result["explanation"]
    assert explanation["cards"][-1]["id"] == "S25"
    review = {
        "explanation_sha256": explanation["sha256"],
        "explanation_tip": explanation["tip"],
        "decision": "confirmed",
        "note": "已复核两份原件的对应区间",
    }
    approved = client.post(f"/evidence-artifacts/{artifact}/reviews", json=review)
    assert approved.status_code == 200, approved.text[:300]
    path = f"{URL}/cases/1"
    assert client.get(path + "?artifact_id=987654").json() == []
    (item,) = client.get(path + f"?artifact_id={artifact}").json()
    assert item["status"] == "confirmed" and "preview" not in item
    delivery = client.post(
        f"{path}/{artifact}/delivery",
        json={"review_id": item["review_id"], "explanation_sha256": explanation["sha256"]},
    )
    assert delivery.status_code == 200, delivery.text[:300]
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(delivery.json()["archive"]))) as archive:
        book = load_workbook(io.BytesIO(archive.read("evidence.xlsx")))
        edits = list(book["改写定位"].values)[1:]
        assert any(row[1] == "插入" and int(row[4]) == 0 for row in edits)
        assert sum(int(row[4]) for row in edits) == 27
        assert archive.read("report.pdf").startswith(b"%PDF")
    (record,) = client.get("/counsel/cases/1").json()["records"]
    brief = {
        "case_id": 1,
        "client": "甲",
        "opponent": "乙",
        "template": "letter",
        "side": "claimant",
        "facts": "双方提交源码。",
        "goal": "请求说明开发过程。",
        "trace_software": True,
        "selections": [{k: record[k] for k in ("id", "version", "review_id")}],
    }
    plan = client.post("/counsel/advice", json=brief).json()
    params = {"brief": brief, "version": plan["version"], "approved": True}
    draft = client.post("/counsel/draft", json=params).json()["text"]
    assert "近似对应 1 段" in draft
    bad = client.post(
        "/counsel/review",
        json=dict(params, text=draft.replace("近似对应 1 段", "近似对应 8 段"), export=True),
    ).json()
    assert bad["status"] == "NEEDS_BUSINESS_REVISION" and "docx" not in bad
    ok = client.post("/counsel/review", json=dict(params, text=draft, export=True)).json()
    assert "docx" in ok, ok
    document = Document(io.BytesIO(base64.b64decode(ok["docx"])))
    text = "\n".join(p.text for p in document.paragraphs)
    assert "src/fees.c:" in text and "fees2.c:" in text
    assert "trace(net)" not in text


def test_p0_pinned_github_and_zip(client_db, monkeypatch):
    import httpx
    from test_p0_alignment import PY, PY_TRACE

    from app.services import software_github

    client, _ = client_db
    sha = "c" * 40
    archive = bundle({f"source-{sha}/lib/net.py": PY})

    def respond(request):
        if request.url.host == "api.github.com":
            return httpx.Response(200, content=sha.encode())
        assert request.url.host == "codeload.github.com" and request.url.path.endswith(
            "/zip/" + sha
        )
        return httpx.Response(200, content=archive)

    factory = httpx.Client
    monkeypatch.setattr(
        software_github.httpx,
        "Client",
        lambda **kwargs: factory(transport=httpx.MockTransport(respond), **kwargs),
    )
    changed = PY.replace(b"    return", PY_TRACE + b"    return")
    req = client.post(
        URL,
        files={"right": ("fork.zip", bundle({"new.py": changed}))},
        data={"left_url": "https://github.com/demo/source/tree/stable", "alignment": True},
    )
    assert req.status_code == 200, req.text[:300]
    data = req.json()
    assert data["report"]["profiles"][0]["github"]["commit"] == sha
    exp = data["report"]["professional"]["expression"]
    (pair,) = exp["alignment"]["pairs"]
    assert pair["left"][0] == "lib/net.py" and pair["right"][0] == "new.py"
    assert any(change["kind"] == "insert" for change in pair["edits"])
    assert data["artifact_id"] is None
