import io
import threading
import zipfile

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.api import software_comparison as routes
from app.api.evidence import router as evidence_router
from app.database import get_db
from app.services import software_comparison as service
from app.services import software_github as github
from app.services.software_worker import sources

SOURCE = b"int compute(int item) { return item * 3 + 4; }"
FILES = {
    "left": ("first.c", SOURCE),
    "right": ("second.c", SOURCE.replace(b"compute", b"calculate")),
}
URL = "/software-comparisons"
needs_os = pytest.mark.skipif(
    not (service.engine_src() / "os_compare_agent/analyzer.py").is_file(), reason="OS engine absent"
)


def bundle(entries):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return stream.getvalue()


@pytest.fixture
def client_db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    models.Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(models.Case(title="测试项目", claimant="A", employer="B"))
    db.commit()
    app = FastAPI()
    app.include_router(routes.router)
    app.include_router(evidence_router)
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        yield client, db
    db.close()
    engine.dispose()


@needs_os
def test_normalized_rename_and_archive(client_db):
    client, db = client_db
    result = client.post(URL, files=FILES).json()
    assert result["artifact_id"] is None and not db.query(models.EvidenceArtifact).count()
    report = result["report"]
    assert report["metrics"]["similarity"] == 1 and report["metrics"]["identical_files"] == 0
    assert report["left_only"] == ["compute"] and report["right_only"] == ["calculate"]
    assert report["sha256"] == service.report_digest(report)
    for _ in range(2):
        saved = client.post(URL, files=FILES, data={"case_id": 1}).json()
        assert saved["artifact_id"] and saved["report"] == report
    artifact = db.query(models.EvidenceArtifact).one()
    assert SOURCE.decode() not in artifact.payload
    assert saved["preview"][0]["left"][0][1] == SOURCE.decode()
    assert client.get(URL + "/cases/1").json() == [
        {key: value for key, value in saved.items() if key != "preview"}
    ]
    artifact.payload = artifact.payload.replace("first.c", "changed.c")
    db.commit()
    assert client.get(URL + "/cases/1").json() == []


@needs_os
def test_baseline_removes_all(client_db):
    client, _ = client_db
    report = client.post(URL, files={**FILES, "baseline": ("base.c", SOURCE)}).json()["report"]
    metrics = report["metrics"]
    assert metrics["shared"] == metrics["excluded"] > 0
    assert metrics["remaining"] == 0 and metrics["similarity"] is None and not report["pairs"]


@needs_os
def test_partial_baseline_keeps_original_line_numbers():
    extra = b"int read(int *ptr) { if (!ptr) return -1; return *ptr; }"
    archive = bundle(
        {"common.c": SOURCE, "src/read.cpp": b"\n" * 5000 + extra, "vendor/skip.c": SOURCE}
    )
    report = service.compare([("one.zip", archive), ("two.zip", archive), ("base.h", SOURCE)])
    assert report["profiles"][0]["files"] == 2
    assert report["metrics"]["remaining"] > 0 and report["metrics"]["excluded"] > 0
    assert report["pairs"][0]["left"] == report["pairs"][0]["right"] == ["src/read.cpp", 5001]


@pytest.mark.parametrize("path", ["../source.c", "/source.c", "C:/test.c"])
def test_zip_paths_rejected(path):
    with pytest.raises(ValueError):
        list(sources("input.zip", bundle({path: SOURCE})))


def test_optional_engine(client_db, monkeypatch, tmp_path):
    client, _ = client_db
    monkeypatch.setenv("LEXFLOW_OS_ROOT", str(tmp_path))
    assert client.post(URL, files=FILES).status_code == 503
    assert client.get(URL + "/cases/1").json() == []


def test_parallel_inputs(monkeypatch):
    barrier = threading.Barrier(3, timeout=5)

    def analyze(name):
        barrier.wait()
        return {
            "name": name,
            "sha256": name,
            "files": {},
            "functions": [],
            "fingerprints": {},
            "lines": 0,
            "capped": 0,
            "window": 9,
            "limit": 400,
        }

    monkeypatch.setattr(service, "analyze", analyze)
    assert [item["name"] for item in service.compare(["A", "B", "base"])["profiles"]] == [
        "A",
        "B",
        "base",
    ]


@pytest.mark.parametrize(
    "suffix,source",
    [
        ("py", "def run(value):\n    return test(value + 1)"),
        ("java", "class Test { int run(int x){return test(x);}}"),
        ("cs", "class Test { int run(int x){return test(x);}}"),
        ("go", "package main\nfunc run(x int) int {return test(x)}"),
        ("js", "function run(x){return test(x);}"),
        ("tsx", "const run = (x:number) => test(x);"),
        ("ts", "const run = (x:number) => test(x);"),
    ],
)
def test_language_without_os(monkeypatch, tmp_path, suffix, source):
    monkeypatch.setenv("LEXFLOW_OS_ROOT", str(tmp_path))
    result = service.analyze(("demo." + suffix, source.encode()))
    assert result["tokenizer"] == "local" and result["fingerprints"]
    assert result["calls"] == [["run", "test"]] and result["shapes"] and not result["skipped"]


