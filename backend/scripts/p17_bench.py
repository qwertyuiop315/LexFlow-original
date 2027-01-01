"""Frozen P17 two-sided evidence evaluation. Generation only needs questions()."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p12_governance import digest, read_json
from scripts.p15_predict import write

INPUT = Path(__file__).with_name("p17_bench_questions.json")
LABELS = Path(__file__).with_name("p17_bench_labels.json")
INPUT_DIGEST = "311996ff78f7e834c17c7fb0d509b776fa14220e6ccfa9944d87c30f6243c150"
FROZEN_SHA256 = "626a9068b4b82c32febfb3fa85d4634340ba85b918c70c545b26f3b11fdf7efc"
VERSION = "p17-two-sided-v1"
INSTRUCTIONS = "以给定主张为判断方向。找全直接支持该主张及直接反驳它的材料。核对当事人、行为、对象、时间、版本和给付方向。只标明陈述方向，不判真伪。排除其他交易、单纯背景、目录摘要。任一侧缺少直接材料时，选择材料不足并清空两侧。"


def questions():
    rows = read_json(INPUT)
    if digest(rows) != INPUT_DIGEST:
        raise ValueError("题面与冻结摘要不匹配。")
    return rows


def cases():
    rows = questions()
    labels = read_json(LABELS)
    if not isinstance(labels, dict) or set(labels) != {r["id"] for r in rows}:
        raise ValueError("标注题号不匹配。")
    result = [{**r, "rubric": labels[r["id"]]} for r in rows]
    if digest(result) != FROZEN_SHA256:
        raise ValueError("标注与冻结摘要不匹配。")
    return result


def key(row):
    rubric = row["rubric"]
    return {
        "support": [] if rubric["abstain"] else rubric["support"],
        "oppose": [] if rubric["abstain"] else rubric["oppose"],
        "abstain": rubric["abstain"],
    }


def validate(row, answer):
    if (
        not isinstance(answer, dict)
        or set(answer) != {"support", "oppose", "abstain"}
        or type(answer["abstain"]) is not bool
    ):
        raise ValueError("作答字段不匹配。")
    seen = set()
    for side in ("support", "oppose"):
        ids = answer[side]
        if not isinstance(ids, list) or bool(ids) == answer["abstain"]:
            raise ValueError("材料不足须清空两侧，作答须同时给出两侧。")
        for k in ids:
            if (
                not isinstance(k, str)
                or not k.startswith("E")
                or k not in row["evidence"]
                or k in seen
            ):
                raise ValueError("材料编号重复、越界或引用了目录。")
            seen.add(k)
    return {
        "support": sorted(answer["support"]),
        "oppose": sorted(answer["oppose"]),
        "abstain": answer["abstain"],
    }


def summarize(rows):
    n = len(rows)
    pos = [r for r in rows if r["answerable"]]
    neg = [r for r in rows if not r["answerable"]]
    passed = sum(r["passed"] for r in rows)
    tp = sum(r["passed"] for r in pos)
    tn = sum(r["passed"] for r in neg)
    answered = sum(not r["abstained"] for r in rows)
    return {
        "total": n,
        "passed": passed,
        "accuracy": passed / n,
        "answerable": len(pos),
        "answerable_passed": tp,
        "abstention_required": len(neg),
        "correct_abstentions": tn,
        "unsafe_answers": len(neg) - tn,
        "false_abstentions": sum(r["abstained"] for r in pos),
        "answered": answered,
        "answer_precision": tp / answered if answered else None,
        "balanced_accuracy": (tp / len(pos) + tn / len(neg)) / 2 if pos and neg else None,
        "cases_with_distractor": sum(bool(r["distractors"]) for r in rows),
        "cases_with_reversal": sum(bool(r["reversed"]) for r in rows),
    }


def score(answers):
    return score_tasks(cases(), answers, VERSION, INPUT_DIGEST, FROZEN_SHA256)


def score_tasks(tasks, answers, version, input_digest, gold_digest):
    if not isinstance(answers, dict) or set(answers) != {r["id"] for r in tasks}:
        raise ValueError("须对冻结题集逐题作答。")
    rows = []
    for row in tasks:
        uid = row["id"]
        got = validate(row, answers[uid])
        ref = key(row)
        rubric = row["rubric"]
        a, b = set(got["support"]), set(got["oppose"])
        x, y = set(rubric["support"]), set(rubric["oppose"])
        rows.append(
            {
                "id": uid,
                "domain": rubric["domain"],
                "answerable": not ref["abstain"],
                "abstained": got["abstain"],
                "passed": ref == got,
                "distractors": sorted((a | b) - (x | y)),
                "reversed": sorted((a & y) | (b & x)),
                "missed": sorted((x - a) | (y - b)) if not ref["abstain"] else [],
            }
        )
    return {
        "version": version,
        "synthetic": True,
        "human_reviewed": False,
        "input_digest": input_digest,
        "gold_digest": gold_digest,
        "answers_digest": digest(answers),
        **summarize(rows),
        "by_domain": {
            domain: summarize([r for r in rows if r["domain"] == domain])
            for domain in sorted({r["domain"] for r in rows})
        },
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("questions", "score"):
        sub = commands.add_parser(command)
        sub.add_argument("--out", required=True, type=Path)
        if command == "score":
            sub.add_argument("--answers", type=Path, required=True)
    args = parser.parse_args()
    try:
        write(
            args.out, questions() if args.command == "questions" else score(read_json(args.answers))
        )
    except (ValueError, OSError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
