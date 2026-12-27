"""Server-owned inference records and retained originals for local review."""

from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import shutil
import threading
import time
import uuid
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .local_vision import VisionError
from .storage import safe_filename

_run_lock = threading.Lock()
# Left in the folder of a run that somebody asked to delete while it was still being analysed.
DISCARD = "discard"
# Left in the folder of a run made for a phone handoff: whose handoff it is. The run ends with it.
HANDOFF = "handoff"
_review_lock = threading.Lock()


def canonical(value) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def root_dir() -> Path:
    default = Path(__file__).resolve().parents[3] / ".local-vision/uploads"
    return Path(os.getenv("UPLOAD_DIR") or default).resolve() / "forensics"


def run_dir(run_id: str) -> Path:
    try:
        if str(uuid.UUID(run_id)) != run_id:
            raise ValueError()
    except ValueError as exc:
        raise VisionError("检测记录编号无效。", 422) from exc
    return root_dir() / run_id


def atomic_json(path: Path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(canonical(value))
    # Brief read handles from progress polling can block ReplaceFile on Windows.
    for attempt in range(8):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.025)


def read_json(path: Path):
    """Retry Windows sharing conflicts without weakening content validation."""
    for attempt in range(6):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.015)


def get_run(run_id: str, verify_original: bool = False):
    directory = run_dir(run_id)
    try:
        envelope = read_json(directory / "result.json")
    except FileNotFoundError as exc:
        raise VisionError("检测记录不存在。", 404) from exc
    except (ValueError, OSError) as exc:
        raise VisionError("检测记录损坏。", 409) from exc
    try:
        result = envelope["result"]
        if hashlib.sha256(canonical(result)).hexdigest() != envelope["result_sha256"]:
            raise VisionError("检测记录校验失败。", 409)
        if (
            verify_original
            and hashlib.sha256((directory / "original.media").read_bytes()).hexdigest()
            != result["source_sha256"]
        ):
            raise VisionError("保留原件校验失败。", 409)
        reviews_path = directory / "reviews.json"
        reviews = (
            json.loads(reviews_path.read_text(encoding="utf-8")) if reviews_path.exists() else []
        )
        for index, review in enumerate(reviews):
            if review["previous_sha256"] != hashlib.sha256(canonical(reviews[:index])).hexdigest():
                raise VisionError("复核记录完整性校验失败。", 409)
    except (KeyError, ValueError, OSError, TypeError) as exc:
        raise VisionError("检测原件或记录损坏。", 409) from exc
    return {
        **result,
        "result_sha256": envelope["result_sha256"],
        "reviews": reviews,
        "review_history_sha256": hashlib.sha256(canonical(reviews)).hexdigest(),
    }


def list_runs(kind: str | None = None):
    root = root_dir()
    if not root.exists():
        return []
    rows = []
    for path in root.glob("*/result.json"):
        try:
            result = get_run(path.parent.name)
        except (VisionError, KeyError, ValueError):
            continue
        if kind and result["kind"] != kind:
            continue
        rows.append(
            {
                key: result.get(key)
                for key in [
                    "id",
                    "kind",
                    "filename",
                    "created",
                    "state",
                    "summary",
                    "source_sha256",
                    "result_sha256",
                    "error",
                ]
            }
        )
    return sorted(rows, key=lambda row: row["created"], reverse=True)[:100]


def delete_run(run_id: str):
    """Remove a run with its original. One that is still being analysed goes as soon as it ends."""
    directory = run_dir(run_id)
    (directory / DISCARD).touch()
    # The slot is held for the whole analysis, so a free slot means nothing is reading these files.
    if _run_lock.acquire(blocking=False):
        try:
            _sweep(directory)
        finally:
            _run_lock.release()


def keep_run(run_id: str):
    """Once a run is evidence in a case it no longer ends with the handoff it was made for."""
    (run_dir(run_id) / HANDOFF).unlink(missing_ok=True)


