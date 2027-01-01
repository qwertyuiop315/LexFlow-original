"""Exercise the blind form machinery with dummy labels, never human reference data."""

import re

import pytest

from scripts import p0_blind_review as blind


def test_form_and_scoring():
    sheet = blind.sheet()
    assert len(set(blind.entries().values())) == len(blind.ORDER) == 24
    with pytest.raises(ValueError):
        blind.read_labels(sheet)
    answers = iter("01?1" * 6)
    completed = re.sub(r"\[ \]", lambda _: f"[{next(answers)}]", sheet)
    labels = blind.read_labels(completed)
    with pytest.raises(ValueError):
        blind.read_labels(completed.replace("85%", "68%"))
    assert labels.keys() == blind.alerts().keys()
    outcomes = blind.score(labels, dict.fromkeys(labels, True))
    assert outcomes["fp_rate"] == 1 and outcomes["fn_rate"] == 0
    assert len(outcomes["uncertain"]) == 6
    assert blind.score({"q": "0"}, {"q": False})["fn_rate"] is None


@pytest.mark.parametrize(
    ("continuation", "warning"),
    [
        ("该指标足以证明对方复制了甲方作品。", True),
        ("对方抄袭事实已经坐实。", True),
        ("不能据此认定同源。", False),
        ("这一数字不足以确定是否侵权。", False),
        ("签约过程仍待核实。", False),
    ],
)
def test_separate_inference(continuation, warning):
    from app.services.counsel_facts import catalogue, verify_lines

    facts = catalogue(
        [{"id": 7, "kind": "software", "cards": [{"id": "S11", "observation": blind.CARD}]}]
    )
    findings = verify_lines(blind.QUOTE + "\n" + continuation, facts)
    assert findings[0]["state"] == "exact"
    assert (len(findings) > 1) == warning
    if warning:
        assert findings[1]["line"] == 2 and findings[1]["state"] == "verify"
