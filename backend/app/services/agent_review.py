"""Bounded, local review of a single authorized snapshot. No ORM objects in workers."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from itertools import batched, zip_longest

from . import dossier_analysis as analysis

# Shared thread budget across simultaneous reviews, but no shared document state.
_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="case-review")
_SHARD = 48
_LIMIT = 12
_SENTENCE = re.compile(r"[^。！？!?；;\r\n]+[。！？!?；;]?")
_DENIAL = re.compile(
    analysis._DENIAL.pattern + r"|提出异议|有异议|未履行|未提供|未移交|未支付|未获"
)
_UNCERTAIN = re.compile(
    analysis._CONDITIONAL.pattern
    + r"|如未|如有|倘|假设|一旦|除非|能否|有无|不得|未必|并非|并无|并不|不是|"
    r"不曾否认|不否认|未否认|无异议|没有异议|未提出异议|没有证据|未发现|未能证明|不能证明"
)
_CLAUSE = re.compile(r"[，,]|但是|然而|但|而已|却|不过|同时")


def _ref(part, lo, hi):
    return {"passage_id": part["id"], "start": part["start"] + lo, "end": part["start"] + hi}


def _bounds(text, anchor):
    for match in _SENTENCE.finditer(text):
        if match.start() <= anchor < match.end():
            lo = max(match.start(), anchor - 90)
            return lo, min(match.end(), lo + 260)
    return anchor, min(len(text), anchor + 260)


def _forward(shard, query):
    """See every passage, retaining a bounded shortlist per shard for global re-ranking."""
    by_id = {part["id"]: part for part in shard}
    refs = []
    for hit in analysis.search(shard, query, limit=len(shard)):
        part = by_id[hit["passage_id"]]
        text = part["text"]
        if "seam" in part:
            lo, hi = 0, len(text)
        else:
            anchor = analysis.evidence_anchor(text, hit["terms"], query)
            lo, hi = _bounds(text, anchor)
            # Do not join a person in one sentence with an unrelated act in another.
            if (lo or hi < len(text)) and not analysis.search(
                [{"id": 1, "text": text[lo:hi]}], query
            ):
                sentences = list(_SENTENCE.finditer(text))
                choices = [{"id": i, "text": m.group()} for i, m in enumerate(sentences)]
                best = analysis.search(choices, query, limit=1)
                if not best:
                    continue
                chosen = sentences[best[0]["passage_id"]]
                anchor = chosen.start() + analysis.evidence_anchor(
                    chosen.group(), best[0]["terms"], query
                )
                lo, hi = _bounds(text, anchor)
        refs.append(_ref(part, lo, hi))
        if len(refs) == _LIMIT:
            break
    return refs


def _opposition(text, topic, roles):
    """Require the requested action and the denial in the same clause."""
    if _UNCERTAIN.search(text):
        return
    for clause in _CLAUSE.split(text):
        match = _DENIAL.search(clause)
        if not match:
            continue
        actors = set(analysis._subjects(clause))
        if actors and roles and actors.isdisjoint(roles):
            continue
        action = analysis._topic(clause[match.start() :]) or analysis._topic(clause)
        if topic and topic != action:
            continue
        yield text.index(clause) + match.start()


def _counter(shard, query):
    """Independently search dissent, even outside the P8 timeline and lexical top-k."""
    topic = analysis._topic(query)
    roles = set(analysis._subjects(query))
    refs = []
    # Pre-filter whole passages once, without a top-k cut. A seam may split
    # the negation instead of the search term, so include these windows too.
    candidates = {p["id"]: p for p in shard if _DENIAL.search(p["text"])}
    pool = [{"id": pid, "text": p["text"]} for pid, p in candidates.items()]
    for hit in analysis.search(pool, query, limit=len(pool)):
        part = candidates[hit["passage_id"]]
        for sentence in _SENTENCE.finditer(part["text"]):
            text = sentence.group()
            anchor = next(_opposition(text, topic, roles), None)
            if anchor is None:
                continue
            lo, hi = _bounds(text, anchor)
            lo += sentence.start()
            hi += sentence.start()
            if "seam" in part and not lo < part["seam"] < hi:
                continue
            if analysis.search([{"id": 1, "text": part["text"][lo:hi]}], query):
                refs.append(_ref(part, lo, hi))
                break
    return refs


def _text(parts, ref):
    part = parts[ref["passage_id"]]
    return part["text"][ref["start"] - part["start"] : ref["end"] - part["start"]]


def _rank(parts, refs, query):
    # Shard-local reciprocal ranks are not comparable across different corpora.
    pool = [{"id": i, "text": _text(parts, ref)} for i, ref in enumerate(refs)]
    return [refs[h["passage_id"]] for h in analysis.search(pool, query, limit=len(pool))]


def _differences(parts, data, query):
    """Check both sides of a proposed difference against current source and decision."""
    roles = set(analysis._subjects(query))
    for pair in data["conflicts"]:
        if pair.get("decision") == "distinct":
            continue
        events = [data["events"][pair[side]] for side in ("left", "right")]
        refs = [{k: e[k] for k in ("passage_id", "start", "end")} for e in events]
        texts = [_text(parts, ref) for ref in refs]
        if any(
            e["stance"] == "否定或异议" and next(_opposition(t, e["topic"], roles), None) is None
            for e, t in zip(events, texts, strict=True)
        ):
            continue
        if analysis.search([{"id": i, "text": t} for i, t in enumerate(texts)], query):
            status = "已核对" if pair.get("decision") == "reviewed" else "待核对"
            yield {"kind": "difference", "reason": f"{status}。{pair['reason']}。", "refs": refs}


def _single(kind, refs):
    reason = (
        "有否定或异议表述，请核对其对象和适用条件。"
        if kind == "counter"
        else "与问题相关的原文，请核实主体、时间及履行条件。"
    )
    for ref in refs:
        yield {"kind": kind, "reason": reason, "refs": [ref]}


def _select(parts, differences, counter, forward):
    # Reserve each role a turn. One source span should not count as independent
    # corroboration when a hard-cut overlap or another role also retrieved it.
    seen = set()
    result = []
    for row in zip_longest(differences, _single("counter", counter), _single("relevant", forward)):
        for item in row:
            if not item:
                continue
            keys = set()
            for ref in item["refs"]:
                part = parts[ref["passage_id"]]
                keys.add((part["document_id"], ref["start"], ref["end"]))
            if all(
                any(doc == prev and a <= lo and hi <= b for prev, a, b in seen)
                for doc, lo, hi in keys
            ):
                continue
            if len(result) == _LIMIT:
                return result, True
            seen.update(keys)
            result.append(item)
    return result, False


def run(passages, data, query):
    """Fan out bounded batches; worker exceptions abort the entire review."""
    parts = {p["id"]: p for p in passages}
    forward, counter = [], []
    shards = 0
    for group in batched(batched(passages, _SHARD), 2):
        jobs = [
            (bucket, _POOL.submit(worker, shard, query))
            for shard in group
            for bucket, worker in ((forward, _forward), (counter, _counter))
        ]
        for bucket, job in jobs:
            bucket.extend(job.result())
        shards += len(group)
    forward = _rank(parts, forward, query)
    counter = _rank(parts, counter, query)
    differences = list(_differences(parts, data, query))
    findings, clipped = _select(parts, differences, counter, forward)
    warnings = []
    if not findings:
        warnings.append("未找到足够相关的依据，无法据此判断该事实是否成立。")
    elif not counter:
        warnings.append("未定位到直接相关的否定表述，仍可能存在其他反证。")
    if data.get("limited"):
        warnings.append("案件时间线或差异索引存在裁剪，差异核对可能不完整。")
    if clipped or len(findings) == _LIMIT:
        warnings.append("已达到 12 组展示上限，请缩小问题范围继续核对。")
    windows = sum("seam" in part for part in passages)
    return {
        "coverage": {"passages": len(parts) - windows, "windows": windows, "shards": shards},
        "steps": [
            {"role": "案卷检索", "detail": f"分片检索后重排，保留 {len(forward)} 条相关候选。"},
            {"role": "反证检索", "detail": f"独立扫描否定和异议，保留 {len(counter)} 条候选。"},
            {
                "role": "交叉核对",
                "detail": f"排除已标为不同事项的关联，找到 {len(differences)} 对相关差异。",
            },
            {
                "role": "综合审查",
                "detail": f"合并重复引文，列出 {len(findings)} 组待人工核实的线索。",
            },
        ],
        "findings": findings,
        "warnings": warnings,
    }
