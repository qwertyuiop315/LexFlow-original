"""Deterministic lexical retrieval over the supplied, verified local passages.

Scores order candidate sources, not legal outcomes. No prompts, retained user
queries, model downloads or network calls. The benchmark uses this same path.
"""

import math
import re
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache

MODES = ("keyword", "bm25", "tfidf", "fusion")
DEFAULT_MODE = "tfidf"
VERSION = "software-search-1.1"
# Use the same support test across methods. Overlap with only the field of law
# or a case caption is not enough to propose a citation.
MIN_CONFIDENCE = 0.35
_RELATED = 0.18
_CONTEXT = frozenset(
    (
        "软件",
        "程序",
        "计算",
        "算机",
        "机软",
        "开发",
        "保护",
        "侵权",
        "著作",
        "作权",
        "规定",
        "纠纷",
        "件著",
        "权保",
        "权纠",
        "权侵",
        "件侵",
        "机程",
        "情况",
        "法律",
        "案件",
        "判决",
        "法院",
        "如何",
        "是否",
        "权利",
        "问题",
        "相关",
        "条文",
    )
)
_WORDS = re.compile(r"[一-鿿]+|[a-z0-9]+")
_STOP = re.compile(
    r"请问|是否|如何|能否|应该|根据|哪些|可以|什么|怎么|需要|对于|有关|关于|如果|怎样|"
    r"哪一条|有没有|能不能|的|了|呢|吗"
)
# Normalize common legal / engineering variants equally on both sides.
_ALIASES = (
    ("著作权", "版权", "软著"),
    ("源程序", "源代码", "源码"),
    ("目标程序", "目标代码"),
    ("委托", "外包", "委外"),
    ("归属", "属于谁", "归谁", "谁享有"),
    ("合同", "协议"),
    ("法人", "公司", "企业"),
    ("自然人", "个人"),
    ("合作开发", "共同开发", "联合开发"),
    ("职务", "履职"),
    ("许可", "授权"),
    ("相同", "一样"),
    ("电子数据", "电子证据"),
    ("真实性", "真伪"),
    ("原件", "原始件"),
    ("聊天记录", "聊天信息"),
    ("公证", "公证处"),
    ("赔偿", "赔钱"),
)
_EQUIV = {v: group[0] for group in _ALIASES for v in group[1:]}
_VARIANTS = re.compile("|".join(sorted(_EQUIV, key=lambda s: -len(s))))


def _clean(text):
    raw = unicodedata.normalize("NFKC", text).casefold()
    return _VARIANTS.sub(lambda m: _EQUIV[m.group()], raw)


def _terms(text, *, query=False):
    text = _clean(text)
    if query:
        text = _STOP.sub(" ", text)
    for word in _WORDS.findall(text):
        if word.isascii():
            yield word
            continue
        for n in (2, 3):
            for i in range(len(word) - n + 1):
                yield word[i : i + n]


def _norm(tf, idf):
    vector = {word: (1 + math.log(n)) * idf[word] for word, n in tf.items() if word in idf}
    norm = math.sqrt(sum(v**2 for v in vector.values())) or 1
    return {word: value / norm for word, value in vector.items()}


@lru_cache(maxsize=8)
def _index(records):
    """Cache public corpus features only. Exact texts form part of the cache key."""
    counts = []
    df = Counter()
    for title, article, text, excerpt, words in records:
        fields = " ".join([title, article, text, excerpt, *words])
        tf = Counter(_terms(fields))
        counts.append(tf)
        df.update(tf.keys())
    n = len(records)
    avg = sum(c.total() for c in counts) / n or 1
    bm_idf = {k: math.log1p((n - v + 0.5) / (v + 0.5)) for k, v in df.items()}
    idf = {k: math.log((1 + n) / (1 + v)) + 1 for k, v in df.items()}
    posts = defaultdict(list)
    for i, tf in enumerate(counts):
        vec = _norm(tf, idf)
        length = 1.2 * (0.25 + 0.75 * tf.total() / avg)
        for term, freq in tf.items():
            bm = bm_idf[term] * freq * 2.2 / (freq + length)
            posts[term].append((i, bm, vec[term]))
    return posts, idf


