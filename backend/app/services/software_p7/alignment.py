"""Optional, bounded alignment of C and Python function bodies.

The exact channel still uses its own 24-token windows. Here a rare, whole
statement retrieves a candidate; a local alignment of syntax-delimited units
proposes correspondences. Every displayed match is verified independently.
Byte offsets refer to the original source file, including any BOM and CRLF.
"""

import json
import re
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

VERSION = "align-v1"
MAX_TOKENS = 60000
MAX_UNITS = 96
MAX_CELLS = 160000
MAX_CANDIDATES = 128
MAX_PAIRS = 32
MAX_EDITS = 512
MIN_TOKENS = 14
OPEN, EXTEND = 4, 1
OPERATORS = {
    b"+",
    b"-",
    b"*",
    b"/",
    b"//",
    b"%",
    b"&",
    b"|",
    b"^",
    b"<",
    b">",
    b"==",
    b"!=",
    b"<=",
    b">=",
    b"<<",
    b">>",
    b"**",
    b"and",
    b"or",
}
BRACES = {(b"{",), (b"}",)}


@dataclass
class Unit:
    # A statement, control header, or delimiter. All token spans are disjoint.
    values: tuple
    shape: tuple
    lines: list
    offsets: list

    def span(self, start=0, end=None):
        end = len(self.values) if end is None else end
        return {
            "lines": [self.lines[start][0], self.lines[end - 1][1]],
            "bytes": [self.offsets[start][0], self.offsets[end - 1][1]],
            "tokens": end - start,
        }


@dataclass
class Function:
    path: str
    digest: str
    language: str
    units: list[Unit]


def _statements(body, starts):
    """Split at statement boundaries without splitting assignments or expressions."""
    cuts = {0, len(starts)}
    todo = [body]
    while todo:
        node = todo.pop()
        if node.type == "function_definition":
            # The nested function is indexed in its own right, never counted twice.
            return []
        if node.type.endswith(("_statement", "_clause")) or node.type in {"declaration", "block"}:
            cuts.add(bisect_left(starts, node.start_byte))
            cuts.add(bisect_left(starts, node.end_byte))
        todo.extend(node.named_children)
    return sorted(cuts)


def _shape(values):
    # Renaming identifiers, or introducing a new name in an earlier statement,
    # must not shift later anchors. Parameter slots remain distinct.
    names = {}
    return tuple(names.setdefault(v, len(names)) if v.startswith(b"id:v") else v for v in values)


class Index:
    def __init__(self):
        self.functions = []
        self.reasons = set()
        self.remaining = MAX_TOKENS
        self.path = None
        self.deltas = []
        self.digest = ""

    def file(self, path, raw, language):
        self.path = path
        if language not in ("C", "Python"):
            self.reasons.add("近似定位仅覆盖 C 和 Python")
            return
        self.digest = sha256(raw).hexdigest()
        # logic.index parses after removing BOM and normalizing newlines.
        delta = 3 if raw.startswith(b"\xef\xbb\xbf") else 0
        self.deltas = [delta]
        for match in re.finditer(rb"\r\n|[\r\n]", raw):
            delta += len(match[0]) - 1
            self.deltas.append(delta)

    def add(self, path, body, language, stream, positions):
        if language not in ("C", "Python"):
            self.reasons.add("近似定位仅覆盖 C 和 Python")
            return
        if not stream:
            return
        if self.path != path:
            # Direct Fragments users may supply already-normalized parser input.
            root = body
            while root.parent is not None:
                root = root.parent
            self.file(path, root.text, language)
        # AST offsets refer to the normalized file, before mapping back to original bytes.
        cuts = _statements(body, [p[0] for p in positions])
        # Share original byte coordinates with the exact-window guard. Even
        # an outer function skipped below can contain a nested aligned body.
        positions[:] = [
            (start + self.deltas[lo - 1], end + self.deltas[hi - 1])
            for (start, end), (_, lo, hi) in zip(positions, stream, strict=True)
        ]
        if len(stream) > self.remaining:
            self.reasons.add("已达到近似定位词元预算")
            return
        self.remaining -= len(stream)
        if not cuts:
            self.reasons.add("含嵌套函数，仅比较内层函数")
            return
        if len(cuts) > MAX_UNITS + 1:
            self.reasons.add("部分函数超过语句数量上限")
            return
        units = []
        for a, b in zip(cuts, cuts[1:], strict=False):
            values = tuple(v for v, _, _ in stream[a:b])
            lines = [(lo, hi) for _, lo, hi in stream[a:b]]
            units.append(Unit(values, _shape(values), lines, positions[a:b]))
        self.functions.append(Function(path, self.digest, language, units))
        return frozenset(cuts)

    @staticmethod
    def compare(indexes, partial):
        return _compare(indexes, partial)


