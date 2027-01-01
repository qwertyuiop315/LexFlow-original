"""Static, repeatable positive and negative dialect fixtures. Never import submitted code."""

import base64
import hashlib
import json
import subprocess
import sys
from io import BytesIO
from zipfile import ZipFile

import pytest

from app.services import software_comparison
from app.services import software_worker as worker
from app.services.repository_index import fingerprints
from app.services.software_p2.bundle import package
from app.services.software_p3 import correspondence

CPP = b"""// UTF-8 offsets checked separately
struct Box {
    int n;
    template<class Self> auto&& value(this Self&& self) { return self.n; }
    constexpr int scaled(this Box const& self, int factor) {
        if consteval { return self.n * factor; }
        else { return self.n * factor + 1; }
    }
};"""
PY = b"""def lookup[K, V = str](items: dict[K,V], key: K) -> V:
    return items[key]
"""


def inspect(name, data):
    return worker.analyze(None, name, data, allow_inventory=True)["compatibility"]["files"][0]


@pytest.mark.parametrize(
    ("name", "source", "kinds", "labels"),
    [
        (
            "src.cpp",
            CPP,
            ["explicit_object", "explicit_object", "if_consteval"],
            ["scaled", "value"],
        ),
        (
            "src.hpp",
            b"struct Unit { int measure(this Unit const& self) { return self.x + self.y; } };",
            ["explicit_object"],
            ["measure"],
        ),
        (
            "src.cpp",
            b"int A::get(this A const& self) { return self.value+1; }",
            ["explicit_object"],
            ["get"],
        ),
        (
            "src.cpp",
            b"constexpr int pick(int x){ if!consteval { return x*2; } else {return 0;} }",
            ["if_consteval"],
            ["pick"],
        ),
        ("src.py", PY, ["type_default"], ["lookup"]),
        (
            "src.py",
            b"def first[T: int = int, U = list[T]](arg: U) -> T:\n    return arg[0]\n",
            ["type_default"] * 2,
            ["first"],
        ),
        (
            "src.py",
            b"type Key[T = int] = list[T]\nclass Box[T = str]:\n    def size(self): return len(self.items)\n",
            ["type_default"] * 2,
            ["size"],
        ),
    ],
)
def test_offsets_ast_and_unchanged_fingerprints(name, source, kinds, labels):
    marker = "# 中文" if name.endswith("py") else "// 中文"
    text = "\n" + marker + "\n" + source.decode()
    raw = text.replace("\n", "\r\n").encode("utf-8-sig")
    facts = worker.analyze(None, name, raw)
    row = facts["compatibility"]["files"][0]
    assert row["mode"] == "full" and not row["error_lines"]
    assert [v["kind"] for v in row["adaptations"]] == kinds
    assert row["functions"] == len(labels) and facts["functions"] == labels
    assert (
        facts["fingerprints"] == worker.analyze(None, name, raw, parse_tree=False)["fingerprints"]
    )
    assert facts["sha256"] == hashlib.sha256(raw).hexdigest()
    tree = worker.parse_source(name, text.encode())
    for node in worker.walk(tree.root_node):
        assert node.text == text.encode()[node.start_byte : node.end_byte]
    funcs, stats = correspondence.collect((name, raw))
    assert not stats["skipped"] and sorted(f.name.split("::")[-1] for f in funcs) == labels
    extraction = fingerprints.extract(name, raw)
    assert not extraction["failed"] and not extraction["partial"]
    assert sorted(f["name"].split("::")[-1] for f in extraction["functions"]) == labels


