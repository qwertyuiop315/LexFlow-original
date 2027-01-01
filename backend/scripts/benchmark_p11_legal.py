"""Offline checks on paraphrases of adjudicated software cases. No database or gateway."""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path
from statistics import mean
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import agent_review, dossier_analysis

DATA = Path(__file__).with_name("p11_cases.json")
RETRIEVAL_GATE = {"recall_at_3": 0.90, "mrr": 0.85, "abstention": 1.0, "valid_spans": 1.0}
RETRIEVAL_GATE.update(precision_at_3=0.85, span_precision=0.85, exact_evidence=0.85)
COHORTS = {
    "original": (DATA, 8, "p11-public-v1"),
    "challenge": (DATA.with_name("p11_challenge.json"), 6, "p11-challenge-v1"),
}
ISSUE_GATE = {"accuracy": 0.75, "citation_f1": 0.75, "joint_exact": 0.625}


class Prediction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str
    answer: Literal["A", "B", "C"]
    basis: list[int] = Field(min_length=1, max_length=5)


def load(cohort="original"):
    path, count, _ = COHORTS[cohort]
    cases = json.loads(path.read_text("utf-8-sig"))
    if len(cases) != count or any(
        len({c[k] for c in cases}) != len(cases) for k in ("id", "source", "docket")
    ):
        raise ValueError("案例数量或标识错误")
    for c in cases:
        probes = c["probes"]
        valid = set(range(1, len(c["facts"]) + 1))
        if (
            len(probes) != 4
            or len({q for q, _ in probes}) != 4
            or sum(not ids for _, ids in probes) != 1
            or not c["basis"]
            or len(set(c["options"])) != 3
            or c["answer"] not in ("A", "B", "C")
            or any(
                len(set(ids)) != len(ids) or set(ids) - valid
                for _, ids in [*probes, ("", c["basis"])]
            )
        ):
            raise ValueError("题目或引文编号错误")
    return cases


def exam(cases):
    # Do not export court IDs, links, expected evidence, retrieval labels or decisions.
    return [
        {
            "id": c["id"],
            "facts": dict(enumerate(c["facts"], 1)),
            "issue": c["issue"],
            "options": dict(zip("ABC", c["options"], strict=True)),
        }
        for c in cases
    ]


def grade(rows, gate):
    domains = sorted({r["domain"] for r in rows})

    def summarize(group):
        return {key: mean(r[key] for r in group if key in r) for key in gate}

    metrics = summarize(rows)
    by_domain = {d: summarize([r for r in rows if r["domain"] == d]) for d in domains}
    failures = [
        f"{name}.{key}"
        for name, values in {"overall": metrics, **by_domain}.items()
        for key, limit in gate.items()
        if values[key] < limit
    ]
    return {
        "passed": not failures,
        "failed_gates": failures,
        "gate": gate,
        "metrics": metrics,
        "by_domain": by_domain,
        "rows": rows,
    }


def retrieve(cases):
    rows = []
    for c in cases:
        parts = [
            {"id": i, "document_id": i, "text": text, "start": 0, "end": len(text)}
            for i, text in enumerate(c["facts"], 1)
        ]
        data = dossier_analysis.analyze(parts)
        for event in data["events"]:
            event.pop("quote")
        for index, (query, gold) in enumerate(c["probes"], 1):
            result = agent_review.run(parts, data, query)
            ranks = []
            valid = True
            total_chars = 0
            for finding in result["findings"]:
                hits = []
                if not finding["refs"]:
                    valid = False
                for ref in finding["refs"]:
                    pid = ref.get("passage_id")
                    start, end = ref.get("start"), ref.get("end")
                    # Each document is one short evidence sentence. A clipped fragment does
                    # not count as provenance for that statement, even if its ID is right.
                    if not (
                        all(type(n) is int for n in (pid, start, end))
                        and 1 <= pid <= len(parts)
                        and start == 0
                        and end == parts[pid - 1]["end"]
                    ):
                        valid = False
                    else:
                        total_chars += end - start
                        hits.append(pid)
                ranks.append(hits)
            row = {
                "id": f"{c['id']}-{index}",
                "domain": c["domain"],
                "expected": gold,
                "groups": ranks,
                "valid_spans": int(valid),
            }
            if gold:
                # Credit each reference once. Repeated passages and all extra text
                # still consume reader attention, even after the third group.
                top = [pid for group in ranks[:3] for pid in group]
                hits3 = set(gold).intersection(top)
                found = [pid for group in ranks for pid in group]
                relevant = set(gold).intersection(found)
                useful_chars = sum(parts[pid - 1]["end"] for pid in relevant)
                row["recall_at_3"] = len(hits3) / len(gold)
                row["precision_at_3"] = len(hits3) / max(1, len(top))
                row["span_precision"] = useful_chars / max(1, total_chars)
                row["extra_chars"] = total_chars - useful_chars
                row["exact_evidence"] = int(valid and sorted(found) == sorted(gold))
                row["mrr"] = next(
                    (1 / i for i, g in enumerate(ranks, 1) if set(g).intersection(gold)), 0
                )
            else:
                row["abstention"] = int(not ranks and bool(result["warnings"]))
            rows.append(row)
    return grade(rows, RETRIEVAL_GATE)


