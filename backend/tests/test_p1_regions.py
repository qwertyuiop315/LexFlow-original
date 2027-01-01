"""Local fixtures only; neither package metadata nor names may cause a deduction."""

import hashlib
import json

import pytest

from app.services.software_attribution import regions

SOURCE = b"""def compute_fees(gross, fee):
    value = gross - fee
    premium = value * 17
    retained = premium // 100
    total = value + retained
    return total - fee
"""
A = {"project-abcdef/src/fees.py": SOURCE}
B = {"clone/copy.py": SOURCE}
U = {"orig/upstream.py": SOURCE}


def checked(a=A, b=B, u=U):
    result = regions.analyze(a, b, u)
    used = {"left": set(), "right": set()}
    for r in result["regions"]:
        for role, files in (("left", a), ("right", b)):
            part = r[role]
            raw = files[part["path"]]
            assert part["sha256"] == hashlib.sha256(raw).hexdigest()
            rows = raw.splitlines(keepends=True)[part["start"] - 1 : part["end"]]
            assert len(rows) == r["lines"]
            assert part["excerpt_sha256"] == hashlib.sha256(b"".join(rows)).hexdigest()
            spans = {(part["path"], i) for i in range(part["start"], part["end"] + 1)}
            assert not (spans & used[role])
            used[role].update(spans)
        if r["eligible"]:
            assert len(r["sources"]) == 1 and not result["partial"]
    assert "premium =" not in json.dumps(result)
    return result


def test_exact_file_and_reproducibility():
    result = checked()
    assert result == checked()
    assert not result["partial"]
    (r,) = result["regions"]
    assert r["lines"] == 6 and r["kind"] == "file" and r["eligible"]
    assert r["sources"][0]["path"] == "orig/upstream.py"
    assert r["sources"][0]["start"] == 1 and r["sources"][0]["end"] == 6


def test_complete_javascript_file_without_counting_the_lone_closing_brace():
    js = {
        "library/index.js": b"function convertFees(net, rate) {\n  const premium = net * rate;\n  return premium / 100;\n}\n"
    }
    (r,) = checked(js, js, js)["regions"]
    assert r["kind"] == "file" and r["eligible"] and r["lines"] == 3


def test_left_occurrence_cap_cannot_create_false_uniqueness():
    repeated = {"src.py": SOURCE * (regions.MAX_OCCURRENCES + 1)}
    result = checked(repeated, B, U)
    assert result["partial"] and all(not r["eligible"] for r in result["regions"])


def test_overlapping_sources_are_separated():
    upstream = {
        "first.py": b"".join(SOURCE.splitlines(keepends=True)[:5]),
        "last.py": b"".join(SOURCE.splitlines(keepends=True)[2:]),
    }
    rows = checked(A, B, upstream)["regions"]
    assert [r["lines"] for r in rows] == [2, 3, 1]
    assert rows[1]["source_count"] == 2
    assert all(not r["eligible"] for r in rows)


def test_distinct_content_beats_path_and_lockfile():
    a = {"same.py": SOURCE, "package.json": b'{"name":"fees"}'}
    other = {
        "same.py": b"def mock():\n    print(1234)\n    return False\n",
        "package.json": a["package.json"],
    }
    assert not checked(a, other, a)["regions"]
    assert not checked(a, a, other)["regions"][0]["eligible"]
    assert not checked(a, a, None)["regions"][0]["eligible"]
    assert checked(a, a, {})["partial"]


def test_duplicate_sides_and_multiple_origins():
    copies = {**A, **B}
    for report in (checked(copies, B), checked(A, copies), checked(A, B, copies)):
        assert report["regions"]
        assert not any(r["eligible"] for r in report["regions"])
    (r,) = checked(A, B, copies)["regions"]
    assert len(r["sources"]) == r["source_count"] == 2
    assert checked(A, B, copies) == checked(A, B, dict(reversed(list(copies.items()))))


def test_private_lines_remain_visible():
    custom = b"    verify_merchant_fee(value)\n"
    body = SOURCE.replace(b"    retained", custom + b"    retained")
    data = {"left.py": body}
    other = {"right.py": body}
    r = checked(data, other)
    assert [z["lines"] for z in r["regions"]] == [3, 1, 3]
    assert [z["eligible"] for z in r["regions"]] == [True, False, True]
    assert r["regions"][1]["left"]["start"] == 4
    modified = checked(data, B)
    assert sum(z["lines"] for z in modified["regions"] if z["eligible"]) == 6
    assert all(z["left"]["start"] > 4 or z["left"]["end"] < 4 for z in modified["regions"])


def test_different_offsets_across_corpora_and_original_hashes():
    body = b"\xef\xbb\xbf" + SOURCE.replace(b"\n", b"\r\n")
    u = {"version/src/lib.py": b"# original module\n\n" + body[3:]}
    (r,) = checked(A, {"version/v.py": body}, u)["regions"]
    assert r["eligible"]
    assert r["sources"][0]["start"] == 3 and r["sources"][0]["end"] == 8
    assert r["left"]["sha256"] != r["right"]["sha256"]
    assert r["sources"][0]["excerpt_sha256"] == hashlib.sha256(body[3:]).hexdigest()
    assert r["id"] != checked()["regions"][0]["id"]


def test_comments_and_gaps_are_not_evidence():
    for sep in (b"\n", b"# intentionally shared comment\n"):
        body = SOURCE.replace(b"    premium", sep + b"    premium")
        rows = checked({"a.py": body}, {"b.py": body})["regions"]
        assert not any(r["eligible"] and r["left"]["start"] <= 3 for r in rows)
    for body in (
        b"x=1\ny=2\nz=3",
        b"# import source example\n# more comments\n",
        b"from nowhere import symbol\nreturn value",
    ):
        data = {"q.py": body}
        assert not any(r["eligible"] for r in checked(data, data, data)["regions"])


@pytest.mark.parametrize(
    "limit",
    [
        "MAX_FILES",
        "MAX_LINES",
        "MAX_BYTES",
        "MAX_OCCURRENCES",
        "MAX_JOINS",
        "MAX_RUNS",
        "MAX_REGIONS",
        "MAX_SOURCES",
    ],
)
def test_budget_exhaustion_never_deducts(monkeypatch, limit):
    monkeypatch.setattr(regions, limit, 0)
    result = checked()
    assert result["partial"] and result["issues"]
    assert not any(r["eligible"] for r in result["regions"])


def test_decoding_gap_and_binary_are_reported():
    for bad in (b"\xff", b"\x00"):
        result = checked(A, B, {**U, "part.py": bad})
        assert result["partial"] and not result["regions"][0]["eligible"]
