"""Position and reparse checks for local function-level retrieval."""

import json
import re
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.services.repository_index import fingerprints as fp

C = b"""int calc(int gross, int fee) {
    int net = gross - fee;
    int bonus = net / 13;
    return (net + bonus) * 7 - fee;
}"""
PY = b"""def calc(gross, fee):
    net = gross - fee
    bonus = net // 13
    return (net + bonus) * 7 - fee
"""


def function(path, data):
    result = fp.extract(path, data)
    assert not result["failed"] and not result["partial"]
    return result["functions"][0]


def hashes(fn):
    return {h for h, _, _ in fn["fingerprints"]}


def check(path, left, right):
    lf = function(path, left)
    rf = function(path, right)
    assert hashes(lf) & hashes(rf)
    del lf["fingerprints"], rf["fingerprints"]
    return fp.verify(path, left, lf, path, right, rf)


@pytest.mark.parametrize(
    "path,src",
    [
        ("c.c", C),
        ("c.py", PY),
        ("q.js", b"function calc(x,y){let v=x*3+y;return v*x+7-y;}"),
        ("q.ts", b"const calc = (x:number,y:number) => {let v=x*3+y;return v*x+7-y;};"),
        ("q.java", b"class Calc { int calc(int x,int y){int v=x*3+y;return v*x+7-y;} }"),
    ],
)
def test_parsed_location_and_fast_path(path, src):
    fn = function(path, src)
    assert fn["name"] == "calc"
    assert 0 <= fn["first"] < fn["last"] <= len(src)
    assert fn["fingerprints"]
    for h, line, token in fn["fingerprints"]:
        assert re.fullmatch("[a-f0-9]{32}", h)
        assert fn["start"] <= line <= fn["end"]
        assert token >= 0
    offsets = [p[2] for p in fn["fingerprints"]]
    assert offsets == sorted(set(offsets))
    assert all(y - x <= fp.WINDOW for x, y in zip(offsets, offsets[1:], strict=False))
    result = check(path, src, src)
    assert result["method"] == "exact" and result["matched_tokens"] >= 14
    assert "return" not in json.dumps(result)


@pytest.mark.parametrize("path,src", [("fees.c", C), ("fees.py", PY)])
def test_move_and_rename(path, src):
    changed = src.replace(b"calc", b"payout").replace(b"net", b"balance")
    moved = b"\n\n" + changed
    assert hashes(function(path, src)) == hashes(function(path, moved))
    result = check(path, src, moved)
    assert result["method"] == "ranges-v4-exact"
    (pair,) = result["ranges"]
    assert pair["right"] == [n + 2 for n in pair["left"]]


@pytest.mark.parametrize("path,src", [("fees.c", C), ("fees.py", PY)])
def test_logging_and_utf8_offsets(path, src):
    prefix = ("# 文件\n" if path.endswith(".py") else "// 文件\n").encode()
    new = src.replace(b"    return", b"    trace(net);\n    return")
    moved = b"\xef\xbb\xbf" + (prefix + new).replace(b"\n", b"\r\n")
    fn = function(path, moved)
    assert moved[fn["first"] : fn["last"]] == new.rstrip().replace(b"\n", b"\r\n")
    logger = next(i for i, row in enumerate(moved.splitlines(), 1) if b"trace" in row)
    result = check(path, src, moved)
    assert result["method"] == "ranges-v4"
    assert len(result["ranges"]) == 2
    assert not any(s["right"][0] <= logger <= s["right"][1] for s in result["ranges"])
    assert result["ranges"][1]["right"][0] == logger + 1


def test_changed_constant_is_not_a_verified_line():
    result = check("x.c", C, C.replace(b"13", b"12"))
    assert result["method"] == "ranges-v4"
    assert all(not s["left"][0] <= 3 <= s["left"][1] for s in result["ranges"])


def test_unreliable_and_invalid_inputs_never_verified():
    src = b"def f(x): return x+1"
    fn = function("q.py", src)
    assert fp.verify("q.py", src, fn, "q.py", src, fn) is None
    bad = function("c.c", C)
    for key in ("first", "last", "start", "end"):
        assert fp.verify("c.c", C, bad, "c.c", C, {**bad, key: bad[key] + 1}) is None
    assert fp.verify("c.c", C, bad, "q.py", PY, function("q.py", PY)) is None
    for path, data in (("q.xyz", b""), ("x.py", b"def f("), ("q.c", b"\0"), ("q.py", b"\xff")):
        result = fp.extract(path, data)
        assert result["failed"] and result["partial"] and result["issues"]
    assert not fp.extract("empty.py", b"import os\n")["functions"]


def test_truncation_is_explicit_and_distributed(monkeypatch):
    base = function("q.c", C)
    monkeypatch.setattr(fp, "MAX_FINGERPRINTS", 3)
    data = fp.extract("q.c", C)
    (fn,) = data["functions"]
    assert data["partial"] and data["issues"] and fn["truncated"]
    assert len(fn["fingerprints"]) == 3
    assert fn["fingerprints"][::2] == [base["fingerprints"][0], base["fingerprints"][-1]]
    monkeypatch.setattr(fp, "MAX_FILE_FINGERPRINTS", 1)
    data = fp.extract("q.c", C + b"\n" + C)
    assert data["partial"] and len(data["functions"]) == 1
    assert len(data["functions"][0]["fingerprints"]) == 1
    monkeypatch.setattr(fp, "MAX_BYTES", 10)
    assert fp.extract("q.c", C)["failed"]


def test_large_file_offsets_and_thread_isolation():
    raw = b"\n".join(PY.replace(b"calc", f"f{i}".encode()) for i in range(90))

    def parse(_):
        return fp.extract("q.py", raw)

    with ThreadPoolExecutor(max_workers=3) as executor:
        a, b, c = executor.map(parse, range(3))
    assert a == b == c
    assert len(a["functions"]) == 90 and not a["failed"]
    first, last = a["functions"][0], a["functions"][-1]
    assert last["start"] > 256
    assert raw[last["first"] : last["last"]].startswith(b"def f89(")
    result = fp.verify("q.py", raw, first, "q.py", raw, last)
    assert result["ranges"][0]["right"][0] == last["start"] + 1


def test_limits_and_version_changes(monkeypatch):
    monkeypatch.setattr(fp, "MAX_TOKENS", 8)
    assert fp.extract("q.py", PY)["functions"][0]["truncated"]
    assert fp._version() != fp.VERSION


def test_adaptive_windows_keep_full_span_and_distinguish_caps():
    import random

    rng = random.Random(129)
    tokens = [(str(rng.randrange(100000)).encode(), i, i) for i in range(6500)]
    marks = fp._winnow(tokens)
    positions = [item[2] for item in marks]
    window = fp.window_size(len(tokens))
    assert window > fp.WINDOW and fp.window_size(100) == fp.WINDOW
    assert positions[0] == 0 and positions[-1] == len(tokens) - fp.K
    assert max(b - a for a, b in zip(positions, positions[1:], strict=False)) <= window
    assert len(marks) < fp.MAX_FINGERPRINTS
    # A constant stream still hits the cap. A longer window never hides that.
    assert len(fp._winnow([tokens[0]] * len(tokens))) > fp.MAX_FINGERPRINTS
