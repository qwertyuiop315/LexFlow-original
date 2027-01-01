"""Independent line labels and adversarial transformations for fragment tracking."""

import json
import re
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.services.repository_index import fingerprints as fp
from app.services.repository_index import fragment as engine
from app.services.repository_index.fragment import VERSION, Fragment

BASE = b"""def credit(gross,fee):
    net = gross - fee
    bonus = net // 13
    scale = bonus * 7
    total = (net + scale) * 11
    return total - fee
"""
SPLIT = BASE.replace(b"    scale", b"    return net,bonus\n\ndef pack(bonus,net,fee):\n    scale")
RENAMED = (
    BASE.replace(b"credit", b"grant").replace(b"gross", b"income").replace(b"net", b"adjusted")
)
ELSEWHERE = b"""def credit(gross,fee):
    period = gross + fee * 71
    rewards = (period + fee) % 31
    return rewards + 36
"""
TESTS = {
    "fees.py": BASE,
    "fees.c": b"int credit(int gross,int fee) {\n int net=gross-fee;\n int bonus=net/13;\n return net*bonus+71-fee;\n}",
    "fees.cc": b"int credit(int gross,int fee){ int net=gross-fee; return net*43+17-fee; }",
    "fees.h": b"int credit(int gross,int fee){ int net=gross-fee; return net*43+17-fee; }",
    "fees.js": b"function credit(gross,fee){const net=gross-fee; return net*43+17-fee;}",
    "fees.ts": b"const credit=(gross:number,fee:number)=>{const net=gross-fee; return net*43+17-fee;};",
    "Fees.java": b"class Fees {int credit(int gross,int fee){int net=gross-fee; return net*43+17-fee;}}",
    "Fees.cs": b"class Fees {int credit(int gross,int fee){int net=gross-fee; return net*43+17-fee;}}",
    "fees.go": b"package finance\nfunc credit(gross,fee int) int {net:=gross-fee; return net*43+17-fee}",
    "fees.rs": b"fn credit(gross:i32,fee:i32)->i32{let net=gross-fee;return net*43+17-fee;}",
    "fees.php": b"<?php\nfunction credit($gross,$fee){$net=$gross-$fee;return $net*43+17-$fee;}\n",
    "fees.rb": b"def credit(gross,fee)\n net=gross-fee\n net*43+17-fee\nend\n",
    "fees.kt": b"fun credit(gross:Int,fee:Int):Int {val net=gross-fee;return net*43+17-fee}\n",
    "fees.kts": b"fun credit(gross:Int,fee:Int)=(gross-fee)*43+fee*13-gross\n",
}


def anchor(src=BASE, path="fees.py"):
    return Fragment(path, src, 1, len(src.splitlines()))


def only(f, raw, path="main.py"):
    result = f.scan(path, raw)
    assert not result["gaps"], result
    (hit,) = result["hits"]
    assert f.coverage([hit]) == hit["coverage"] == hit["matched_tokens"] / f.token_count
    for pair in hit["ranges"]:
        assert f.start <= pair["left"][0] <= pair["left"][1] <= f.end
        assert hit["start"] <= pair["right"][0] <= pair["right"][1] <= hit["end"]
    return hit


@pytest.mark.parametrize("path", TESTS)
def test_languages_and_renamed_position(path):
    data = TESTS[path]
    f = anchor(data, path)
    assert f.name == "credit" and f.language == fp.LANGUAGES["." + path.split(".")[-1]]
    assert only(f, data, path)["method"] == "exact"
    other = b"\n\n" + data.replace(b"gross", b"margin").replace(b"net", b"balance").replace(
        b"credit", b"debit"
    )
    hit = only(f, other, path)
    assert hit["method"] == "normalized" and hit["name"] == "debit"
    assert hit["coverage"] == 1
    assert all(span["right"] == [n + 2 for n in span["left"]] for span in hit["ranges"])


@pytest.mark.parametrize(
    "source",
    [
        b"def f(a): return a\n",
        b"def f(a):\n  # long prose " + b"alpha " * 50 + b"\n  pass\n",
        b'def f(a):\n  """code plus long prose\n  a=x*13+7\n  return i*j+91"""\n  return a\n',
        b"def f(a):\n" + b"  a = a + 1\n" * 100,
        b"def f(a):\n  if a == 0: return 0\n  if a<0: return -1\n  return 1\n",
        b"def f(a):\n" + b"".join(f"  log('message {i}')\n".encode() for i in range(12)),
        b"def f(a):\n  q=a\n  w=a\n  e=a\n  r=a\n  return r\n",
        b"def f(:\n",
        b"import os\nfrom pathlib import Path\n",
        b"\x00",
        b"\xff",
    ],
)
def test_reject_short_templates_and_invalid_source(source):
    with pytest.raises(ValueError, match=r"[\u4e00-\u9fff]"):
        anchor(source)