def end_handoffs(alive: set[str]):
    """Remove the runs made for handoffs that are over, whether or not a browser is still open."""
    for owner in root_dir().glob(f"*/{HANDOFF}"):
        if owner.read_text(encoding="utf-8") not in alive:
            delete_run(owner.parent.name)


def _sweep(directory: Path):
    if (directory / DISCARD).exists():
        shutil.rmtree(directory, ignore_errors=True)


def recover_interrupted_runs():
    """Called once on backend startup; never promote incomplete work to a result."""
    if not root_dir().exists():
        return
    for path in root_dir().glob(f"*/{DISCARD}"):
        _sweep(path.parent)
    for path in root_dir().glob("*/result.json"):
        try:
            envelope = json.loads(path.read_text(encoding="utf-8"))
            result = envelope["result"]
            if (
                result["state"] == "running"
                and hashlib.sha256(canonical(result)).hexdigest() == envelope["result_sha256"]
            ):
                message = "服务重启前检测尚未完成；原件已保留，请重新提交检测。"
                result.update(
                    state="failed",
                    error=message,
                    progress={"stage": "failed", "label": message, "completed": 0, "total": 0},
                )
                atomic_json(
                    path,
                    {
                        "result": result,
                        "result_sha256": hashlib.sha256(canonical(result)).hexdigest(),
                    },
                )
        except (OSError, ValueError, KeyError):
            continue


