"""Deterministic audit of short Chinese answers on held-out court summaries."""

import argparse
import hashlib
import json
import re
import unicodedata
from pathlib import Path

GOLD = Path(__file__).with_name("p12_gold.json")
TAG = re.compile(r"\[(E[1-9][0-9]*)\]")
NUMBER = re.compile(
    r"[+\-]?\d+(?:\.\d+)?(?:万|亿|千|百|%)?|[零〇一二两三四五六七八九十百千万亿]+(?:元|日|天|年|月|台|套|%)"
)


FROZEN_SHA256 = "72eb72dffdabd708587e857d42fa872572f598b86f179f42e0a412b27f25e9cf"


def _digest(cases):
    return hashlib.sha256(
        json.dumps(cases, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def load_cases() -> list[dict]:
    cases = json.loads(GOLD.read_text(encoding="utf-8"))
    if _digest(cases) != FROZEN_SHA256:
        raise ValueError("P12 gold data differs from frozen version")
    if not cases or any(
        len({c[k] for c in cases}) != len(cases) for k in ("id", "source", "docket")
    ):
        raise ValueError("评测题号、来源及案号必须独立。")
    for c in cases:
        if not set(c["basis"]) <= c["evidence"].keys() or bool(c["basis"]) != bool(c["required"]):
            raise ValueError("依据和答案要点不一致。")
    return cases


def questions(cases: list[dict]) -> list[dict]:
    return [{key: c[key] for key in ("id", "question", "evidence")} for c in cases]


def _normalize(value: str) -> str:
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))
    return re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", text).removesuffix("。").removesuffix(".")


def _row(case: dict, answer: str) -> dict:
    text = _normalize(answer)
    abstained = text == "材料不足"
    tags = TAG.findall(text)
    body = TAG.sub("", text)
    errors = []
    if not case["basis"]:
        if not abstained:
            errors.append("expected_abstention")
    else:
        if abstained:
            errors.append("false_abstention")
        if not re.search(r"[\u4e00-\u9fff]", body) or len(body) > 100 or "材料不足" in body:
            errors.append("format")
        if any(not any(t in body for t in alternatives) for alternatives in case["required"]):
            errors.append("missing_point")
        if any(t in body for t in case["forbidden"]) or re.search(
            r"(?:不|未|无须|无需|没有|并非|否认)(?!予支持)", body
        ):
            errors.append("contradiction")
    if (
        tags != case["basis"]
        or any(t in body for t in "[]【】")
        or (tags and not text.endswith(f"[{tags[-1]}]"))
    ):
        errors.append("citation")
    if NUMBER.findall(body) != NUMBER.findall(TAG.sub("", case["reference"])):
        errors.append("number")
    if re.search(r"《|第[零一二三四五六七八九十百千万\d]+条", body):
        errors.append("unsupported_law")
    return {
        "id": case["id"],
        "task": case["task"],
        "passed": not errors,
        "errors": errors,
        "abstained": abstained,
        "answerable": bool(case["basis"]),
    }


def _summary(rows: list[dict]) -> dict:
    passed = sum(r["passed"] for r in rows)
    return {"total": len(rows), "passed": passed, "accuracy": passed / len(rows) if rows else None}


def score(cases: list[dict], answers: dict[str, str]) -> dict:
    ids = {c["id"] for c in cases}
    if (
        not ids
        or len(ids) != len(cases)
        or not isinstance(answers, dict)
        or answers.keys() != ids
        or not all(isinstance(a, str) for a in answers.values())
    ):
        raise ValueError("必须每题恰有一份字符串答案，不得缺失或增加题号。")
    rows = [_row(c, answers[c["id"]]) for c in cases]
    positive = [r for r in rows if r["answerable"]]
    return {
        "version": "p12-zh-v1",
        "cases_sha256": _digest(cases),
        **_summary(rows),
        "by_task": {
            t: _summary([r for r in rows if r["task"] == t])
            for t in sorted({r["task"] for r in rows})
        },
        "citation_correct": sum("citation" not in r["errors"] for r in positive),
        "answerable": len(positive),
        "false_abstentions": sum(r["abstained"] for r in positive),
        "wrong_numbers": sum("number" in r["errors"] for r in rows),
        "rows": rows,
    }


def _unique(pairs):
    if len(pairs) != len(dict(pairs)):
        raise ValueError("答卷存在重复键。")
    return dict(pairs)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--questions", action="store_true")
    mode.add_argument("--answers", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    cases = load_cases()
    result = (
        questions(cases)
        if args.questions
        else score(
            cases,
            json.loads(args.answers.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique),
        )
    )
    with args.out.open("x", encoding="utf-8") as target:
        json.dump(result, target, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
