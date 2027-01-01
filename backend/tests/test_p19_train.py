from argparse import Namespace

import pytest

from scripts import p19_data
from scripts import p19_train as trainer


def prepared(originals):
    ordered, quality = trainer.schedule(originals)
    controls = trainer.p14_feedback.demo_data()["rows"][:2]
    audit = {
        "synthetic": True,
        "holdouts": list(trainer.p14_feedback.PANEL_HOLDOUTS),
        "pool": {
            "submitted": len(ordered) + 2,
            "accepted": len(ordered),
            "deferred": [
                {"row_sha256": trainer.digest(r), "reason": why}
                for r, why in zip(controls, ("disputed", "hold"), strict=True)
            ],
        },
        "quality": quality,
        "lineage": [{"row_sha256": trainer.digest(r)} for r in ordered],
        "train": sum(r["split"] == "train" for r in ordered),
        "dev": sum(r["split"] == "dev" for r in ordered),
    }
    return audit, [{k: r[k] for k in trainer.ROW_FIELDS} for r in ordered]


def test_exact_order_and_full_signed_metadata():
    originals = p19_data.rows()
    audit, rows = prepared(originals)
    assert trainer.admitted(audit, rows, originals) == [r for r in originals if r["split"] == "dev"]
    for bad in (rows[::-1], rows[:-1], [{**rows[0], "chosen": "材料不足伪造"}, *rows[1:]]):
        with pytest.raises(ValueError):
            trainer.admitted(audit, bad, originals)
    for bad in (
        {"synthetic": False},
        {"holdouts": ["P18"]},
        {"pool": {}},
        {"quality": {}},
        {"lineage": []},
    ):
        with pytest.raises(ValueError):
            trainer.admitted({**audit, **bad}, rows, originals)
    originals[0]["authorization_id"] = "x"
    with pytest.raises(ValueError):
        trainer.admitted(audit, rows, originals)


def test_family_separation_enforced_against_recreated_batch():
    originals = p19_data.rows()
    train = next(r for r in originals if r["split"] == "train")
    dev = next(r for r in originals if r["split"] == "dev")
    dev["family_id"] = train["family_id"]
    with pytest.raises(ValueError, match="跨分区"):
        trainer.admitted(*prepared(originals), originals)


def test_unguided_answers_match_only_full_text_and_refs(monkeypatch):
    dev = [r for r in p19_data.rows() if r["split"] == "dev"]
    it = iter(dev)

    def generate(model, tok, case, guided):
        row = next(it)
        assert not guided and trainer.p12.prompt_for(case) == row["prompt"]
        return row["chosen"] + "。" if row["error_kind"] != "citation" else row["rejected"]

    monkeypatch.setattr(trainer.p12, "generate", generate)
    result = trainer.generation(None, None, dev)
    assert result["chosen"] + result["rejected"] == len(dev)
    assert result["by_kind"]["citation"]["chosen"] == 0 and result["rejected"] > 0
    assert all(r["prompt"] not in str(result) and r["chosen"] not in str(result) for r in dev)


def test_no_implicit_training():
    with pytest.raises(ValueError, match="确认"):
        trainer.run(Namespace(confirm_offline_training=False))


def test_changed_approval_stops_before_gradient(monkeypatch):
    torch = pytest.importorskip("torch")
    snapshots = iter([({"revision": 1}, [], [], []), ({"revision": 2}, [], [], [])])
    monkeypatch.setattr(trainer, "preflight", lambda args: next(snapshots))
    monkeypatch.setattr(trainer.p12, "base_digest", lambda *_: "hash")
    model = Namespace(config=Namespace(max_position_embeddings=1024))
    monkeypatch.setattr(
        trainer.p12, "load_base", lambda *_: (model, Namespace(model_max_length=1024))
    )
    monkeypatch.setattr(trainer.p12_train, "_encode_rows", lambda *_: ([], []))
    monkeypatch.setattr(trainer.p18_retention, "fit", lambda m, t, d, recheck: recheck())
    monkeypatch.setattr(torch, "manual_seed", lambda *_: None)
    monkeypatch.setattr(torch, "use_deterministic_algorithms", lambda *_: None)
    monkeypatch.setattr(torch, "set_num_threads", lambda *_: None)
    with pytest.raises(ValueError, match="发生变化"):
        trainer.run(Namespace(device="cpu", model="local"))
