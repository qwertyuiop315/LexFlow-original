"""Offline training only. Input files are fixed by SHA-1 Git object identifiers."""

import sys
import hashlib
import json
import re
from pathlib import Path
from collections import Counter
from style_model import ROOT, DIM, eligible, features, score

BLOBS = {
    "train": "40d1d2d44d90b485714b498bac31006e2a515772",
    "test_with_label": "44655ebbf8050c0ff6f6f7a9c153488d9000651a",
    "py": "e2fa2d8fcb311e62abfaaea841777e0a971f821e",
    "c": "82fdcd51a0c5036886f5bf55f871b90732493a93",
}


def rows(name):
    data = (Path(sys.argv[1]) / (name + ".json")).read_bytes()
    if (
        hashlib.sha1(("blob %d\0" % len(data)).encode() + data).hexdigest()
        != BLOBS[name]
    ):
        raise ValueError(name)
    return (
        json.loads(data)
        if data.startswith(b"[")
        else [json.loads(x) for x in data.splitlines()]
    )


def key(t):
    return hashlib.sha256(re.sub(r"\s+", "", t).encode()).hexdigest()


def split(lang):
    train = []
    test = []
    if lang == "cn":
        for name, dest in [("train", train), ("test_with_label", test)]:
            dest.extend((x["text"], x["label"]) for x in rows(name))
    else:
        for row in rows(lang):
            if row["label"] != 1:
                continue
            human = row["human_src"]
            machine = row["llm_src"]
            hold = int(key(human)[:8], 16) % 4 == 0
            if hold != (row["paraphrased_by"] == "gpt3.5"):
                continue
            if key(human) == key(machine):
                continue
            (test if hold else train).extend([(human, 0), (machine, 1)])
    seen = set()

    def unique(data):
        for t, y in data:
            k = key(t)
            if k in seen:
                continue
            seen.add(k)
            yield t, y

    return list(unique(train)), list(unique(test))


def fit(lang):
    from sklearn.linear_model import LogisticRegression
    from scipy.sparse import csr_matrix

    train, test = split(lang)
    indices = []
    values = []
    ptr = [0]
    labels = []
    for t, y in train:
        if not eligible(t, lang):
            continue
        x = features(t, lang)
        indices.extend(x)
        values.extend(x.values())
        ptr.append(len(indices))
        labels.append(y)
    matrix = csr_matrix((values, indices, ptr), shape=(len(labels), DIM))
    reg = LogisticRegression(
        C=5, class_weight="balanced", max_iter=300, random_state=42
    ).fit(matrix, labels)
    model = dict(bias=float(reg.intercept_[0]), coef=reg.coef_[0].round(8).tolist())
    data = json.dumps(model, separators=(",", ":")).encode()
    (ROOT / "models" / f"{lang}.json").write_bytes(data)
    count = Counter()
    for t, y in test:
        s = score(t, lang, model)
        if s is None or 0.2 < s < 0.8:
            count["abstain_ai" if y else "abstain_human"] += 1
        else:
            count[("tp" if y else "fp") if s >= 0.8 else ("fn" if y else "tn")] += 1
    tp, fp, tn, fn = [count[k] for k in ["tp", "fp", "tn", "fn"]]
    result = dict(
        training=len(labels),
        test=len(test),
        counts=dict(count),
        false_positive=fp / (fp + tn) if fp + tn else None,
        false_negative=fn / (tp + fn) if tp + fn else None,
        coverage=(tp + tn + fp + fn) / len(test),
        recall_all=tp / (tp + fn + count["abstain_ai"]),
        sha256=hashlib.sha256(data).hexdigest(),
    )
    print(lang, result, flush=True)
    return result


if __name__ == "__main__":
    (ROOT / "models").mkdir(exist_ok=True)
    results = {lang: fit(lang) for lang in ["cn", "c", "py"]}
    (ROOT / "models" / "evaluation.json").write_text(json.dumps(results, indent=2))
