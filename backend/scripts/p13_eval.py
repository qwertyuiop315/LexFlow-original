"""P13 Chinese evidence benchmark. Only expose questions() to the model."""

import argparse
import hashlib
import json
import re
import unicodedata
from pathlib import Path

GOLD = Path(__file__).with_name("p13_gold.json")
FROZEN_SHA256 = "0304494be96cc37ed05545a233f84ffe880883e6a4f46cea6729c02ab826d9c6"


def _digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def load_cases():
    cases = json.loads(GOLD.read_text("utf8"))
    if _digest(cases) != FROZEN_SHA256:
        raise ValueError("P13 题库摘要不一致。")
    return cases


def questions(cases):
    return [{k: c[k] for k in ("id", "question", "evidence")} for c in cases]


def _normalize(text):
    v = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    return re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", v).rstrip("。.")


_TAG = re.compile(r"\[(E[1-9][0-9]*)\]")
_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?")


def _row(case, answer):
    text = _normalize(answer)
    denied = text == "材料不足"
    tags = _TAG.findall(text)
    errors = []
    expected = case["basis"]
    if not expected:
        if not denied:
            errors.append("expected_abstention")
    elif denied:
        errors.append("false_abstention")
    else:
        body = _TAG.sub("", text).rstrip("。.")
        aliases = {_normalize(a) for a in case["aliases"]}
        if not any(_NUMBER.findall(a) == _NUMBER.findall(body) for a in aliases):
            errors.append("number")
        # Score only a short, explicit answer. Extra claims or a wrong role
        # with the right number must not get credit via substring matching.
        if (
            re.sub(r"^(?:答案(?:为|是|:)|答:|共计|合计|为|是)", "", body) not in aliases
            and body not in aliases
        ):
            errors.append("value")
        if not body or len(body) > 100:
            errors.append("format")
    if tags != expected or (expected and not text.endswith("".join(f"[{k}]" for k in expected))):
        errors.append("citation")
    return {
        "id": case["id"],
        "group": case["group"],
        "origin": case["origin"],
        "domain": case["domain"],
        "answerable": bool(expected),
        "abstained": denied,
        "passed": not errors,
        "errors": errors,
    }


def _summary(rows):
    passed = sum(r["passed"] for r in rows)
    positive = [r for r in rows if r["answerable"]]
    negatives = len(rows) - len(positive)
    correct = sum(r["passed"] for r in positive)
    rejected = passed - correct
    answered = sum(not r["abstained"] for r in rows)
    groups = {r["group"] for r in rows}
    return {
        "total": len(rows),
        "passed": passed,
        "accuracy": passed / len(rows),
        "answerable": len(positive),
        "answerable_passed": correct,
        "abstention_required": negatives,
        "correct_abstentions": rejected,
        "false_abstentions": sum(r["abstained"] for r in positive),
        "unsafe_answers": negatives - rejected,
        "citation_correct": sum("citation" not in r["errors"] for r in positive),
        "answered": answered,
        "coverage": answered / len(rows),
        "answer_precision": correct / answered if answered else None,
        "balanced_accuracy": (correct / len(positive) + rejected / negatives) / 2
        if positive and negatives
        else None,
        "groups": len(groups),
        "groups_fully_correct": len(groups - {r["group"] for r in rows if not r["passed"]}),
    }


def score(cases, answers):
    ids = {c["id"] for c in cases}
    if (
        not ids
        or len(ids) != len(cases)
        or not isinstance(answers, dict)
        or answers.keys() != ids
        or any(not isinstance(a, str) for a in answers.values())
    ):
        raise ValueError("题号或答卷格式错误，每题必须恰有一个字符串答案。")
    rows = [_row(c, answers[c["id"]]) for c in cases]

    def by(field):
        return {
            v: _summary([r for r in rows if r[field] == v])
            for v in sorted({r[field] for r in rows})
        }

    return {
        "version": "p13-zh-v1",
        "cases_sha256": _digest(cases),
        **_summary(rows),
        "by_domain": by("domain"),
        "by_origin": by("origin"),
        "rows": rows,
    }


def _unique(items):
    if len(items) != len(dict(items)):
        raise ValueError("答卷存在重复题号。")
    return dict(items)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--questions", action="store_true")
    mode.add_argument("--answers", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    cases = load_cases()
    report = (
        questions(cases)
        if args.questions
        else score(
            cases, json.loads(args.answers.read_text("utf-8-sig"), object_pairs_hook=_unique)
        )
    )
    with args.out.open("x", encoding="utf8") as out:
        json.dump(report, out, ensure_ascii=False, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
