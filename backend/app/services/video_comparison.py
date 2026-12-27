"""Original-file visual correspondence with retained evidence and real progress."""

from __future__ import annotations

import base64
import hashlib
import threading
import time
import uuid
from datetime import UTC
from pathlib import Path

import cv2
import numpy as np

from ..clock import utc_now
from .aigc_sampling import sample_original
from .forensic_runs import atomic_json, canonical, read_json, root_dir
from .local_vision import VisionError

METHOD = "phash-orb-correspondence-v1"
_lock = threading.Lock()


def directory(run_id):
    try:
        if str(uuid.UUID(run_id)) != run_id:
            raise ValueError()
    except ValueError:
        raise VisionError("比对记录编号无效", 422) from None
    return root_dir().parent / "comparisons" / run_id


def write_result(result):
    public = (
        {**result, "completed_comparisons": len(result["comparisons"]), "comparisons": []}
        if result["state"] == "running"
        else result
    )
    atomic_json(
        directory(result["id"]) / "result.json",
        {"result": public, "sha256": hashlib.sha256(canonical(public)).hexdigest()},
    )


def read_result(run_id, verify_originals=False):
    path = directory(run_id)
    try:
        envelope = read_json(path / "result.json")
        result = envelope["result"]
        if hashlib.sha256(canonical(result)).hexdigest() != envelope["sha256"]:
            raise VisionError("比对记录校验失败", 409)
        if verify_originals:
            for asset in [result["source"], *result["suspects"]]:
                if (
                    hashlib.sha256((path / asset["stored_file"]).read_bytes()).hexdigest()
                    != asset["sha256"]
                ):
                    raise VisionError("比对原件校验失败", 409)
        return {**result, "result_sha256": envelope["sha256"]}
    except (OSError, ValueError, KeyError) as exc:
        raise VisionError("比对记录不存在或损坏", 404) from exc


def start(source, suspects, samples, include_ai):
    if samples not in {96, 240} or not 1 <= len(suspects) <= 4:
        raise VisionError("请选择96或240帧采样，待比对视频最多4份", 422)
    for _, data in [source, *suspects]:
        if not data or len(data) > 200 * 1024 * 1024:
            raise VisionError("视频原件须为非空且不超过200 MB", 413)
    if not _lock.acquire(blocking=False):
        raise VisionError("另一个视频比对任务正在处理", 429)
    ident = str(uuid.uuid4())
    path = directory(ident)
    try:
        path.mkdir(parents=True)

        def store(item, name):
            filename, data = item
            if not data or len(data) > 200 * 1024 * 1024:
                raise VisionError("视频原件须为非空且不超过200 MB", 413)
            (path / name).write_bytes(data)
            return {
                "filename": Path(filename).name,
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                "stored_file": name,
            }

        result = {
            "id": ident,
            "state": "running",
            "created_at": utc_now().replace(tzinfo=UTC).isoformat(),
            "execution": "server_local_visual_correspondence",
            "source": store(source, "source.media"),
            "suspects": [
                store(item, f"suspect-{index}.media") for index, item in enumerate(suspects)
            ],
            "requested_samples": samples,
            "include_ai": include_ai,
            "method": METHOD,
            "comparisons": [],
            "progress": {"stage": "source", "label": "原件已保存", "completed": 0, "total": 0},
        }
        write_result(result)
        return result
    except BaseException:
        _lock.release()
        raise


def image(jpeg):
    decoded = cv2.imdecode(
        np.frombuffer(base64.b64decode(jpeg.split(",", 1)[1]), dtype=np.uint8), cv2.IMREAD_COLOR
    )
    if decoded is None:
        raise VisionError("采样图像不能解码", 422)
    ratio = min(1, 320 / max(decoded.shape[:2]))
    return cv2.resize(
        decoded,
        (max(32, round(decoded.shape[1] * ratio)), max(32, round(decoded.shape[0] * ratio))),
    )


def phash(gray):
    low = cv2.dct(cv2.resize(gray, (32, 32)).astype(np.float32))[:8, :8].flatten()
    return low > np.median(low[1:])