def _support(tf, matched):
    """Measure query coverage, counting unseen terms in the denominator."""
    core = {t for t in tf if t not in _CONTEXT and (len(t) == 2 or t.isascii())}
    hits = core.intersection(matched)
    if not core or (len(hits) < 2 and len(core) > 2):
        return 0.0
    return len(hits) / len(core)


def _ranked(scores, records):
    return sorted(scores, key=lambda i: (-scores[i], records[i]["id"]))


def _fusion(scores, records):
    # Mean reciprocal rank with k=20. Group equal scores before combining so
    # IDs affect only final presentation, never how many votes a passage gets.
    merged = Counter()
    for table in scores:
        last = None
        for pos, i in enumerate(_ranked(table, records), 1):
            if table[i] != last:
                rank, last = pos, table[i]
            merged[i] += 1 / (20 + rank)
    return {i: score * 21 / len(scores) for i, score in merged.items()}


def _excerpt(doc, vector):
    """Keep cases intact. For laws prefer the most relevant whole sentence or item."""
    if doc.get("kind") != "law":
        return {}
    text = doc["text"]
    initial = len(doc["article"]) if text.startswith(doc["article"]) else 0
    best = 0
    result = {}
    for match in re.finditer(r"[^。\n]+。?", text[initial:]):
        line = match.group().strip()
        if not line:
            continue
        terms = set(_terms(line))
        score = sum(w for t, w in vector.items() if t in terms and t not in _CONTEXT)
        if score <= best:
            continue
        best = score
        start = initial + match.start() + match.group().index(line)
        result = {"start": start, "end": start + len(line), "excerpt": line}
    return result


def rank(
    query: str, passages, *, mode=DEFAULT_MODE, limit=10, confidence=MIN_CONFIDENCE
) -> list[dict]:
    """Return original excerpts with source-relative [start,end) offsets or abstain."""
    if mode not in MODES or limit < 1 or not _RELATED <= confidence <= 1:
        raise ValueError("检索方式或结果数无效")
    records = list(passages)
    if not records or not query.strip():
        return []
    features = tuple(
        (d["title"], d["article"], d["text"], d["excerpt"], tuple(d["keywords"])) for d in records
    )
    posts, idf = _index(features)
    # An unknown acronym can refer to a specific licence, standard or
    # jurisdiction. General copyright rules do not answer that narrower issue.
    # Check whole tokens, matching the index's NFKC + casefold convention.
    # A digit or a switch of case does not end a versioned identifier.
    if any(
        word.isascii() and sum(ch.isalpha() for ch in word) >= 2 and word not in posts
        for word in _WORDS.findall(_clean(query))
    ):
        return []
    tf = Counter(_terms(query, query=True))
    vector = _norm(tf, idf)
    lexical, bm25, cosine = Counter(), Counter(), Counter()
    support = defaultdict(set)
    for term, weight in vector.items():
        for i, bm, feature in posts[term]:
            support[i].add(term)
            bm25[i] += bm
            cosine[i] += feature * weight
    coverage = {i: _support(tf, matched) for i, matched in support.items()}
    eligible = {i for i, confidence in coverage.items() if confidence >= _RELATED}
    if not eligible:
        return []
    if mode in ("keyword", "fusion"):
        # Deliberately simple baseline: literal occurrences of curated keywords
        # or a requested document number. No synonym normalization or weights.
        text = query.casefold()
        for i in sorted(eligible):
            words = {*records[i]["keywords"], records[i]["article"], records[i]["title"]}
            hits = sum(bool(w) and w.casefold() in text for w in words)
            if hits:
                lexical[i] = hits
    tables = {"keyword": lexical, "bm25": bm25, "tfidf": cosine}
    scores = _fusion(tables.values(), records) if mode == "fusion" else tables[mode]
    ranked = [i for i in _ranked(scores, records) if i in eligible]
    if not ranked or coverage[ranked[0]] < confidence:
        return []
    return [
        {
            **records[i],
            **_excerpt(records[i], vector),
            "score": round(scores[i], 9),
            "term_coverage": round(coverage[i], 5),
        }
        for i in ranked[:limit]
    ]
