"""Deterministic long-context routing on synthetic, non-client materials."""

import json
import random

import pytest
from fastapi import HTTPException

from app.services.p21_retrieval import _allocate, _windows, retrieve


def sources(*texts):
    return [
        {"编号": i + 1, "用途": "本案材料", "内容": t, "title": "不得外发的文件名"}
        for i, t in enumerate(texts)
    ]


def assert_exact(records, trace, docs):
    by_ref = {str(row["编号"]): row for row in records}
    assert len(by_ref) == len(records)
    assert trace["included"] == sum(len(r["内容"]) for r in records) <= trace["budget"]
    assert trace["scanned"] == sum(len(d["内容"]) for d in docs)
    assert "不得外发" not in json.dumps([trace, records], ensure_ascii=False)
    for d, s in zip(trace["documents"], docs, strict=True):
        end = 0
        assert d["included"] == sum(h["end"] - h["start"] for h in d["hits"]) > 0
        for h in d["hits"]:
            assert end <= h["start"] < h["end"] <= len(s["内容"])
            row = by_ref.pop(h["ref"])
            assert row["内容"] == s["内容"][h["start"] : h["end"]]
            assert len(row["内容"]) <= 6000
            assert row["截断"] == (d["included"] < len(s["内容"]))
            end = h["end"]
    assert not by_ref


@pytest.mark.parametrize(
    ("query", "literal", "amount"),
    [
        ("2025-01-03，100元", "１００元", "100元"),
        ("2025-01-03,100000元", "１０万元", "100000元"),
        ("金额，100000元", "１００，０００元", "100000元"),
    ],
)
def test_amount_after_separator_survives_normalization(query, literal, amount):
    from app.services import dossier_analysis as analysis

    date = "2025-01-03" if query.startswith("2025") else "金额"
    text = f"{date}，{literal}。"
    measures = analysis._measures(analysis._normalize(query))
    assert measures == ({date, amount} if query.startswith("2025") else {amount})
    assert analysis.search([{"id": 1, "text": text}], query)
    assert not analysis._measures(analysis._normalize("金额1,20元"))
    raw = "附件。" * 9000 + text + "附件。" * 7000
    docs = sources(raw)
    records, trace = retrieve(docs, query)
    assert_exact(records, trace, docs)
    assert any(text in r["内容"] for r in records)
    assert any(
        "日期或金额同值" in h["reasons"] and literal in raw[h["start"] : h["end"]]
        for h in trace["documents"][0]["hits"]
    )


def test_long_query_finds_middle_and_tail_with_change_and_numeric():
    middle = "补充合同约定于２０２５年１月３日支付１０万元。"
    last = "对方明确否认该笔款项已到账。"
    docs = sources("📄常规条款。" * 7000 + middle + "🔍履约材料。" * 8000 + last)
    records, trace = retrieve(docs, "付款日期 2025-01-03，100000元 是否到账", "hybrid", 12000)
    assert_exact(records, trace, docs)
    matched = [h for h in trace["documents"][0]["hits"] if h["matched"]]
    for snippet in (middle, last):
        assert any(snippet in docs[0]["内容"][h["start"] : h["end"]] for h in matched)
    assert any("日期或金额同值" in h["reasons"] for h in matched)
    assert any("含否认、变更或例外线索" in h["reasons"] for h in matched)
    assert middle not in str(trace)


def test_hard_boundaries_and_reproducibility():
    text = "甲" * 898 + "ZX.Project-1729" + "乙" * 28000
    windows = list(_windows(text))
    assert windows[0][0] == 0 and windows[-1][1] == len(text)
    assert all(
        a < b and d > b and c < b for (a, b), (c, d) in zip(windows, windows[1:], strict=False)
    )
    docs = sources(text)
    records, trace = retrieve(docs, "zx.project-1729")
    assert (records, trace) == retrieve(docs, "zx.project-1729")
    assert_exact(records, trace, docs)
    assert any("ZX.Project-1729" in r["内容"] for r in records)
    assert any(h["matched"] for h in trace["documents"][0]["hits"])


def test_synonym_without_literal_terms():
    docs = sources("证据。" * 4200 + "涉案软件的原始代码尚未移交。" + "其他。" * 5100)
    records, trace = retrieve(docs, "源码交付")
    assert_exact(records, trace, docs)
    assert any("原始代码" in r["内容"] for r in records)
    assert "关联概念" in str(trace)


def test_context_budget_is_shared_and_each_source_contributes():
    assert _allocate([10000, 30, 16000], 12000) == [5985, 30, 5985]
    text = "一、按时交付软件。" * 620 + "不得延期交付，双方存在异议。"
    docs = sources(*([text] * 48))
    records, trace = retrieve(docs, "交付期限", "hybrid", 12000)
    assert_exact(records, trace, docs)
    assert len(trace["documents"]) == 48
    assert all("不得延期" in r["内容"] for r in records)