@pytest.mark.parametrize(
    ("name", "raw"),
    [
        ("bad.cpp", b"void free(this X& self) { return; }"),
        ("bad.cpp", b"struct X { static int f(this X& self) {return 42;} };"),
        ("bad.cpp", b"struct X { int f(this X& self) const {return 42;} };"),
        ("bad.cpp", b"void f(){call(this item);}"),
        ("bad.cpp", b"int f(int x){ if consteval {return x+x;} else return x; }"),
        ("bad.cpp", CPP + b"\nint invalid( {"),
        ("bad.py", b"def f[T = list[ ]](x:T): return x"),
        ("bad.py", b"def f[T = int, U](x:T): return x"),
        ("bad.py", b"def f[T = int, T = str](x:T): return x"),
        ("bad.py", b"def f[T = int](x:T):\n    return x +\n"),
        ("bad.py", b"def f[T = side_effect()](x:T): return x"),
    ],
)
def test_invalid_context_never_repaired(name, raw):
    row = inspect(name, raw)
    assert row["adaptations"] == [] and row["reason"] == "syntax" and row["mode"] != "full"


def test_static_features_ignore_literals_and_comments():
    cpp = b"""// if consteval { return 1; }
    int f() { auto t = R"src(int f(this T& who) { co_return 0; })src"; return 2; }"""
    py = b'''# def f[T = int]():
note="""print x
match t:
 case 1: pass"""
print(note)
'''
    for name, raw in [("src.cpp", cpp), ("src.py", py)]:
        row = inspect(name, raw)
        assert row["features"] == [] and row["adaptations"] == []


def test_consteval_branch_has_distinct_ir():
    def key(expr):
        facts = worker.analyze(
            None,
            "x.cpp",
            b"constexpr int test(int x) { if " + expr + b" {return x*2;} else {return x+2;} }",
        )
        return next(iter(facts["shapes"]))

    assert len({key(b"consteval"), key(b"! consteval"), key(b"(0)")}) == 3


def test_project_version_scope_and_notes():
    out = BytesIO()
    with ZipFile(out, "w") as z:
        z.writestr("CMakeLists.txt", "set(CMAKE_CXX_STANDARD 17)")
        z.writestr("lib/fast.cpp", CPP)
        z.writestr("recent/CMakeLists.txt", "set(CMAKE_CXX_STANDARD 23)")
        z.writestr("recent/fast.cpp", CPP)
        z.writestr("pyproject.toml", '[project]\nrequires-python=">=3.9"')
        z.writestr("latest.py", PY)
        z.writestr("legacy.py", b"def show(x):\n print x\n return x*2")
    rows = worker.analyze(None, "app.zip", out.getvalue())["compatibility"]["files"]
    warnings = {r["path"] for r in rows if r["version_note"]}
    assert warnings == {"latest.py", "legacy.py", "lib/fast.cpp"}


def test_replay_checks_dialect_lines_even_with_updated_digest(tmp_path):
    report = software_comparison.compare([("box.cpp", CPP), ("box.cpp", CPP)])
    row = report["profiles"][0]["compatibility"]["files"][0]
    assert [v["line"] for v in row["adaptations"]] == [4, 5, 6]
    with ZipFile(BytesIO(base64.b64decode(package(report)["archive"]))) as z:
        assert "software_dialects.py" in z.namelist()
        z.extractall(tmp_path)
    (tmp_path / "source.cpp").write_bytes(CPP)

    def check():
        (tmp_path / "report.json").write_text(json.dumps(report), encoding="utf8")
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "verify.py",
                "report.json",
                "source.cpp",
                "source.cpp",
                "--expected",
                report["sha256"],
                "--syntax",
            ],
            cwd=tmp_path,
            capture_output=True,
            timeout=30,
        )
        return json.loads(result.stdout)

    assert check()["status"] == "PASS"
    row["adaptations"][0]["line"] = 99
    report["sha256"] = software_comparison.report_digest(report)
    assert check()["status"] == "FAIL"


