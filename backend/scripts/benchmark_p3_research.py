"""Replay frozen, source-span annotations. No remote provider or model.

Run with --split dev to select a retriever. Once its parameters are fixed,
run --split all for final reporting. Case groups never cross partitions.
"""

import argparse
import json
import math
import sys
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import mean
from time import perf_counter

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.software_research import ranking

QUESTIONS = BACKEND / "tests" / "p3_retrieval.json"


def questions(passages, path=QUESTIONS):
    groups = json.loads(path.read_text("utf-8"))
    cases, queries = set(), set()
    by_id = {doc["id"]: doc for doc in passages}
    if len(by_id) != len(passages):
        raise ValueError("语料 ID 重复")
    rows = []
    for group in groups:
        case, split = group["case"], group["split"]
        if case in cases or split not in {"dev", "test"}:
            raise ValueError("同一案组不得重复分配")
        cases.add(case)
        relevant = set()
        for i, (query, answers) in enumerate(group["questions"], start=1):
            if query in queries or not query:
                raise ValueError("问题为空或重复")
            queries.add(query)
            gold = {}
            for key, quote in answers.items():
                text = by_id[key]["text"]
                if not quote or text.count(quote) != 1:
                    raise ValueError(f"{case}/{key} 标注不能唯一定位到原文")
                start = text.index(quote)
                gold[key] = (start, start + len(quote))
                relevant.add(key)
            rows.append(
                {"case": case, "split": split, "id": f"{case}/{i}", "query": query, "gold": gold}
            )
        if len(relevant) < 2:
            raise ValueError(f"{case} 需包含不同争点")
    return rows


def span_f1(prediction, gold):
    """Character positions must overlap in the same document, not just vocabulary."""
    if not prediction or prediction["id"] not in gold:
        return 0.0
    a, b = gold[prediction["id"]]
    x, y = prediction["start"], prediction["end"]
    overlap = max(0, min(b, y) - max(a, x))
    return 2 * overlap / (b - a + y - x)


def measure(gold, hits):
    ids = [item["id"] for item in hits]
    if len(ids) != len(set(ids)):
        raise ValueError("检索结果包含重复引用")
    if not gold:
        return {"correct_abstention": not hits}
    dcg = sum(1 / math.log2(i + 2) for i, key in enumerate(ids[:10]) if key in gold)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(10, len(gold))))
    return {
        "recall_at_5": len(gold.keys() & set(ids[:5])) / len(gold),
        "ndcg_at_10": dcg / ideal,
        "char_f1": span_f1(hits[0] if hits else None, gold),
        "top1_correct": bool(ids) and ids[0] in gold,
    }


def _check_hits(hits, originals):
    errors = 0
    for hit in hits:
        source = originals.get(hit["id"])
        if (
            not source
            or not (0 <= hit["start"] < hit["end"] <= len(source["text"]))
            or hit["excerpt"] != source["text"][hit["start"] : hit["end"]]
            or hit["sha256"] != sha256(source["text"].encode()).hexdigest()
            or hit["url"] != source["url"]
        ):
            errors += 1
    return errors


