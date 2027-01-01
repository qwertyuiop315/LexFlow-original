"""Independent review agents, citation provenance and abstention on synthetic files."""

import json
import threading

import pytest

from app.services import agent_review as review
from app.services import dossier_analysis as analysis


def _parts(*texts):
    return [
        {"document_id": n + 100, "id": n, "start": 22, "end": 22 + len(t), "text": t}
        for n, t in enumerate(texts, start=1)
    ]


def _graph(parts):
    data = analysis.analyze([p for p in parts if "seam" not in p])
    for event in data["events"]:
        event.pop("quote")
    return data


def _quotes(parts, result, kind=None):
    for finding in result["findings"]:
        if kind and finding["kind"] != kind:
            continue
        for ref in finding["refs"]:
            part = parts[ref["passage_id"] - 1]
            assert part["start"] <= ref["start"] < ref["end"] <= part["end"]
            assert ref["end"] - ref["start"] <= 260
            yield part["text"][ref["start"] - part["start"] : ref["end"] - part["start"]]


def test_counter_survives_top_k_and_timeline_truncation():
    texts = [f"甲方交付批次{i}。" for i in range(601)]
    texts[250] = "📜甲方尚未交付。"
    parts = _parts(*texts)
    data = _graph(parts)
    query = "甲方交付"
    assert data["limited"]
    assert all(e["passage_id"] != 251 for e in data["events"])
    assert all(h["passage_id"] != 251 for h in analysis.search(parts, query))
    result = review.run(parts, data, query)
    assert list(_quotes(parts, result, "counter")) == [texts[250]]
    assert result["coverage"] == {"passages": 601, "windows": 0, "shards": 13}
    assert len(result["findings"]) == 12
    assert len(result["steps"]) == 4 and result["warnings"]
    assert texts[250] not in json.dumps(result, ensure_ascii=False)
    assert result == review.run(parts, data, query)


def test_anchors_on_disputed_sentence_inside_one_passage():
    parts = _parts("乙方已交付。" * 60 + "乙方否认交付。")
    result = review.run(parts, _graph(parts), "乙方交付")
    assert list(_quotes(parts, result, "counter")) == ["乙方否认交付。"]
    assert list(_quotes(parts, result, "relevant")) == ["乙方已交付。"]


@pytest.mark.parametrize(
    "text",
    [
        "如果甲方未交付，则应赔偿。",
        "甲方是否未交付？",
        "甲方不否认交付。",
        "甲方没有异议，交付完成。",
        "甲方未付款但已交付。",
        "甲方并非没有交付。",
        "甲方已交付，乙方未交付。",
        "甲方已交付，尚未收到付款。",
        "甲方未发现交付问题。",
    ],
)
def test_conditional_unrelated_or_double_negation(text):
    parts = _parts(text, "甲方已交付。")
    result = review.run(parts, _graph(parts), "甲方交付")
    assert all(x["kind"] == "relevant" for x in result["findings"])


def test_differences_are_audited_and_decisions_respected():
    parts = _parts("合同金额100元。", "合同金额2万元。", "发票尚未开具。")
    graph = _graph(parts)
    (pair,) = graph["conflicts"]
    pair["decision"] = "reviewed"
    result = review.run(parts, graph, "合同金额20000元")
    assert list(_quotes(parts, result)) == ["合同金额100元。", "合同金额2万元。"]
    assert "已核对" in result["findings"][0]["reason"]
    pair["decision"] = "distinct"
    assert list(_quotes(parts, review.run(parts, graph, "合同金额20000元"))) == ["合同金额2万元。"]


@pytest.mark.parametrize("query", ["合同金额999元", "乙方交付", "账号", "", "股权过户"])
def test_no_support_no_finding(query):
    parts = _parts("甲方未交付。乙方付款。", "合同金额100元。", "合同金额200元。")
    result = review.run(parts, _graph(parts), query)
    assert not result["findings"] and result["warnings"]


def test_preserve_unicode_and_long_sentence_offsets():
    parts = _parts("合同金额100元，" + "📜" * 670 + "合同金额２万元。")
    result = review.run(parts, _graph(parts), "合同金额20000元")
    (quote,) = _quotes(parts, result)
    assert "２万元" in quote and "100元" not in quote


def test_seam_counts_once_and_does_not_split_a_denial():
    parts = _parts("🗂甲方尚未交", "付源码。", "🗂甲方尚未交付源码。")
    parts[1].update(document_id=101, start=28, end=32)
    parts[2].update(document_id=101, seam=6)
    result = review.run(parts, _graph(parts), "交付")
    assert result["coverage"] == {"passages": 2, "windows": 1, "shards": 1}
    assert list(_quotes(parts, result, "counter")) == [parts[2]["text"]]
    assert len(result["findings"]) == 1


def test_workers_run_concurrently_and_fail_closed(monkeypatch):
    parts = _parts("交付文件。")
    barrier = threading.Barrier(2, timeout=3)

    def first(*args):
        barrier.wait()
        return []

    def second(*args):
        barrier.wait()
        raise RuntimeError("injected worker failure")

    monkeypatch.setattr(review, "_forward", first)
    monkeypatch.setattr(review, "_counter", second)
    with pytest.raises(RuntimeError, match="injected worker failure"):
        review.run(parts, _graph(parts), "交付")


def test_denial_terms_cross_boundary_even_if_query_does_not():
    parts = _parts("乙方尚未", "交付代码。", "乙方尚未交付代码。")
    parts[1].update(document_id=101, start=26, end=31)
    parts[2].update(document_id=101, seam=4)
    result = review.run(parts, _graph(parts), "交付")
    assert list(_quotes(parts, result, "counter")) == [parts[2]["text"]]
    assert len(result["findings"]) == 1


def test_repeated_irrelevant_denials_do_not_trigger_one_search_per_sentence(monkeypatch):
    parts = _parts(*["乙方未交付。" * 120 for _ in range(50)])
    calls = []
    search = analysis.search

    def track(*args, **kwargs):
        calls.append(1)
        return search(*args, **kwargs)

    monkeypatch.setattr(analysis, "search", track)
    result = review.run(parts, _graph(parts), "账号")
    assert not result["findings"]
    assert len(calls) < 10
