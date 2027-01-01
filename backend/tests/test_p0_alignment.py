"""Regression examples for optional statement alignment. Input programs are never executed."""

import hashlib
import io
import json
import subprocess
import sys
import zipfile

import pytest

from app.services.software_p7 import alignment, logic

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
TRACE = b"    trace(net);\n"
PY_TRACE = TRACE.replace(b";", b"")
BASE = ("fees.c", C)
CHANGED = ("fees2.c", C.replace(b"    return", TRACE + b"    return"))


def analyze(*inputs):
    return logic.analyze(inputs, True, range_version="ranges-v4")["expression"]


def test_keeps_exact_channel_unchanged():
    for inputs in ([BASE, BASE], [BASE, CHANGED], [BASE, BASE, BASE]):
        result = analyze(*inputs)
        assert result.pop("version") == "ranges-v4"
        result.pop("alignment")
        old = logic.analyze(inputs, True)["expression"]
        assert old.pop("version") == "ranges-v3"
        assert old == result
    assert not analyze(BASE, BASE)["alignment"]["pairs"]


def test_trace_annotation_and_replay():
    result = analyze(BASE, CHANGED)
    assert not result["pairs"]
    a = result["alignment"]
    assert not a["partial"]
    (pair,) = a["pairs"]
    assert pair["tokens"] == 27
    assert a["matched_tokens"] == [27, 27]
    assert pair["sha256"] == [hashlib.sha256(x[1]).hexdigest() for x in (BASE, CHANGED)]
    assert len(pair["fingerprint"]) == 64
    (inserted,) = [op for op in pair["edits"] if op["kind"] == "insert"]
    assert inserted["left"] is None and inserted["right"]["lines"] == [4, 4]
    for op in pair["edits"]:
        if op["kind"] == "match":
            lo, hi = op["right"]["bytes"]
            assert b"trace" not in CHANGED[1][lo:hi]
    assert result == analyze(BASE, CHANGED)
    (flipped,) = analyze(CHANGED, BASE)["alignment"]["pairs"]
    assert flipped["tokens"] == 27 and any(op["kind"] == "delete" for op in flipped["edits"])


def test_crlf_bom_multibyte_and_name_change():
    raw = b"\xef\xbb\xbf" + ("# 工资计算\n".encode() + PY).replace(b"\n", b"\r\n")
    other = raw.replace(b"    bonus", b"    trace(net)\r\n    bonus").replace(
        b"net", "应收".encode()
    )
    (pair,) = analyze(("x.py", raw), ("y.py", other))["alignment"]["pairs"]
    (insert,) = [op["right"] for op in pair["edits"] if op["kind"] == "insert"]
    assert insert["lines"] == [4, 4]
    start, end = insert["bytes"]
    assert other[start:end] == "trace(应收)".encode()
    assert pair["sha256"][0] == hashlib.sha256(raw).hexdigest()
    assert (
        pair["fingerprint"]
        != analyze(("x.py", PY), ("y.py", other))["alignment"]["pairs"][0]["fingerprint"]
    )


def test_changed_literal_is_not_a_match():
    other = C.replace(b"13", b"201")
    (pair,) = analyze(BASE, ("x.c", other))["alignment"]["pairs"]
    (op,) = [op for op in pair["edits"] if op["kind"] == "change"]
    assert op["detail"] == "constant"
    assert C[slice(*op["left"]["bytes"])] == b"13"
    assert other[slice(*op["right"]["bytes"])] == b"201"
    assert pair["tokens"] == 26


def test_operator_change_and_contiguous_gap():
    changed = PY.replace(b"//", b"*").replace(
        b"    bonus", b"    debug = net * 3\n    trace(debug)\n    bonus"
    )
    (pair,) = analyze(("left.py", PY), ("right.py", changed))["alignment"]["pairs"]
    operators = [e for e in pair["edits"] if e.get("detail") == "operator"]
    (edit,) = operators
    assert PY[slice(*edit["left"]["bytes"])] == b"//"
    assert changed[slice(*edit["right"]["bytes"])] == b"*"
    inserts = [e["right"]["lines"] for e in pair["edits"] if e["kind"] == "insert"]
    assert inserts == [[3, 3], [4, 4]]
    for side in ("left", "right"):
        ranges = sorted(e[side]["bytes"] for e in pair["edits"] if e[side])
        assert all(prev[1] <= current[0] for prev, current in zip(ranges, ranges[1:], strict=False))


def test_upstream_statement_is_removed_from_an_otherwise_valid_pair():
    # A short upstream function contains just one of the matching statements.
    baseline = ("shared.c", b"int f(int gross, int fee){int net = gross - fee;}")
    result = analyze(BASE, CHANGED, baseline)["alignment"]
    (pair,) = result["pairs"]
    assert result["filters"]["upstream"] == 1
    # Local alignment starts after the shared statement, omitting the opening brace too.
    assert pair["tokens"] == 19
    uncovered = [e for e in pair["edits"] if e["kind"] == "uncovered"]
    assert uncovered[0]["left"]["lines"] == uncovered[0]["right"]["lines"] == [2, 2]
    for e in pair["edits"]:
        if e["kind"] == "match":
            assert 2 not in e["left"]["lines"] and 2 not in e["right"]["lines"]


