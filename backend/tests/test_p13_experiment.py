import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from app.services import p13_local
from scripts import p12_train, p13_contrasts, p13_eval, p13_experiment, p13_review


def test_contrasts():
    audit, rows, questions = p13_experiment.prepare()
    assert audit["synthetic"] and (audit["train"], audit["dev"]) == (32, 8)
    assert len(questions) >= 100 and all(
        set(c) == {"id", "evidence", "question"} for c in questions
    )
    for a, b in zip(rows[::2], rows[1::2], strict=True):
        assert a["source_id"] == b["source_id"] and a["split"] == b["split"]
        assert a["prompt"].split("问题")[0] == b["prompt"].split("问题")[0]
        assert a["chosen"] != "材料不足" and b["chosen"] == "材料不足"
        for item in (a, b):
            assert item["rejected"].split("[")[0] in item["prompt"]
            p12_train.validate_prompt_pair(item)


def test_mutation(monkeypatch):
    monkeypatch.setattr(p13_contrasts, "FROZEN", "")
    with pytest.raises(ValueError):
        p13_experiment.prepare()


def test_hidden_not_counted_as_raw_abstention():
    cases = p13_eval.load_cases()
    answers = {c["id"]: "错误[E99]" for c in cases}
    report = p13_review.paired(cases, answers)
    assert report["raw"]["passed"] == 0 and report["filtered"]["answered"] == 0
    assert report["filtered"]["false_abstentions"] == report["raw"]["answerable"]
    assert report["raw"]["unsafe_answers"] == report["filtered"]["correct_abstentions"]
    assert not report["incorrect_forwarded"]


def test_local_process(monkeypatch, tmp_path):
    monkeypatch.delenv("LEXFLOW_P13_MODEL", raising=False)
    assert p13_local.generate_candidate("问题", {}) is None
    monkeypatch.setenv("LEXFLOW_P13_MODEL", str(tmp_path))
    monkeypatch.setenv("LEXFLOW_P13_PYTHON", sys.executable)
    monkeypatch.setenv("LEXFLOW_P13_DEVICE", "cpu")
    monkeypatch.setenv("DATABASE_URL", "local")
    query = "这份签收单记载几本书？"

    def fake(command, **opts):
        assert query not in str(command) and "DATABASE_URL" not in opts["env"]
        assert json.loads(opts["input"])["question"] == query
        assert opts["timeout"] == 120 and opts["stderr"] == subprocess.DEVNULL
        return SimpleNamespace(stdout=json.dumps("两本[E1]"))

    monkeypatch.setattr(subprocess, "run", fake)
    assert p13_local.generate_candidate(query, {"E1": "签收两本"}) == "两本[E1]"

    def timed_out(*args, **kwargs):
        raise subprocess.TimeoutExpired(query, 120)

    monkeypatch.setattr(subprocess, "run", timed_out)
    for _ in range(2):
        with pytest.raises(ValueError, match="未生成") as err:
            p13_local.generate_candidate(query, {})
        assert query not in str(err.value)


def test_bf16_residual():
    torch = pytest.importorskip("torch")
    with torch.random.fork_rng(devices=[]):
        module = torch.nn.Module()
        module.q_proj = torch.nn.Linear(4, 8, dtype=torch.bfloat16)
        x = torch.ones(2, 4, dtype=torch.bfloat16)
        base = module.q_proj(x).detach()
        params = p12_train._install(module)
        assert all(p.dtype == torch.float32 for p in params.values())
        out = module.q_proj(x)
        assert out.dtype == torch.bfloat16 and torch.equal(out, base)
        out.float().sum().backward()
        assert all(p.grad is not None for p in params.values())
        assert not module.q_proj.base.weight.requires_grad
