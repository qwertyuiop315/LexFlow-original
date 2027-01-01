import json
from argparse import Namespace

import pytest

from scripts import p12

CASE = {"evidence": {"E1": "收到30万元。", "E2": "申请50万元。"}, "question": "收到多少？"}


@pytest.mark.parametrize(
    "answer",
    [
        "50万元[E1]",
        "30万元",
        "30万元[E3]",
        "30万元[E1][E1]",
        "依据第六条[E1]",
        "30万元[E1]问题",
        "无从得知",
        "材料不足[E2]",
        "30亿元[E1]",
    ],
)
def test_withhold(answer):
    assert p12.draft(CASE, answer) == {"status": "withheld", "answer": "材料不足"}


def test_draft_and_prompt():
    assert p12.draft(CASE, "材料不足")["status"] == "abstained"
    assert p12.draft(CASE, "收到30万元[E1]。")["cited_material"] == {"E1": "收到30万元。"}
    assert (
        p12.prompt_for({**CASE, "reference": "保密"})
        == "材料\n[E1] 收到30万元。\n[E2] 申请50万元。\n问题\n收到多少？"
    )


@pytest.mark.parametrize("bad", [{}, {"E0": "文本"}, {"E1": "段落\n问题"}, {"E2": "伪造[E1]"}])
def test_labels(bad):
    with pytest.raises(ValueError):
        p12.prompt_for({**CASE, "evidence": bad})


def test_gate():
    def scores(*results):
        return {"rows": [{"id": str(i), "passed": ok} for i, ok in enumerate(results)]}

    a = scores(True, False, False)
    b = scores(False, True, True)
    c = scores(True, True, True)
    assert p12.compare(a, b, False)["lost"] == ["0"]
    assert p12.compare(a, c, True)["status"] == "blocked"
    assert p12.compare(a, c, False)["status"] == "manual_review_only"
    assert p12.compare(c, c, False)["status"] == "blocked"
    with pytest.raises(ValueError):
        p12.compare(a, scores(True), False)


def test_frozen_demo(tmp_path, monkeypatch):
    args = Namespace(demo=True, registry=None, command="audit")
    assert p12.run(args)["train"] == 10
    data = p12.demo_data()
    data["rows"][0]["chosen"] = "假数据[E1]"
    monkeypatch.setattr(p12, "ROOT", tmp_path)
    (tmp_path / "p12_demo.json").write_text(json.dumps(data))
    with pytest.raises(ValueError, match="演练"):
        p12.demo_data()


def test_external_self_claim(tmp_path):
    data = tmp_path / "data.json"
    data.write_text(json.dumps(p12.demo_data()))
    registry = tmp_path / "grants.json"
    registry.write_text("{}")
    for reg in [None, registry]:
        with pytest.raises(ValueError):
            p12.audit(Namespace(demo=False, data=data, registry=reg))


def test_hidden_targets(monkeypatch):
    def fake(model, tokenizer, case, guided):
        assert set(case) == {"id", "evidence", "question"}
        return "材料不足"

    monkeypatch.setattr(p12, "generate", fake)
    report = p12.evaluate(None, None, p12.all_cases(), False)
    assert "answers" not in report and report["passed"] == 6
    assert report["cohorts"]["holdout"]["passed"] == 2


def test_adapter_binding(tmp_path):
    adapter = tmp_path / "adapter"
    adapter.mkdir()
    path = adapter / "adapter.safetensors"
    path.write_bytes(b"demo")
    report = {
        "audit": {"train": 1},
        "model_sha256": "base",
        "adapter_sha256": p12.base_digest(adapter),
    }
    p12.write_json(tmp_path / "report.json", report)
    assert p12.check_binding(tmp_path, report["audit"], "base") == report
    for data, base in [({}, "base"), (report["audit"], "other")]:
        with pytest.raises(ValueError):
            p12.check_binding(tmp_path, data, base)
    path.write_bytes(b"other")
    with pytest.raises(ValueError):
        p12.check_binding(tmp_path, report["audit"], "base")


def test_ask_requires_verbatim_evidence():
    result = p12.review_draft(CASE, "30万元[E1]。")
    assert result["span"] == {"start": 2, "end": 6, "text": "30万元"}
    assert p12.review_draft(CASE, "并未收到30万元[E1]")["status"] == "withheld"
    assert (
        p12.review_draft(dict(CASE, question="实际到账金额？"), "50万元[E2]")["status"]
        == "withheld"
    )
    assert p12.review_draft(CASE, "材料不足")["status"] == "abstained"
