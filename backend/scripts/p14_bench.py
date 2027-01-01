"""P14 held-out Chinese legal retrieval. Keep gold and source files off the answerer."""

import argparse
import hashlib
import json
import math
import re
import sys
import unicodedata
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import p13_eval

QUESTIONS_SHA256 = "e3136ffffc06605f05bc35126a6fe8f26115bc87985fdd83c11c3f1651e99aeb"
GOLD = Path(__file__).with_name("p14_bench_gold.json")
FROZEN_SHA256 = "df0ebed0ba4fd6d260da84c67747484af2b870add186e1c30ffc0ebac1a0bbe9"


def manifest():
    data = json.loads(GOLD.read_bytes(), object_pairs_hook=p13_eval._unique)
    if p13_eval._digest(data) != FROZEN_SHA256:
        raise ValueError("P14 题库或来源清单发生变化。")
    return data


class _Article(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "div" and (self.depth or dict(attrs).get("class") in ("txt_txt", "detail-news")):
            self.depth += 1

    def handle_endtag(self, tag):
        if tag == "div" and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if self.depth:
            self.parts.append(data)


def _text(raw):
    parser = _Article()
    parser.feed(raw.decode("utf-8"))
    parser.close()
    return re.sub(r"\s+", "", "".join(parser.parts)).removesuffix("【打印】【关闭窗口】")


def _check(text, source):
    if (
        len(text) != source["length"]
        or hashlib.sha256(text.encode()).hexdigest() != source["sha256"]
    ):
        raise ValueError(f"正文摘要不一致，请核对官方来源并停止本轮评测 {source['doc']}")


def corpus(folder: Path, *, fetch=False):
    folder = Path(folder)
    if fetch:
        folder.mkdir(parents=True, exist_ok=True)
    documents = {}
    for source in manifest()["sources"]:
        key = source["doc"]
        path = folder / f"{key}.html"
        if not path.exists() and fetch:
            request = Request(
                source["source"], headers={"User-Agent": "LexFlow public benchmark/1.0"}
            )
            with urlopen(request, timeout=30) as response:
                raw = response.read(2_000_000)
            _check(_text(raw), source)
            with path.open("xb") as f:
                f.write(raw)
        text = _text(path.read_bytes())
        _check(text, source)
        documents[key] = text
    return documents


def _terms(text):
    for word in re.findall(
        "[a-z0-9]+|[\u4e00-\u9fff]+", unicodedata.normalize("NFKC", text).lower()
    ):
        if word.isascii():
            yield word
        else:
            for n in (2, 3):
                for i in range(len(word) - n + 1):
                    yield word[i : i + n]


def _segments(text):
    start = 0
    while start < len(text):
        end = min(start + 320, len(text))
        if end < len(text):
            for marks in ("。！？", "；", "，,"):
                cut = max(text.rfind(mark, start + 105, end) for mark in marks)
                if cut != -1:
                    end = cut + 1
                    break
        yield start, end
        start = end


class Index:
    """Two-level ranking. The search interface accepts a query and no annotations."""

    def __init__(self, documents):
        self.parts = []
        self.df = Counter()
        self.doc_terms = {}
        for doc, text in sorted(documents.items()):
            self.doc_terms[doc] = set(_terms(text))
            for a, b in _segments(text):
                counts = Counter(_terms(text[a:b]))
                self.df.update(counts.keys())
                self.parts.append((doc, a, b, counts))

    def search(self, question):
        weights = {
            term: math.log1p((len(self.parts) + 1) / (1 + self.df[term]))
            for term in sorted(set(_terms(question)))
        }
        scores = {
            d: sum(w for t, w in weights.items() if t in terms)
            for d, terms in self.doc_terms.items()
        }

        def rank(part):
            doc, a, b, counts = part
            value = sum(
                w * counts[t] / (counts[t] + 0.9 + 0.4 * (b - a) / 320)
                for t, w in weights.items()
                if t in counts
            )
            return value + 0.33 * scores[doc]

        return [(d, a, b) for d, a, b, _ in sorted(self.parts, key=rank, reverse=True)[:4]]


def _spans(document, task):
    spans = []
    for item in task["spans"]:
        a, b = item
        if not (0 <= a < b <= len(document)):
            raise ValueError("无效证据范围。")
        spans.append((task["doc"], a, b))
    return spans


def load_cases(documents):
    cases = _build(documents, Index)
    if p13_eval._digest(p13_eval.questions(cases)) != QUESTIONS_SHA256:
        raise ValueError("题面或检索排序发生变化，请单独发布新版本。")
    return cases


def _build(documents, index_class):
    data = manifest()
    sources = {s["doc"]: s for s in data["sources"]}
    if sources.keys() != documents.keys():
        raise ValueError("评测语料缺失或夹带未登记材料。")
    for doc, text in documents.items():
        _check(text, sources[doc])
    indices = {"all": index_class(documents)}
    cases = []
    for task in data["tasks"]:
        doc = task["doc"]
        scope = doc if task["origin"] == "single_decision" else "all"
        if scope not in indices:
            indices[scope] = index_class({doc: documents[doc]})
        hits = indices[scope].search(task["question"])
        cases.append(_case(task, documents, sources[doc], hits))
    return cases


def _case(task, documents, source, hits):
    doc = task["doc"]
    expected = _spans(documents[doc], task)
    evidence = {
        f"E{i}": re.sub(r"\d{16,}", "【已遮盖】", documents[d][a:b])
        for i, (d, a, b) in enumerate(hits, 1)
    }
    keys = []
    for d, a, b in expected:
        keys.append(
            next(
                (
                    k
                    for k, (x, y, z) in zip(evidence, hits, strict=True)
                    if x == d and y <= a < b <= z
                ),
                "MISSING",
            )
        )
    basis = sorted(set(keys))
    return {
        **task,
        "docket": source["docket"],
        "source": source["source"],
        "group": doc,
        "evidence": evidence,
        "basis": basis,
        "hits": hits,
        "keys": keys,
        "search_chars": len(documents[doc])
        if task["origin"] == "single_decision"
        else sum(map(len, documents.values())),
    }


def _retrieval(rows):
    positive = [r for r in rows if r["answerable"]]
    useful = sum(r["overlap_chars"] for r in positive)
    examined = sum(r["retrieved_chars"] for r in positive)
    target = sum(r["gold_chars"] for r in positive)
    return {
        "answerable": len(positive),
        **{
            f"all_spans_at_{k}": sum(
                r["needed_k"] is not None and r["needed_k"] <= k for r in positive
            )
            for k in (1, 2, 4)
        },
        "micro_character_precision": useful / examined if examined else None,
        "micro_character_recall": useful / target if target else None,
    }


def _retrieval_row(c):
    spans = c["spans"]
    hits = c["hits"]
    keys = c["keys"]
    return {
        "id": c["id"],
        "answerable": bool(spans),
        "kind": c["kind"],
        "hits": hits,
        "spans": spans,
        "search_chars": c["search_chars"],
        "needed_k": max((int(k[1:]) for k in keys), default=None)
        if "MISSING" not in keys
        else None,
        "retrieved_chars": sum(end - start for _, start, end in hits),
        "gold_chars": sum(b - a for a, b in spans),
        "overlap_chars": sum(
            max(0, min(end, b) - max(start, a))
            for d, start, end in hits
            if d == c["doc"]
            for a, b in spans
        ),
    }


def score(cases, answers):
    report = p13_eval.score(cases, answers)
    rows = report["rows"]
    for row, c in zip(rows, cases, strict=True):
        row.update(_retrieval_row(c))
    report.update(
        version="p14-long-zh-v1",
        gold_sha256=FROZEN_SHA256,
        questions_sha256=p13_eval._digest(p13_eval.questions(cases)),
        answers_sha256=p13_eval._digest(answers),
        retrieval=_retrieval(rows),
        by_kind={},
    )
    for field in ("kind", "origin"):
        for name in sorted({r[field] for r in rows}):
            group = [r for r in rows if r[field] == name]
            report["by_" + field][name] = {
                **p13_eval._summary(group),
                "retrieval": _retrieval(group),
            }
    return report


class _Dossier:
    """Same chunks, original application's lexical ranker without case feedback."""

    def __init__(self, documents):
        self.hits = []
        self.passages = []
        for doc, text in sorted(documents.items()):
            for a, b in _segments(text):
                self.hits.append((doc, a, b))
                self.passages.append({"id": len(self.hits), "text": text[a:b]})

    def search(self, question):
        from app.services.dossier_analysis import search

        return [self.hits[r["passage_id"] - 1] for r in search(self.passages, question, limit=4)]


def compare(documents):
    result = {}
    for name, cases in [
        ("two_level", load_cases(documents)),
        ("dossier", _build(documents, _Dossier)),
    ]:
        rows = [_retrieval_row(c) for c in cases]
        result[name] = {**_retrieval(rows), "rows": rows}
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--fetch", action="store_true")
    modes.add_argument("--questions", action="store_true")
    modes.add_argument("--operands", action="store_true")
    modes.add_argument("--compare", action="store_true")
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
    documents = corpus(args.corpus)
    if args.operands:
        cases = load_cases(documents)
        result = [
            dict(
                q,
                documents={
                    key: hit[0] for key, hit in zip(q["evidence"], case["hits"], strict=True)
                },
            )
            for q, case in zip(p13_eval.questions(cases), cases, strict=True)
        ]
    elif args.compare:
        result = compare(documents)
    else:
        cases = load_cases(documents)
        result = (
            p13_eval.questions(cases)
            if args.questions
            else score(
                cases,
                json.loads(args.answers.read_text("utf-8-sig"), object_pairs_hook=p13_eval._unique),
            )
        )
    with args.out.open("x", encoding="utf8") as out:
        json.dump(result, out, ensure_ascii=False, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