def test_local_reuse_and_provenance():
    common = b"// SPDX-License-Identifier: MIT\nfunction helper(value){return value + 1;}"
    manifest = b'{"dependencies":{"example":"file:private/path"},"license":"MIT"}'
    left = bundle(
        {
            "helper.js": common,
            "package.json": manifest,
            "LICENSE": b"license text",
            "vendor/other.js": common,
        }
    )
    right = bundle(
        {
            "lib/util.js": common,
            "entry.js": b"function run(value){if(value>0)return helper(value);return null;}",
            "package.json": manifest,
            "other/package.json": b"bad json",
        }
    )
    report = service.compare([("a.zip", left), ("b.zip", right)])
    extra = report["insights"]
    assert extra["coverage"][0] == 1 and 0 < extra["coverage"][1] < 1
    assert extra["files"][0]["exact"] and extra["files"][0]["right"] == "lib/util.js"
    assert extra["common_packages"] == ["npm/example"] and "private/path" not in str(report)
    assert extra["modules"][3]["edges"] == [("entry.js", "lib/util.js")]
    first, second = report["profiles"]
    assert first["notices"] == [["helper.js", 1, "MIT"]] and first["inventory"]["omitted"] == 1
    assert "LICENSE" in first["inventory"]["licenses"] and second["inventory"]["unread"] == [
        "other/package.json"
    ]
    clean = service.compare([("a.zip", left), ("b.zip", right), ("base.zip", left)])["insights"]
    assert (
        clean["coverage"] == [None, 0] and clean["files"] == [] and clean["upstream_packages"] == 1
    )


def test_scope_of_case_search(client_db):
    client, db = client_db
    db.add(models.Case(title="另一案件", claimant="B", employer="C"))
    db.commit()
    client.post(URL, files=FILES, data={"case_id": 1}).raise_for_status()
    query = {"left": FILES["left"]}
    assert client.post(URL + "/cases/2/search", files=query).json()["matches"] == []
    rows = client.post(URL + "/cases/1/search", files=query).json()["matches"]
    assert len(rows) == 2 and rows[0]["exact"] and not rows[1]["exact"]
    assert rows[1]["score"] == 1 and db.query(models.EvidenceArtifact).count() == 1
    artifact = db.query(models.EvidenceArtifact).one()
    artifact.payload = artifact.payload.replace("first.c", "wrong.c")
    db.commit()
    assert client.post(URL + "/cases/1/search", files=query).json()["invalid"] == 1


def test_assets_are_distinct_from_source_matching():
    first = bundle(
        {"main.c": SOURCE, "common.css": b"body {}", "app.css": b".app {}", "extra.css": b".app {}"}
    )
    second = bundle({"main.c": SOURCE, "common.css": b"body {}", "renamed.css": b".app {}"})
    base = bundle({"main.c": SOURCE, "common.css": b"body {}"})
    report = service.compare([("a.zip", first), ("b.zip", second), ("base.zip", base)])
    extra = report["insights"]
    assert extra["asset_count"] == extra["excluded_assets"] == 1
    assert extra["assets"][0]["right"] == "renamed.css" and report["metrics"]["similarity"] is None
    assert service.evidence_base(report)["cards"][-1]["id"] == "S8"


def test_common_ir_and_original_locations(client_db):
    client, _ = client_db
    inputs = {
        "left": ("add.py", b"\n\ndef add(x):\n    return x + 1"),
        "right": ("value.ts", b"function increment(y:number){return y + 1;}"),
    }
    result = client.post(URL, files=inputs).json()
    report = result["report"]
    assert report["structure"][0]["similarity"] == 1
    assert (
        report["ir_pairs"][0]["left"] == ["add.py", 3] and result["preview"][-1]["right"][0][0] == 1
    )
    assert not client.post(URL, files={**inputs, "baseline": inputs["left"]}).json()["report"][
        "ir_pairs"
    ]
    assert not client.post(
        URL, files={**inputs, "right": ("value.js", b"function subtract(y){return y - 1;}")}
    ).json()["report"]["ir_pairs"]


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/a/b",
        "http://github.com/org/repo",
        "https://github.com/u/r/blob/main/a.c",
        "https://github.com/org/repo?token=x",
        "https://github.com/a/b/tree/../c",
    ],
)
def test_github_input_validation(client_db, url):
    client, _ = client_db
    assert (
        client.post(URL, data={"left_url": url}, files={"right": FILES["right"]}).status_code == 422
    )