@pytest.mark.parametrize("bounds", [(0, 2), (2, 1), (1, 7), (True, 3), (1, 1), (2.5, 6)])
def test_selection_bounds(bounds):
    with pytest.raises(ValueError):
        Fragment("file.py", BASE, *bounds)


def test_anchor_inside_body_and_true_original_line_numbers():
    base = b"\xef\xbb\xbf# header\r\n" + BASE.replace(b"\n", b"\r\n")
    f = Fragment("a.PY", base, 3, 4)
    assert f.token_count == 10
    hit = only(f, BASE)
    assert hit["ranges"] == [{"left": [3, 4], "right": [2, 3]}]
    assert hit["method"] == "exact" and hit["coverage"] == 1
    other = ("\n# 移动后\n".encode() + RENAMED).replace(b"\n", b"\r")
    hit = only(f, other)
    assert hit["ranges"] == [{"left": [3, 4], "right": [4, 5]}]
    assert hit["method"] == "normalized" and hit["coverage"] == 1


def test_two_parts_around_inner_share_a_single_owner():
    src = b"""def outer(gross,fee):
    net = gross - fee
    bonus = net // 13
    def inside(gross,fee):
        net = gross - fee
        bonus = net // 13
        return bonus
    scale = bonus * 7
    total = (net + scale) * 11
    return total - fee
"""
    f = anchor(src)
    found = f.scan("moved.py", src)
    assert not found["gaps"]
    outer, inner = found["hits"]
    assert outer["name"] == "outer" and inner["name"] == "inside"
    assert outer["ranges"] == [
        {"left": [2, 3], "right": [2, 3]},
        {"left": [8, 10], "right": [8, 10]},
    ]
    assert inner["ranges"] == [{"left": [5, 7], "right": [5, 7]}]
    assert f.coverage(found["hits"]) == 1


def test_insertions_do_not_count_as_whole_exact_programs():
    f = anchor()
    data = RENAMED.replace(b"    scale", b"    audit(adjusted)\n    scale")
    hit = only(f, data)
    assert hit["method"] == "partial" and hit["coverage"] == 1
    assert hit["ranges"] == [{"left": [2, 3], "right": [2, 3]}, {"left": [4, 6], "right": [5, 7]}]
    assert hit["anchor_tokens"] == [[0, 10], [10, 26]]
    back = only(anchor(data), BASE)
    assert back["method"] == "partial" and back["coverage"] < 1
    assert not any(pair["left"][0] <= 4 <= pair["left"][1] for pair in back["ranges"])


@pytest.mark.parametrize(
    "before,after,line",
    [
        (b"13", b"12", 3),
        (b"//", b"/", 3),
        (b"* 7", b"* 17", 4),
        (b"gross - fee", b"fee - gross", 2),
        (b"bonus * 7", b"net * 7", 4),
        (b"total - fee", b"total - gross", 6),
        (b"net + scale", b"scale + net", 5),
        (b"scale = bonus * 7", b"scale = bonus * 7; log(scale)", 4),
    ],
)
def test_changed_line_is_excluded(before, after, line):
    f = anchor()
    hit = only(f, BASE.replace(before, after))
    assert 0 < hit["coverage"] < 1 and hit["method"] == "partial"
    for span in hit["ranges"]:
        for side in ("left", "right"):
            assert not span[side][0] <= line <= span[side][1], hit


def test_split_merge_and_disjoint_union():
    f = anchor()
    result = f.scan("parts.py", SPLIT)
    assert not result["gaps"]
    first, last = sorted(result["hits"], key=lambda hit: hit["start"])
    assert first["name"] == "credit" and first["ranges"] == [{"left": [2, 3], "right": [2, 3]}]
    assert last["name"] == "pack" and last["ranges"] == [{"left": [4, 6], "right": [7, 9]}]
    assert f.coverage([first, first, last]) == f.coverage([last, first]) == 1
    assert f.coverage([last, last]) == last["coverage"]
    assert f.coverage([]) == 0
    reverse = anchor(SPLIT)
    assert reverse.name == ""
    merged = only(reverse, BASE)
    assert merged["method"] == "partial"
    assert merged["ranges"] == [
        {"left": [2, 3], "right": [2, 3]},
        {"left": [7, 9], "right": [4, 6]},
    ]
    assert reverse.coverage(reverse.scan("parts.py", SPLIT)["hits"]) == 1


