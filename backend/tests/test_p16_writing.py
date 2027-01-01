"""Synthetic positive controls and one-change counterexamples, never used in prompts."""

import json
from collections import Counter

import pytest

from scripts import p16_writing as bench
from scripts import p16_writing_model as model


def control(row):
    gold = row["rubric"]
    ev = row["evidence"]
    a, b, c, d, e = row["sections"]
    left, right = gold["analysis_terms"]
    lines = [ev[k] + f"[{k}]。" for k in gold["refs"]]
    law = ev["L1"] + "[L1]。" if "L1" in ev else "未提供法律依据，待核。"
    analysis = f"需核实{left}与{right}之间的关系，区分双方主张与实际情况以明确争点与举证方向。"
    return "\n".join(
        [
            row["title"],
            a,
            lines[0],
            b,
            *lines[1:],
            c,
            analysis,
            d,
            law,
            e,
            "建议补充" + gold["missing"] + "。",
        ]
    )


def packet():
    drafts = {r["id"]: control(r) for r in bench.cases()}
    return {
        "input_sha256": model.INPUT_DIGEST,
        "prompts_sha256": bench.digest([model.prompt(r) for r in bench.questions()]),
        "model_sha256": "a" * 64,
        "torch": "synthetic",
        "transformers": "test",
        "batch": 2,
        "limit": 512,
        "truncated": [],
        "drafts": drafts,
        "drafts_sha256": bench.digest(drafts),
    }


def test_frozen_inputs_and_independent_cases():
    tasks = bench.cases()
    assert len(tasks) == len({r["id"] for r in tasks}) == 12
    assert Counter(r["title"] for r in tasks) == {
        "民事起诉状": 3,
        "代理词": 3,
        "民事答辩状": 3,
        "法律意见书": 3,
    }
    assert sum("L1" in r["evidence"] for r in tasks) == 6
    assert len({v for r in tasks for k, v in r["evidence"].items() if k.startswith("E")}) == 60
    for r in bench.questions():
        assert set(r) == {"id", "title", "focus", "evidence", "sections"}
        assert "rubric" not in str(model.prompt(r))
    with pytest.raises(ValueError):
        model.validate(tasks)
    with pytest.raises(ValueError):
        model.validate(bench.questions()[::-1])


def test_score_control_and_no_draft_leak():
    result = bench.score(packet())
    assert (
        result["passed"] == 12 and result["verified_links"] == 48 and result["verified_facts"] == 48
    )
    assert all(v["passed"] == 3 for v in result["by_title"].values())
    assert result["by_legal_material"]["absent"]["passed"] == 6
    assert "drafts" not in result["run"] and "云溪社" not in str(result)
    assert not result["human_reviewed"] and result["synthetic"]


@pytest.mark.parametrize(
    "before,after,failed",
    [
        ("38000元", "83000元", "facts"),
        ("主张另获", "确认另获", "facts"),
        ("青麦社", "云溪社", "facts"),
        ("[E5]", "[E6]", "citations"),
        ("[E5]", "", "citations"),
        ("[E5]", "[E4][E5]", "citations"),
        ("纸质与网络", "仓储与运输", "analysis"),
        ("争议分析", "案情简述", "structure"),
        ("争议分析", "争议分析\n争议分析", "structure"),
        ("建议补充授权书", "建议补充回单", "missing"),
        ("[L1]", "[L2]", "law"),
        ("第3、10", "第7、10", "law"),
        ("与实际情况", "与法院判决", "risk_clear"),
        ("与实际情况", "与民法典", "risk_clear"),
        ("与实际情况", "与玉羽公司", "risk_clear"),
        ("与实际情况", "与五万元", "risk_clear"),
        ("与实际情况", "与3万元", "risk_clear"),
        ("与实际情况", "与必然构成侵权", "risk_clear"),
        ("民事起诉状", "法律意见书", "structure"),
    ],
)
def test_single_mutation(before, after, failed):
    row = bench.cases()[0]
    text = control(row)
    assert before in text
    r = bench.grade(row, text.replace(before, after, 1))
    assert not r["passed"] and not r["checks"][failed]


def test_no_law_supplied():
    row = bench.cases()[1]
    text = control(row).replace("未提供法律依据，待核。", "目录摘要《民法典》第五条[L1]。")
    r = bench.grade(row, text)
    assert not r["passed"] and "missing_or_unverified_law" in r["flags"]


def test_distractor_and_duplicate():
    row = bench.cases()[0]
    lines = control(row).splitlines()
    for replacement in (lines[4], row["evidence"]["E2"] + "[E2]。"):
        lines[5] = replacement
        r = bench.grade(row, "\n".join(lines))
        assert r["checks"]["structure"] and not r["passed"]
        assert not r["checks"]["facts"] and not r["checks"]["citations"]
        assert r["verified_facts"] == 3


def test_no_silent_truncation_or_empty_credit():
    data = packet()
    data["truncated"] = ["W01"]
    assert bench.score(data)["passed"] == 11
    assert not bench.grade(bench.cases()[0], "")["passed"]
    assert not bench.grade(bench.cases()[0], control(bench.cases()[0]) + "\n法院认定事实成立。")[
        "passed"
    ]


@pytest.mark.parametrize(
    "update",
    [
        {"model_sha256": "x"},
        {"input_sha256": "a" * 64},
        {"prompts_sha256": "b" * 64},
        {"drafts_sha256": "1" * 64},
        {"truncated": ["W01", "W01"]},
        {"truncated": ["BAD"]},
        {"batch": True},
        {"limit": 32},
        {"extra": True},
        {"drafts": {}},
    ],
)
def test_packet(update):
    with pytest.raises(ValueError):
        bench.score({**packet(), **update})


def test_frozen_manifest(tmp_path, monkeypatch):
    file = tmp_path / "manifest.json"
    file.write_text("[]", encoding="utf8")
    monkeypatch.setattr(bench, "GOLD", file)
    with pytest.raises(ValueError, match="冻结"):
        bench.cases()


def test_cli(tmp_path, monkeypatch):
    q = tmp_path / "tasks.json"
    a = tmp_path / "answers.json"
    r = tmp_path / "report.json"
    monkeypatch.setattr("sys.argv", ["benchmark", "--questions", "--out", str(q)])
    bench.main()
    assert json.loads(q.read_bytes()) == bench.questions()
    with pytest.raises(FileExistsError):
        bench.main()
    a.write_text(json.dumps(packet()), "utf8")
    monkeypatch.setattr("sys.argv", ["benchmark", "--answers", str(a), "--out", str(r)])
    bench.main()
    assert json.loads(r.read_bytes())["passed"] == 12
    a.write_text('{"drafts":{},"drafts":{}}', "utf8")
    with pytest.raises(ValueError):
        bench.main()
