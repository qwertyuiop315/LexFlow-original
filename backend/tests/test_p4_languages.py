"""Windows-compatible repository language regressions. Source is never executed."""

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
from threading import local
from zipfile import ZipFile

import pytest
from test_p2_api import api as api
from test_p2_api import wait
from test_p22_matches import ROOT
from test_p22_matches import task as task
from test_software_comparison import client_db as client_db

from app.services import software_worker
from app.services.repository_index import fingerprints as fp
from app.services.repository_index import ingest, store

# Two representative declaration forms per new language. One-based line
# numbers were marked on the originals, not obtained from a parser.
CASES = {
    "checkout/Amount.php": (
        """<html>
<?php
function calc($gross, $fee) {
    $net = $gross - $fee;
    $bonus = $net / 13;
    return ($net + $bonus) * 7 - $fee;
}
?>
</html>
""",
        (3, 7),
        (3, 7),
    ),
    "src/Cart.PHP": (
        """<?php
namespace Billing;
class Cart {
  public function calc(int $gross, int $fee): int {
    $net = $gross - $fee;
    $bonus = $net / 13;
    return ($net + $bonus) * 7 - $fee;
  }
}
""",
        (4, 8),
        (4, 8),
    ),
    "lib/cart.rb": (
        """module Orders
 class Cart
  def calc(gross, fee)
    net = gross - fee
    bonus = net / 13
    (net + bonus) * 7 - fee
  end
 end
end
""",
        (3, 7),
        (4, 6),
    ),
    "lib/total.rb": (
        """class Cart
 def self.calc(gross, fee)
    net = gross - fee
    bonus = net / 13
    (net + bonus) * 7 - fee
 end
end
""",
        (2, 6),
        (3, 5),
    ),
    "src/Cart.kt": (
        """package demo
class Cart {
 fun calc(gross: Int, fee: Int): Int {
    val net = gross - fee
    val bonus = net / 13
    return (net + bonus) * 7 - fee
 }
}
""",
        (3, 7),
        (3, 7),
    ),
    "scripts/pay.kts": (
        """#!/usr/bin/env kotlin
println("begin")
fun calc(gross: Int, fee: Int) = ((gross - fee) + (gross - fee) / 13) * 7 - fee
println(calc(120, 4))
""",
        (3, 3),
        (3, 3),
    ),
}


def moved(path, text):
    marker = "//" if not path.endswith(".rb") else "#"
    added = marker + " 移动后修改变量名\n\n"
    if ".php" in path.lower():
        added = "<!-- 移动 -->\n\n"
    text = text.replace("\n", "\n" + added, 1) if text.startswith("#!") else added + text
    for old, new in (
        ("calc", "price"),
        ("net", "balance"),
        ("bonus", "reward"),
        ("gross", "total"),
        ("fee", "tax"),
    ):
        text = text.replace(old, new)
    return text.replace("\n", "\r\n").encode("utf-8-sig")


def snapshot(path, data):
    blob = BytesIO()
    with ZipFile(blob, "w") as archive:
        archive.writestr(path, data)
        archive.writestr("vendor/" + path, data)
        archive.writestr("README.md", b"ignore")
    return ingest.archive(blob.getvalue())


@pytest.mark.parametrize("path", CASES)
def test_parser_original_offsets_renames_and_controls(path):
    text, lines, body = CASES[path]
    raw, renamed = text.encode(), moved(path, text)
    sources = [fp.extract(path, item) for item in (raw, renamed)]
    assert all(s["parser"] and not s["partial"] and not s["failed"] for s in sources)
    (left,), (right,) = (s["functions"] for s in sources)
    assert left["name"] == "calc" and right["name"] == "price"
    assert (left["start"], left["end"]) == lines
    assert (right["start"], right["end"]) == tuple(n + 2 for n in lines)
    fragment = renamed[right["first"] : right["last"]]
    assert b"price" in fragment and b"println(" not in fragment and b"\xef\xbb\xbf" not in fragment
    assert (
        left["fingerprints"]
        and [[h, line + 2, offset] for h, line, offset in left["fingerprints"]]
        == right["fingerprints"]
    )
    assert fp.verify(path, raw, left, path, raw, left)["method"] == "exact"
    proof = fp.verify(path, raw, left, path, renamed, right)
    assert proof["method"] == "ranges-v4-exact"
    assert proof["ranges"] == [{"left": list(body), "right": [n + 2 for n in body]}]
    assert fp.verify(path, raw, left, path, renamed, dict(right, first=0)) is None
    changed = text.replace("/ 13", "/ 16").encode()
    reversed_inputs = (
        text.replace("gross - fee", "fee - gross")
        .replace("$gross - $fee", "$fee - $gross")
        .encode()
    )
    for altered in (changed, reversed_inputs):
        assert altered != raw
        (fn,) = fp.extract(path, altered)["functions"]
        assert fp.verify(path, raw, left, path, altered, fn) is None


