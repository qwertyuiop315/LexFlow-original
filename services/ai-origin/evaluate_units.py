"""Run production segmentation on the held-out documents, with labels at source level."""

from train_style import split
from documents import analyze
from style_model import ROOT
from collections import Counter
import json


def evaluate(lang, local=True):
    _, test = split(lang)
    counts = Counter()
    for source, y in test:
        try:
            doc = analyze(
                source.encode(),
                "sample." + ("txt" if lang == "cn" else lang),
                test_local_scores=local,
            )["document"]
            units = doc["units"]
            if not local and lang != "cn":
                value = doc["file_score"]
                units = (
                    []
                    if value is None or 0.2 < value < 0.8
                    else [dict(score=value, reason="")]
                )
        except ValueError:
            units = []
        hits = [u["score"] for u in units if not u["reason"]]
        if not hits:
            counts["abstain_ai" if y else "abstain_human"] += 1
        elif max(hits) >= 0.8:
            counts["tp" if y else "fp"] += 1
        else:
            counts["fn" if y else "tn"] += 1
    return dict(total=len(test), counts=dict(counts))


if __name__ == "__main__":
    results = {lang: evaluate(lang) for lang in ("cn", "py", "c")}
    actual = {lang: evaluate(lang, False) for lang in ("py", "c")}
    actual["cn"] = results["cn"]
    print(actual)
    (ROOT / "models" / "workflow.json").write_text(json.dumps(actual, indent=2))
    (ROOT / "models" / "localization.json").write_text(json.dumps(results, indent=2))