def _substitution(a, b):
    """Resolve a single literal/operator change, never counting the change itself."""
    if len(a) != len(b) or len(a) < 4:
        return None
    changes = [i for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y]
    if len(changes) != 1:
        return None
    i = changes[0]
    if all(v in OPERATORS for v in (a[i], b[i])):
        return i, "operator"
    if all(
        isinstance(v, bytes) and (v[:1].isdigit() or v.startswith(b"string:")) for v in (a[i], b[i])
    ):
        return i, "constant"
    return None


def _align(a, b):
    """Smith-Waterman on statements with affine gap costs and deterministic ties."""
    n, m = len(a), len(b)
    score = [[0] * (m + 1) for _ in range(n + 1)]
    down = [[-10000] * (m + 1) for _ in range(n + 1)]
    across = [[-10000] * (m + 1) for _ in range(n + 1)]
    direction = [bytearray(m + 1) for _ in range(n + 1)]
    best, end = 0, (0, 0)
    for i, x in enumerate(a, 1):
        for j, y in enumerate(b, 1):
            weight = -6
            if x and y:
                if x == y:
                    weight = min(16, len(x))
                elif _substitution(x, y):
                    weight = min(12, len(x) - 2)
            diagonal = score[i - 1][j - 1] + weight
            down[i][j] = max(score[i - 1][j] - OPEN, down[i - 1][j] - EXTEND)
            across[i][j] = max(score[i][j - 1] - OPEN, across[i][j - 1] - EXTEND)
            val = max(0, diagonal, down[i][j], across[i][j])
            score[i][j] = val
            direction[i][j] = 1 if val == diagonal else 2 if val == down[i][j] else 3
            if val > best:
                best, end = val, (i, j)
    i, j = end
    anchors = []
    while score[i][j] > 0:
        if direction[i][j] == 1:
            i, j = i - 1, j - 1
            if a[i] and b[j] and (a[i] == b[j] or _substitution(a[i], b[j])):
                anchors.append((i, j))
        elif direction[i][j] == 2:
            while down[i][j] != score[i - 1][j] - OPEN:
                i -= 1
            i -= 1
        else:
            while across[i][j] != score[i][j - 1] - OPEN:
                j -= 1
            j -= 1
    return anchors[::-1]


def _bindings(left, right, anchors):
    """Enforce one-to-one local-variable names across the matching statements."""
    direct, reverse = {}, {}
    accepted = []
    for i, j in anchors:
        pairs = [
            (x, y)
            for x, y in zip(left[i].values, right[j].values, strict=True)
            if x.startswith(b"id:v")
        ]
        if any(direct.get(x, y) != y or reverse.get(y, x) != x for x, y in pairs):
            continue
        direct.update(pairs)
        reverse.update((y, x) for x, y in pairs)
        accepted.append((i, j))
    return accepted


def _edits(left, right, a, b, anchors):
    """Only accepted anchors can generate matches. All other tokens stay visible."""
    matched = dict(anchors)
    used = set(matched.values())
    unmatched = {y: j for j, y in enumerate(b) if j not in used and y and y not in BRACES}
    # A failed binding check at the same position is not a move. Require
    # an inversion relative to at least one verified correspondence.
    moves = {
        i: unmatched[x]
        for i, x in enumerate(a)
        if i not in matched
        and x in unmatched
        and any((i - p) * (unmatched[x] - q) < 0 for p, q in anchors)
    }
    moved = set(moves.values())

    def gaps(lo, hi, start, end):
        ls = [i for i in range(lo, hi) if i not in moves]
        rs = [j for j in range(start, end) if j not in moved]
        for i in range(lo, hi):
            if i in moves:
                yield {"kind": "move", "left": left[i].span(), "right": right[moves[i]].span()}
        for i in range(max(len(ls), len(rs))):
            li = ls[i] if i < len(ls) else None
            ri = rs[i] if i < len(rs) else None
            kind = "insert" if li is None else "delete" if ri is None else "change"
            if (li is not None and not a[li]) or (ri is not None and not b[ri]):
                kind = "uncovered"
            yield {
                "kind": kind,
                "left": left[li].span() if li is not None else None,
                "right": right[ri].span() if ri is not None else None,
            }

    lo = start = 0
    for i, j in anchors:
        yield from gaps(lo, i, start, j)
        x, y = left[i], right[j]
        sub = _substitution(a[i], b[j])
        if not sub:
            yield {"kind": "match", "left": x.span(), "right": y.span()}
        else:
            k, detail = sub
            if k:
                yield {"kind": "match", "left": x.span(0, k), "right": y.span(0, k)}
            yield {
                "kind": "change",
                "detail": detail,
                "left": x.span(k, k + 1),
                "right": y.span(k, k + 1),
            }
            if k + 1 < len(a[i]):
                yield {"kind": "match", "left": x.span(k + 1), "right": y.span(k + 1)}
        lo, start = i + 1, j + 1
    yield from gaps(lo, len(a), start, len(b))