def test_added_call_between_statements_on_the_same_line():
    left = C.replace(b"\n", b" ")
    right = CHANGED[1].replace(b"\n", b" ")
    (pair,) = analyze(("x.c", left), ("y.c", right))["alignment"]["pairs"]
    (insert,) = [e for e in pair["edits"] if e["kind"] == "insert"]
    assert right[slice(*insert["right"]["bytes"])] == b"trace(net);"
    assert all(
        b"trace" not in right[slice(*e["right"]["bytes"])]
        for e in pair["edits"]
        if e["kind"] == "match"
    )


@pytest.mark.parametrize("suffix,valid", [(b"(fee * 5 - bonus)", 28), (b"~bonus", 23)])
@pytest.mark.parametrize("reverse", [False, True])
def test_exact_windows_must_not_reintroduce_inserted_semicolon(suffix, valid, reverse):
    # A long suffix is identical. Its preceding semicolon is part of a new
    # statement on only one side, so starting an exact run there is misleading.
    source = C.replace(b"- fee;\n}", b"- fee + (gross * 11 - net) + " + suffix + b";\n}")
    inserted = source.replace(b"    return", TRACE + b"    return")
    files = [("source.c", source), ("edited.c", b"\xef\xbb\xbf" + inserted.replace(b"\n", b"\r\n"))]
    if reverse:
        files.reverse()
    old = logic.analyze(files, True)["expression"]
    assert old["pairs"][0]["tokens"] == valid + 1
    result = analyze(*files)
    assert result["alignment"]["excluded_windows"] == result["filters"]["alignment"] == 1
    assert sum(result["filters"].values()) == result["shared"]
    if valid < result["window"]:
        assert not result["pairs"]
    else:
        (pair,) = result["pairs"]
        assert pair["tokens"] == valid
        assert pair["left"][1] == (5 if reverse else 4)
        assert pair["right"][1] == (4 if reverse else 5)


def test_exclusions_and_missing_upstream():
    for up in [BASE, CHANGED]:
        result = analyze(BASE, CHANGED, up)["alignment"]
        assert not result["pairs"] and result["filters"]["upstream"]
    repeated = analyze(("x.c", C + b"\n" + C), CHANGED)["alignment"]
    assert not repeated["pairs"] and repeated["filters"]["repeated"]
    invalid = analyze(BASE, CHANGED, ("upstream.c", b"int f("))["alignment"]
    assert not invalid["pairs"] and invalid["partial"] and invalid["reasons"]
    empty = analyze(BASE, CHANGED, ("upstream.c", b"/* missing source */"))["alignment"]
    assert not empty["pairs"] and empty["partial"]
    template = b"def f(x):\n    y=x+1\n    return y\n"
    assert not analyze(
        ("a.py", template), ("b.py", template.replace(b"    return", b"    log(y)\n    return"))
    )["alignment"]["pairs"]


def test_zip_and_moved_statement():
    lines = C.replace(b"net / 13", b"fee / 13").splitlines()
    changed = b"\n".join([lines[i] for i in (0, 2, 1, 3, 4)])

    def packet(body):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as f:
            f.writestr("test/fees.c", body)
        return "project.zip", data.getvalue()

    (pair,) = analyze(packet(b"\n".join(lines)), packet(changed))["alignment"]["pairs"]
    assert pair["left"][0] == "test/fees.c"
    assert any(op["kind"] == "move" for op in pair["edits"])


def test_budget_and_unsupported(monkeypatch):
    unsupported = analyze(("a.py", PY), ("q.js", b"function f(){return 0}"))["alignment"]
    assert unsupported["partial"] and not unsupported["pairs"]
    monkeypatch.setattr(alignment, "MAX_CELLS", 1)
    result = analyze(BASE, CHANGED)["alignment"]
    assert result["partial"] and result["reasons"] and not result["pairs"]
    with pytest.raises(ValueError):
        logic.analyze([BASE, CHANGED], True, range_version="ranges-unknown")


def test_standalone_worker(tmp_path):
    files = []
    for name, raw in (BASE, CHANGED):
        path = tmp_path / name
        path.write_bytes(raw)
        files.append([name, str(path)])
    for flags, version in [([], "ranges-v3"), (["--ranges-v4"], "ranges-v4")]:
        result = subprocess.run(
            [sys.executable, "-I", "-B", logic.__file__, *flags],
            input=json.dumps(files).encode(),
            capture_output=True,
            cwd=tmp_path,
            check=True,
            timeout=30,
        )
        expected = logic.analyze([BASE, CHANGED], True, range_version=version)
        assert json.loads(result.stdout) == expected


def test_v4_ends_before_identifier_at_next_statement():
    # The freshly introduced function name occupies the same local ID slot as
    # the following assignment. A v3 window can extend one token too far.
    original = b"""def f(x, y, z):
    one = x + y
    two = z + x
    if one < 3: one = 3
    if two < 3: two = 3
    total = one * two
    scale = total * 17
    return scale + 31
"""
    target = original.replace(b"    scale =", b"    audit(x)\n    scale =")
    inputs = [("a.py", original), ("b.py", target)]
    before = logic.analyze(inputs, True)["expression"]
    assert before["pairs"][0]["ends"] == [7, 7]
    result = analyze(*inputs)
    assert result["pairs"][0]["ends"] == [6, 6]
    assert result["alignment"]["excluded_windows"] >= 1
