"""Frozen, grouped model comparison. Never uses source labels in inference."""

import argparse
import hashlib
import json
import statistics
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image

from app.services.aigc_preprocessing import prepare_pixels, synthetic_score

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/aigc-revision"
MODELS = ROOT / "backend/models/aigc"
SPLITS = ["development", "development", "validation", "holdout", "holdout"]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze():
    target = OUT / "split.json"
    if target.exists():
        raise RuntimeError("Split already frozen; refusing to overwrite")
    rows = []
    for name in ["aigc-benchmarks.json", "aigc-frontier.json"]:
        rows += json.loads((ROOT / "frontend/lib" / name).read_text())
    rows = [r for r in rows if r["engine"] == "general"]
    groups = defaultdict(list)
    for row in rows:
        group = "fake:" + row["family"] if row["label"] == "fake" else "real:" + row["family"]
        groups[group].append(row)
    fake_groups = sorted(
        (g for g in groups if g.startswith("fake:")),
        key=lambda g: hashlib.sha256(("lexflow-v2:" + g).encode()).hexdigest(),
    )
    for i, group in enumerate(fake_groups):
        for row in groups[group]:
            row["split"] = SPLITS[i % 5]
    # Real sources are few. Stratify their files separately and disclose this limitation.
    for group in groups:
        if group.startswith("real:"):
            for i, row in enumerate(sorted(groups[group], key=lambda r: r["sha256"])):
                row["split"] = SPLITS[i % 5]
    for row in rows:
        if digest(ROOT / "frontend/public" / row["original"].lstrip("/")) != row["sha256"]:
            raise RuntimeError(f"Source integrity mismatch: {row['id']}")
    payload = {
        "created": datetime.now(UTC).isoformat(),
        "seed": "lexflow-v2",
        "strategy": "Generated families are disjoint across splits; real files stratified within source family.",
        "limitations": "Previously exposed public demo set. Holdout means unseen by candidate selection, not independently collected or guaranteed absent from upstream training.",
        "pipeline": {
            "frames": 6,
            "aggregation": "median",
            "threshold": 0.5,
            "low": 0.2,
            "high": 0.8,
            "resize": "1280 maximum side",
            "frame_encoding": "JPEG quality 92",
        },
        "rows": rows,
    }
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {
                "split_sha256": digest(target),
                "counts": {
                    split: {
                        label: sum(r["split"] == split and r["label"] == label for r in rows)
                        for label in ["real", "fake"]
                    }
                    for split in set(SPLITS)
                },
            },
            indent=2,
        )
    )


def metrics(rows):
    if not rows:
        return None
    tp = sum(r["median"] >= 0.5 and r["label"] == "fake" for r in rows)
    tn = sum(r["median"] < 0.5 and r["label"] == "real" for r in rows)
    fp = sum(r["median"] >= 0.5 and r["label"] == "real" for r in rows)
    fn = sum(r["median"] < 0.5 and r["label"] == "fake" for r in rows)
    pos = [r["median"] for r in rows if r["label"] == "fake"]
    neg = [r["median"] for r in rows if r["label"] == "real"]
    return {
        "count": len(rows),
        "correct": tp + tn,
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "accuracy": (tp + tn) / len(rows),
        "fake_recall": tp / len(pos) if pos else None,
        "real_specificity": tn / len(neg) if neg else None,
        "balanced_accuracy": (tp / len(pos) + tn / len(neg)) / 2 if pos and neg else None,
        "precision": tp / (tp + fp) if tp + fp else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
        "auc": sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))
        if pos and neg
        else None,
        "high": sum(r["median"] >= 0.8 for r in rows),
        "low": sum(r["median"] <= 0.2 for r in rows),
        "uncertain": sum(0.2 < r["median"] < 0.8 for r in rows),
        "mean_frame_ms": statistics.mean(r["mean_ms"] for r in rows),
    }


