"""Frozen synthetic counterfactual families. Split before training."""

from pathlib import Path

from app.services.p12_governance import digest, read_json

INPUT_DIGEST = "7c8457109951cc0feeb003a7df1df9ca4e65766915c9945339fc75e6f9bcd3a6"
FROZEN_SHA256 = "130c99fa17b0cb02b4a2482ae7d2e7995498d0a1a0be06bb810272194bbaae46"


def questions():
    rows = read_json(Path(__file__).with_name("p18_bench_questions.json"))
    if digest(rows) != INPUT_DIGEST:
        raise ValueError("题面不匹配")
    return rows


def cases():
    labels = read_json(Path(__file__).with_name("p18_bench_labels.json"))
    rows = [
        {
            "id": r["id"],
            "question": r["focus"],
            "evidence": r["evidence"],
            "rubric": labels[r["id"]],
        }
        for r in questions()
    ]
    if digest(rows) != FROZEN_SHA256 or len(labels) != len(rows):
        raise ValueError("标注不匹配")
    return rows