def analyze_visual(data: bytes, kind: str, engine: str, frames_count: int, progress=None):
    import numpy as np
    from PIL import Image, ImageOps, UnidentifiedImageError

    from .aigc_comparison import agreement_band, comparison_summary, verification_model
    from .aigc_detector import detector
    from .aigc_sampling import sample_original

    notify = progress or (lambda **kwargs: None)
    engines = ("general", "community") if engine == "verify" else (engine,)
    for index, key in enumerate(engines):
        notify(
            stage="model",
            label=f"加载检测模型 {index + 1}/{len(engines)}",
            completed=index,
            total=len(engines),
            unit="模型",
        )
        detector().prepare(key)
    model = (
        verification_model(detector().manifest)
        if engine == "verify"
        else detector().manifest[engine]
    )
    notify(stage="decode", label="解码原件与提取采样", completed=0, total=0, unit="帧")
    if kind == "video":
        decoded = sample_original(data, frames_count, on_progress=notify)
        samples = decoded["frames"]
        duration = decoded["duration"]
        decoder = decoded["decoder"]
    else:
        try:
            with Image.open(BytesIO(data)) as image:
                if (
                    image.format not in {"PNG", "JPEG", "WEBP"}
                    or min(image.size) < 32
                    or image.width * image.height > 48_000_000
                ):
                    raise ValueError()
                image = ImageOps.exif_transpose(image).convert("RGB")
                image.thumbnail((1280, 1280))
                encoded = BytesIO()
                image.save(encoded, "JPEG", quality=92)
                samples = [
                    {
                        "time": 0,
                        "index": 0,
                        "jpeg": "data:image/jpeg;base64,"
                        + base64.b64encode(encoded.getvalue()).decode(),
                    }
                ]
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise VisionError(
                "图片编码或尺寸不受支持（32 像素以上，最多 4800 万像素）。", 422
            ) from exc
        duration, decoder = 0, "pillow-exif-rgb-jpeg92-v1"
    frames = []
    excluded = []
    face_detector = None
    if engine == "face":
        import cv2

        from .local_vision import MODEL_DIR as VISION_MODEL_DIR

        weights = (VISION_MODEL_DIR / "face_detection_yunet_2023mar.onnx").read_bytes()
        if (
            hashlib.sha256(weights).hexdigest()
            != "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
        ):
            raise VisionError("人脸定位模型校验失败。", 503)
        face_detector = cv2.FaceDetectorYN.create(
            "onnx",
            np.frombuffer(weights, np.uint8),
            np.empty(0, np.uint8),
            (320, 320),
            score_threshold=0.8,
            nms_threshold=0.4,
            top_k=20,
        )
    for sample_index, sample in enumerate(samples):
        notify(
            stage="inference",
            label="双模型逐帧复核" if engine == "verify" else "运行视觉检测模型",
            completed=sample_index,
            total=len(samples),
            unit="帧",
        )
        encoded = base64.b64decode(sample["jpeg"].split(",")[1])
        if face_detector is None:
            frame = detector().score(engines[0], encoded)
            if engine == "verify":
                second = detector().score("community", encoded)
                scores = {
                    "general": frame["synthetic_score"],
                    "community": second["synthetic_score"],
                }
                frame = {
                    **frame,
                    "engine": "verify",
                    "model_scores": scores,
                    "band": agreement_band(scores),
                    "component_model_hashes": {
                        "general": frame["model_sha256"],
                        "community": second["model_sha256"],
                    },
                    "processing_ms": round(frame["processing_ms"] + second["processing_ms"], 2),
                }
        else:
            image = cv2.imdecode(np.frombuffer(encoded, np.uint8), cv2.IMREAD_COLOR)
            height, width = image.shape[:2]
            ratio = min(1.0, 640 / max(height, width))
            detection_image = cv2.resize(
                image, (max(32, int(width * ratio)), max(32, int(height * ratio)))
            )
            sx, sy = width / detection_image.shape[1], height / detection_image.shape[0]
            face_detector.setInputSize((detection_image.shape[1], detection_image.shape[0]))
            _, boxes = face_detector.detect(detection_image)
            faces = []
            for box in [] if boxes is None else boxes:
                x, y, w, h = [
                    float(value) * scale
                    for value, scale in zip(box[:4], [sx, sy, sx, sy], strict=False)
                ]
                if min(w, h) < 48:
                    continue
                left, top = max(0, int(x - w * 0.2)), max(0, int(y - h * 0.2))
                right, bottom = min(width, int(x + w * 1.2)), min(height, int(y + h * 1.2))
                crop = cv2.imencode(
                    ".jpg", image[top:bottom, left:right], [cv2.IMWRITE_JPEG_QUALITY, 92]
                )[1].tobytes()
                scored = detector().score(engine, crop)
                faces.append(
                    {
                        **scored,
                        "box": [left, top, right, bottom],
                        "detection_confidence": float(box[-1]),
                        "crop": "data:image/jpeg;base64," + base64.b64encode(crop).decode(),
                    }
                )
            if not faces:
                excluded.append(
                    {
                        "time": sample["time"],
                        "reason": "未定位到至少 48 像素的人脸；人脸深伪模型不适用。",
                    }
                )
                notify(
                    stage="inference",
                    label="运行人脸检测模型",
                    completed=sample_index + 1,
                    total=len(samples),
                    unit="帧",
                )
                continue
            frame = {
                **max(faces, key=lambda item: item["synthetic_score"]),
                "faces": faces,
                "width": width,
                "height": height,
                "original_frame_sha256": hashlib.sha256(encoded).hexdigest(),
            }
        frames.append(
            {
                **frame,
                "time": sample["time"],
                "index": sample.get("index"),
                "thumbnail": sample["jpeg"],
            }
        )
        notify(
            stage="inference",
            label="双模型逐帧复核" if engine == "verify" else "运行视觉检测模型",
            completed=sample_index + 1,
            total=len(samples),
            unit="帧",
        )
    scores = [f["synthetic_score"] for f in frames]
    high, low = sum(s >= 0.8 for s in scores), sum(s <= 0.2 for s in scores)
    score = float(np.median(scores)) if scores else None
    band = (
        "insufficient"
        if not scores
        else "uncertain"
        if high and low
        else "high"
        if score >= 0.8
        else "low"
        if score <= 0.2
        else "uncertain"
    )
    comparison = comparison_summary(frames) if engine == "verify" else None
    if comparison:
        band = comparison["band"]
        high, low = (
            sum(f["band"] == "high" for f in frames),
            sum(f["band"] == "low" for f in frames),
        )
    title = {
        "high": "检出合成视觉线索",
        "low": "未检出稳定合成视觉信号",
        "uncertain": "视觉信号存在分歧或证据不足",
        "insufficient": "未发现适用的人脸，无法形成检测结论",
    }[band]
    limitations = [
        "分数未经业务校准，不代表 AI 含量或真实性概率。",
        "视觉采样不能排除未采样片段中的局部编辑；本次未检测音频。",
        "低分不能证明真实，高分不能确认生成工具、身份或侵权事实；应结合原件来源与人工复核。",
    ]
    if comparison:
        limitations.append(
            "双模型分数分别保留，不平均成真实性概率；任一待定采样或模型/片段冲突都会要求复核。这是风险分流，整体准确率尚未独立验证。"
        )
    if engine == "face":
        limitations.append(
            f"YuNet 在最长边不超过 640 像素的画面上定位，坐标映射回采样帧后裁剪推理；每个时间点取各人脸最高分。{len(excluded)}/{len(samples)} 个采样因缺少足够大的人脸而排除；此裁剪流程未经独立业务验证。"
        )
    face_model = {}
    if engine == "face":
        locator = next(
            item
            for item in json.loads(
                (VISION_MODEL_DIR / "manifest.json").read_text(encoding="utf-8")
            )["models"]
            if item["name"] == "YuNet"
        )
        face_model = {
            "face_model": {
                **locator,
                "revision": "face_detection_yunet_2023mar",
                "max_side": 640,
                "minimum_face_pixels": 48,
                "confidence_threshold": 0.8,
                "crop_margin": 0.2,
            }
        }
    return {
        "frames": frames,
        "engine": engine,
        "model": {**model, "id": engine},
        "duration": duration,
        "complete": True,
        "sampling": {
            "requested": len(samples),
            "completed": len(frames),
            "excluded": len(excluded),
            "decoder": decoder,
            "strategy": "uniform_frame_midpoints" if kind == "video" else "single_image",
            "preview_sha256": hashlib.sha256(data).hexdigest(),
            "preview_is_derived": False,
        },
        "summary": {
            "title": title,
            "band": band,
            "median": score,
            "high": high,
            "low": low,
            "uncertain": len(scores) - high - low,
        },
        "excluded_samples": excluded,
        "limitations": limitations,
        **face_model,
        **({"cross_check": comparison} if comparison else {}),
    }