@pytest.mark.parametrize("path", CASES)
def test_repository_zip_directory_preview_proofs_and_u_suppression(path, tmp_path):
    text, _, _ = CASES[path]
    raw, renamed = text.encode(), moved(path, text)
    repo = store.Repository(tmp_path, 1, "a" * 32)
    sources, origin = snapshot(path, raw)
    assert sources == {path: raw} and origin["ignored"] == 2
    repo.stage("A", "zip", sources, origin)
    repo.stage("B", "directory", *ingest.directory(["copy/" + path], [renamed]))
    repo.run()
    (result,) = repo.results()
    (candidate,) = result["candidates"]
    assert result["left"]["digest"] == sha256(raw).hexdigest()
    assert candidate["right"]["digest"] == sha256(renamed).hexdigest()
    assert candidate["checked"] and candidate["verification"]["method"] == "ranges-v4-exact"
    preview = repo.preview(result["id"], 0)
    assert preview["verification"] == candidate["verification"]
    assert "price" in preview["right"] and "calc" in preview["left"]
    out = StringIO()
    repo.report(out)
    data = json.loads(out.getvalue())
    assert all(f["info"]["parser"] for f in data["files"])
    assert "bonus =" not in out.getvalue()
    repo.stage("U", "upstream", {path: raw})
    repo.run()
    (query,) = repo.results()
    assert query["upstream"] and not query["candidates"]
    assert repo.coverage(reason="upstream")["total"] == 1


@pytest.mark.parametrize("path", CASES)
def test_fragment_history_preserves_language_and_declaration_boundaries(path):
    from app.services.repository_index.fragment import Fragment

    text, span, _ = CASES[path]
    fragment = Fragment(path, text.encode(), *span)
    result = fragment.scan("moved/" + path, moved(path, text))
    (hit,) = result["hits"]
    assert hit["name"] == "price" and hit["coverage"] == 1
    assert hit["method"] == "normalized" and not result["gaps"]
    assert (hit["start"], hit["end"]) == tuple(line + 2 for line in span)


def test_non_function_scripts_abstract_declarations_and_broken_input():
    for name, raw in [
        ("task.kts", b'println("one")\nprintln("two")\nprintln("three")'),
        ("lib.kt", b"interface Cart {\n fun cost(v:Int):Int\n}\n"),
        ("tool.rb", b'puts "hello"'),
        ("lib.php", b"<?php interface Cart { public function cost(int $v):int; }"),
    ]:
        out = fp.extract(name, raw)
        assert not out["functions"] and not out["failed"]
    for name, raw in [
        ("task.kts", b"fun broken( {"),
        ("tool.rb", b"def broken(\n"),
        ("page.php", b"function not_in_a_php_tag() { return 1; }"),
        ("page.php", b"<?php function invalid( {"),
    ]:
        out = fp.extract(name, raw)
        assert out["failed"] and out["issues"]


def test_no_cross_language_proofs_and_kt_kts_interoperate():
    path = "src/Cart.kt"
    source = CASES[path][0].encode()
    fn = fp.extract(path, source)["functions"][0]
    assert fp.verify(path, source, fn, "other.kts", source, fn)
    assert not fp.verify(path, source, fn, "other.php", source, fn)
    assert not fp.verify(path, source, fn, "other.rb", source, fn)


@pytest.mark.parametrize("ext", [".php", ".rb", ".kt", ".kts"])
def test_missing_or_unpinned_grammar_does_not_silently_cache_failures(monkeypatch, ext):
    monkeypatch.setattr(fp, "_CACHE", local())
    monkeypatch.setattr(fp, "version", lambda name: "0.0.0")
    with pytest.raises(ValueError, match="tree-sitter-"):
        ingest.directory(["lib" + ext], [b"source"])
    failure = fp.extract("lib" + ext, b"source")
    assert failure["failed"] and not failure["functions"]
    assert ingest.directory(["old.py"], [b"pass"])[0]


def test_saved_legacy_cache_keys_and_shared_worker_are_unchanged(monkeypatch):
    extensions = {".php", ".rb", ".kt", ".kts"}
    assert extensions <= fp.EXTENSIONS
    assert not extensions.intersection(software_worker.LANGUAGES)
    before = fp._version()
    original = fp.version

    def legacy(name):
        assert name not in {"tree-sitter-php", "tree-sitter-ruby", "tree-sitter-kotlin"}
        return original(name)

    monkeypatch.setattr(fp, "version", legacy)
    assert fp._version() == before
    # Pin the old cache ID on the original grammar set. The environment may
    # also contain newer legacy parsers, which should still invalidate caches.
    versions = dict(
        line.split("==")
        for line in (Path(__file__).parents[1] / "requirements-software.txt")
        .read_text()
        .splitlines()
        if line.startswith("tree-sitter")
    )
    if all(original(name) == v for name, v in versions.items()):
        assert before == "repo-winnow-v1-aacb488015d159748a0d"


