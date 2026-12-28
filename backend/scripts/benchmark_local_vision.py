"""HTTP latency benchmark; optional manually labelled frames for precision/recall."""

from __future__ import annotations

import argparse
import json
import platform
import resource
import time
from pathlib import Path

import cv2
import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SOURCES = [
    "idforge/face_rvc_textmismatch_1.webm",
    "idforge/lip_tts_textgen_1.webm",
    "chug/short-portrait-3m.webm",
    "stall/real-msrvtt-6282.webm",
    "chug/platform-3m.webm",
]


def overlap(a, b):
    intersection = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(
        0, min(a[3], b[3]) - max(a[1], b[1])
    )
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - intersection
    return intersection / union if union > 0 else 0


def evaluate_annotations(client, annotations):
    counts = {"tp": 0, "fp": 0, "fn": 0}
    for index, item in enumerate(annotations):
        image = cv2.imread(item["image"])
        if image is None or max(image.shape[:2]) > 1280:
            raise ValueError(f"Invalid labelled image: {item['image']}")
        labels = item["faces_xyxy_normalized"]
        if any(
            len(box) != 4
            or not all(0 <= x <= 1 for x in box)
            or box[2] <= box[0]
            or box[3] <= box[1]
            for box in labels
        ):
            raise ValueError("Invalid normalized ground-truth boxes")
        session = client.post("/vision/sessions").raise_for_status().json()["session_id"]
        try:
            data = cv2.imencode(".jpg", image)[1].tobytes()
            reply = (
                client.post(
                    f"/vision/sessions/{session}/frames",
                    params={"timestamp": 0, "sequence": index, "mode": "faces"},
                    content=data,
                )
                .raise_for_status()
                .json()
            )
            candidates = sorted(reply["detections"], key=lambda d: -d["score"])
            matched = set()
            for detection in candidates:
                choices = [
                    (overlap(detection["box"], box), j)
                    for j, box in enumerate(labels)
                    if j not in matched
                ]
                best = max(choices, default=(0, -1))
                if best[0] >= 0.5:
                    counts["tp"] += 1
                    matched.add(best[1])
                else:
                    counts["fp"] += 1
            counts["fn"] += len(labels) - len(matched)
        finally:
            client.delete(f"/vision/sessions/{session}").raise_for_status()
    tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
    return {
        **counts,
        "images": len(annotations),
        "iou": 0.5,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://127.0.0.1:8785")
    parser.add_argument(
        "--output", type=Path, default=ROOT / "artifacts/local-vision/benchmark.json"
    )
    parser.add_argument(
        "--annotations",
        type=Path,
        help="JSON list with image and faces_xyxy_normalized, independently labelled",
    )
    args = parser.parse_args()
    report = {
        "hardware": platform.platform(),
        "machine": platform.machine(),
        "latency_scope": "resize + JPEG encode + loopback HTTP + server inference; excludes source-video decode and display vsync",
        "accuracy": {
            "status": "not_validated",
            "reason": "No independent ground-truth annotations provided",
        },
        "runs": [],
    }
    with httpx.Client(base_url=args.api, timeout=60, trust_env=False) as client:
        for name in SOURCES:
            started = time.perf_counter()
            session = client.post("/vision/sessions").raise_for_status().json()
            session_ms = (time.perf_counter() - started) * 1000
            video = cv2.VideoCapture(str(ROOT / "frontend/public/open-source-forensics" / name))
            fps = video.get(cv2.CAP_PROP_FPS) or 25
            total = 0
            while video.grab():
                total += 1
            video.set(cv2.CAP_PROP_POS_FRAMES, 0)
            selected = set(np.linspace(0, max(0, total - 1), min(24, total), dtype=int).tolist())
            latencies, timings, targets = [], [], []
            try:
                for frame_index in range(total):
                    ok, image = video.read()
                    if not ok:
                        raise RuntimeError(f"Video decode failed: {name}/{frame_index}")
                    if frame_index not in selected:
                        continue
                    start = time.perf_counter()
                    scale = min(1, 960 / max(image.shape[:2]))
                    resized = cv2.resize(
                        image, (int(image.shape[1] * scale), int(image.shape[0] * scale))
                    )
                    data = cv2.imencode(".jpg", resized, [cv2.IMWRITE_JPEG_QUALITY, 82])[
                        1
                    ].tobytes()
                    response = (
                        client.post(
                            f"/vision/sessions/{session['session_id']}/frames",
                            params={"timestamp": frame_index / fps, "sequence": frame_index},
                            content=data,
                        )
                        .raise_for_status()
                        .json()
                    )
                    latencies.append((time.perf_counter() - start) * 1000)
                    timings.append(response["timing"])
                    targets.append(
                        {d["label"] for d in response["detections"] if not d["predicted"]}
                    )
            finally:
                video.release()
                client.delete(f"/vision/sessions/{session['session_id']}").raise_for_status()
            report["runs"].append(
                {
                    "source": name,
                    "frames": len(latencies),
                    "session_prepare_ms": round(session_ms, 2),
                    "p50_ms": round(float(np.percentile(latencies, 50)), 2),
                    "p95_ms": round(float(np.percentile(latencies, 95)), 2),
                    "max_ms": round(max(latencies), 2),
                    "target_met": bool(np.percentile(latencies, 95) < 200),
                    "mean_model_ms": round(float(np.mean([t["inference_ms"] for t in timings])), 2),
                    "classes_observed": sorted(set.union(*targets)),
                }
            )
        report["engine"] = client.get("/vision/status").raise_for_status().json()
        if args.annotations:
            report["accuracy"] = evaluate_annotations(
                client, json.loads(args.annotations.read_text())
            )
    # RSS here belongs to the benchmark client; server RSS is measured independently.
    report["benchmark_client_peak_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