def start_run(data: bytes, filename: str, kind: str, handoff: str | None = None):
    if not _run_lock.acquire(blocking=False):
        raise VisionError("本地检测工作台正在处理另一个原件，请稍后重试。", 429)
    try:
        run_id = str(uuid.uuid4())
        directory = run_dir(run_id)
        directory.mkdir(parents=True)
        if handoff:
            (directory / HANDOFF).write_text(handoff, encoding="utf-8")
        source_hash = hashlib.sha256(data).hexdigest()
        (directory / "original.media").write_bytes(data)
        base = {
            "id": run_id,
            "schema_version": "lexflow.forensics.v1",
            "kind": kind,
            "filename": safe_filename(filename),
            "created": datetime.now(UTC).isoformat(),
            "source_sha256": source_hash,
            "size": len(data),
            "storage_policy": "local_case_store",
            "execution": "server_local_onnx_cpu",
            "state": "running",
            "complete": False,
            "progress": {
                "stage": "queued",
                "label": "原件已保留，准备检测",
                "completed": 0,
                "total": 0,
            },
        }
        _persist_run(directory, base)
        return get_run(run_id)
    except BaseException:
        _run_lock.release()
        raise


def _persist_run(directory, value):
    atomic_json(
        directory / "result.json",
        {"result": value, "result_sha256": hashlib.sha256(canonical(value)).hexdigest()},
    )


