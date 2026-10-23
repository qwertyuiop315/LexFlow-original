"""Fetch attributed public examples and exercise the running local backend.

These are functional examples, not an independent accuracy benchmark. Sample
selection is fixed before inference, and inconclusive results stay inconclusive.
Run with backend/.venv/Scripts/python.exe on Windows, with the app running.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import sys
import tarfile
import time
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parents[1]
HIDF_REV = "0319a5ab688d5e2e2a41cd8ae427b7b03fd1bb0f"
SD_REV = "21f890f9da3cfbeaba8e2ac3c425ee9e998d5229"
COG_REV = "7a1af7154511e0ce4e4be8d62faa8c5e5a3532d2"
F5_PAGE = "https://swivid.github.io/F5-TTS/"
SKIMAGE_PAGE = "https://scikit-image.org/docs/stable/api/skimage.data.html"


def save(path: Path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)


def sha(data: bytes):
    return hashlib.sha256(data).hexdigest()


def selection():
    samples = []

    def add(key, filename, kind, label, family, url, page, basis, engines, license_note, **extra):
        samples.append(dict(key=key, filename=filename, kind=kind, label=label,
                            family=family, url=url, source_page=page, label_basis=basis,
                            engines=engines, license_note=license_note, **extra))

    for name, license_note in [("astronaut", "NASA public domain"), ("coffee", "CC0, Rachel Michetti"),
                               ("chelsea", "CC0, Stefan van der Walt")]:
        add("photo-" + name, "photo-" + name + ".png", "image", "real", "scikit-image photographs",
            f"https://raw.githubusercontent.com/scikit-image/scikit-image/v0.19.3/skimage/data/{name}.png",
            SKIMAGE_PAGE + "#skimage.data." + name, "Official data documentation identifies the photograph and photographer.",
            ["general", "community"] + (["face"] if name == "astronaut" else []), license_note, revision="v0.19.3")
    for number in ["000002025", "000002035"]:
        add("sd-" + number, "sd-" + number + ".png", "image", "synthetic", "Stable Diffusion v1",
            f"https://raw.githubusercontent.com/CompVis/stable-diffusion/{SD_REV}/assets/stable-samples/txt2img/{number}.png",
            f"https://github.com/CompVis/stable-diffusion/blob/{SD_REV}/README.md#text-to-image-with-stable-diffusion",
            "Official txt2img generated sample directory; README explains the generated examples.",
            ["general", "community"], "Repository CreativeML OpenRAIL-M; local research examples, no separate media clearance claimed.", revision=SD_REV)
    for name in ["c01287_c01260", "c01291_c01313", "c01292_c01349"]:
        add("hidf-" + name, "hidf-" + name + ".jpg", "image", "synthetic", "HiDF face swaps",
            f"https://raw.githubusercontent.com/DSAIL-SKKU/HiDF/{HIDF_REV}/samples/images/{name}.jpg",
            f"https://github.com/DSAIL-SKKU/HiDF/blob/{HIDF_REV}/README.md",
            "Authors explicitly describe samples/images as 100 deepfake images.",
            ["face", "general"], "CC BY-NC 4.0; research use", revision=HIDF_REV)
    for number, asset in [(1, "cf5953ea-96d3-48fd-9907-c4708752c714"), (2, "fe0a78e6-b669-4800-8cf0-b5f9b5145b52")]:
        add(f"cogvideo-5b-{number}", f"cogvideo-5b-{number}.mp4", "video", "synthetic", "CogVideoX-5B",
            "https://github.com/user-attachments/assets/" + asset,
            f"https://github.com/zai-org/CogVideo/blob/{COG_REV}/README.md#gallery",
            "First two videos in the authors' CogVideoX-5B generated gallery, in README order.",
            ["general", "community"], "Public research gallery; standalone video redistribution permission not inferred from code/model license.", revision=COG_REV)
    add("hidf-video-51", "hidf-video-51.mp4", "video", "synthetic", "HiDF face swaps",
        f"https://raw.githubusercontent.com/DSAIL-SKKU/HiDF/{HIDF_REV}/samples/videos/51.mp4",
        f"https://github.com/DSAIL-SKKU/HiDF/blob/{HIDF_REV}/README.md",
        "Authors explicitly describe samples/videos as 10 deepfake videos.",
        ["face", "general"], "CC BY-NC 4.0; research use", revision=HIDF_REV)
    benchmark = json.loads((REPO / "frontend/lib/aigc-benchmarks.json").read_text(encoding="utf-8"))
    for key in ["stall-msr-vtt-6282", "stall-msr-vtt-6501"]:
        row = next(r for r in benchmark if r["id"] == key)
        add(key, key + ".mp4", "video", "real", "MSR-VTT via STALL",
            row["source"].replace("https://github.com/", "https://raw.githubusercontent.com/").replace("/blob/", "/"),
            row["label_source"], "Author-provided real/MSR-VTT folder and demo videos.csv label.",
            ["general", "community"], row["license"] + "; research use", revision=row["revision"], expected_sha256=row["sha256"])
    for language, numbers in [("zh", [1, 2, 3]), ("en", [1, 2])]:
        for number in numbers:
            relative = f"audios/zero_shot/seedtts_ref_{language}_{number}_gen_{language}.wav"
            add(f"f5-{language}-{number}", f"f5-{language}-{number}.wav", "audio", "synthetic", "F5-TTS " + language.upper(),
                F5_PAGE + relative, F5_PAGE, "Same Language Generation column, not the reference/prompt column; page explicitly identifies F5-TTS generation.",
                ["audio"], "Demo page states research demonstration purposes only; local research use.", language=language)
    for number in [1, 2, 3]:
        member = f"LibriSpeech/test-clean/6930/75918/6930-75918-{number:04d}.flac"
        add(f"librispeech-{number}", f"librispeech-{number}.flac", "audio", "real", "LibriSpeech test-clean",
            "https://www.openslr.org/resources/12/test-clean.tar.gz", "https://www.openslr.org/12",
            "OpenSLR describes LibriSpeech as read English speech from LibriVox audiobooks; consecutive utterances from one speaker/chapter.",
            ["audio"], "CC BY 4.0", archive_member=member, language="en")
    add("ocr-rapid", "ocr-rapid.jpg", "ocr", "text", "RapidOCR mixed Chinese/English/numbers",
        "https://github.com/RapidAI/RapidOCR/releases/download/v1.1.0/ch_en_num.jpg",
        "https://github.com/RapidAI/RapidOCR", "Official OCR test image referenced by the project's usage examples.",
        ["ocr"], "Public project test asset; no separate media clearance claimed.")
    add("ocr-page", "ocr-page.png", "ocr", "text", "scikit-image scanned English page",
        "https://raw.githubusercontent.com/scikit-image/scikit-image/v0.19.3/skimage/data/page.png",
        SKIMAGE_PAGE + "#skimage.data.page", "Official documentation identifies this as a scanned page.",
        ["ocr"], "scikit-image public test image; see upstream data documentation.", revision="v0.19.3")
    add("ocr-paddle", "ocr-paddle.jpg", "ocr", "text", "PaddleOCR Chinese sample",
        "https://raw.githubusercontent.com/PaddlePaddle/PaddleOCR/release/2.7/doc/imgs/11.jpg",
        "https://github.com/PaddlePaddle/PaddleOCR/tree/release/2.7/doc/imgs", "Official project's documentation image; text checked visually for this test.",
        ["ocr"], "Public documentation test asset; no separate media clearance claimed.", revision="release/2.7")
    return samples


def fetch_one(sample, output):
    path = output / "samples" / sample["filename"]
    old = output / "sources" / (sample["key"] + ".json")
    if path.exists() and old.exists():
        cached = json.loads(old.read_text(encoding="utf-8"))
        if sha(path.read_bytes()) == cached["sha256"]:
            return cached
    if "archive_member" in sample:
        raise ValueError("Archive files must use the archive stream")
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        with client.stream("GET", sample["url"]) as response:
            response.raise_for_status()
            chunks, length = [], 0
            limit = 50 * 1024 * 1024 if sample["kind"] == "video" else 15 * 1024 * 1024
            for chunk in response.iter_bytes():
                length += len(chunk)
                if length > limit:
                    raise ValueError("Public sample exceeds bounded download limit")
                chunks.append(chunk)
            data = b"".join(chunks)
            content_type = response.headers.get("content-type")
    if sample.get("expected_sha256") and sha(data) != sample["expected_sha256"]:
        raise ValueError("Pinned source checksum changed")
    if sample["kind"] in {"image", "ocr"}:
        from PIL import Image
        with Image.open(BytesIO(data)) as image:
            image.verify()
    path.write_bytes(data)
    result = dict(sample, sha256=sha(data), bytes=len(data), content_type=content_type,
                  fetched_at=datetime.now(timezone.utc).isoformat(), download_state="complete")
    save(old, result)
    return result


def fetch_archive(samples, output):
    pending = {}
    for sample in samples:
        source_path = output / "sources" / (sample["key"] + ".json")
        media_path = output / "samples" / sample["filename"]
        valid = source_path.exists() and media_path.exists()
        if valid:
            cached = json.loads(source_path.read_text(encoding="utf-8"))
            valid = sha(media_path.read_bytes()) == cached["sha256"]
        if not valid:
            pending[sample["archive_member"]] = sample
    if pending:
        with urllib.request.urlopen(next(iter(pending.values()))["url"], timeout=45) as response:
            with tarfile.open(fileobj=response, mode="r|gz") as archive:
                for member in archive:
                    if member.name not in pending:
                        continue
                    sample = pending.pop(member.name)
                    if not member.isfile() or member.size > 15 * 1024 * 1024:
                        raise ValueError("Unexpected LibriSpeech member")
                    data = archive.extractfile(member).read()
                    (output / "samples" / sample["filename"]).write_bytes(data)
                    save(output / "sources" / (sample["key"] + ".json"), dict(sample, sha256=sha(data), bytes=len(data),
                         content_type="audio/flac", fetched_at=datetime.now(timezone.utc).isoformat(), download_state="complete"))
                    print(f"FETCH {sample['key']} {len(data)} bytes", flush=True)
                    if not pending:
                        break
        if pending:
            raise ValueError("LibriSpeech members not found")
    return [json.loads((output / "sources" / (s["key"] + ".json")).read_text(encoding="utf-8")) for s in samples]


def outcome(label, band):
    if band not in {"high", "low"}:
        return "inconclusive"
    if label == "synthetic":
        return "detected" if band == "high" else "missed"
    return "no_signal" if band == "low" else "false_alarm"


def run_sample(client, base, sample, engine, output, force=False):
    result_path = output / "results" / f"{sample['key']}--{engine}.json"
    if result_path.exists() and not force:
        saved = json.loads(result_path.read_text(encoding="utf-8"))
        if saved.get("source_sha256") == sample["sha256"] and saved.get("state", "complete") == "complete":
            return saved
    data = (output / "samples" / sample["filename"]).read_bytes()
    started = time.perf_counter()
    endpoint = "/vision/ocr/recognize" if engine == "ocr" else "/vision/forensics/runs"
    form = None if engine == "ocr" else dict(kind=sample["kind"], engine="general" if engine == "audio" else engine, frames="6")
    response = client.post(base + endpoint, files={"file": (sample["filename"], data)}, data=form)
    response.raise_for_status()
    result = response.json()
    if result["source_sha256"] != sample["sha256"]:
        raise ValueError("Backend source hash does not match fetched original")
    if engine != "ocr":
        if result.get("state") != "complete":
            raise ValueError(f"Backend run failed: {result.get('error')}")
        retained = client.get(base + f"/vision/forensics/runs/{result['id']}/original")
        retained.raise_for_status()
        if sha(retained.content) != sample["sha256"]:
            raise ValueError("Retained backend original does not match")
    save(result_path, result)
    print(json.dumps(dict(sample=sample["key"], engine=engine, summary=result.get("summary"),
                          text=result.get("raw_text", "")[:100], seconds=round(time.perf_counter() - started, 2)), ensure_ascii=False), flush=True)
    return result


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:8785")
    parser.add_argument("--fetch-only", action="store_true")
    parser.add_argument("--rerun", action="store_true", help="Run inference again even when successful local result files exist; downloads remain hash-checked and cached.")
    args = parser.parse_args()
    output = args.output.resolve()
    for name in ["samples", "sources", "results", "exports"]:
        (output / name).mkdir(parents=True, exist_ok=True)
    samples = selection()
    save(output / "selection-before-inference.json", samples)
    sources, failures = [], []
    direct = [s for s in samples if "archive_member" not in s]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        tasks = {executor.submit(fetch_one, s, output): s for s in direct}
        for task in concurrent.futures.as_completed(tasks):
            sample = tasks[task]
            try:
                sources.append(task.result())
                print(f"FETCH {sample['key']} complete", flush=True)
            except Exception as error:
                failures.append(dict(sample=sample["key"], stage="download", error=str(error)))
                print(f"FETCH {sample['key']} FAILED: {error}", flush=True)
    try:
        sources.extend(fetch_archive([s for s in samples if "archive_member" in s], output))
    except Exception as error:
        failures.append(dict(sample="librispeech", stage="download", error=str(error)))
    order = {s["key"]: i for i, s in enumerate(samples)}
    sources.sort(key=lambda s: order[s["key"]])
    save(output / "sources.json", sources)
    save(output / "failures.json", failures)
    if args.fetch_only:
        print(f"Downloaded {len(sources)} / {len(samples)} samples into {output}", flush=True)
        return
    records = []
    with httpx.Client(timeout=httpx.Timeout(300, connect=10)) as client:
        client.get(args.base_url + "/health").raise_for_status()
        for sample in sources:
            for engine in sample["engines"]:
                try:
                    result = run_sample(client, args.base_url.rstrip("/"), sample, engine, output, force=args.rerun)
                    row = dict(sample=sample["key"], family=sample["family"], kind=sample["kind"], label=sample["label"],
                               engine=engine, source_sha256=sample["sha256"], processing_ms=result.get("processing_ms"),
                               result_file=f"results/{sample['key']}--{engine}.json", run_id=result.get("id"))
                    if engine == "ocr":
                        row.update(lines=result["parsed_json"]["line_count"], method=result["parsed_json"]["extraction_method"],
                                   characters=len(result["raw_text"]), outcome="recognized")
                        (output / "results" / f"{sample['key']}--ocr.txt").write_text(result["raw_text"], encoding="utf-8")
                    else:
                        row.update(summary=result["summary"], outcome=outcome(sample["label"], result["summary"]["band"]))
                    records.append(row)
                except Exception as error:
                    failures.append(dict(sample=sample["key"], engine=engine, stage="inference", error=str(error)))
                    print(f"RUN {sample['key']} {engine} FAILED: {error}", flush=True)
                save(output / "summary.json", dict(scope="公开便利样本功能测试；非独立准确率评估，训练集重叠未知，同一素材多模型结果不可当作独立样本。",
                     sample_count=len(sources), completed_runs=len(records), records=records, failures=failures,
                     created_at=datetime.now(timezone.utc).isoformat(), base_url=args.base_url))
        for key, engine in [("f5-zh-1", "audio"), ("hidf-c01287_c01260", "face"), ("cogvideo-5b-1", "general")]:
            row = next((r for r in records if r["sample"] == key and r["engine"] == engine), None)
            if row:
                for fmt in ["pdf", "zip"]:
                    response = client.get(args.base_url + f"/vision/forensics/runs/{row['run_id']}/report", params={"format": fmt})
                    response.raise_for_status()
                    (output / "exports" / f"{key}--{engine}.{fmt}").write_bytes(response.content)
    save(output / "failures.json", failures)
    groups = defaultdict(Counter)
    for row in records:
        groups[(row["kind"], row["engine"], row["label"])][row["outcome"]] += 1
    for group, counts in groups.items():
        print(json.dumps(dict(group=group, counts=dict(counts)), ensure_ascii=False))
    print(f"COMPLETE {len(sources)} samples; {len(records)} runs; {len(failures)} failures", flush=True)


if __name__ == "__main__":
    main()
