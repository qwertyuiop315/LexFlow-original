"""Read-only projections of completed LexFlow media runs. No inference or writes."""

import math
from fastapi import HTTPException
from ..services import forensic_runs as runs
from ..services.local_vision import VisionError
from ..models import EvidenceArtifact


def permitted(db, case_id):
    if case_id is None:
        return None
    return {
        row[0]
        for row in db.query(EvidenceArtifact.derived_sha256).filter(
            EvidenceArtifact.case_id == case_id,
            EvidenceArtifact.deleted_at.is_(None),
            EvidenceArtifact.artifact_type == "detection",
            EvidenceArtifact.created_by == "local-forensics",
        )
    }


def records(db, case_id):
    allowed = permitted(db, case_id)
    return [
        r
        for r in runs.list_runs()
        if r["state"] == "complete"
        and (allowed is None or r["result_sha256"] in allowed)
    ]


def read_record(db, case_id, record_id):
    try:
        run = runs.get_run(str(record_id))
    except VisionError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    allowed = permitted(db, case_id)
    if allowed is not None and run["result_sha256"] not in allowed:
        raise HTTPException(404, "该案件中没有此检测记录")
    if (
        run["state"] != "complete"
        or not run.get("complete")
        or run["id"] != str(record_id)
    ):
        raise HTTPException(409, "仅可引用已完成的检测记录")
    return run, runs.run_dir(str(record_id)) / "original.media"


def project(run):
    """Only pass measurements, never thumbnails, reviewer text or local paths."""
    data = {
        k: run[k]
        for k in (
            "id",
            "kind",
            "source_sha256",
            "result_sha256",
            "created",
            "duration",
            "model",
            "limitations",
            "summary",
        )
    }
    data["engine"] = run.get("engine") or run["model"]["id"]
    data["sampling"] = run.get("sampling") or run.get("method")
    data["points"] = []
    audio = run["kind"] == "audio"
    for frame in run["segments" if audio else "frames"]:
        if audio:
            scores = {"aasist": frame["score"]} if frame["score"] is not None else {}
            point = dict(
                start=frame["start"],
                end=frame["end"],
                sha256=frame["pcm_sha256"],
                input_sha256=frame["model_input_sha256"],
                reason=frame.get("excluded_reason"),
                padded=frame.get("repeated_padding"),
            )
        else:
            scores = frame.get("model_scores") or {
                run["engine"]: frame["synthetic_score"]
            }
            point = dict(
                start=frame["time"],
                index=frame["index"],
                sha256=frame.get("original_frame_sha256", frame["frame_sha256"]),
                input_sha256=frame["frame_sha256"],
                box=frame.get("box"),
            )
        if any(not math.isfinite(v) or not 0 <= v <= 1 for v in scores.values()):
            raise ValueError("score")
        data["points"].append(dict(**point, scores=scores, band=frame["band"]))
    for omitted in run.get("excluded_samples", []):
        data["points"].append(
            dict(
                start=omitted["time"],
                reason=omitted["reason"],
                scores={},
                band="excluded",
            )
        )
    data["points"].sort(key=lambda p: p["start"])
    return data
