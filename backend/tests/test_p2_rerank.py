"""Boundaries and optional local integration for the semantic reranker."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from app.services.repository_index import rerank

SOURCE = b"def add(x,y):\n    return x+y"
SUB = b"def subtract(x,y):\n    return x-y"


@pytest.mark.parametrize("bad", [[], [SOURCE] * 11, [b""], [b" \n"], [b"\xff"]])
def test_invalid_candidate_set_never_starts_model(monkeypatch, bad):
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("launched model"))
    with pytest.raises(ValueError):
        rerank.rank(SOURCE, bad)


def test_input_normalization_limits_and_no_unrelated_env(monkeypatch):
    monkeypatch.setenv("LEXFLOW_TEST_CONTEXT", "private")
    normalized = SOURCE.replace(b"\n", b"\r\n")

    def local(args, **kwargs):
        assert "-I" in args and "-B" in args and kwargs["timeout"] > 0
        assert "LEXFLOW_TEST_CONTEXT" not in kwargs["env"]
        assert "private" not in str(kwargs["input"])
        chunks = json.loads(kwargs["input"])
        assert chunks[0] == [SOURCE.decode(), False] == chunks[1]
        assert chunks[2] == ["x" * 16384, True]
        assert len(chunks) == 3
        data = {"model": "test", "revision": "test", "scores": [1.0, 0.4], "truncated": 1}
        return subprocess.CompletedProcess(args, 0, json.dumps(data).encode())

    monkeypatch.setattr(subprocess, "run", local)
    row = rerank.rank(b"\xef\xbb\xbf" + normalized, [SOURCE, b"x" * 200_000])
    assert row["scores"] == [1.0, 0.4] and row["truncated"] == 1


def test_invalid_local_model_fails_before_encoding(tmp_path, monkeypatch):
    # Never download weights. An existing file with the wrong digest also fails.
    monkeypatch.setenv("LEXFLOW_CODE_MODEL", str(tmp_path))
    (tmp_path / "model_quantized.onnx").write_bytes(b"not a model")
    with pytest.raises(ValueError, match="本地代码模型不可用"):
        rerank.rank(SOURCE, [SUB])


def test_timeout_preserves_existing_order(monkeypatch):
    def timeout(args, **kwargs):
        raise subprocess.TimeoutExpired(args, 45)

    monkeypatch.setattr(subprocess, "run", timeout)
    rows = [SUB, SOURCE]
    with pytest.raises(ValueError, match="超时"):
        rerank.rank(SOURCE, rows)
    assert rows == [SUB, SOURCE]


@pytest.mark.parametrize("scores", [[1, 2], [2], [float("nan")], []])
def test_invalid_child_scores_rejected(monkeypatch, scores):
    def invalid(args, **kwargs):
        return subprocess.CompletedProcess(args, 0, json.dumps({"scores": scores}).encode())

    monkeypatch.setattr(subprocess, "run", invalid)
    with pytest.raises(ValueError, match="本地代码模型不可用"):
        rerank.rank(SOURCE, [SOURCE])


def test_cpu_rerank_preserves_duplicate_positions_and_counts_truncation():
    models = Path(
        os.environ.get(
            "LEXFLOW_CODE_MODEL",
            Path(__file__).resolve().parents[2] / ".local-tools/software-model",
        )
    )
    if not all((models / name).is_file() for name in ("model_quantized.onnx", "tokenizer.json")):
        pytest.skip("Optional local semantic weights are not installed")
    for lib in ("numpy", "onnxruntime", "tokenizers"):
        pytest.importorskip(lib)
    candidates = [SUB, SOURCE, b"result += x + 1\n" * 200, SOURCE]
    result = rerank.rank(SOURCE, candidates)
    assert len(result["scores"]) == 4
    assert result["scores"][1] == result["scores"][3] == 1.0
    assert result["scores"][0] < result["scores"][1]
    assert result["truncated"] == 1
    assert result["model"] == "jinaai/jina-embeddings-v2-base-code"
    assert result["revision"] == "516f4baf13dec4ddddda8631e019b5737c8bc250"