def _pair(x, y, excluded):
    left, right = x.units, y.units
    a, b = [
        [u.shape if (f.language, u.shape) not in excluded else () for u in f.units] for f in (x, y)
    ]
    if a == b:
        # Pure renames already belong to the exact matcher.
        return None
    anchors = _bindings(left, right, _align(a, b))
    substantial = [(i, j) for i, j in anchors if len(a[i]) >= 4]
    if len(substantial) < 2:
        return None
    edits = list(_edits(left, right, a, b, anchors))
    count = sum(edit["left"]["tokens"] for edit in edits if edit["kind"] == "match")
    lengths = [sum(len(u.values) for u in units) for units in (left, right)]
    if count < MIN_TOKENS or count * 5 < min(lengths) * 3 or count * 5 < max(lengths) * 2:
        return None
    if len({v for i, _ in substantial for v in left[i].values}) < 8:
        return None
    result = {
        "left": [x.path, left[0].lines[0][0]],
        "right": [y.path, right[0].lines[0][0]],
        "ends": [left[-1].lines[-1][1], right[-1].lines[-1][1]],
        "sha256": [x.digest, y.digest],
        "tokens": count,
        "edits": edits,
    }
    data = json.dumps([VERSION, result], sort_keys=True, separators=(",", ":")).encode()
    result["fingerprint"] = sha256(data).hexdigest()
    return result


def _compare(indexes, partial):
    reasons = set().union(*(index.reasons for index in indexes))
    if partial:
        reasons.add("部分源文件或函数未解析")
    if any(not index.functions for index in indexes):
        reasons.add("部分输入没有可定位的 C 或 Python 函数体")
    # All occurrences are inventoried before generating candidates. Repeated
    # templates and known upstream statements cannot contribute alignment score.
    counts = [
        Counter(
            (fn.language, u.shape)
            for fn in index.functions
            for u in fn.units
            if u.shape not in BRACES
        )
        for index in indexes
    ]
    upstream = set(counts[2]) if len(counts) == 3 else set()
    repeated = {key for side in counts[:2] for key, n in side.items() if n > 1}
    excluded = upstream | repeated
    common = set(counts[0]) & set(counts[1])
    filters = {
        "upstream": len(common & upstream),
        "repeated": len(common & (repeated - upstream)),
        "simple": 0,
    }
    candidates = Counter()
    owners = {}
    for side, index in enumerate(indexes[:2]):
        for i, fn in enumerate(index.functions):
            for u in fn.units:
                key = (fn.language, u.shape)
                if len(u.values) < 4 or key not in common or key in excluded:
                    continue
                if side == 0:
                    owners[key] = i
                else:
                    candidates[owners[key], i] += min(len(u.values), 16)
    pairs = []
    cells = edits = 0
    used_a, used_b = set(), set()
    # If upstream could not be fully parsed, it is not safe to reintroduce
    # regions through the approximate channel.
    if len(indexes) == 3 and (partial or indexes[2].reasons or not indexes[2].functions):
        reasons.add("共同上游解析不完整，已停用近似定位")
        candidates.clear()
    for pos, (i, j) in enumerate(sorted(candidates, key=lambda ij: (-candidates[ij], ij))):
        if pos >= MAX_CANDIDATES or len(pairs) >= MAX_PAIRS:
            reasons.add("已达到候选或展示数量上限")
            break
        if i in used_a or j in used_b:
            continue
        x, y = indexes[0].functions[i], indexes[1].functions[j]
        cells += len(x.units) * len(y.units)
        if cells > MAX_CELLS:
            reasons.add("已达到局部对齐计算预算")
            break
        pair = _pair(x, y, excluded)
        if not pair:
            filters["simple"] += 1
            continue
        edits += len(pair["edits"])
        if edits > MAX_EDITS:
            reasons.add("已达到改动区间展示上限")
            break
        pairs.append(pair)
        used_a.add(i)
        used_b.add(j)
    total = sum(p["tokens"] for p in pairs)
    return {
        "version": VERSION,
        "parameters": {
            "window_guard": "edits-and-statements-v2",
            "min_tokens": MIN_TOKENS,
            "gap_open": OPEN,
            "gap_extend": EXTEND,
            "max_tokens": MAX_TOKENS,
            "max_units": MAX_UNITS,
            "max_candidates": MAX_CANDIDATES,
            "max_cells": MAX_CELLS,
            "max_pairs": MAX_PAIRS,
            "max_edits": MAX_EDITS,
        },
        "partial": bool(reasons),
        "reasons": sorted(reasons),
        "candidates": len(candidates),
        "filters": filters,
        "pairs": pairs,
        "matched_tokens": [total, total],
    }