def finish_run(run_id: str, engine: str = "general", frames: int = 6, raise_errors: bool = False):
    """The start call reserves the single inference slot before a job is acknowledged."""
    directory = run_dir(run_id)
    started = time.perf_counter()
    base = None
    try:
        saved = get_run(run_id)
        base = {
            key: value
            for key, value in saved.items()
            if key not in {"result_sha256", "reviews", "review_history_sha256"}
        }
        data = (directory / "original.media").read_bytes()

        def progress(**value):
            base["progress"] = {
                **value,
                "elapsed_ms": round((time.perf_counter() - started) * 1000),
            }
            _persist_run(directory, base)

        if base["kind"] == "audio":
            from .local_audio import audio_detector

            analyzed = audio_detector().analyze(data, progress=progress)
        else:
            analyzed = analyze_visual(data, base["kind"], engine, frames, progress=progress)
        progress(stage="save", label="生成报告并保存检测结果", completed=0, total=0)
        value = {
            **base,
            **analyzed,
            "state": "complete",
            "processing_ms": round((time.perf_counter() - started) * 1000, 2),
            "progress": {
                "stage": "complete",
                "label": "检测结果已保存",
                "completed": 1,
                "total": 1,
            },
        }
        _persist_run(directory, value)
        return get_run(run_id)
    except Exception as exc:
        message = str(exc) if isinstance(exc, VisionError) else "检测失败，未生成结论。"
        if base is not None:
            _persist_run(
                directory,
                {
                    **base,
                    "state": "failed",
                    "complete": False,
                    "error": message,
                    "progress": {"stage": "failed", "label": message, "completed": 0, "total": 0},
                },
            )
        if raise_errors:
            if isinstance(exc, VisionError):
                raise
            raise VisionError(message, 503) from exc
    finally:
        _sweep(directory)
        _run_lock.release()


def create_run(
    data: bytes,
    filename: str,
    kind: str,
    engine: str = "general",
    frames: int = 6,
    handoff: str | None = None,
):
    result = start_run(data, filename, kind, handoff)
    return finish_run(result["id"], engine, frames, raise_errors=True)


def append_review(run_id, reviewer, decision, note):
    get_run(run_id, verify_original=True)
    with _review_lock:
        path = run_dir(run_id) / "reviews.json"
        previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        entry = {
            "id": str(uuid.uuid4()),
            "reviewer": reviewer,
            "decision": decision,
            "note": note,
            "created": datetime.now(UTC).isoformat(),
            "previous_sha256": hashlib.sha256(canonical(previous)).hexdigest(),
        }
        previous.append(entry)
        atomic_json(path, previous)
    return entry


