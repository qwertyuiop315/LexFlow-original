"""Conservative agreement checks; never calibrate or average model probabilities."""

import hashlib
import json
from statistics import median

RULE = "two-model-agreement-v1-low0.2-high0.8"


def verification_model(manifest):
    components = [{"id": key, **manifest[key]} for key in ("general", "community")]
    identity = {
        "rule": RULE,
        "models": [
            {
                "id": item["id"],
                "sha256": item["sha256"],
                "preprocessor_sha256": item.get("preprocessor_sha256"),
            }
            for item in components
        ],
    }
    return {
        "id": "verify",
        "name": "SigLIP + Community · 双模型交叉复核",
        "components": components,
        "sha256": hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest(),
        "revision": RULE,
        "license": "Apache-2.0 + MIT",
        "source": components[0]["source"],
        "scope": "两种图像模型逐帧复核；有模型冲突或待定采样时整体待复核，未检测时序一致性。",
    }


def agreement_band(scores):
    if all(value >= 0.8 for value in scores.values()):
        return "high"
    if all(value <= 0.2 for value in scores.values()):
        return "low"
    return "uncertain"


def comparison_summary(frames):
    bands = [frame["band"] for frame in frames]
    band = (
        "insufficient"
        if not frames
        else "high"
        if all(b == "high" for b in bands)
        else "low"
        if all(b == "low" for b in bands)
        else "uncertain"
    )
    models = {}
    for engine in ("general", "community"):
        values = [frame["model_scores"][engine] for frame in frames]
        models[engine] = {
            "median": median(values) if values else None,
            "high": sum(v >= 0.8 for v in values),
            "low": sum(v <= 0.2 for v in values),
        }
    opposed = sum(
        (scores["general"] >= 0.8 and scores["community"] <= 0.2)
        or (scores["community"] >= 0.8 and scores["general"] <= 0.2)
        for scores in (frame["model_scores"] for frame in frames)
    )
    return {
        "rule": RULE,
        "band": band,
        "models": models,
        "opposed_samples": opposed,
        "agreement_samples": sum(b != "uncertain" for b in bands),
        "samples": len(frames),
    }
