"""Independent whole-file evidence must survive sparse function ranking."""

import json
from hashlib import sha256
from io import StringIO

import pytest
from test_p2_api import api as api
from test_p2_api import wait
from test_software_comparison import client_db as client_db

from app.services.repository_index import fingerprints, ingest, store

BODY = b"""def fees(gross, fee):
    net = gross - fee
    premium = net // 13
    return (net + premium) * 7 - fee
"""
SCRIPT = b"""income = gross - deductions
bonus = income // 100
print(income + bonus)
"""


@pytest.fixture
def repo(tmp_path):
    return store.Repository(tmp_path, 1, "a" * 32)


@pytest.mark.parametrize(
    ("name", "data", "tag"),
    [
        ("main.py", SCRIPT, "no_function"),
        ("map.ts", b"export const data = {lat:10, lon:25};", "no_function"),
        ("fee.py", b"def fee(x): return x+1\n", "short"),
        ("text.py", b"\xff\xff", "failed"),
    ],
)
def test_identical_without_function_proof(repo, name, data, tag):
    repo.stage("A", "first", {name: data})
    repo.stage("B", "second", {"copy/" + name: data})
    with pytest.raises(store.Busy):
        repo.coverage()
    repo.run()
    page = repo.coverage(reason="identical")
    (item,) = page["items"]
    assert page["total"] == page["counts"][tag] == 1
    assert item["digest"] == sha256(data).hexdigest() and item["kind"] == "file"
    assert [loc["side"] for loc in item["locations"]] == ["A", "B"]
    assert not repo.summary()["stats"]["verified"]
    assert tag == "short" or not repo.results()
    out = StringIO()
    repo.report(out)
    assert json.loads(out.getvalue())["coverage"] == page
    assert "income = gross" not in out.getvalue()


@pytest.mark.parametrize("copies", [12, 127, 128, 130])
def test_duplicate_paths_do_not_suppress_or_crowd_distinct_hits(repo, copies):
    repo.stage("A", "source", {"main.py": BODY})
    files = {f"copies/{i:03}.py": BODY for i in range(copies)}
    files["z.py"] = BODY.replace(b"fees", b"renamed")
    repo.stage("B", "dest", files)
    repo.run()
    (row,) = repo.results()
    first, second = row["candidates"]
    assert first["verification"] and first["right"]["path"] == "copies/000.py"
    assert second["right"]["path"] == "z.py"
    assert not row["hot"]
    (record,) = repo.coverage(q=f"COPIES/{copies - 1:03}.PY", reason="duplicate")["items"]
    assert len(record["locations"]) == copies + 1
    assert {"indexed", "identical", "duplicate"} <= set(record["reasons"])
    repo.stage("B", "dest", {"new.py": BODY})
    repo.run()
    assert repo.coverage(reason="duplicate")["total"] == 0
    assert repo.coverage(reason="identical")["total"] == 1


def test_upstream_is_separate_from_same_file_and_reversible(repo):
    repo.stage("A", "first", {"one.py": BODY})
    repo.stage("B", "second", {"two.py": BODY})
    repo.stage("U", "base", {"other.py": BODY.replace(b"fees", b"inherited")})
    repo.run()
    (row,) = repo.results()
    assert row["upstream"] > 0 and row["candidates"] == []
    assert repo.coverage(reason="suppressed")["total"] == 1
    assert repo.coverage(reason="upstream")["total"] == 0
    repo.stage("U", "base", {"other.py": BODY})
    repo.run()
    (triple,) = repo.coverage(reason="upstream")["items"]
    assert "identical" in triple["reasons"]
    assert [loc["side"] for loc in triple["locations"]] == ["A", "B", "U"]
    repo.stage("U", "base", {})
    repo.run()
    assert repo.coverage(reason="suppressed")["total"] == 0
    assert repo.results()[0]["candidates"][0]["verification"]