def test_github_pinned_mixed_and_search(client_db, monkeypatch):
    client, _ = client_db
    sha = "a" * 40
    calls = []
    # Serve the same ZIP bytes across requests, including member timestamps.
    archive = bundle({f"project-{sha}/src/code.c": SOURCE})

    def request(req):
        calls.append(str(req.url))
        if req.url.host == "api.github.com":
            return httpx.Response(200, content=sha.encode())
        assert req.url.host == "codeload.github.com" and req.url.path.endswith("/zip/" + sha)
        return httpx.Response(200, content=archive)

    factory = httpx.Client
    monkeypatch.setattr(
        github.httpx,
        "Client",
        lambda **kwargs: factory(transport=httpx.MockTransport(request), **kwargs),
    )
    url = "https://github.com/demo/project/tree/feature/example"
    result = client.post(
        URL, data={"left_url": url, "case_id": 1}, files={"right": FILES["right"]}
    ).json()
    report = result["report"]
    assert report["profiles"][0]["github"]["commit"] == sha and report[
        "sha256"
    ] == service.report_digest(report)
    assert report["pairs"][0]["left"] == ["src/code.c", 1]
    assert result["preview"][0]["left"][0][1] == SOURCE.decode()
    assert client.get(URL + "/cases/1").json()[0]["report"] == report
    assert client.post(URL + "/cases/1/search", data={"left_url": url}).json()["matches"][0][
        "exact"
    ]
    assert client.post(URL, files=FILES, data={"left_url": url}).status_code == 422
    all_remote = client.post(
        URL,
        data={
            "left_url": url,
            "right_url": "https://github.com/demo/fork.git",
            "baseline_url": url,
        },
    ).json()
    assert all_remote["report"]["metrics"]["similarity"] is None and len(calls) == 8


def test_github_no_redirects_and_bounded_reads():
    for status, expected in [(302, 502), (200, 413), (403, 429)]:
        with httpx.Client(
            transport=httpx.MockTransport(
                lambda _, status=status: httpx.Response(status, content=b"12345")
            )
        ) as client:
            with pytest.raises(routes.HTTPException) as error:
                github.read(client, "https://api.github.com/", 4, float("inf"), "application/zip")
            assert error.value.status_code == expected


@needs_os
def test_busy_and_invalid_source_release_slot(client_db):
    client, _ = client_db
    with routes._slot:
        assert client.post(URL, files=FILES).status_code == 429
    assert client.post(URL, files={**FILES, "left": ("empty.c", b"")}).status_code == 422
    assert client.post(URL, files=FILES).status_code == 200


@needs_os
@pytest.mark.parametrize(
    "suffix,source",
    [("c", SOURCE), ("cpp", SOURCE), ("rs", b"fn calc(item:i32)->i32{item * 3 + 4}")],
)
def test_parser_line_offsets(suffix, source):
    pytest.importorskip("tree_sitter_" + {"rs": "rust"}.get(suffix, suffix))
    result = service.analyze(("file." + suffix, b"\n" * 5000 + source))
    assert not result["skipped"] and next(iter(result["shapes"].values()))[1] == 5001


@needs_os
def test_cross_file_calls_and_tree():
    pytest.importorskip("tree_sitter_c")
    archive = bundle({"src/main.c": b"int main(void){return compute(9);}", "lib/math.c": SOURCE})
    first = ("one.zip", archive)
    shapes, calls, modules = service.compare([first, first])["structure"]
    assert shapes["remaining"] == 2 and shapes["similarity"] == 1
    assert calls["samples"] == ["main → compute"]
    assert modules["samples"] == ["src/main.c → lib/math.c"]
    changed = bundle(
        {
            "src/main.c": b"int main(void){return compute(9);}",
            "lib/math.c": SOURCE.replace(b"+", b"-"),
        }
    )
    assert "局部指纹的重合比例高于" in service.compare([first, ("diff.zip", changed)])["advice"]
    for row in service.compare([first, first, first])["structure"]:
        assert row["excluded"] > 0 and row["remaining"] == 0 and row["similarity"] is None


@needs_os
def test_parse_failure_keeps_fingerprints():
    broken = ("broken.c", SOURCE + b"\nint fail( {")
    report = service.compare([broken, broken])
    assert report["profiles"][0]["skipped"] == ["broken.c"]
    assert report["metrics"]["similarity"] == 1
    assert all(row["similarity"] is None for row in report["structure"])