def frames(path, config, count=6):
    cap = cv2.VideoCapture(str(path))
    try:
        length = 0
        while cap.grab():
            length += 1
        if not length:
            raise RuntimeError(f"Empty video: {path}")
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        indices = {min(length - 1, int((i + 0.5) * length / count)) for i in range(count)}
        for index in range(length):
            ok, frame = cap.read()
            if not ok:
                raise RuntimeError(f"Decode failure: {path}/{index}")
            if index not in indices:
                continue
            ratio = min(1, 1280 / max(frame.shape[:2]))
            frame = cv2.resize(
                frame, (max(32, int(frame.shape[1] * ratio)), max(32, int(frame.shape[0] * ratio)))
            )
            encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 92])[1]
            from io import BytesIO

            with Image.open(BytesIO(encoded.tobytes())) as image:
                yield prepare_pixels(image, config)
    finally:
        cap.release()


def evaluate(args):
    split_file = OUT / "split.json"
    split = json.loads(split_file.read_text())
    model_file = (
        MODELS
        / {
            "baseline": "general_uint8.onnx",
            "baseline_fp32": "general_fp32.onnx",
            "siglip": "siglip/model.onnx",
            "community": "community/model.onnx",
        }[args.model]
    )
    config_path = model_file.parent / "preprocessor_config.json"
    config = json.loads(config_path.read_text())
    model_hash = digest(model_file)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    session = ort.InferenceSession(
        str(model_file), sess_options=options, providers=["CPUExecutionProvider"]
    )
    input_name = session.get_inputs()[0].name
    size = 384 if args.model == "community" else 224
    session.run(None, {input_name: np.zeros((1, 3, size, size), dtype=np.float32)})
    selected = [r for r in split["rows"] if args.split == "all" or r["split"] == args.split]
    index = json.loads((ROOT / "frontend/lib/aigc-media-index.json").read_text())
    results = []
    for row in selected:
        path = ROOT / "frontend/public" / row["original"].lstrip("/")
        if digest(path) != row["sha256"]:
            raise RuntimeError("Original mismatch: " + row["id"])
        if args.preview == "h264":
            media = index[row["id"]]
            path = ROOT / "frontend/public" / media["h264_path"].lstrip("/")
            if digest(path) != media["h264_sha256"]:
                raise RuntimeError("Preview mismatch: " + row["id"])
        scores, latency = [], []
        for tensor in frames(path, config):
            start = time.perf_counter()
            logits = session.run(None, {input_name: tensor})[0][0]
            scores.append(
                synthetic_score(logits, "sigmoid" if args.model == "community" else "softmax")
            )
            latency.append((time.perf_counter() - start) * 1000)
        record = {
            "id": row["id"],
            "label": row["label"],
            "family": row["family"],
            "split": row["split"],
            "median": statistics.median(scores),
            "scores": scores,
            "mean_ms": statistics.mean(latency),
        }
        results.append(record)
        print(json.dumps(record), flush=True)
    report = {
        "model": args.model,
        "model_sha256": model_hash,
        "split_sha256": digest(split_file),
        "preview": args.preview,
        "pipeline": split["pipeline"],
        "preprocessor": config,
        "limitations": split["limitations"],
        "metrics": metrics(results),
        "splits": {s: metrics([r for r in results if r["split"] == s]) for s in set(SPLITS)},
        "families": {
            f: metrics([r for r in results if r["family"] == f])
            for f in sorted({r["family"] for r in results})
        },
        "results": results,
    }
    dest = OUT / f"{args.model}-{args.split}-{args.preview}.json"
    if dest.exists():
        raise RuntimeError(f"Refusing to overwrite prior evaluation: {dest}")
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report["metrics"], indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--model", choices=["baseline", "baseline_fp32", "siglip", "community"])
    parser.add_argument(
        "--split", choices=["development", "validation", "holdout", "all"], default="development"
    )
    parser.add_argument("--preview", choices=["original", "h264"], default="original")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.freeze:
        freeze()
    elif args.model:
        evaluate(args)
    else:
        parser.error("--freeze or --model is required")
