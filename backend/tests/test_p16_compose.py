import pytest

from app.services.p12_governance import digest
from scripts import p16_compose as comp
from scripts import p16_writing as bench
from scripts.p16_writing_review import render


def example():
    rows = bench.questions()
    choices = {
        r["id"]: "E2\n需核实发行合同与网络许可的范围是否一致，避免将纸质发行与网络传播混同。"
        for r in rows
    }
    return comp.assemble(
        rows,
        {
            "drafts": choices,
            "drafts_sha256": digest(choices),
            "input_sha256": digest(rows),
            "prompts_sha256": digest([comp.prompt(r) for r in rows]),
            "model_sha256": "a" * 64,
            "batch": 3,
            "limit": 512,
            "truncated": [],
            "torch": "test",
            "transformers": "test",
        },
    )


def test_replay_and_distinct_protocol():
    p = example()
    report = bench.score(p)
    assert report["run"]["method"] == "compose-v1"
    assert report["run"]["selections_sha256"] != report["run"]["drafts_sha256"]
    assert "原文编排实验" in render(p)
    with pytest.raises(ValueError):
        bench.score(p["record"])
    p["drafts"][next(iter(p["drafts"]))] += "额外结论"
    p["drafts_sha256"] = digest(p["drafts"])
    with pytest.raises(ValueError):
        bench.score(p)


def test_source_and_abstain():
    row = bench.questions()[0]
    sel = "E2\n需核实许可。"
    assert row["evidence"]["E5"] + "[E5]。" in comp.compose(row, sel)
    for v in [
        sel + "说明",
        sel.replace("E2", "E5"),
        sel.replace("E2", "E3"),
        sel.replace("许可", "许可9万元"),
    ]:
        assert comp.compose(row, v) == ""


def test_neutral_protocol_cannot_relabel_control():
    packet = example()
    packet["method"] = "compose-v2"
    with pytest.raises(ValueError):
        bench.score(packet)
    rows = bench.questions()
    rec = packet["record"]
    rec["prompts_sha256"] = digest([comp.neutral_prompt(r) for r in rows])
    assert bench.score(packet)["run"]["method"] == "compose-v2"
    assert "如E3" not in comp.neutral_prompt(rows[0])[1]["content"]