def variants(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    output = []
    for ratio in [1.0, 0.90, 0.75, 0.60]:
        height, width = gray.shape
        y = round(height * (1 - ratio) / 2)
        x = round(width * (1 - ratio) / 2)
        crop = gray[y : height - y or None, x : width - x or None]
        for mirror in [False, True]:
            pixels = cv2.flip(crop, 1) if mirror else crop
            label = "水平镜像" if mirror else "原始构图"
            if ratio < 1:
                label = ("镜像与中心裁切" if mirror else "中心裁切") + f" · {ratio:.0%} 匹配视窗"
            output.append({"hash": phash(pixels), "gray": pixels, "transform": label})
    return output


def fingerprints(decoded, notify, label):
    frames = []
    for index, record in enumerate(decoded["frames"]):
        pixels = image(record["jpeg"])
        gray = cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY)
        hist = cv2.calcHist(
            [cv2.cvtColor(pixels, cv2.COLOR_BGR2HSV)], [0, 1], None, [12, 8], [0, 180, 0, 256]
        ).flatten()
        hist = hist / max(float(np.linalg.norm(hist)), 1e-12)
        frames.append(
            {
                "time": record["time"],
                "index": record["index"],
                "jpeg": record["jpeg"],
                "image": pixels,
                "gray": gray,
                "variants": variants(pixels),
                "hist": hist,
                "informative": float(np.std(gray)) >= 10,
                "frame_sha256": hashlib.sha256(
                    base64.b64decode(record["jpeg"].split(",", 1)[1])
                ).hexdigest(),
            }
        )
        notify(
            stage="fingerprint",
            label=label,
            completed=index + 1,
            total=len(decoded["frames"]),
            unit="帧",
        )
    return frames


def orb_match(source, suspect):
    detector = cv2.ORB_create(nfeatures=500)
    left, desc_left = detector.detectAndCompute(source, None)
    right, desc_right = detector.detectAndCompute(suspect, None)
    if desc_left is None or desc_right is None or min(len(left), len(right)) < 8:
        return 0, 0, 0
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(desc_left, desc_right, k=2)
    good = [
        pair[0] for pair in pairs if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance
    ]
    if len(good) < 8:
        return 0, len(good), 0
    a = np.float32([left[match.queryIdx].pt for match in good])
    b = np.float32([right[match.trainIdx].pt for match in good])
    homography, mask = cv2.findHomography(a, b, cv2.RANSAC, 4)
    if homography is None or mask is None:
        return 0, len(good), 0
    inliers = int(mask.sum())
    return inliers / max(1, len(good)), len(good), inliers


def union_seconds(intervals):
    if not intervals:
        return 0
    if any(end < start for start, end in intervals):
        raise VisionError("采样时间轴异常，不能计算片段重合程度", 422)
    start, end = sorted(intervals)[0]
    total = 0
    for a, b in sorted(intervals)[1:]:
        if a <= end:
            end = max(end, b)
        else:
            total += end - start
            start, end = a, b
    return total + end - start


