"""Deterministic hybrid retrieval on explicitly selected, prefiltered workspace texts.

Positions are half-open Unicode code-point offsets in unmodified materials. The
caller replaces any style-only text with its structural description beforehand.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from fastapi import HTTPException

from . import dossier_analysis as analysis

# No server-side corpus cache. Only the texts approved for this request enter this module.
# Keep sent spans below the downstream redaction scanner's per-text bound.
_MAX_SPAN = 6000
_NEIGHBOR = 104
_WINDOW = 900
_BOUNDARY = re.compile(r"[。！？!？\n；;]")
_COUNTER = re.compile(
    r"反对|异议|例外|除外|撤销|作废|取代|替代|另有约定|另行约定|尚未|未能|未履行|不成立|未收到|不适用|已撤回"
)
_POSITIONAL = re.compile(
    "|".join(p.pattern for p in (_COUNTER, analysis._DENIAL, analysis._AMENDMENT))
)
_EXTRA = {
    "著作权": ("著作权", "版权"),
    "举证": ("举证", "证明责任", "举证责任"),
    "侵权": ("侵权", "侵犯", "侵害"),
    "开源": ("开源", "开放源代码"),
    "时效": ("时效", "起算日", "中断事由"),
    "保密": ("保密", "商业秘密", "泄密"),
    "违约": ("违约", "不履行", "未履行", "迟延履行"),
    "仲裁": ("仲裁", "仲裁庭"),
}
_CONCEPTS = {**analysis._CONCEPTS, **_EXTRA}


@dataclass(slots=True)
class _Candidate:
    start: int
    end: int
    anchor: int
    coverage: frozenset[str]
    counter: bool
    score: float = 0.0


def _windows(text: str):
    """Overlapping search windows. Return original code-point offsets only."""
    start = 0
    while start < len(text):
        end = min(len(text), start + _WINDOW)
        if end < len(text):
            # Prefer a paragraph/sentence boundary, but advance even on huge unbroken runs.
            end = max((m.end() for m in _BOUNDARY.finditer(text, end - 190, end)), default=end)
        yield start, end
        if end == len(text):
            return
        start = end - _NEIGHBOR


def _normalized_terms(query):
    cleaned = analysis._FILLER.sub(" ", analysis._normalize(query))
    tokens = frozenset(analysis._tokens(cleaned))
    concepts = {
        key: aliases for key, aliases in _CONCEPTS.items() if any(a in cleaned for a in aliases)
    }
    measures = analysis._measures(cleaned)
    phrases = sorted(set(analysis._TOKENS.findall(cleaned)), key=lambda t: (-len(t), t))
    return tokens, concepts, measures, [t for t in phrases if 1 < len(t) <= 64][:20]


def _literal_anchor(raw, normalized, words, measures):
    if measures:
        for offset, _ in analysis._measure_spans(raw, measures):
            return offset
    for term in words:
        offset = normalized.find(term)
        if offset < 0:
            continue
        if len(raw) == len(normalized):
            return offset
        # Ligatures can expand under NFKC. Map a hit back into the unmodified source.
        n = 0
        for i, char in enumerate(raw):
            n += len(analysis._normalize(char))
            if n > offset:
                return i
    return len(raw) // 2


def _ranks(rows):
    """Equal scores share ranks. Reciprocal fusion avoids mixing unlike score units."""
    last = None
    rank = 0
    for index, (value, candidate) in enumerate(sorted(rows, key=lambda r: -r[0]), 1):
        if value <= 0:
            break
        if value != last:
            rank, last = index, value
        candidate.score += 1 / (12 + rank)


def _scan(text, terms):
    tokens, concepts, measures, phrases = terms
    freq = Counter()
    rows = []
    count = 0
    for start, end in _windows(text):
        count += 1
        raw = text[start:end]
        folded = analysis._normalize(raw)
        hits = Counter(t for t in analysis._tokens(folded) if t in tokens)
        matched = {
            k: next((a for a in aliases if a in folded), None) for k, aliases in concepts.items()
        }
        aliases = [a for a in matched.values() if a]
        numeric = measures.intersection(analysis._measures(folded)) if measures else set()
        if not hits and not aliases and not numeric:
            continue
        freq.update(hits.keys())
        exact = [p for p in phrases if p in folded]
        contrary = bool(
            _COUNTER.search(raw) or analysis._DENIAL.search(raw) or analysis._AMENDMENT.search(raw)
        )
        # All terms are sorted before score computation and span selection. Preview
        # and approval may be served by processes with different hash seeds.
        meaningful = {k for k, a in matched.items() if a} | numeric | set(exact)
        candidate = _Candidate(start, end, 0, frozenset(meaningful), contrary)
        semantic = 3 * len(numeric) + len(aliases) + sum(min(8, len(v)) for v in exact) / 8
        rows.append((candidate, hits, semantic, exact + aliases, numeric))
    bm = []
    sem = []
    for c, hits, semantic, phrases_here, numeric in rows:
        norm = 1.2 * (0.25 + 0.75 * (c.end - c.start) / _WINDOW)
        idf = {t: math.log1p((count - freq[t] + 0.5) / (freq[t] + 0.5)) for t in hits}
        lexical = sum(idf[t] * n * 2.2 / (n + norm) for t, n in hits.items())
        bm.append((lexical, c))
        sem.append((semantic, c))
        raw = text[c.start : c.end]
        anchor_terms = phrases_here + sorted(hits, key=lambda t: (-idf[t], t))
        c.anchor = c.start + _literal_anchor(raw, analysis._normalize(raw), anchor_terms, numeric)
        if c.counter and not numeric:
            # When the same clause recurs many times, center the window on the version
            # with a change or denial, rather than on an earlier boilerplate copy.
            for m in _POSITIONAL.finditer(raw):
                local = analysis._normalize(raw[max(0, m.start() - 76) : m.end() + 76])
                if any(t in local for t in anchor_terms[:16]):
                    c.anchor = c.start + m.start()
                    # Keep a short final amendment competitive even if many earlier
                    # boilerplate windows tie for first place on the lexical rank.
                    c.score += 1 / 12
                    break
        # Even a rare normalized payment or date should survive repeated boilerplate.
        if numeric:
            c.score += 0.10
        if semantic:
            c.score += min(semantic, 6) * 0.005
    _ranks(bm)
    _ranks(sem)
    return count, sorted((row[0] for row in rows), key=lambda c: (-c.score, c.start))


def _allocate(lengths: list[int], budget: int):
    """Max-min fair allocation, returning unused quota from short documents."""
    assigned = [0] * len(lengths)
    for i, k in enumerate(sorted(range(len(lengths)), key=lengths.__getitem__)):
        assigned[k] = min(lengths[k], budget // (len(lengths) - i))
        budget -= assigned[k]
    return assigned


def _available(length, spans):
    start = 0
    for a, b, *_ in sorted(spans):
        if start < a:
            yield start, a
        start = b
    if start < length:
        yield start, length


def _span(text, lo, hi, anchor, width):
    start = max(lo, min(hi - width, anchor - width // 2))
    end = min(hi, start + width)
    # Prefer natural boundaries, without excluding the hit or expanding the budget.
    if start > lo:
        sep = _BOUNDARY.search(text, start, min(start + 70, anchor))
        if sep:
            start = sep.end()
    if end < hi:
        end = max(
            (m.end() for m in _BOUNDARY.finditer(text, max(anchor + 65, end - 70), end)),
            default=end,
        )
    return start, end


def _pick(text, quota, candidates):
    """Diversify across signals and source positions. Never send duplicate overlap."""
    spans = []
    seen = set()
    counter = False
    selected_text = set()
    # Bound output metadata. At most about 24k/900 + 2 entries per document.
    max_parts = max(1, math.ceil(quota / _WINDOW) + 1)
    while candidates and quota >= 140 and len(spans) < max_parts:
        gaps = list(_available(len(text), spans))
        best = None
        score = -1
        for c in candidates:
            gap = next(
                ((lo, hi) for lo, hi in gaps if lo <= c.anchor < hi and hi - lo >= 140), None
            )
            if gap is None:
                continue
            novelty = min(3, len(c.coverage - seen))
            value = c.score * (
                1 + 0.23 * novelty + 0.49 * bool(c.counter and spans and not counter)
            )
            if value <= score:
                continue
            a, b = _span(text, *gap, c.anchor, min(quota, _WINDOW))
            if text[a:b] in selected_text:
                continue
            best = (c, a, b)
            score = value
        if not best:
            break
        c, a, b = best
        selected_text.add(text[a:b])
        spans.append((a, b, [], True))
        seen.update(c.coverage)
        counter |= c.counter
        quota -= b - a
    # For broad instructions or scarce matches, make the fallback transparent.
    if quota >= 140 or not spans:
        gaps = list(_available(len(text), spans))
        fallback = []
        for lo, hi in gaps:
            for a in range(lo, hi, _MAX_SPAN):
                fallback.append((a, min(a + _MAX_SPAN, hi)))
        slots = min(3, len(fallback), max(1, quota // 320))
        for i in range(slots):
            lo, hi = fallback[round(i * (len(fallback) - 1) / max(1, slots - 1))]
            width = min(hi - lo, quota // (slots - i))
            if width <= 0:
                continue
            a = lo if i == 0 else hi - width if i == slots - 1 else (lo + hi - width) // 2
            spans.append((a, a + width, ["补充抽样，未据此判定相关"], False))
            quota -= width
        # Redistribute any unused tail quota across the largest uncovered gaps.
        for lo, hi in sorted(_available(len(text), spans), key=lambda gap: gap[0] - gap[1]):
            if quota < 140 or len(spans) >= max_parts + 4:
                break
            width = min(_MAX_SPAN, hi - lo, quota)
            a = (lo + hi - width) // 2
            spans.append((a, a + width, ["补充抽样，未据此判定相关"], False))
            quota -= width
    return sorted(spans)


def _explain(raw, terms):
    # Only label signals still present in the final excerpt after fair allocation.
    tokens, concepts, measures, phrases = terms
    text = analysis._normalize(raw)
    reasons = []
    if any(p in text for p in phrases):
        reasons.append("原词匹配")
    elif any(t in tokens for t in analysis._tokens(text)):
        reasons.append("词组匹配")
    if any(a in text for aliases in concepts.values() for a in aliases):
        reasons.append("关联概念")
    if measures and measures.intersection(analysis._measures(text)):
        reasons.append("日期或金额同值")
    if not reasons:
        return ["检索窗口上下文，原命中点未完整纳入"], False
    if _POSITIONAL.search(raw):
        reasons.append("含否认、变更或例外线索")
    return reasons, True


def retrieve(sources: list[dict], query: str, mode: str = "hybrid", budget: int = 18000):
    """Return model-ready bounded excerpts and an independent, text-free trace."""
    if mode not in {"head", "hybrid", "full"} or not 12000 <= budget <= 24000 or len(sources) > 48:
        raise HTTPException(422, "请核对检索方式、资料数量与字数预算。")
    lengths = [len(s["内容"]) for s in sources]
    total = sum(lengths)
    if mode == "full" and total > budget:
        raise HTTPException(
            422, f"全文共 {total} 字，超过当前 {budget} 字预算。请改用全卷检索或减少所选资料。"
        )
    if mode == "head":
        budget = min(budget, 18000)
    allocation = _allocate(lengths, budget)
    terms = _normalized_terms(query)
    records = []
    docs = []
    for i, (src, quota, length) in enumerate(zip(sources, allocation, lengths, strict=True), 1):
        text = src["内容"]
        count = 0
        if mode == "head":
            width = min(_MAX_SPAN, budget // len(sources), length)
            spans = [(0, width, ["篇首截取" if width < length else "完整纳入"], False)]
        elif length <= quota:
            spans = [
                (a, min(a + _MAX_SPAN, length), ["完整纳入"], False)
                for a in range(0, length, _MAX_SPAN)
            ]
        else:
            count, candidates = _scan(text, terms)
            spans = _pick(text, quota, candidates)
        included = sum(b - a for a, b, *_ in spans)
        hits = []
        for n, (start, end, reasons, matched) in enumerate(spans, 1):
            if matched:
                reasons, matched = _explain(text[start:end], terms)
            ref = f"{i}.{n}" if len(spans) > 1 else str(i)
            records.append(
                {
                    "编号": ref if len(spans) > 1 else i,
                    "用途": src["用途"],
                    "内容": text[start:end],
                    "原文位置": f"第{start + 1}至{end}字",
                    "截断": included < length,
                }
            )
            hits.append(
                {"ref": ref, "start": start, "end": end, "reasons": reasons, "matched": matched}
            )
        docs.append(
            {"source": i, "length": length, "included": included, "passages": count, "hits": hits}
        )
    return records, {
        "mode": mode,
        "budget": budget,
        "scanned": total,
        "included": sum(d["included"] for d in docs),
        "documents": docs,
    }
