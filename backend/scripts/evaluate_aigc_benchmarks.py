"""Evaluate every imported sample. Labels are consumed only after pixel inference."""

import argparse
import hashlib
import json
import statistics
from pathlib import Path

import cv2

from app.services.aigc_detector import detector

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--include-frontier", action="store_true")
    args = parser.parse_args()
    rows = json.loads((ROOT / "frontend/lib/aigc-benchmarks.json").read_text())
    if args.include_frontier:
        rows += json.loads((ROOT / "frontend/lib/aigc-frontier.json").read_text())
    engine = detector()
    results = []
    for row in rows:
        source = ROOT / "frontend/public" / row["original"].lstrip("/")
        assert hashlib.sha256(source.read_bytes()).hexdigest() == row["sha256"]
        engine.prepare(row["engine"])
        scored = []
        if row["kind"] == "image":
            scored.append(engine.score(row["engine"], source.read_bytes()))
        else:
            cap = cv2.VideoCapture(str(source))
            count = 0
            while cap.grab():
                count += 1
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            indices = {min(count - 1, int((i + 0.5) * count / 6)) for i in range(6)}
            try:
                for index in range(count):
                    ok, frame = cap.read()
                    if not ok:
                        raise RuntimeError(f"Failed frame: {row['id']}/{index}")
                    if index not in indices:
                        continue
                    ratio = min(1, 1280 / max(frame.shape[:2]))
                    frame = cv2.resize(
                        frame,
                        (
                            max(32, int(frame.shape[1] * ratio)),
                            max(32, int(frame.shape[0] * ratio)),
                        ),
                    )
                    data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()
                    scored.append(engine.score(row["engine"], data))
            finally:
                cap.release()
        median = statistics.median(s["synthetic_score"] for s in scored)
        band = "high" if median >= 0.8 else "low" if median <= 0.2 else "uncertain"
        results.append(
            {
                "id": row["id"],
                "label": row["label"],
                "engine": row["engine"],
                "median": median,
                "band": band,
                "frames": len(scored),
                "mean_ms": statistics.mean(s["processing_ms"] for s in scored),
            }
        )
        print(json.dumps(results[-1]), flush=True)
    report = {
        "samples": len(results),
        "results": results,
        "models": engine.status(),
        "note": "Small public demo set, not independent validation; no accuracy guarantee.",
    }
    for model in ["general", "face"]:
        subset = [r for r in results if r["engine"] == model]
        report[model] = {
            "count": len(subset),
            "correct_at_0_5": sum((r["median"] >= 0.5) == (r["label"] == "fake") for r in subset),
            "agreement_at_0_5": sum((r["median"] >= 0.5) == (r["label"] == "fake") for r in subset)
            / len(subset),
            "high": sum(r["band"] == "high" for r in subset),
            "low": sum(r["band"] == "low" for r in subset),
            "uncertain": sum(r["band"] == "uncertain" for r in subset),
            "real_count": sum(r["label"] == "real" for r in subset),
        }
    out = ROOT / ("artifacts/aigc-expansion" if args.include_frontier else "artifacts/aigc")
    out.mkdir(parents=True, exist_ok=True)
    (out / "benchmark.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    if not args.include_frontier:
        (ROOT / "frontend/lib/aigc-evaluation.json").write_text(
            json.dumps(
                {
                    "scope": "41 份公开演示样本，非独立测试集；视频抽取 6 帧后取中位数",
                    "general": report["general"],
                    "face": report["face"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    print(
        json.dumps(
            {k: v for k, v in report.items() if k != "results"}, ensure_ascii=False, indent=2
        )
    )


if __name__ == "__main__":
    main()
