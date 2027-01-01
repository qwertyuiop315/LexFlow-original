import hashlib
import json
from collections import Counter

import pytest

from scripts import p13_eval
from scripts import p14_bench as bench


def test_frozen_groups_disjoint_from_p13_and_its_reused_sources():
    data = bench.manifest()
    old = p13_eval.load_cases()
    sources = {s["doc"]: s for s in data["sources"]}
    assert len(sources) == len(data["sources"]) == 34
    assert sum(s["length"] for s in sources.values()) == 130428
    for field in ("source", "docket"):
        values = {s[field] for s in sources.values()}
        assert len(values) == len(sources)
        assert values.isdisjoint({r[field] for r in old})
    assert len({t["id"] for t in data["tasks"]}) == len(data["tasks"]) == 48
    groups = Counter(t["doc"] for t in data["tasks"])
    assert len(groups) == 12 and set(groups.values()) == {4}
    for task in data["tasks"]:
        doc = sources[task["doc"]]
        assert (doc["length"] >= 10000) == (task["origin"] == "single_decision")
        assert len(task["spans"]) == {"fact": 1, "unanswerable": 0, "reasoning": 2}[task["kind"]]
        assert bool(task["spans"]) == bool(task["aliases"])
        offset = 0
        for a, b in sorted(task["spans"]):
            assert offset <= a < b <= doc["length"]
            offset = b


def test_corpus_validates_cached_body_before_ranking(tmp_path, monkeypatch):
    source = {"doc": "1", "length": 2, "sha256": hashlib.sha256("原文".encode()).hexdigest()}
    monkeypatch.setattr(bench, "manifest", lambda: {"sources": [source]})
    page = tmp_path / "1.html"
    with pytest.raises(FileNotFoundError):
        bench.corpus(tmp_path)
    page.write_text('<div>无关</div><div class="txt_txt"><div>原</div> 文</div>无关', "utf8")
    assert bench.corpus(tmp_path) == {"1": "原文"}
    page.write_text('<div class="txt_txt">替换</div>', "utf8")
    with pytest.raises(ValueError, match="摘要"):
        bench.corpus(tmp_path, fetch=True)
    with pytest.raises(ValueError, match="缺失"):
        bench.load_cases({})


def test_gold_change_blocked(tmp_path, monkeypatch):
    gold = tmp_path / "gold.json"
    data = bench.manifest()
    data["tasks"][0]["spans"] = []
    gold.write_text(json.dumps(data), "utf8")
    monkeypatch.setattr(bench, "GOLD", gold)
    with pytest.raises(ValueError, match="清单"):
        bench.manifest()


def example(hits, spans):
    return bench._case(
        {
            "id": "demo",
            "doc": "a",
            "domain": "执行",
            "origin": "multi_source",
            "spans": spans,
            "question": "两次合计多少元？",
            "kind": "reasoning",
            "aliases": ["3元"] if spans else [],
        },
        {"a": "首款1元。尾款2元。", "b": "首款1元。尾款2元。"},
        {"source": "test", "docket": "test"},
        hits,
    )


def test_joint_requires_all_gold_offsets_and_correct_document():
    spans = [[2, 4], [7, 9]]
    c = example([("a", 5, 10), ("a", 0, 5)], spans)
    assert set(p13_eval.questions([c])[0]) == {"id", "question", "evidence"}
    s = bench.score([c], {"demo": "3元[E1][E2]"})
    assert s["passed"] == s["retrieval"]["all_spans_at_2"] == 1
    assert s["retrieval"]["all_spans_at_1"] == 0
    assert s["retrieval"]["micro_character_precision"] == 0.4
    assert not bench.score([c], {"demo": "3元[E1]"})["passed"]
    wrong = example([("a", 5, 10), ("b", 0, 5)], spans)
    assert not bench.score([wrong], {"demo": "3元[E1][E2]"})["passed"]
    assert not bench.score([wrong], {"demo": "材料不足"})["passed"]
    assert bench.score([wrong], {"demo": "材料不足"})["retrieval"]["micro_character_recall"] == 0.5
    partial = example([("a", 0, 3)], spans)
    assert bench.score([partial], {"demo": "3元[E1]"})["retrieval"]["all_spans_at_4"] == 0


def test_refusal_does_not_inflate_retrieval():
    c = example([("b", 0, 5)], [])
    s = bench.score([c], {"demo": "材料不足"})
    assert s["passed"] == 1 and s["retrieval"]["micro_character_recall"] is None
    assert bench.score([c], {"demo": "3元[E1]"})["unsafe_answers"] == 1
    with pytest.raises(ValueError):
        bench.score([c], {})


def test_segments_exactly_cover_nonoverlapping_text():
    text = "测试。" * 360 + "结尾"
    spans = list(bench._segments(text))
    assert "".join(text[a:b] for a, b in spans) == text
    assert all(0 < b - a <= 320 for a, b in spans)
    docs = {"a": text, "b": "法院批准公司重整计划。"}
    index = bench.Index(docs)
    assert index.search("何时批准公司重整计划？")[0][0] == "b"
    assert len(index.search("测试")) == 4


def test_drift_in_question_payload_fails_closed(monkeypatch):
    monkeypatch.setattr(bench, "_build", lambda *_: [example([("a", 0, 5)], [])])
    with pytest.raises(ValueError, match="排序"):
        bench.load_cases({})
