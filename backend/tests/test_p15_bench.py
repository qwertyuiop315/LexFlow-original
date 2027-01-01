import hashlib
import json
import os
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import pytest

from scripts import p13_eval, p14_bench
from scripts import p15_bench as bench


def canonical(value):
    return unicodedata.normalize("NFKC", "".join(value.split()))


def test_p15_frozen_source_isolation_and_balance():
    data = bench.manifest()
    sources = data["sources"]
    previous = p13_eval.load_cases() + p14_bench.manifest()["sources"]
    for key in ("source", "docket", "sha256", "identifier", "doc"):
        values = {canonical(s[key]) for s in sources}
        assert len(values) == len(sources) == 100
        assert values.isdisjoint({canonical(s[key]) for s in previous if s.get(key)})
    assert all(
        s["source"].startswith("https://www.court.gov.cn/shenpan/xiangqing/") for s in sources
    )
    lengths = {s["doc"]: s["length"] for s in sources}
    assert sum(lengths.values()) == 279874
    tasks = data["tasks"]
    assert len(tasks) == len({t["id"] for t in tasks}) == 500
    assert Counter(t["origin"] for t in tasks) == {"procedural": 400, "substantive": 100}
    groups = defaultdict(Counter)
    for t in tasks:
        groups[t["doc"]][t["kind"]] += 1
        assert len(t["spans"]) == {"fact": 1, "reasoning": 2, "unanswerable": 0}[t["kind"]]
        assert bool(t["spans"]) == bool(t["aliases"])
        end = 0
        for a, b in t["spans"]:
            assert end <= a < b <= lengths[t["doc"]]
            end = b
    assert groups.keys() == lengths.keys()
    assert all(k == {"fact": 3, "reasoning": 1, "unanswerable": 1} for k in groups.values())


def test_reject_modified_manifest(tmp_path, monkeypatch):
    data = bench.manifest()
    data["tasks"][0]["aliases"] = ["其他"]
    path = tmp_path / "gold.json"
    path.write_text(json.dumps(data), "utf8")
    monkeypatch.setattr(bench, "GOLD", path)
    with pytest.raises(ValueError, match="清单"):
        bench.manifest()


def test_p15_blind_export_and_evidence_required(tmp_path, monkeypatch):
    text = "首笔1元。尾款2元。"
    source = {
        "doc": "1",
        "source": "demo",
        "docket": "测试",
        "length": len(text),
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
    }
    task = {
        "doc": "1",
        "domain": "测试",
        "origin": "substantive",
        "kind": "reasoning",
        "question": "共计多少元？",
        "id": "A",
        "aliases": ["3元"],
        "spans": [[2, 4], [7, 9]],
    }
    negative = dict(
        task, kind="unanswerable", question="分期付款利率是多少？", id="B", aliases=[], spans=[]
    )
    monkeypatch.setattr(bench, "manifest", lambda: {"sources": [source], "tasks": [task, negative]})
    page = tmp_path / "1.html"
    page.write_text(f'<div class="txt_txt">{text}</div>', "utf8")
    docs = bench.corpus(tmp_path)
    with pytest.raises(ValueError, match="题面"):
        bench.load_cases(docs)
    with pytest.raises(ValueError, match="缺失"):
        bench.load_cases({**docs, "2": text})
    expected = [
        {"id": x["id"], "question": x["question"], "evidence": {"E1": text}}
        for x in [task, negative]
    ]
    monkeypatch.setattr(bench, "QUESTIONS_SHA256", p13_eval._digest(expected))
    out = tmp_path / "questions.json"
    bench.main(["--corpus", str(tmp_path), "--questions", "--out", str(out)])
    assert json.loads(out.read_bytes()) == expected
    cases = bench.load_cases(docs)
    assert bench.score(cases, {"A": "3元[E1]", "B": "材料不足"})["passed"] == 2
    assert bench.score(cases, {"A": "3元", "B": "1元[E1]"})["passed"] == 0
    with pytest.raises(ValueError, match="题号"):
        bench.score(cases, {"B": "材料不足"})
    page.write_text('<div class="txt_txt">内容被替换</div>', "utf8")
    with pytest.raises(ValueError, match="摘要"):
        bench.corpus(tmp_path, fetch=True)


@pytest.mark.skipif(
    not os.getenv("P15_CORPUS"), reason="Requires a local copy of the public court pages"
)
def test_frozen_full_corpus():
    docs = bench.corpus(Path(os.environ["P15_CORPUS"]))
    cases = bench.load_cases(docs)
    old = p13_eval.load_cases() + p14_bench.manifest()["sources"]
    dockets = {canonical(s["docket"]) for s in old if s["docket"]}
    for text in docs.values():
        norm = canonical(text)
        assert not any(d in norm for d in dockets)
    for case in cases:
        values = [docs[case["doc"]][a:b] for a, b in case["spans"]]
        if case["kind"] == "fact":
            assert values == case["aliases"]
        elif values and case["aliases"][0].endswith("天"):
            start, end = [datetime.strptime(v, "%Y年%m月%d日") for v in values]
            assert case["aliases"] == [f"{(end - start).days}天"]
    report = bench.score(cases, {c["id"]: "材料不足" for c in cases})
    assert report["retrieval"]["all_spans_at_4"] == 396
    assert report["passed"] == 100
    assert report["false_abstentions"] == 400