def report_text(run):
    summary = run.get("summary", {})
    lines = [
        "LexFlow 本地内容检测与复核记录",
        "",
        f"文件：{run['filename']}",
        f"记录编号：{run['id']}",
        f"检测时间（UTC）：{run['created']}",
        f"执行方式：{run['execution']}",
        "",
        summary.get("title", run["state"]),
        "模型分数未经校准；本记录用于技术线索复核。",
        "",
    ]
    if run.get("error"):
        lines.append(run["error"])
    if run.get("cross_check"):
        check = run["cross_check"]
        lines.extend(
            [
                "双模型交叉复核（分数分别保留）",
                f"一致采样：{check['agreement_samples']}/{check['samples']}；相反判断采样：{check['opposed_samples']}",
            ]
        )
        for key, item in check["models"].items():
            lines.append(
                f"{key} 中位分数：{item['median']}；高分 {item['high']}，低分 {item['low']}"
            )
    if "median" in summary:
        label = "SigLIP 中位分数（双模型不取平均）" if run.get("cross_check") else "中位分数"
        lines.extend(
            [
                f"{label}：{summary['median']}",
                f"高分：{summary.get('high', 0)}；低分：{summary.get('low', 0)}；不确定：{summary.get('uncertain', 0)}",
            ]
        )
    if run["kind"] == "audio" and run.get("segments"):
        lines.extend(
            [
                f"有效片段覆盖：{summary['coverage']:.1%}；排除片段：{summary['excluded']}",
                "",
                "时间段（秒） | 分数 | 语音占比 | 排除原因 | PCM SHA-256",
            ]
        )
        lines += [
            f"{s['start']:.3f}–{s['end']:.3f} | {s['score'] if s['score'] is not None else '—'} | {s['speech_fraction']:.1%} | {s['excluded_reason'] or '—'} | {s['pcm_sha256']}"
            for s in run["segments"]
        ]
    if run.get("frames"):
        if run.get("cross_check"):
            lines.extend(["", "时间（秒） | SigLIP / Community | 复核区间 | 帧 SHA-256"])
            lines += [
                f"{f['time']:.3f} | {f['model_scores']['general']:.6f} / {f['model_scores']['community']:.6f} | {f['band']} | {f['frame_sha256']}"
                for f in run["frames"]
            ]
        else:
            lines.extend(["", "时间（秒） | 分数 | 帧 SHA-256"])
            lines += [
                f"{f['time']:.3f} | {f['synthetic_score']:.6f} | {f['frame_sha256']}"
                for f in run["frames"]
            ]
    if run.get("excluded_samples"):
        lines += [
            "",
            "排除的视觉采样",
            *[f"{f['time']:.3f} 秒：{f['reason']}" for f in run["excluded_samples"]],
        ]
    lines.extend(
        [
            "",
            "检测范围与限制",
            *run.get("limitations", []),
            "",
            "完整性与模型来源",
            f"原件 SHA-256：{run['source_sha256']}",
            f"结果 SHA-256：{run['result_sha256']}",
        ]
    )
    for key in ["model", "vad_model", "face_model"]:
        if key in run:
            model = run[key]
            lines += [
                f"模型：{model['name']}",
                f"版本：{model['revision']}",
                f"模型 SHA-256：{model['sha256']}",
                f"来源：{model['source']}",
                f"许可：{model['license']}",
            ]
            for component in model.get("components", []):
                lines += [
                    f"组成模型：{component['name']}",
                    f"版本：{component['revision']}",
                    f"模型 SHA-256：{component['sha256']}",
                    f"来源：{component['source']}",
                ]
    lines.extend(["", "人工复核（追加记录）"])
    lines.append(f"复核历史 SHA-256：{run.get('review_history_sha256', '')}")
    lines += [
        f"{r['created']} | {r['reviewer']} | {r['decision']}\n{r['note']}"
        for r in run.get("reviews", [])
    ] or ["尚未人工复核。"]
    return "\n".join(lines)


def report_html(run):
    text = html.escape(report_text(run))
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>LexFlow 检测记录</title>
<style>body{{font:14px/1.8 "Times New Roman","SimSun","Songti SC",serif;color:#24382d;max-width:1000px;margin:40px auto;padding:24px}}
header{{border-bottom:2px solid #285f4b;padding-bottom:20px}}h1{{font-size:24px}}pre{{font:inherit;white-space:pre-wrap;overflow-wrap:anywhere}}
button{{padding:10px 18px;background:#285f4b;color:white;border:0;border-radius:6px}}@page{{size:A4;margin:18mm}}@media print{{body{{margin:0;padding:0}}button{{display:none}}}}</style>
<header><h1>本地内容检测与复核记录</h1><p>LexFlow · 服务端保存的检测结果</p><button onclick="window.print()">打印 / 保存 PDF</button></header><pre>{text}</pre></html>"""


def report_bundle(run_id):
    from .forensic_pdf import render_forensic_pdf

    run = get_run(run_id, verify_original=True)
    contents = {
        "result.json": canonical(run),
        "report.txt": report_text(run).encode("utf-8"),
        "report.html": report_html(run).encode("utf-8"),
        "report.pdf": render_forensic_pdf(run),
        "original/" + run["filename"]: (run_dir(run_id) / "original.media").read_bytes(),
    }
    for index, frame in enumerate(run.get("frames", []), 1):
        contents[f"frames/{index:04d}.jpg"] = base64.b64decode(frame["thumbnail"].split(",")[1])
        for face_index, face in enumerate(frame.get("faces", []), 1):
            contents[f"faces/{index:04d}-{face_index:02d}.jpg"] = base64.b64decode(
                face["crop"].split(",")[1]
            )
    checksums = (
        "\n".join(f"{hashlib.sha256(data).hexdigest()}  {name}" for name, data in contents.items())
        + "\n"
    )
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as package:
        for name, data in contents.items():
            package.writestr(name, data)
        package.writestr("SHA256SUMS.txt", checksums)
    return stream.getvalue()
