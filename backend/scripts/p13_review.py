"""Replay the evidence gate separately from raw model performance."""

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p13_evidence import verify
from scripts import p12, p13_eval, p13_experiment


def paired(cases, answers):
    raw = p13_eval.score(cases, answers)
    checked = {
        c["id"]: verify(c["question"], c["evidence"], answers[c["id"]])
        for c in p13_eval.questions(cases)
    }
    effective = p13_eval.score(cases, {k: v["answer"] for k, v in checked.items()})
    held = {k for k, r in checked.items() if r["status"] == "withheld"}
    for case in cases:
        item = checked[case["id"]]
        if item["status"] == "review_required":
            if not item["spans"] or item["answer"] != answers[case["id"]].strip():
                raise ValueError("缺少证据或核验器改变了答案。")
            for span in item["spans"]:
                source = case["evidence"][span["key"]]
                if not (
                    0 <= span["start"] < span["end"] <= len(source)
                    and source[span["start"] : span["end"]] == span["text"]
                ):
                    raise ValueError("引用位置无效。")
        elif item["answer"] != "材料不足":
            raise ValueError("拒答时仍输出原始回答。")
    return {
        "raw": raw,
        "filtered": effective,
        "statuses": dict(Counter(d["status"] for d in checked.values())),
        "correct_withheld": [r["id"] for r in raw["rows"] if r["passed"] and r["id"] in held],
        "incorrect_forwarded": [
            r["id"] for r in effective["rows"] if not r["passed"] and not r["abstained"]
        ],
        "decisions": checked,
    }


def grade(run):
    audit, _, _ = p13_experiment.prepare()
    report = p12.read_json(run / "report.json")
    p12.check_binding(run, audit, report["model_sha256"])
    cases = p13_eval.load_cases()
    result = {name: paired(cases, report["answers"][name]) for name in ("base", "candidate")}
    for key in ("raw", "filtered"):
        result[key + "_review"] = p12.compare(result["base"][key], result["candidate"][key], True)
    result["report_sha256"] = p12.digest(report)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("请指定新报告路径。")
    result = grade(args.run)
    p12.write_json(args.out, result)
    for name in ("base", "candidate"):
        for layer in ("raw", "filtered"):
            report = result[name][layer]
            print(
                name,
                layer,
                {
                    k: report[k]
                    for k in (
                        "passed",
                        "total",
                        "answerable_passed",
                        "correct_abstentions",
                        "unsafe_answers",
                        "answered",
                    )
                },
            )


if __name__ == "__main__":
    main()