def test_parser_cache_is_thread_local():
    def parse(path):
        text, _, _ = CASES[path]
        return fp.extract(path, text.encode())

    expected = [parse(path) for path in CASES] * 3
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(parse, list(CASES) * 3)) == expected


@pytest.mark.parametrize("path", ["src/Cart.PHP", "lib/cart.rb", "src/Cart.kt", "scripts/pay.kts"])
def test_reviewed_match_can_recover_original_after_index_deletion(task, path):
    client, _, url = task
    raw = CASES[path][0]
    for side, data in (("A", raw.encode()), ("B", moved(path, raw))):
        resp = client.post(
            url + "/stage",
            data={"side": side, "batch": "01", "paths": json.dumps([path])},
            files={"files": (path, data)},
        )
        assert resp.is_success, resp.text
    assert client.post(url + "/run").is_success
    wait(client, url, "ready")
    row = client.get(url + "/results").json()["items"][0]
    resp = client.post(
        ROOT,
        json={"index_id": url.split("/")[-1], "query": row["id"], "position": 0, "retained": True},
    )
    assert resp.is_success, resp.text
    item = resp.json()
    assert item["report"]["verification"]["parser"].startswith("tree-sitter-")
    assert client.delete(url).is_success
    originals = client.get(f"{ROOT}/{item['id']}/originals")
    assert originals.is_success, originals.text
    assert "price" in originals.json()["right"] and "calc" in originals.json()["left"]


# Pinned, optional public samples. Never fetch, import or execute source code.
PUBLIC = {
    "Str.php": (
        "0747006eb6b370588416e5c31afee5d67b3e79b5d7d80754a4a7852d09d350dd",
        95,
        95,
        "afterLast",
        "subject",
        (98, 111),
    ),
    "methods.rb": (
        "3b8028113ff51eac58aec28315a0acf95772decfd3f06f220b9431dcad911831",
        20,
        19,
        "camelize",
        "term",
        (70, 86),
    ),
    "HttpUrl.kt": (
        "a93bb5a139d851730aff522b4357534631f0458559d3da823d9126a58098d603",
        91,
        66,
        "queryParameter",
        "name",
        (584, 592),
    ),
}


def test_pinned_public_repositories(tmp_path):
    if not os.environ.get("LEXFLOW_P4_REALWORLD"):
        pytest.skip("set LEXFLOW_P4_REALWORLD to the directory in docs/software-analysis.md")
    folder = Path(os.environ["LEXFLOW_P4_REALWORLD"])
    base, edited = {}, {}
    for name, (digest, count, indexed, label, arg, lines) in PUBLIC.items():
        data = base[name] = (folder / name).read_bytes()
        assert sha256(data).hexdigest() == digest
        parsed = fp.extract(name, data)
        assert not parsed["partial"] and not parsed["failed"]
        assert len(parsed["functions"]) == count
        assert sum(bool(fn["fingerprints"]) for fn in parsed["functions"]) == indexed
        fn = next(f for f in parsed["functions"] if f["name"] == label)
        assert (fn["start"], fn["end"]) == lines
        start, end = fn["first"], fn["last"]
        new = re.sub(
            rb"\b" + arg.encode() + rb"\b",
            b"newArg",
            data[start:end].replace(label.encode(), b"renamed", 1),
        )
        edited["copy/" + name] = data[:start] + new + data[end:]
    declarations = (folder / "ByteString.kt").read_bytes()
    assert (
        sha256(declarations).hexdigest()
        == "7b6b988be78673e99f6bc09ec87da71cc71d6769d171866b62cf927dc5d717e4"
    )
    assert len(fp._parse(".kt", declarations)[0]) == 40
    assert not fp.extract("ByteString.kt", declarations)["functions"]
    repo = store.Repository(tmp_path, 1, "b" * 32)
    repo.stage("A", "public", base)
    repo.stage("B", "mutations", edited)
    repo.run()
    stats = repo.summary()["stats"]
    assert stats["queries"] == 206 and stats["no_candidates"] == 26
    assert stats["failed"] == stats["truncated"] == 0
    for name, (_, _, _, label, _, _) in PUBLIC.items():
        row = next(
            r for r in repo.results() if r["left"]["path"] == name and r["left"]["name"] == label
        )
        first = row["candidates"][0]
        assert first["right"]["name"] == "renamed"
        assert first["verification"]["method"] == "ranges-v4-exact"