def evaluate(mode, rows, passages, confidence=ranking.MIN_CONFIDENCE):
    # Time the same public path after one warm-up on a non-benchmark query.
    originals = {item["id"]: item for item in passages}
    ranking.rank("法律检索", passages, mode=mode)
    durations, outcomes, groups = [], [], defaultdict(list)
    citation_errors = 0
    for row in rows:
        before = perf_counter()
        hits = ranking.rank(row["query"], passages, mode=mode, limit=10, confidence=confidence)
        durations.append((perf_counter() - before) * 1000)
        citation_errors += _check_hits(hits, originals)
        ids = [hit["id"] for hit in hits]
        result = {
            "id": row["id"],
            "gold": list(row["gold"]),
            "ranked": ids,
            **measure(row["gold"], hits),
        }
        outcomes.append(result)
        if row["gold"]:
            groups[row["case"]].append(result)
    pos = [r for r in outcomes if r["gold"]]
    neg = [r for r in outcomes if not r["gold"]]
    returned = [r for r in outcomes if r["ranked"]]
    wrong_citations = sum(r["ranked"][0] not in r["gold"] for r in returned)
    unsolicited = sum(bool(r["ranked"]) for r in neg)
    pairs = [
        (r, s)
        for case in groups.values()
        for i, r in enumerate(case)
        for s in case[:i]
        if not set(r["gold"]).intersection(s["gold"])
    ]
    metrics = {
        "answerable": len(pos),
        "unanswerable": len(neg),
        "positive_abstentions": sum(not r["ranked"] for r in pos),
        "correct_abstentions": len(neg) - unsolicited,
        "correct_abstention_rate": (len(neg) - unsolicited) / len(neg),
        "false_answers": unsolicited,
        "false_answer_rate": unsolicited / len(neg),
        "top1_citations": len(returned),
        "top1_without_gold_support": wrong_citations,
        "unsupported_top1_rate": wrong_citations / len(returned) if returned else None,
        "provenance_errors_at_10": citation_errors,
        "latency_p95_ms": sorted(durations)[math.ceil(0.95 * len(durations)) - 1],
        "paired_issues": len(pairs),
        "paired_both_top1": sum(x["top1_correct"] and y["top1_correct"] for x, y in pairs),
    }
    for key in ("recall_at_5", "ndcg_at_10", "char_f1", "top1_correct"):
        metrics[key] = mean(row[key] for row in pos)
    metrics["selection_score"] = mean(
        metrics[key] for key in ("recall_at_5", "ndcg_at_10", "char_f1", "correct_abstention_rate")
    )
    return {"metrics": metrics, "results": outcomes}


def benchmark(split="all"):
    from app.services.software_research.corpus import passages

    docs = passages()
    dataset = questions(docs)
    report = {
        "ranking_version": ranking.VERSION,
        "default_mode": ranking.DEFAULT_MODE,
        "questions_sha256": sha256(QUESTIONS.read_text(encoding="utf-8").encode()).hexdigest(),
        "min_confidence": ranking.MIN_CONFIDENCE,
        "corpus_sha256": sha256(
            json.dumps(docs, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest(),
        "corpus_count": len(docs),
        "protocol": {
            "split": "合成案情分组。开发与留测不共用案组，法源库相同。无模型训练。",
            "positive": "多法源二值相关度，拒答在召回、排序、首位摘录字符 F1 中均按零分。",
            "negative": "无答案指本地库没有覆盖争点。给出任意候选均计误答。",
            "citation": "首位候选未命中人工标注即记无依据，未标注的相关来源也可能计错。另查前十原文回链。",
            "latency": "单线程，热缓存，按问题取一次，不计语料加载与校验，最近秩法。",
            "selection": "只按开发集 Recall@5、nDCG@10、首位字符 F1、正确拒答率的算术均值选默认。",
        },
        "splits": {},
    }
    for key in ("dev", "test", "all") if split == "all" else (split,):
        rows = [r for r in dataset if key == "all" or r["split"] == key]
        report["splits"][key] = {m: evaluate(m, rows, docs) for m in ranking.MODES}
    if "dev" in report["splits"]:
        dev = report["splits"]["dev"]
        report["dev_winner"] = max(dev, key=lambda m: dev[m]["metrics"]["selection_score"])
        development = [row for row in dataset if row["split"] == "dev"]
        report["dev_selection_scores"] = {
            str(threshold): {
                m: evaluate(m, development, docs, threshold)["metrics"]["selection_score"]
                for m in ranking.MODES
            }
            for threshold in (0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5)
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "test", "all"), default="all")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = benchmark(args.split)
    if args.output:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {
        s: {m: v["metrics"] for m, v in modes.items()} for s, modes in report["splits"].items()
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
