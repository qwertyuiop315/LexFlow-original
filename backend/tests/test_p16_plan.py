import json
import sys

import pytest

from app.services import p16_plan as plan
from app.services.p12_governance import digest
from scripts import p16_eval as evaluation
from scripts import p16_holdout as hold
from scripts import p16_planner as planner


def row(*values, q="违约金与货款合计多少元？"):
    ev = {f"E{i}": v for i, v in enumerate(values, 1)}
    return {"id": "x", "question": q, "evidence": ev, "documents": dict.fromkeys(ev, "doc")}


def bundle(rows):
    b = {
        "input_digest": digest(rows),
        "model_digest": "0" * 64,
        "proposals": {r["id"]: "STOP" for r in rows},
    }
    b["results"] = planner.replay(rows, b)
    return b


def test_exact_sum_and_offsets():
    r = row("违约金1.2万元。", "货款200.01元。")
    assert "1 E1 违约金【1.2万元】" in plan.prompt(r)
    out = plan.execute(r, "ADD 2 1")
    assert out["answer"] == "12200.01元[E1][E2]"
    assert out["source_sha256"] == digest(r)
    assert out["reason"] == "review_required"
    for x in out["operands"]:
        assert r["evidence"][x["key"]][x["start"] : x["end"]] == x["text"]


@pytest.mark.parametrize("prefix", ["法定期限", "工作日", "估算", "复利", "百分之", "汇率"])
def test_outside_scope(prefix):
    r = row("货款200元。", "违约金10元。")
    r["question"] = prefix + r["question"]
    assert plan.intent(r["question"]) is None
    assert plan.prompt(r) is None
    assert plan.execute(r, "ADD 1 2")["reason"] == "intent"


def test_filter_candidates():
    r = row(
        "甲合同甲方已付货款50元。",
        "乙合同甲方已付货款99元。",
        "甲合同乙方已付货款10元。",
        "甲合同甲方拟付货款20元。",
        "甲合同甲方已付货款至少60元。",
        "甲合同甲方约定货款30元。",
        q="甲合同甲方第一笔和第二笔已付货款合计多少元？",
    )
    assert [f["text"] for f in plan.catalog(r)] == ["50元"]
    assert plan.prompt(r) is None
    over = row("。".join(f"货款{i}元" for i in range(1, 42)))
    assert plan.prompt(over) is None
    assert plan.execute(over, "ADD 1 2")["reason"] == "range"


@pytest.mark.parametrize(
    "proposal,reason",
    [
        (None, "syntax"),
        ("STOP", "abstention"),
        ("ADD 0 2", "syntax"),
        ("ADD 1 2\nSTOP", "syntax"),
        ("ADD 1 2 3 4 5 6 7", "syntax"),
        ("ADD 1 1", "arity"),
        ("SUB 1 2", "intent"),
        ("ADD 1 3", "range"),
        (" " * 65 + "STOP", "syntax"),
    ],
)
def test_refusals(proposal, reason):
    r = row("货款1元。", "违约金2元。")
    result = plan.execute(r, proposal)
    assert result == {
        "answer": "材料不足",
        "reason": reason,
        "operands": [],
        "source_sha256": digest(r),
    }


def test_document_duplicate_source_overlap(monkeypatch):
    r = row("货款10元。", "货款10元。")
    assert plan.execute(r, "ADD 1 2")["reason"] == "duplicate"
    r["documents"]["E2"] = "other"
    assert plan.execute(r, "ADD 1 2")["reason"] == "document"
    facts = plan.catalog(r)
    facts[1].update(key="E1", context="distinct")
    monkeypatch.setattr(plan, "catalog", lambda _: facts)
    assert plan.execute(r, "ADD 1 2")["reason"] == "overlap"
    facts[1]["text"] = "15元"
    assert plan.execute(r, "ADD 1 2")["reason"] == "source"


def test_event_order_count_negative_and_stage():
    r = row(
        "应付货款20元。",
        "第一笔已付货款11元。",
        "第二笔已付货款10元。",
        q="应付货款扣除已付的两笔货款后还剩多少元？",
    )
    for proposal, reason in [
        ("SUB 1 2", "arity"),
        ("SUB 2 1 3", "event"),
        ("SUB 1 2 3", "negative"),
    ]:
        assert plan.execute(r, proposal)["reason"] == reason
    r = row(
        "一审判赔经济损失10元。",
        "一审判赔经济损失20元。",
        "二审判赔经济损失30元。",
        q="一审与二审判赔的经济损失相差多少元？",
    )
    assert plan.execute(r, "GAP 1 2")["reason"] == "stage"
    assert plan.execute(r, "GAP 1 2 3")["reason"] == "arity"
    assert plan.execute(r, "GAP 1 3")["answer"] == "20元[E1][E3]"


class Tokenizer:
    eos_token_id = 0

    def encode(self, text, add_special_tokens):
        assert not add_special_tokens
        return list(map(ord, text))

    def decode(self, ids, skip_special_tokens):
        assert skip_special_tokens
        return "".join(map(chr, ids))


class Tokens(list):
    def __getitem__(self, index):
        return Tokens(super().__getitem__(index))

    def tolist(self):
        return list(self)