def issues(cases, raw):
    answers = TypeAdapter(list[Prediction]).validate_json(raw)
    by_id = {a.id: a for a in answers}
    if len(by_id) != len(answers) or by_id.keys() != {c["id"] for c in cases}:
        raise ValueError("每题须提交且仅提交一次")
    rows = []
    for c in cases:
        a = by_id[c["id"]]
        cited = set(a.basis)
        if len(cited) != len(a.basis) or not 1 <= min(cited) <= max(cited) <= len(c["facts"]):
            raise ValueError("引文编号重复或越界")
        gold = set(c["basis"])
        correct = a.answer == c["answer"]
        rows.append(
            {
                "id": a.id,
                "domain": c["domain"],
                "accuracy": int(correct),
                "citation_f1": 2 * len(cited & gold) / (len(cited) + len(gold)),
                "joint_exact": int(correct and cited == gold),
            }
        )
    return grade(rows, ISSUE_GATE)


def compare(current, previous):
    """Compare the same task version only. Do not let better rows mask regressions."""
    for key in ("dataset", "sha256", "scope", "scorer"):
        if current[key] != previous[key]:
            raise ValueError("评测集、评分版本或任务范围不一致")
    regressions = []
    for section in ("retrieval", "issues"):
        part = current[section]
        if part is None:
            continue
        reference = previous[section]
        if part["gate"] != reference["gate"]:
            raise ValueError("评分门槛不一致")
        old = {r["id"]: r for r in reference["rows"]}
        if len(old) != len(reference["rows"]) or set(old) != {r["id"] for r in part["rows"]}:
            raise ValueError("题号缺失或重复")
        for row in part["rows"]:
            prior = old[row["id"]]
            for key in part["gate"]:
                if key not in row:
                    continue
                before, after = prior[key], row[key]
                if type(before) not in (int, float) or not 0 <= before <= 1:
                    raise ValueError("参考分数无效")
                if before > after:
                    regressions.append(
                        {
                            "task": section,
                            "id": row["id"],
                            "metric": key,
                            "before": before,
                            "after": after,
                        }
                    )
    return {"passed": not regressions, "regressions": regressions}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", type=Path, help="另存不含答案的争点题（新文件）")
    parser.add_argument("--predictions", type=Path, help="离线争点作答 JSON 数组")
    parser.add_argument("--report", type=Path, help="另存 JSON 报告（新文件）")
    parser.add_argument(
        "--cohort", choices=tuple(COHORTS), default="original", help="原始回归集或独立挑战集"
    )
    parser.add_argument(
        "--baseline", type=Path, help="与同一评分版本、同一题集及范围的基线报告逐题比较"
    )
    args = parser.parse_args(argv)
    cases = load(args.cohort)
    digest = sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()
    result = {
        "dataset": COHORTS[args.cohort][2],
        "scorer": "p11.1-v1",
        "sha256": digest,
        "cases": len(cases),
        "retrieval": retrieve(cases),
        "issues": None,
    }
    if args.predictions:
        try:
            result["issues"] = issues(cases, args.predictions.read_text("utf-8-sig"))
        except (ValidationError, ValueError, OSError):
            parser.error("作答文件无效。请核对题号、选项、引文编号和文件编码。")
    result["passed"] = result["retrieval"]["passed"] and (
        result["issues"] is None or result["issues"]["passed"]
    )
    result["scope"] = "retrieval+issues" if result["issues"] is not None else "retrieval-only"
    if args.baseline:
        try:
            result["comparison"] = compare(result, json.loads(args.baseline.read_text("utf-8-sig")))
            result["passed"] &= result["comparison"]["passed"]
        except (ValueError, KeyError, TypeError, OSError):
            parser.error("无法比较基线，请核对报告内容、题集、评分版本和任务范围。")
    for path, data in ((args.questions, exam(cases)), (args.report, result)):
        if path:
            with path.open("x", encoding="utf-8") as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