def test_exact_non_function_paragraph_with_line_numbers(repo):
    a = b"\xef\xbb\xbf# header\r\n" + SCRIPT.replace(b"\n", b"\r\n") + BODY
    b = b"\n\n" + SCRIPT + b"\n# end\n"
    repo.stage("A", "src", {"one.py": a})
    repo.stage("B", "dst", {"two.py": b})
    repo.stage("U", "base", {"three.py": SCRIPT})
    repo.run()
    (item,) = repo.coverage(reason="block")["items"]
    assert item["digest"] == sha256(SCRIPT.rstrip()).hexdigest()
    assert "upstream" in item["reasons"] and item["kind"] == "block"
    assert [(p["start"], p["end"]) for p in item["locations"]] == [(2, 4), (3, 5), (1, 3)]
    assert item["locations"][0]["source_digest"] == sha256(a).hexdigest()
    assert repo.coverage(reason="identical")["total"] == 0
    assert not repo.summary()["stats"]["verified"]
    assert not fingerprints.extract("a.py", BODY)["blocks"]
    assert "income = gross" not in json.dumps(item)
    repo.stage("B", "dst", {"two.py": b.replace(b"100", b"110")})
    repo.run()
    assert repo.coverage(reason="block")["total"] == 0


def test_ignored_filters_and_no_client_path_guess(repo):
    names = ["code.py", "vendor/copy.py", *(f"note-{i:02}.md" for i in range(20))]
    files, origin = ingest.directory(names, [SCRIPT] * len(names))
    origin["ignored"] += 9
    origin["ignored_by_reason"]["client_size"] = 9
    repo.stage("A", "inputs", files, origin)
    repo.stage("B", "more", {"test.py": b"", "bad.py": b"\xff"})
    repo.run()
    assert repo.summary()["stats"]["ignored"] == 30
    assert "ignored_files" not in repo.summary()["batches"][0]["origin"]
    page = repo.coverage(q="INPUTS", reason="ignored")
    assert len(page["items"]) == 3
    assert sum(i["skipped"] for i in page["items"]) == 30
    assert repo.coverage(q="note-19.md", reason="extension")["total"] == 1
    assert repo.coverage(q="vendor", reason="directory")["total"] == 1
    assert repo.coverage(reason="client_size")["items"][0]["locations"][0]["path"] == ""
    assert repo.coverage(reason="empty")["total"] == 1
    assert repo.coverage(q="utf-8", reason="failed")["total"] == 1
    assert repo.coverage(offset=1, limit=1, reason="ignored")["items"] == page["items"][1:2]
    with pytest.raises(ValueError):
        repo.coverage(reason="unknown")
    with pytest.raises(ValueError):
        repo.coverage(limit=101)


def test_block_limit_is_visible(repo):
    data = (SCRIPT + b"\n") * (fingerprints.MAX_BLOCKS + 1)
    repo.stage("A", "src", {"many.py": data})
    repo.stage("B", "dst", {"none.py": b""})
    repo.run()
    (item,) = repo.coverage(reason="limited")["items"]
    assert item["issues"] and "no_function" in item["reasons"]


def test_coverage_http_roundtrip_and_directory_skip_reasons(api):
    client, _, url = api
    assert client.get(url + "/coverage").status_code == 409
    for side in ("A", "B"):
        result = client.post(
            url + "/stage",
            data={
                "side": side,
                "batch": "web",
                "paths": '["script.py"]',
                "skipped": "7",
                "skipped_reasons": '{"client_size":3,"client_directory":3,"client_extension":1}',
            },
            files={"files": ("script.py", SCRIPT)},
        )
        assert result.is_success, result.text
    assert client.post(url + "/run").is_success
    assert wait(client, url, "ready")["stats"]["ignored"] == 14
    assert client.get(url + "/results").json()["total"] == 0
    coverage = client.get(url + "/coverage").json()
    assert coverage["counts"]["identical"] == 1
    assert client.get(url + "/report").json()["coverage"] == coverage
    skipped = client.get(url + "/coverage?reason=client_size&offset=1&limit=1").json()
    assert skipped["total"] == 2 and len(skipped["items"]) == 1
    assert skipped["items"][0]["locations"] == [{"side": "B", "batch": "web", "path": ""}]
    assert client.get(url + "/coverage?reason=unknown").status_code == 422
    assert client.get(url + "/coverage?q=SCRIPT").json()["total"] == 1