def compare(source_frames, suspect_frames, source_duration, suspect_duration, notify):
    for frames, duration in [(source_frames, source_duration), (suspect_frames, suspect_duration)]:
        if not duration > 0 or any(not 0 <= frame["time"] <= duration for frame in frames):
            raise VisionError("采样时间轴异常，不能计算片段重合程度", 422)
    source_hashes = np.asarray(
        [variant["hash"] for frame in source_frames for variant in frame["variants"]]
    )
    source_hist = np.asarray([frame["hist"] for frame in source_frames])
    observations = []
    for index, target in enumerate(suspect_frames):
        scores = 1 - np.mean(source_hashes != target["variants"][0]["hash"], axis=1)
        hist_scores = source_hist @ target["hist"]
        ranking = scores * 0.8 + np.repeat(hist_scores, 8) * 0.2
        best = None
        for candidate in np.argsort(-ranking, kind="stable")[:4]:
            frame_index = int(candidate) // 8
            variant_index = int(candidate) % 8
            source = source_frames[frame_index]
            variant = source["variants"][variant_index]
            if (
                not target["informative"]
                or not source["informative"]
                or scores[candidate] < 0.72
                or hist_scores[frame_index] < 0.50
            ):
                continue
            consistency, good, inliers = orb_match(variant["gray"], target["gray"])
            matched = (
                inliers >= 8 and consistency >= 0.6 and (scores[candidate] >= 0.82 or inliers >= 20)
            )
            if not matched:
                continue
            score = float(
                scores[candidate] * 0.55 + hist_scores[frame_index] * 0.2 + consistency * 0.25
            )
            record = {
                "source_time": source["time"],
                "suspect_time": target["time"],
                "similarity": round(score, 6),
                "phash_similarity": round(float(scores[candidate]), 6),
                "color_similarity": round(float(hist_scores[frame_index]), 6),
                "geometric_consistency": round(consistency, 6),
                "feature_matches": good,
                "inliers": inliers,
                "transform": variant["transform"],
                "source_frame_sha256": source["frame_sha256"],
                "suspect_frame_sha256": target["frame_sha256"],
                "source_thumbnail": source["jpeg"],
                "suspect_thumbnail": target["jpeg"],
            }
            if best is None or record["similarity"] > best["similarity"]:
                best = record
        observations.append(best)
        notify(
            stage="correspondence",
            label="画面与局部特征对齐",
            completed=index + 1,
            total=len(suspect_frames),
            unit="帧",
        )
    source_step = source_duration / max(1, len(source_frames))
    suspect_step = suspect_duration / max(1, len(suspect_frames))
    matched = [item for item in observations if item]
    intervals = [
        (
            max(0, item["suspect_time"] - suspect_step / 2),
            min(suspect_duration, item["suspect_time"] + suspect_step / 2),
        )
        for item in matched
    ]
    source_intervals = [
        (
            max(0, item["source_time"] - source_step / 2),
            min(source_duration, item["source_time"] + source_step / 2),
        )
        for item in matched
    ]
    seconds = union_seconds(intervals)
    coverage = seconds / max(0.001, suspect_duration)
    segments = []
    group = []

    def finish_group():
        if len(group) >= 2:
            segments.append(
                {
                    "source_start": max(
                        0, min(item["source_time"] for item in group) - source_step / 2
                    ),
                    "source_end": min(
                        source_duration,
                        max(item["source_time"] for item in group) + source_step / 2,
                    ),
                    "suspect_start": max(0, group[0]["suspect_time"] - suspect_step / 2),
                    "suspect_end": min(
                        suspect_duration, group[-1]["suspect_time"] + suspect_step / 2
                    ),
                    "samples": len(group),
                    "similarity": round(sum(item["similarity"] for item in group) / len(group), 6),
                    "transforms": sorted({item["transform"] for item in group}),
                }
            )

    for item in observations:
        if item and (
            not group
            or (
                item["source_time"] >= group[-1]["source_time"] - source_step
                and item["suspect_time"] - group[-1]["suspect_time"] <= suspect_step * 1.8
            )
        ):
            group.append(item)
        else:
            finish_group()
            group = [item] if item else []
    finish_group()
    previews = (
        [
            matched[index]
            for index in sorted(
                {
                    round(i * (len(matched) - 1) / min(11, max(1, len(matched) - 1)))
                    for i in range(min(12, len(matched)))
                }
            )
        ]
        if matched
        else []
    )
    return {
        "band": "high" if coverage >= 0.5 and segments else "medium" if matched else "low",
        "matched_samples": len(matched),
        "compared_samples": len(suspect_frames),
        "matched_seconds_estimate": round(seconds, 3),
        "suspect_coverage_estimate": round(coverage, 6),
        "source_used_seconds_estimate": round(union_seconds(source_intervals), 3),
        "mean_similarity": round(sum(item["similarity"] for item in matched) / len(matched), 6)
        if matched
        else None,
        "segments": segments,
        "pairs": previews,
        "sample_correspondences": [
            {k: v for k, v in item.items() if not k.endswith("thumbnail")} for item in matched
        ],
    }