def test_same_file_duplicates_and_cross_file_overlap():
    f = anchor()
    versions = [BASE + b"\n" + RENAMED, BASE.replace(b"13", b"39"), BASE.replace(b"7", b"3")]
    both, one, two = [f.scan("x.py", v)["hits"] for v in versions]
    assert [h["start"] for h in both] == [1, 8]
    assert [h["method"] for h in both] == ["exact", "normalized"]
    assert f.coverage(one + two) == f.coverage(one + two + both) == 1
    assert f.coverage(one) == f.coverage(two) < 1
    assert f.coverage(json.loads(json.dumps(both))) == 1
    with pytest.raises(ValueError):
        f.coverage([{"anchor_tokens": [[10, 99]]}])


def test_docstrings_whitespace_and_statement_wraps():
    a = BASE.replace(b"    net", b'    """first line\n    other"""\n    net')
    b = RENAMED.replace(b"    adjusted", b"    # adjusted by review\n    adjusted")
    b = b.replace(
        b"adjusted = income - fee",
        b"adjusted = income - " + bytes([92]) + b"\n       fee",
    )
    f = anchor(a)
    hit = only(f, b)
    assert all(c not in json.dumps(hit) for c in ("income", "first line", "adjusted"))
    assert hit["method"] == "normalized" and hit["coverage"] == 1


@pytest.mark.parametrize(
    "path,raw",
    [
        ("empty.py", b""),
        ("foo.xyz", BASE),
        ("bad.py", b"\xff\xfe"),
        ("bad.py", b"\0"),
        ("broken.py", b"def broken(:"),
        ("module.py", b"print('no functions')"),
        ("unrelated.rb", b"def f(a)\na\nend"),
        pytest.param("big.py", b"#" * (fp.MAX_BYTES + 1), id="oversized"),
    ],
)
def test_uncheckable_is_not_a_negative(path, raw):
    result = anchor().scan(path, raw)
    assert result["gaps"] and not result["hits"]
    assert anchor().scan("credit.py", ELSEWHERE) == {"hits": [], "gaps": []}


def test_unrelated_same_shape_and_common_shell_do_not_match():
    f = anchor()
    other = (
        BASE.replace(b"- fee", b"+ fee")
        .replace(b"13", b"14")
        .replace(b"7", b"37")
        .replace(b"11", b"3")
    )
    assert not f.scan("fees.py", other)["hits"]
    wrapper = b"def credit(gross,fee):\n    if gross is None or fee is None:\n        return 0\n"
    a = wrapper + BASE.split(b"\n", 1)[1]
    b = wrapper + ELSEWHERE.split(b"\n", 1)[1]
    assert anchor(a).scan("fees.py", b) == {"hits": [], "gaps": []}


def test_file_limits_reported(monkeypatch):
    f = anchor()
    monkeypatch.setattr(engine, "MAX_HITS", 2)
    result = f.scan("copies.py", BASE * 3)
    assert len(result["hits"]) == 2 and result["gaps"]
    monkeypatch.setattr(engine, "MAX_SEEDS", 1)
    assert f.scan("copies.py", SPLIT)["gaps"]
    monkeypatch.setattr(fp, "MAX_FUNCTIONS", 1)
    result = f.scan("copies.py", BASE + ELSEWHERE)
    assert len(result["hits"]) == 1 and result["gaps"]


def test_parse_once_concurrent_reuse_and_no_target_execution(monkeypatch, tmp_path):
    f = anchor()
    original = fp._parse
    calls = []

    def count(ext, data):
        calls.append(ext)
        return original(ext, data)

    monkeypatch.setattr(fp, "_parse", count)
    flag = tmp_path / "must-not-exist"
    raw = f"open({str(flag)!r},'w').close()\n".encode() + BASE
    with ThreadPoolExecutor(max_workers=4) as pool:
        hits = list(pool.map(lambda _: f.scan("a.py", raw), range(25)))
    assert hits == [hits[0]] * 25 and all(iter(hits[0]["hits"]))
    assert calls == [".py"] * 25 and not flag.exists()
    assert re.fullmatch("fragment-v1-[0-9a-f]{20}", VERSION)