@needs_os
def test_adopted_review_document(client_db, monkeypatch):
    from app.services.evidence_advice import GatewayAdviceProvider

    client, db = client_db
    result = client.post(URL, files=FILES, data={"case_id": 1}).json()
    artifact = result["artifact_id"]
    target = f"{URL}/cases/1/{artifact}/document"
    advice = f"/v1/evidence-artifacts/{artifact}/advice"
    reviews = f"/evidence-artifacts/{artifact}/reviews"
    monkeypatch.setattr(
        GatewayAdviceProvider, "select", lambda self, signals: '{"tip":"source","score":100}'
    )
    assert client.post(advice, json={}).json()["mode"] == "rule_fallback"
    monkeypatch.setattr(GatewayAdviceProvider, "select", lambda self, signals: '{"tip":"limits"}')
    version = client.post(advice, json={}).json()["explanation"]
    assert version["tip"] == "limits" and version["cards"] == result["explanation"]["cards"]
    body = {"explanation_sha256": version["sha256"], "review_id": 1}
    assert client.post(target, json=body).status_code == 409
    review = {
        "explanation_sha256": version["sha256"],
        "explanation_tip": "limits",
        "decision": "confirmed",
        "note": "已核对原件",
    }
    assert client.post(reviews, json=dict(review, explanation_tip="source")).status_code == 409
    assert client.post(reviews, json=review).status_code == 200
    assert client.get(URL + "/cases/1").json()[0]["explanation"] == version
    for _ in range(2):
        doc = client.post(target, json=body).json()
        assert version["sha256"] in doc["text"] and "已核对原件" in doc["text"]
    assert db.query(models.Document).one().processing_status == "derived"
    assert db.query(models.EvidenceLink).one().artifact_id == artifact
    assert client.post(reviews, json=dict(review, decision="rejected")).status_code == 200
    assert client.post(target, json=body).status_code == 409


TRACE_SAMPLE = (
    b"def total(x,y):\n    a=x*3+y*7\n    if a>10:\n        return a*5+7\n    return a-11\n"
)


@pytest.mark.parametrize("expression", ["y - x", "x - x", "x - 99"])
def test_lineage_counterexamples(expression):
    original = "x - 1" if "99" in expression else "x - y"
    report = service.compare(
        [
            (name, f"def fn(x,y):\n    return {expr}".encode())
            for name, expr in [("a.py", original), ("b.py", expression)]
        ]
    )
    assert report["structure"][0]["similarity"] == 1
    assert report["lineage"]["conflicts"] == 1
    assert report["lineage"]["pairs"][0]["kind"] == "结构差异"
    assert not any(row["remaining"] for row in report["lineage"]["rows"])


def test_lineage_edit_and_baseline(client_db):
    client, _ = client_db
    edited = TRACE_SAMPLE.replace(b"x", b"key").replace(b"    if", b"    unused=4\n    if")
    files = {"left": ("a.py", TRACE_SAMPLE), "right": ("b.py", edited)}
    output = client.post(URL, files=files).json()
    report = output["report"]
    strict, blocks, anchors = report["lineage"]["rows"]
    assert strict["remaining"] == 0 and blocks["remaining"] and anchors["remaining"]
    assert len(output["preview"]) == sum(
        len(items) for items in [report["pairs"], report["ir_pairs"], report["lineage"]["pairs"]]
    )
    card = next(card for card in output["explanation"]["cards"] if card["id"] == "S9")
    assert "a.py:" in card["support"] and "b.py:" in card["support"]
    clean = client.post(URL, files={**files, "baseline": files["left"]}).json()["report"]["lineage"]
    assert not clean["pairs"] and all(not row["remaining"] for row in clean["rows"])
    legacy = {k: v for k, v in report.items() if k != "lineage"}
    assert not any(card["id"] == "S9" for card in service.evidence_base(legacy)["cards"])


def test_lineage_os_fallback_and_renaming(monkeypatch, tmp_path):
    samples = [
        ("a.py", TRACE_SAMPLE),
        ("b.py", TRACE_SAMPLE.replace(b"x", b"key").replace(b"total", b"sum2")),
    ]
    original = service.compare(samples)["lineage"]
    monkeypatch.setenv("LEXFLOW_OS_ROOT", str(tmp_path))
    assert service.compare(samples)["lineage"] == original
    assert original["conflicts"] == 0 and all(row["similarity"] == 1 for row in original["rows"])


def test_lineage_partial_and_same_commit():
    origins = [{"commit": "a" * 40}] * 2
    samples = [("a.py", TRACE_SAMPLE), ("b.py", TRACE_SAMPLE + b"\nif :\n")]
    trace = service.compare(samples, origins)["lineage"]
    assert trace["partial"] and trace["same_commit"] and not trace["same_bytes"]
    assert all(row["similarity"] is None for row in trace["rows"])
