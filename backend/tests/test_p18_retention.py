"""Synthetic-only tests. The small gradient test needs the optional CPU trainer."""

from argparse import Namespace

import pytest

from scripts import p18_retention as experiment


def test_replay_prioritizes_regression_and_respects_budget():
    base = [(1, 1), (-10, -10), (-5, -1), (1, 1), (2, 2)]
    assert experiment.hard_replay(base, base) == [1, 2]
    assert experiment.hard_replay(base, [(0, 1), *base[1:]]) == [0, 1]
    assert experiment.hard_replay(base, [(1, 1)] * len(base)) == []
    with pytest.raises(ValueError):
        experiment.hard_replay(base, base[:-1])


def test_dev_wins_cannot_mask_single_regression():
    base = [(2, 0.3), (-4, 0.1), (-1, -1)]
    better = [(3, 0.4), (1, 0.1), (2, 2)]
    rank = experiment.dev_rank(base, base)
    assert experiment.dev_rank(base, better) > rank
    for loss in [(0, 2), (8, 0)]:
        assert experiment.dev_rank(base, [loss, *better[1:]]) < rank


def test_nonfinite_or_empty_margins_refused():
    pairs = [([], [1, 2], [3])]
    assert experiment.margins(pairs, [(-3, -2)]) == [(-1, 0.5)]
    with pytest.raises(ValueError):
        experiment.margins(pairs, [(float("nan"), 0)])
    with pytest.raises(ValueError):
        experiment.margins([], [])


def test_holdout_regression_cannot_be_offset_by_initial_gains():
    def report(wins):
        rows = [{"id": i, "passed": i in wins} for i in range(4)]
        return {
            "rows": rows,
            "cohorts": {"initial": {"rows": rows[:2]}, "holdout": {"rows": rows[2:]}},
        }

    review = experiment.gate({"dev_improved": False}, report([2]), report([0, 1, 3]))
    assert review["holdout"] == {"lost": [2], "gained": [3]}
    assert {"synthetic", "dev_not_improved", "holdout_regression", "regression"} <= set(
        review["reasons"]
    )
    assert review["status"] == "blocked"
    good = experiment.gate({"dev_improved": True}, report([2]), report(range(4)))
    assert good["reasons"] == ["synthetic"]
    assert good["status"] == "blocked"


@pytest.mark.parametrize(
    "demo,version,confirm", [(False, "P18", True), (True, "P17", True), (True, "P18", False)]
)
def test_refuse_external_or_stale_or_unconfirmed_batches_before_loading(
    monkeypatch, demo, version, confirm
):
    audit = {
        "synthetic": demo,
        "holdouts": [*experiment.p14_feedback.PANEL_HOLDOUTS[:-1], version],
        "quality": {"policy": experiment.POLICY},
    }
    monkeypatch.setattr(experiment.p14_feedback, "preflight", lambda args: (audit, [], []))
    with pytest.raises(ValueError, match="P18"):
        experiment.run(Namespace(confirm_offline_training=confirm))


def test_anchor_penalties_and_gradient():
    torch = pytest.importorskip("torch")
    ref = torch.tensor([-2.0, -3.0])
    values = torch.tensor([-4.0, -3.0], requires_grad=True)
    loss = experiment.objective(values, ref, 2)
    dpo = torch.nn.functional.softplus(torch.tensor(0.2))
    assert loss.item() == pytest.approx(dpo.item() + 0.5 + 1 + 0.04)
    loss.backward()
    assert values.grad[0] < 0 < values.grad[1]


def test_fit_dev_never_backpropagates_and_restore_is_exact(monkeypatch):
    torch = pytest.importorskip("torch")
    param = torch.nn.Parameter(torch.zeros(()))
    train = [("training", [1], [2])]
    dev = [("validation", [3], [4])]
    calls = []

    def logp(model, pair):
        if torch.is_grad_enabled():
            calls.append(pair[0])
        # Development degrades after the first update while training continues to improve.
        score = param - 1 if pair[0] == "training" else -abs(param - 2 * experiment.LR)
        return torch.stack([score, param * 0])

    monkeypatch.setattr(experiment.p12_train, "_install", lambda model: {"param": param})
    monkeypatch.setattr(experiment.p12_train, "_pair_logp", logp)
    checks = []
    summary, activate = experiment.fit(None, train, dev, lambda: checks.append(1))
    assert summary["candidate_epoch"] == 1
    assert calls == ["training"] * 6 and len(checks) == 3
    assert param.item() == 0
    activate()
    assert param.item() == pytest.approx(2 * experiment.LR, rel=0.001)


def test_forged_synthetic_flag_cannot_enable_training(monkeypatch):
    audit = {
        "synthetic": True,
        "holdouts": list(experiment.p14_feedback.PANEL_HOLDOUTS),
        "quality": {"policy": experiment.POLICY},
    }
    monkeypatch.setattr(
        experiment.p14_feedback, "preflight", lambda args: (audit, [{"prompt": "伪造演练"}], [])
    )
    with pytest.raises(ValueError, match="内置虚构"):
        experiment.run(Namespace(confirm_offline_training=True))