def test_full_exceeds_budget_fails_closed():
    with pytest.raises(HTTPException, match="全文"):
        retrieve(sources("甲" * 12001), "审阅", "full", 12000)
    docs = sources("甲" * 11999 + "😀", "乙" * 12000)
    records, trace = retrieve(docs, "审阅", "full", 24000)
    assert_exact(records, trace, docs)
    assert all(not r["截断"] for r in records)
    assert "".join(r["内容"] for r in records) == "".join(s["内容"] for s in docs)


def test_legacy_and_no_match_distinguished():
    docs = sources("甲" * 90000 + "文末")
    records, trace = retrieve(docs, "开源许可", "head", 18000)
    assert len(records) == 1 and len(records[0]["内容"]) == 6000 and records[0]["截断"]
    records, trace = retrieve(docs, "开源许可", "hybrid", 24000)
    assert_exact(records, trace, docs)
    assert all(not h["matched"] for h in trace["documents"][0]["hits"])
    assert "抽样" in str(trace) and any("文末" in r["内容"] for r in records)


@pytest.mark.parametrize(
    ("mode", "n", "budget"),
    [("other", 1, 18000), ("head", 49, 18000), ("full", 1, 24001), ("hybrid", 2, 11999)],
)
def test_unbounded_requests_rejected(mode, n, budget):
    with pytest.raises(HTTPException) as exc:
        retrieve(sources(*(["材料"] * n)), "任务", mode, budget)
    assert exc.value.status_code == 422


def test_no_selection():
    records, trace = retrieve([], "任务")
    assert not records and trace["scanned"] == trace["included"] == 0


def test_generated_cases_never_repeat_offsets_or_exceed_budget():
    rng = random.Random(12037)
    for _ in range(12):
        docs = sources(
            *[
                rng.choice(["甲方，乙方。\n", "证据附件。", "合同关于违约金的说明。", "😀"])
                * rng.randint(1, 1080)
                for _ in range(rng.randint(1, 12))
            ]
        )
        records, trace = retrieve(docs, "违约金", "hybrid", rng.randint(12000, 24000))
        assert_exact(records, trace, docs)


def test_preview_bound_to_mode_budget_and_selection(monkeypatch):
    from app.api import studio

    def material(text, purpose="研究参考", reviewed=True):
        return {
            "title": "客户真名禁止发送",
            "space": "library",
            "purpose": purpose,
            "reviewed": reviewed,
            "text": text,
        }

    files = {
        "a": material("甲" * 27500 + "截止日调整为2026年3月16日。" + "乙" * 22000),
        "b": material("仅作参考的私有原文", "写作风格"),
        "c": material("禁止传输的笔记", "仅本地"),
        "d": material("不应自动带入"),
        "e": material("不可用", reviewed=False),
    }
    state = {"spaces": {}, "history": [], "templates": {}, "learning": {}, "files": files}
    monkeypatch.setattr(studio, "read", lambda db, key, revision: (revision, state))
    task = studio.Task(
        revision=2,
        space="library",
        selected=["a", "b"],
        query="截止日 2026-03-16",
        retrieval="hybrid",
        budget=12000,
    )
    plan = studio.preview(task, None, "vault")
    assert "截止日调整为" in str(plan["messages"])
    for hidden in ["客户真名", "私有原文", "禁止传输", "不应自动带入", "不可用"]:
        assert hidden not in str(plan)
    request = task.model_copy(update={"approved": True, "ticket": plan["ticket"]})
    assert "截止日调整为" in studio.generate(request, None, "vault")["text"]
    for updates in [
        {"budget": 18000},
        {"retrieval": "head"},
        {"selected": ["a", "b", "c"]},
        {"selected": ["a", "e"]},
        {"selected": ["a"]},
    ]:
        with pytest.raises(HTTPException) as exc:
            studio.generate(request.model_copy(update=updates), None, "vault")
        assert exc.value.status_code == 409
    # A change outside the included excerpts must still invalidate approval.
    files["a"]["text"] = files["a"]["text"][:16000] + "异" + files["a"]["text"][16001:]
    with pytest.raises(HTTPException) as exc:
        studio.generate(request, None, "vault")
    assert exc.value.status_code == 409


def test_short_final_exception_beats_repetitive_boilerplate_under_tiny_share():
    clause = "另行约定，不得延期交付。"
    text = ("甲方约定分期交付。" * 11108 + clause).ljust(100000, "。")
    docs = sources(text, *["参考" * 190] * 47)
    records, trace = retrieve(docs, "交付期限", "hybrid", 18000)
    assert_exact(records, trace, docs)
    assert clause in records[0]["内容"]
