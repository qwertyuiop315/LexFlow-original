"""Verify the shipped original-file pipeline against every frozen video score."""

import base64
import json
import statistics
from datetime import UTC, datetime

from benchmark_aigc_revision import OUT, ROOT, digest, metrics

from app.services.aigc_detector import AIGCDetector
from app.services.aigc_sampling import sample_original


def main():
    engine = AIGCDetector()
    selection = json.loads((OUT / "selection.json").read_text())
    assert engine.manifest["general"]["sha256"] == selection["model_sha256"]
    reference = {}
    for split in ["development", "validation", "holdout"]:
        report = json.loads((OUT / f"siglip-{split}-original.json").read_text())
        assert report["split_sha256"] == selection["split_sha256"]
        assert report["model_sha256"] == selection["model_sha256"]
        reference.update({r["id"]: r for r in report["results"]})
    split_file = OUT / "split.json"
    assert digest(split_file) == selection["split_sha256"]
    rows = json.loads(split_file.read_text())["rows"]
    results, max_deviation = [], 0.0
    for row in rows:
        path = ROOT / "frontend/public" / row["original"].lstrip("/")
        assert digest(path) == row["sha256"]
        sampled = sample_original(path.read_bytes(), 6)
        assert sampled["original_sha256"] == row["sha256"]
        outputs = [
            engine.score("general", base64.b64decode(f["jpeg"].split(",")[1]))
            for f in sampled["frames"]
        ]
        scores = [r["synthetic_score"] for r in outputs]
        assert len(scores) == len(reference[row["id"]]["scores"]) == 6
        deviation = max(
            abs(a - b) for a, b in zip(scores, reference[row["id"]]["scores"], strict=False)
        )
        assert deviation < 2e-6, (row["id"], deviation)
        max_deviation = max(max_deviation, deviation)
        result = {
            "id": row["id"],
            "label": row["label"],
            "family": row["family"],
            "split": row["split"],
            "median": statistics.median(scores),
            "scores": scores,
            "mean_ms": statistics.mean(r["processing_ms"] for r in outputs),
            "max_deviation": deviation,
        }
        results.append(result)
        print(json.dumps(result), flush=True)
    payload = {
        "created": datetime.now(UTC).isoformat(),
        "model": engine.manifest["general"],
        "split_sha256": digest(split_file),
        "decoder": "opencv-original-v1",
        "max_score_deviation": max_deviation,
        "all_primary_predictions_match": True,
        "metrics": metrics(results),
        "splits": {
            s: metrics([r for r in results if r["split"] == s])
            for s in ["development", "validation", "holdout"]
        },
        "results": results,
    }
    (OUT / "serving-parity.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    )
    print(json.dumps(payload["metrics"], indent=2), flush=True)


if __name__ == "__main__":
    main()