def finish(run_id):
    result = read_result(run_id)
    result.pop("result_sha256", None)
    path = directory(run_id)
    started = time.perf_counter()

    def notify(**progress):
        result["progress"] = progress
        write_result(result)

    def decode(data, label):
        for _attempt in range(120):
            try:
                return sample_original(
                    data,
                    result["requested_samples"],
                    lambda **value: notify(
                        **{**value, "label": label + " · " + value.get("label", "")}
                    ),
                )
            except VisionError as error:
                if error.status != 429:
                    raise
                notify(stage="queued", label="等候原件解码", completed=0, total=0)
                time.sleep(0.5)
        raise VisionError("解码任务繁忙，请稍后重试", 429)

    try:
        source_data = (path / result["source"]["stored_file"]).read_bytes()
        source_decoded = decode(source_data, "原始视频")
        result["source"].update(
            {
                key: source_decoded[key]
                for key in ["duration", "width", "height", "total_frames", "fps_source", "decoder"]
            }
        )
        source_frames = fingerprints(source_decoded, notify, "原始视频特征提取")
        for index, asset in enumerate(result["suspects"]):
            data = (path / asset["stored_file"]).read_bytes()
            decoded = decode(data, f"待比对视频 {index + 1}/{len(result['suspects'])}")
            asset.update(
                {
                    key: decoded[key]
                    for key in [
                        "duration",
                        "width",
                        "height",
                        "total_frames",
                        "fps_source",
                        "decoder",
                    ]
                }
            )
            frames = fingerprints(decoded, notify, "待比对视频特征提取")
            comparison = compare(
                source_frames, frames, source_decoded["duration"], decoded["duration"], notify
            )
            comparison["suspect_index"] = index
            if result["include_ai"]:
                from .forensic_runs import analyze_visual

                comparison["ai_analysis"] = analyze_visual(
                    data,
                    "video",
                    "verify",
                    6,
                    lambda **value: notify(
                        **{**value, "label": "双模型合成线索检验 · " + value.get("label", "")}
                    ),
                )
            result["comparisons"].append(comparison)
        result.update(
            state="complete",
            processing_ms=round((time.perf_counter() - started) * 1000),
            progress={
                "stage": "complete",
                "label": "比对记录已保存",
                "completed": len(result["suspects"]),
                "total": len(result["suspects"]),
                "unit": "视频",
            },
            sampling={
                "strategy": "uniform_frame_midpoints",
                "requested": result["requested_samples"],
                "source_samples": len(source_frames),
            },
            implementation={
                "opencv": cv2.__version__,
                "numpy": np.__version__,
                "working_image_max_edge": 320,
                "phash_bits": 64,
                "orb_features": 500,
                "lowe_ratio": 0.75,
                "ransac_reprojection_px": 4,
                "min_inliers": 8,
                "min_geometric_consistency": 0.6,
                "informative_min_gray_std": 10,
                "candidate_phash_min": 0.72,
                "candidate_color_min": 0.50,
                "strong_phash_min": 0.82,
                "alternative_inliers_min": 20,
                "crop_ratios": [1, 0.9, 0.75, 0.6],
                "mirroring": True,
            },
            evidence_scope="采样画面结构、颜色与局部特征；相似时段占比为采样映射估计。技术分数不等同于侵权比例。",
        )
        write_result(result)
    except Exception as exc:
        result.update(
            state="failed",
            error=str(exc),
            progress={"stage": "failed", "label": str(exc), "completed": 0, "total": 0},
        )
        write_result(result)
    finally:
        _lock.release()


def recover_interrupted():
    root = root_dir().parent / "comparisons"
    for path in root.glob("*/result.json"):
        try:
            result = read_result(path.parent.name)
            if result["state"] == "running":
                result.pop("result_sha256", None)
                result.update(
                    state="failed",
                    error="服务重启前比对未完成，原件已保留",
                    progress={"stage": "failed", "label": "请重新比对", "completed": 0, "total": 0},
                )
                write_result(result)
        except VisionError:
            continue
