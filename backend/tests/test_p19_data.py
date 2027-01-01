"""Check the synthetic P19 curriculum independently of generation and model output."""

import re
from argparse import Namespace
from collections import Counter, defaultdict

import pytest

from app.services import p16_pool as pool
from app.services.p12_governance import digest
from app.services.p14_governance import ERRORS, PIN, _shape
from scripts import p12_train, p14_feedback, p19_data


def test_balanced_partition_and_balance():
    rows = p19_data.rows()
    assert digest(rows) == "aaf82a5be1aa8b9fe419c1666af136df8fe93bf310fa0476fd6d4b527d94f833"
    prompts = set()
    seen = set()
    for split, n in [("train", 16), ("dev", 4)]:
        part = [r for r in rows if r["split"] == split]
        assert Counter(r["error_kind"] for r in part) == dict.fromkeys(ERRORS, n)
        for field in ("source_id", "family_id", "authorization_id"):
            counts = Counter(r[field] for r in part)
            assert len(counts) == n and set(counts.values()) == {5}
            assert seen.isdisjoint(counts)
            seen.update(counts)
        assert sum(r["chosen"] == "材料不足" for r in part) == n // 2
        assert sum(r["rejected"] == "材料不足" for r in part) == n // 2
        for row in part:
            assert row["cross_case_training"] is True
            key = _shape(row["prompt"])
            assert key not in prompts
            prompts.add(key)
        facts = {_shape(s) for r in part for s in r["prompt"].splitlines()[1:-2]}
        assert seen.isdisjoint(facts)
        seen.update(facts)


def _parts(r):
    facts = {line[:4]: line[5:-1] for line in r["prompt"].splitlines()[1:-2]}

    def answer(key):
        text = r[key]
        return text.split("[")[0], [facts[k] for k in re.findall(r"\[E\d+\]", text)]

    return facts, answer("chosen"), answer("rejected")


def test_grounding_and_counterexamples():
    for row in p19_data.rows():
        p12_train.validate_prompt_pair(row)
        assert pool._quality(row) is None
        facts, (good, refs), (bad, wrong) = _parts(row)
        assert len(facts) == 3
        if row["error_kind"] == "sequence":
            dated = []
            for fact in refs:
                match = re.fullmatch(r"(\d+)月(\d+)日(.+)", fact)
                dated.append((int(match[1]), int(match[2]), match[3]))
            first, last = sorted(dated)
            assert first[:2] < last[:2] and refs == wrong
            x, y = first[2], last[2]
            assert good in {f"先{x}，后{y}", f"{x}早于{y}", f"{y}在{x}之后", f"{x}发生在{y}之前"}
            assert bad == good.replace(x, "_").replace(y, x).replace("_", y)
        elif good == "材料不足":
            assert not refs and bad not in facts.values()
            assert bad in row["prompt"].splitlines()[-1]
        else:
            assert refs == [good]
            if row["error_kind"] == "citation":
                assert bad == good and wrong != refs and good not in wrong
            elif row["error_kind"] == "fact":
                assert bad not in facts.values()
                assert re.findall(r"\d+元", bad)[0] in " ".join(set(facts.values()) - set(refs))
            elif row["error_kind"] == "role":
                assert Counter(good) == Counter(bad) and good != bad and bad not in facts.values()
            else:
                assert bad == "材料不足"


def test_question_styles_do_not_force_refusal():
    labels = defaultdict(set)
    for row in p19_data.rows():
        if row["error_kind"] == "abstention":
            question = row["prompt"].splitlines()[-1]
            style = next(k for k in ("足以确认", "能否认定", "能断定", "能否证明") if k in question)
            labels[style].add(row["chosen"] == "材料不足")
    assert len(labels) == 4
    assert all(v == {True, False} for v in labels.values())


def test_panel_uses_only_builtin_balanced(tmp_path, monkeypatch):
    args = Namespace(batch=tmp_path / "test", corpus=tmp_path, p15_corpus=tmp_path, command="train")
    monkeypatch.setattr(
        p14_feedback,
        "frozen_cases",
        lambda _: [
            {"id": "earlier", "question": "公园何时开放？", "evidence": {"E1": "今日闭园。"}}
        ],
    )
    info = p19_data.demo(args)
    monkeypatch.setenv(PIN, info["trust_sha256"])
    monkeypatch.setenv(pool.PIN, info["panel_sha256"])
    audit, rows, _ = p14_feedback.preflight(args)
    assert audit["synthetic"] is True
    assert audit["pool"]["counts"] == {"disputed": 1, "hold": 1}
    assert audit["train"] == 80 and audit["dev"] == 20
    assert audit["sources"] == audit["families"] == 20
    assert {r["id"] for r in rows} == {r["id"] for r in p19_data.rows()}
    assert audit["holdouts"] == list(p14_feedback.PANEL_HOLDOUTS)
    path = args.batch / "feedback.json"
    path.write_text(path.read_text("utf8").replace("插图底稿", "插图原图"), "utf8")
    with pytest.raises(ValueError):
        p14_feedback.preflight(args)
