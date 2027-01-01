import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.services.p20_learning import instructions, public_view, update
from scripts import p20_lora


def pair(name="合同", split="train", reverse=False):
    a = f"核对{name}，补充说明。"
    b = f"一、核对{name}。\n二、补充说明。"
    return {
        "action": "add",
        "before": b if reverse else a,
        "after": a if reverse else b,
        "split": split,
        "authorized": True,
        "redacted": True,
    }


def trained(reverse=False):
    state = {}
    for p in [pair(), pair("账单"), pair("图纸", "dev", reverse)]:
        state = update(state, p)
    return update(state, {"action": "train"})


def test_explicit_preference_lifecycle():
    s = trained()
    assert instructions(s) == ""
    assert public_view(s)["versions"][0]["wins"] == 1
    a = update(s, {"action": "activate", "id": 1})
    assert "按序号" in instructions(a)
    assert "展开表述" not in instructions(a)
    assert instructions(s) == ""
    assert "核对" not in json.dumps(a, ensure_ascii=False)
    assert not set(public_view(a)["samples"][0]) - {"id", "split", "at"}
    with pytest.raises(HTTPException):
        update(a, {"action": "train"})
    b = update(update(a, pair("档案")), {"action": "train"})
    c = update(b, {"action": "activate", "id": 2})
    assert update(c, {"action": "activate", "id": 1})["active"] == 1
    assert not instructions(update(c, {"action": "disable"}))
    assert not instructions(update(c, {"action": "delete", "id": 2}))
    d = update(c, {"action": "revoke", "id": c["samples"][-1]["id"]})
    assert not instructions(d) and len(d["versions"]) == 1
    assert not update(d, {"action": "revoke", "id": d["samples"][0]["id"]})["versions"]


def test_holdout_is_independent_and_rechecked_on_change():
    s = trained(True)
    assert s["versions"][0]["weights"] == trained()["versions"][0]["weights"]
    with pytest.raises(HTTPException):
        update(s, {"action": "activate", "id": 1})
    a = update(trained(), {"action": "activate", "id": 1})
    assert not instructions(update(a, pair("文书", "dev", True)))
    assert not instructions(update(a, {"action": "revoke", "id": a["samples"][-1]["id"]}))
    with pytest.raises(HTTPException):
        update(a, pair("合同", "dev", True))


@pytest.mark.parametrize(
    "patch",
    [
        {"authorized": 1},
        {"redacted": False},
        {"split": "other"},
        {"after": "联系 13800138000"},
        {"before": ""},
        {"before": "x" * 8193},
        {"after": pair()["before"]},
        {"action": "train"},
        {"action": "activate", "id": True},
    ],
)
def test_rejects_invalid_samples_and_training(patch):
    with pytest.raises(HTTPException):
        update({}, {**pair(), **patch})


def test_only_signed_panel_can_reach_lora(tmp_path, monkeypatch):
    args = SimpleNamespace(batch=tmp_path, command="audit")
    with pytest.raises(ValueError, match="双人"):
        p20_lora.run(args)
    (tmp_path / "panel.json").write_text("{}")
    with pytest.raises((ValueError, OSError)):
        p20_lora.run(
            SimpleNamespace(batch=tmp_path, command="audit", corpus=tmp_path, p15_corpus=tmp_path)
        )
    record = {
        "synthetic": False,
        "pool": {"present": True},
        "quality": {"policy": p20_lora.POLICY},
        "holdouts": list(p20_lora.p14_feedback.PANEL_HOLDOUTS),
        "train": 4,
        "dev": 2,
    }
    monkeypatch.setattr(p20_lora.p14_feedback, "preflight", lambda _: (record, [], []))
    assert p20_lora.run(args) == record
    for key in list(record):
        old = record.pop(key)
        with pytest.raises(ValueError):
            p20_lora.run(args)
        record[key] = old
    record["synthetic"] = True
    with pytest.raises(ValueError):
        p20_lora.run(args)
    args.command = "train"
    args.confirm_offline_training = False
    with pytest.raises(ValueError, match="确认"):
        p20_lora.run(args)
    args.confirm_offline_training = True
    args.corpus = args.p15_corpus = args.model = tmp_path
    args.out = tmp_path / "result"
    with pytest.raises(ValueError, match="独立"):
        p20_lora.run(args)


def test_reject_even_signed_demo_pool(tmp_path, monkeypatch):
    from app.services import p16_pool as pool
    from scripts import p16_pool as tool

    args = SimpleNamespace(
        batch=tmp_path / "demo", corpus=tmp_path, p15_corpus=tmp_path, command="demo"
    )
    feedback = p20_lora.p14_feedback
    monkeypatch.setattr(
        feedback,
        "frozen_cases",
        lambda _: [
            {"id": "sample", "question": "哪日布展？", "evidence": {"E1": "在展馆内布展。"}}
        ],
    )
    info = tool.run(args)
    monkeypatch.setenv(pool.PIN, info["panel_sha256"])
    monkeypatch.setenv(feedback.gov.PIN, info["trust_sha256"])
    args.command = "audit"
    assert feedback.preflight(args)[0]["synthetic"] is True
    with pytest.raises(ValueError, match="真实数据标记"):
        p20_lora.run(args)
    (args.batch / "legal.json").write_text("{}")
    with pytest.raises(ValueError, match="签"):
        p20_lora.run(args)
