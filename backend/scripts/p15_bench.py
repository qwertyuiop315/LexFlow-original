"""Frozen P15 single-case benchmark. Keep this evaluator separate from the answerer."""

import argparse
import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import p13_eval
from scripts import p14_bench as base

GOLD = Path(__file__).with_name("p15_bench_gold.json")
FROZEN_SHA256 = "bb091372320f6e07b26720699505a13f91a80510053db578ff0948c5b00a28e6"
QUESTIONS_SHA256 = "5f1a3460036fce8a010b89fac655741e483e52483e0737c4adc965c11a9c7fdb"


def manifest():
    data = json.loads(GOLD.read_bytes(), object_pairs_hook=p13_eval._unique)
    if p13_eval._digest(data) != FROZEN_SHA256:
        raise ValueError("P15 题库或来源清单发生变化。")
    return data


def corpus(folder, *, fetch=False):
    folder = Path(folder)
    if fetch:
        folder.mkdir(parents=True, exist_ok=True)
    docs = {}
    for s in manifest()["sources"]:
        doc = s["doc"]
        file = folder / f"{doc}.html"
        if fetch and not file.exists():
            request = Request(s["source"], headers={"User-Agent": "LexFlow public benchmark/1.0"})
            with urlopen(request, timeout=30) as r:
                raw = r.read(2_000_000)
            base._check(base._text(raw), s)
            with file.open("xb") as out:
                out.write(raw)
        text = base._text(file.read_bytes())
        base._check(text, s)
        docs[doc] = text
    return docs


def _build(documents):
    data = manifest()
    sources = {s["doc"]: s for s in data["sources"]}
    if sources.keys() != documents.keys():
        raise ValueError("评测语料缺失或夹带未登记材料。")
    for doc, text in documents.items():
        base._check(text, sources[doc])
    indices = {doc: base.Index({doc: text}) for doc, text in documents.items()}
    cases = []
    for task in data["tasks"]:
        doc = task["doc"]
        hits = indices[doc].search(task["question"])
        case = base._case(task, {doc: documents[doc]}, sources[doc], hits)
        cases.append(case)
    return cases


def load_cases(documents):
    cases = _build(documents)
    if p13_eval._digest(p13_eval.questions(cases)) != QUESTIONS_SHA256:
        raise ValueError("P15 题面或检索排序发生变化。")
    return cases


def score(cases, answers):
    report = base.score(cases, answers)
    report.update(version="p15-single-zh-v1", gold_sha256=FROZEN_SHA256)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--fetch", action="store_true")
    modes.add_argument("--questions", action="store_true")
    modes.add_argument("--operands", action="store_true")
    modes.add_argument("--answers", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if args.fetch:
        if args.out:
            parser.error("下载只写入 --corpus，不接受 --out。")
        documents = corpus(args.corpus, fetch=True)
        print(f"{len(documents)} 份材料，共 {sum(map(len, documents.values()))} 字符。")
        return
    if not args.out:
        parser.error("请指定 --out。")
    cases = load_cases(corpus(args.corpus))
    if args.answers:
        result = score(
            cases,
            json.loads(args.answers.read_text("utf-8-sig"), object_pairs_hook=p13_eval._unique),
        )
    else:
        result = p13_eval.questions(cases)
        if args.operands:
            for q, c in zip(result, cases, strict=True):
                q["documents"] = {
                    key: hit[0] for key, hit in zip(q["evidence"], c["hits"], strict=True)
                }
    with args.out.open("x", encoding="utf8") as out:
        json.dump(result, out, ensure_ascii=False, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
