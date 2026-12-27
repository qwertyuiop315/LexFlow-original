import json
import subprocess

from test_software_comparison import URL, bundle
from test_software_comparison import client_db as client_db
from test_software_p2 import unpack, verify

from app.api.software_tools import router
from app.services.software_comparison import report_digest
from app.services.software_p4 import attach
from app.services.software_p4 import topology as graph


def project(names=("orders", "billing", "ledger"), edges=((0, 1), (1, 2), (2, 1)), prefix=""):
    entries = {}
    for i, name in enumerate(names):
        refs = "".join(f"from {names[t]}.core import work_{t}\n" for s, t in edges if s == i)
        entries[f"{prefix}{name}/core.py"] = (
            refs + f"def work_{i}(x):\n    n = x * {i + 2} + 7\n    return n - x * 13\n"
        ).encode()
    return entries


def run(*entries):
    return graph.analyze([(f"{i}.zip", bundle(item)) for i, item in enumerate(entries)])


def test_renamed_components_cycles_and_reuse():
    a = project()
    b = project(("sales", "charge", "audit"))
    result = run(a, b)
    assert len(result["links"]) == 3 and result["common"] == 3
    assert result["cycle_groups"] == 1 and result["similarity"] == 1
    assert run(a, a)["sides"][1]["reused"] == 3
    assert run(dict(reversed(list(a.items()))), b) == result
    assert all(p["left"][1] == 1 for p in result["pairs"] if p["kind"] == "架构依赖")


def test_reverse_direction_is_not_preserved():
    result = run(project(edges=[(0, 1)]), project(edges=[(1, 0)]))
    assert result["common"] == 0 and result["union"] == 2 and result["similarity"] == 0
    assert all(side["edges"][0]["state"] == "only" for side in result["sides"])


def test_partial_and_ambiguous():
    a = project()
    b = project(edges=[(1, 2)])
    b["invalid.py"] = b"def bad("
    result = run(a, b)
    assert result["partial"] and result["similarity"] is None
    assert "unknown" in {e["state"] for e in result["sides"][0]["edges"]}
    b = {
        "a.py": b"def f(): return h(1)",
        "b.py": b"def h(x): return x",
        "c.py": b"def h(x): return 2*x",
    }
    result = run(b, b)
    assert result["sides"][0]["ambiguous"] == 1 and not result["sides"][0]["edges"]


def test_baseline_and_duplicate_anchors():
    a = project()
    result = run(a, a, a)
    assert not result["links"] and result["similarity"] is None
    assert result["sides"][0]["excluded"] == 3
    a["extra/core.py"] = a["ledger/core.py"]
    result = run(a, a)
    assert len(result["links"]) == 2


def test_cross_repo_and_files():
    data = project(prefix="repos/")
    result = run(data, data)
    assert result["sides"][0]["cross_repo"] == 3
    files = {
        "a.c": b"int total(int a) { return second(a) + 2 * a - 17; }",
        "b.c": b"int second(int x) { return (x + 3) * 7 - x; }",
    }
    result = run(files, files)
    assert result["common"] == 1 and result["sides"][0]["mode"] == "file"
    assert result["sides"][0]["edges"][0]["kinds"] == ["call"]


def test_typescript_relative_import():
    files = {
        "ui/a.ts": b'import {calc} from "../logic/b"; export function show(x:number){return calc(x) + 2*x - 18;}',
        "logic/b.ts": b"export function calc(x:number){return (x+17)*16-7*x;}",
    }
    result = run(files, files)
    assert result["common"] == 1 and result["sides"][0]["edges"][0]["sites"] == 2


def test_tied_votes_abstain():
    x, y = b"x", b"y"
    a = {x: (0, "a", 1, "f", 12), y: (0, "a", 2, "g", 12)}
    b = {x: (0, "x", 1, "f", 12), y: (1, "y", 2, "g", 12)}
    assert graph.align(a, b) == ({}, [], 1)


def test_no_edges_and_timeout(monkeypatch):
    result = run(project(edges=[]), project(edges=[]))
    assert result["similarity"] is None and result["union"] == 0

    def fail(*args, **kwargs):
        raise subprocess.TimeoutExpired("topology", 30)

    monkeypatch.setattr(subprocess, "run", fail)
    report = {"metrics": {"shared": 3}}
    attach(report, [])
    assert report["metrics"]["shared"] == 3 and "error" in report["architecture"]


def test_api_archive_replay(client_db, tmp_path):
    client, _ = client_db
    client.app.include_router(router)
    data = project()
    files = {"left": ("a.zip", bundle(data)), "right": ("b.zip", bundle(data))}
    old = client.post(URL, files=files).json()["report"]
    assert "architecture" not in old
    result = client.post(URL, files=files, data={"architecture": True, "case_id": 1}).json()
    report = result["report"]
    assert old["metrics"] == report["metrics"] and "refactoring" not in report
    assert report["architecture"]["similarity"] == 1
    assert [c["id"] for c in result["explanation"]["cards"]][-2:] == ["S17", "S18"]
    assert result["preview"][-1]["left"][0][0] == 1
    assert client.get(URL + "/cases/1").json()[0]["report"] == report
    unpack(client, report, tmp_path)
    import shutil

    from test_software_p2 import MODELS

    parser = MODELS.parent / "software-parsers" / "tree_sitter_python"
    if parser.is_dir():
        shutil.copytree(parser, tmp_path / "software-parsers" / parser.name)
    check = verify(tmp_path, files, report["sha256"])
    assert check.returncode == 0, check.stdout
    report["architecture"]["common"] = 9
    report["sha256"] = report_digest(report)
    (tmp_path / "report.json").write_text(json.dumps(report), encoding="utf8")
    assert verify(tmp_path, files, report["sha256"]).returncode != 0


def test_incremental_rebuild_and_invalidation(tmp_path, monkeypatch):
    a = tmp_path / "a.zip"
    b = tmp_path / "b.zip"
    a.write_bytes(bundle(project()))
    b.write_bytes(bundle(project()))
    payload = {"files": [["a.zip", str(a)], ["b.zip", str(b)]]}
    cold = graph.worker(payload)
    payload["cache"] = json.loads(json.dumps(cold["cache"]))
    calls = []
    parse = graph.parse

    def trace(path, content):
        calls.append(path)
        return parse(path, content)

    monkeypatch.setattr(graph, "parse", trace)
    assert graph.worker(payload)["result"] == cold["result"] and not calls
    b.write_bytes(bundle(project(edges=[(0, 1), (1, 2)])))
    changed = graph.worker(payload)["result"]
    assert calls == ["ledger/core.py"] and changed["common"] == 2
    payload["cache"]["signature"] = "old"
    calls.clear()
    assert graph.worker(payload)["result"] == changed and len(calls) == 4


def test_cross_repository_name_collision_is_not_a_dependency():
    entries = {
        "repos/a/main.py": b"def f(): return helper(1)",
        "repos/b/core.py": b"def helper(x): return x*3",
    }
    data = run(entries, entries)
    assert not data["sides"][0]["edges"] and data["uncertain"]