def test_legacy_index_refreshes_dialects_without_rekeying(tmp_path):
    from app.services.repository_index import store

    repo = store.Repository(tmp_path, 1, "d" * 32)
    repo.create("migration")
    repo.stage("A", "01", {"box.cpp": CPP, "keep.js": b"function stay() { return 42; }"})
    repo.stage("B", "01", {"lookup.py": PY})
    repo.run()
    with repo.connect() as db, db:
        old = dict(db.execute("SELECT path,cache_key FROM files"))
        legacy = fingerprints.VERSION + "/" + store.search.VERSION
        for path, data in (("box.cpp", CPP), ("lookup.py", PY)):
            digest = hashlib.sha256(data).hexdigest()
            payload = store.dump([legacy, "." + path.split(".")[1], digest])
            assert old[path] == hashlib.sha256(payload.encode()).hexdigest()
        db.execute("UPDATE job SET version=?", (legacy,))
        db.execute("UPDATE objects SET info='{}' WHERE cache_key != ?", (old["keep.js"],))
        for a, b in (("box.cpp", "keep.js"), ("keep.js", "lookup.py")):
            db.execute("INSERT INTO proofs VALUES(?,?,999,999,'{}')", (old[a], old[b]))
    repo.run()
    assert repo.summary()["stats"]["reused"] == 1
    with repo.connect() as db:
        assert dict(db.execute("SELECT path,cache_key FROM files")) == old
        assert not db.execute("SELECT 1 FROM proofs WHERE a=999").fetchone()
        for (info,) in db.execute("SELECT info FROM objects"):
            assert not json.loads(info)["partial"]


def test_c_only_header_uses_same_grammar_for_worker_index_and_recheck(tmp_path):
    from app.services.repository_index import store
    from app.services.repository_index.fragment import Fragment

    # A K&R definition parses as C, but the C++ grammar rejects it.
    raw = (
        "/* 中文 */\r\nint fold(n, seed)\r\nint n;\r\nint seed;\r\n{\r\n"
        " int total = seed;\r\n for(int i=0; i<n; ++i){ total += i * n; }\r\n"
        " return total;\r\n}\r\n"
    ).encode("utf-8-sig")
    row = inspect("legacy.h", raw)
    assert row["parser"] == "c" and row["mode"] == "full"
    info = fingerprints.extract("legacy.h", raw)
    assert not info["failed"] and not info["partial"]
    (fn,) = info["functions"]
    assert fn["name"] == "fold" and (fn["start"], fn["end"]) == (2, 9)
    assert raw[fn["first"] : fn["last"]] == raw[raw.index(b"int fold") :].rstrip()
    assert fingerprints.extract("broken.h", raw + b"int incomplete( {")["partial"]
    assert not fingerprints.extract("box.h", CPP)["partial"]
    # Same byte offsets cannot stand in for reparsing with the C++-only grammar.
    assert fingerprints.verify("legacy.h", raw, fn, "legacy.hpp", raw, fn) is None

    fragment = Fragment("legacy.h", raw, 2, 9)
    trace = fragment.scan("renamed.H", raw.replace(b"fold", b"calc"))
    assert not trace["gaps"] and trace["hits"][0]["coverage"] == 1

    repo = store.Repository(tmp_path, 1, "e" * 32)
    repo.create("C header upgrade")
    repo.stage("A", "01", {"src/legacy.h": raw, "keep.py": PY})
    repo.stage("B", "01", {"pkg/lib.H": raw.replace(b"fold", b"calc")})
    repo.run()
    assert repo.summary()["stats"]["verified"] == 1
    with repo.connect() as db, db:
        old = dict(db.execute("SELECT path,cache_key FROM files"))
        legacy = (
            fingerprints.VERSION
            + "/"
            + store.search.VERSION
            + "/"
            + store.software_dialects.VERSION
        )
        db.execute("UPDATE job SET version=?", (legacy,))
        db.execute("UPDATE objects SET info='{}' WHERE cache_key != ?", (old["keep.py"],))
        db.execute("UPDATE proofs SET doc='null'")
    with pytest.raises(store.Busy):
        repo.results()
    repo.run()
    stats = repo.summary()["stats"]
    assert stats["reused"] == stats["verified"] == 1
    assert stats["failed"] == stats["limited"] == 0
    with repo.connect() as db:
        assert dict(db.execute("SELECT path,cache_key FROM files")) == old
