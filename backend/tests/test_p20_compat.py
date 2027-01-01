import hashlib
from io import BytesIO
from zipfile import ZipFile

import pytest

from app.services import software_comparison, software_worker

CPP23 = [
    b"struct X { int f(this X const& self) { return self.x; } int x; };",
    b"constexpr int f(int x) { if consteval { return x+x; } else { return x; } }",
]
NORMAL = b"int ordinary(int a, int b) {return a * b + a - b;}"


def row(name, source, **kwargs):
    return software_worker.analyze(None, name, source, **kwargs)["compatibility"]["files"][0]


@pytest.mark.parametrize(
    ("filename", "source", "feature"),
    [
        ("old.py", b"def show(x):\n    print x\n    return x + 123\n", "Python 2"),
        (
            "match.py",
            b"def f(x):\n    match x:\n        case [a, b]: return a+b\n        case _: return 0\n",
            "Python 3.10",
        ),
        ("generic.py", b"def first[T](data: list[T]) -> T:\n    return data[0]\n", "Python 3.12"),
        ("template.py", b'def render(name):\n    return t"Hello {name}"\n', "Python 3.14"),
        ("binding.cpp", b"int f() { auto [x, y] = point(); return x+y; }", "C++17"),
        (
            "concept.cpp",
            b"template<typename T> requires Integral<T> T twice(T x) {return x+x;}",
            "C++20",
        ),
    ],
)
def test_language_features(filename, source, feature):
    data = row(filename, source)
    assert data["mode"] == "full" and data["functions"] == 1
    assert any(hint.startswith(feature) for hint in data["features"])


@pytest.mark.parametrize("source", CPP23, ids=["explicit-object-parameter", "if-consteval"])
def test_partial_cpp23_preserves_original_tokens_and_sibling(source):
    text = source + b"\r\n" + NORMAL
    facts = software_worker.analyze(None, "modern.cpp", text)
    item = facts["compatibility"]["files"][0]
    assert item["features"][0].startswith("C++23")
    assert facts["sha256"] == facts["files"]["modern.cpp"] == hashlib.sha256(text).hexdigest()
    assert (
        facts["fingerprints"]
        == software_worker.analyze(None, "modern.cpp", text, parse_tree=False)["fingerprints"]
    )
    assert ["modern.cpp", 2, "ordinary"] in facts["shapes"].values()
    if item["mode"] != "full":  # A future grammar may recognize this construct.
        assert item["error_lines"] == [1] and item["mode"] == "partial"
        assert item["functions"] == 1 and facts["skipped"] == ["modern.cpp"]
        assert row("alone.cpp", source)["mode"] == "tokens"


def test_header_alternate_grammar():
    result = row("old.h", b"int add(a,b) int a; int b; { return a+b; }")
    assert result["parser"] == "c" and result["mode"] == "full"


def test_missing_parser_and_disabled_parser(monkeypatch):
    def missing(*args):
        raise ImportError

    monkeypatch.setattr(software_worker, "syntax", missing)
    item = row("normal.cpp", NORMAL)
    assert item["mode"] == "tokens" and item["reason"] == "unavailable"
    assert row("normal.cpp", NORMAL, parse_tree=False)["reason"] == "disabled"
    assert row("empty.py", b"", parse_tree=False, allow_inventory=True)["mode"] == "none"


@pytest.mark.parametrize("github", [True, False])
def test_config_scoping_archive_and_isolated_report(github):
    commit = "a" * 40
    prefix = f"project-{commit}/" if github else ""
    archive = BytesIO()
    with ZipFile(archive, "w") as z:
        z.writestr(prefix + "nested/src/lib.py", b"def add(x):\n    return x+1\n")
        z.writestr(prefix + "lib.py", b"def mul(x):\n    return x*2\n")
        z.writestr(prefix + "src/mixed.cpp", NORMAL + b"\nint bad( {")
        z.writestr(prefix + "CMakeLists.txt", "set(CMAKE_CXX_STANDARD 23)")
        z.writestr(prefix + "pyproject.toml", '[project]\nrequires-python = ">=3.8"')
        z.writestr(
            prefix + "nested/pyproject.toml",
            '[project]\nrequires-python = ">=3.12,<4"\nprivate = "not-for-report"',
        )
    snapshot = (f"project-{commit[:12]}.zip" if github else "upload.zip", archive.getvalue())
    report = software_comparison.compare([snapshot, snapshot])
    data = report["profiles"][0]["compatibility"]
    assert data["counts"] == {"full": 2, "partial": 1, "tokens": 0, "none": 0}
    assert "not-for-report" not in str(data)
    items = {item["path"]: item for item in data["files"]}
    assert items["lib.py"]["declaration"]["version"] == ">=3.8"
    assert items["nested/src/lib.py"]["declaration"]["version"] == ">=3.12,<4"
    assert items["src/mixed.cpp"]["declaration"]["version"] == "23"
    assert items["src/mixed.cpp"]["error_lines"] == [2]
    assert report["metrics"]["similarity"] == 1
    assert all(group["similarity"] is None for group in report["structure"])
    assert report["sha256"] == software_comparison.report_digest(report)
    items["src/mixed.cpp"]["error_lines"] = []
    assert report["sha256"] != software_comparison.report_digest(report)


def test_python_recovery_keeps_only_unaffected_sibling():
    source = b"def bad(x):\n    return x +\n\ndef safe(y):\n    return y + 1\n"
    facts = software_worker.analyze(None, "mixed.py", source)
    data = facts["compatibility"]["files"][0]
    assert data["mode"] == "partial" and data["error_lines"] == [2]
    assert facts["functions"] == ["safe"]
    assert ["mixed.py", 4, "safe"] in facts["shapes"].values()
    assert len(row("many.py", source + b"bad = ?\n" * 20)["error_lines"]) <= 8


def test_header_uses_c_if_cpp_missing(monkeypatch):
    original = software_worker.importlib.import_module

    def without_cpp(name, *args, **kwargs):
        if name == "tree_sitter_cpp":
            raise ImportError
        return original(name, *args, **kwargs)

    monkeypatch.setattr(software_worker.importlib, "import_module", without_cpp)
    assert row("math.h", NORMAL)["parser"] == "c"
    assert row("math.cpp", NORMAL)["mode"] == "tokens"