def test_grammar_batch_prefix_stop_distinct_and_limit():
    values = ["货款1元。", "货款2元。", "货款3元。"]
    allowed = planner.grammar(
        Tokenizer(),
        2,
        [
            row(*values),
            row(*values, q="货款相差多少元？"),
            row(*(f"货款{i}元。" for i in range(1, 11))),
        ],
    )
    for i, text, next_chars in [
        (0, "", "AS"),
        (0, "A", "D"),
        (0, "ST", "O"),
        (0, "STOP", "\0"),
        (0, "ADD", " "),
        (0, "ADD 1 ", "23"),
        (0, "ADD 1 2", "\0 "),
        (0, "ADD 1 2 3", "\0"),
        (1, "", "GS"),
        (1, "GAP 1 2", "\0"),
        (2, "ADD 1", "0 "),
        (2, "ADD 1 2 3 4 5 6", "\0"),
        (2, "ADD 10 2\0", "\0"),
    ]:
        assert allowed(i, Tokens([42, 42, *map(ord, text)])) == sorted(map(ord, next_chars)), text


def test_frozen_contrasts(monkeypatch):
    cases = hold.cases()
    assert len(cases) == len({c["id"] for c in cases}) == 72
    rows = hold.inputs(cases)
    assert planner.p15_predict.validate(rows) == {c["id"] for c in cases}
    for c, r in zip(cases, rows, strict=True):
        assert set(r["documents"].values()) == {c["group"]}
        facts = plan.catalog(r)
        if not c["aliases"]:
            assert plan.prompt(r) is None or plan.execute(r, "SUB 1 2")["answer"] == plan.DENY
            continue
        # Exercise the executor with known operands, independent of model accuracy.
        indices = [str(i) for i, f in enumerate(facts, 1) if f["key"] in c["basis"]]
        if c["domain"] == "balance":
            indices.sort(key=lambda n: "已付" in facts[int(n) - 1]["context"])
        proposal = " ".join([plan.intent(r["question"])[0], *indices])
        result = plan.execute(r, proposal)
        assert result["answer"] == c["aliases"][0] + "".join(f"[{k}]" for k in c["basis"])
    monkeypatch.setattr(hold, "FROZEN", "f" * 64)
    with pytest.raises(ValueError, match="对照集"):
        hold.cases()


@pytest.mark.parametrize(
    "change",
    [
        {"input_digest": "bad"},
        {"proposals": {}},
        {"proposals": {"x": 1}},
        {"proposals": []},
        {"proposals": {"x": "STOP", "y": "STOP"}},
    ],
)
def test_invalid_manifest(change):
    rows = [row("金额1元。")]
    with pytest.raises(ValueError, match="计划清单"):
        planner.replay(rows, {**bundle(rows), **change})


def test_cli_replay(tmp_path, monkeypatch):
    rows = [row("违约金5元。", "货款10元。")]
    src, plans, out = [tmp_path / name for name in ["input.json", "plans.json", "out.json"]]
    src.write_text(json.dumps(rows), encoding="utf8")
    b = bundle(rows)
    plans.write_text(json.dumps(b), encoding="utf8")
    argv = ["planner", "--input", str(src), "--out", str(out), "--replay", str(plans)]
    monkeypatch.setattr(sys, "argv", argv)
    planner.main()
    assert json.loads(out.read_text(encoding="utf8")) == b
    with pytest.raises(SystemExit):
        planner.main()
    argv[4] = str(tmp_path / "second.json")
    b["results"]["x"]["answer"] = "999元"
    plans.write_text(json.dumps(b), encoding="utf8")
    with pytest.raises(ValueError, match="计算结果"):
        planner.main()
    argv.append("--constrained")
    with pytest.raises(SystemExit):
        planner.main()


def test_eval_routing_and_tamper(monkeypatch):
    case = next(c for c in hold.cases() if c["domain"] == "sum")
    real = {
        **case,
        "id": "real",
        "kind": "reasoning",
        "doc": "d",
        "hits": [("d", 0, len(v)) for v in case["evidence"].values()],
    }
    cases = [
        real,
        {**real, "id": "miss", "question": "签约主体是谁？"},
        {**real, "id": "extra", "kind": "fact"},
    ]
    monkeypatch.setattr(evaluation.p15_bench, "corpus", lambda _: {})
    monkeypatch.setattr(evaluation.p15_bench, "load_cases", lambda _: cases)
    monkeypatch.setattr(hold, "cases", lambda: [case])
    rows, groups = evaluation.datasets(None)
    assert [r["id"] for r in rows] == [case["id"], "real", "extra"]
    b = bundle(rows)
    summary = evaluation.score(rows, groups, b)
    assert summary["missed"] == ["miss"]
    assert summary["misrouted"] == ["extra"]
    assert summary["regression"]["outcomes"] == {"abstention": 1, "unrouted": 1}
    assert summary["bundle_digest"] == digest(b)
    b["results"]["real"]["answer"] = "999元"
    with pytest.raises(ValueError, match="原文复算不符"):
        evaluation.score(rows, groups, b)
    with pytest.raises(ValueError, match="缺少作答计划"):
        evaluation.score(rows[:1], groups, bundle(rows[:1]))


@pytest.mark.parametrize(
    "first,second", [("甲方", "乙方"), ("甲合同", "乙合同"), ("松石公司", "砚青公司")]
)
def test_require_each_named_scope(first, second):
    q = f"{first}与{second}违约金合计多少元？"
    for last, reason in [(first, "scope"), (second, "review_required")]:
        r = row(first + "违约金1元。", last + "违约金2元。", q=q)
        assert plan.execute(r, "ADD 1 2")["reason"] == reason
