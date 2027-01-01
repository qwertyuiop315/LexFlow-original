"""Bounded, line-verifiable tracking of a selected source interval.

A position in the anchor is counted at most once, even across different
functions and files. No source or path is retained in the serialized hits.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from itertools import islice
from pathlib import PurePosixPath

from . import fingerprints as fp

K = 5
MIN_TOKENS = 10
MIN_PARTIAL = 9
MAX_ANCHOR = 16384
MAX_POSTINGS = 16
MAX_SEEDS = 250000
MAX_RUNS = 8192
MAX_HITS = 128
MAX_RANGES = 64
VERSION = (
    "fragment-v1-"
    + sha256(
        repr(
            (
                fp.VERSION,
                # A saved trace can outlive its repository. Pin parsing rules
                # separately from the stable on-disk object keys.
                fp.software_dialects.VERSION,
                fp.HEADER_VERSION,
                sorted(fp.LANGUAGES.items()),
                sorted(fp._EXTRA.items()),
                "owner-union-v1",
                K,
                MIN_TOKENS,
                MIN_PARTIAL,
                MAX_ANCHOR,
                MAX_POSTINGS,
                MAX_SEEDS,
                MAX_RUNS,
                MAX_HITS,
                MAX_RANGES,
            )
        ).encode()
    ).hexdigest()[:20]
)

_PUNCT = frozenset(b"( ) [ ] { } ; , . : -> ::".split())
_LOGIC = frozenset(
    b"+ - * ** / // % & | ^ ~ << >> += -= *= /= %= //= &= |= ^= == != === !== > >= < <= && || and or not in is ! ? ??".split()
)
_LITERAL = frozenset(
    {
        "string",
        "string_literal",
        "raw_string_literal",
        "character_literal",
        "template_string",
        "encapsed_string",
        "heredoc",
        "regex",
        "regex_literal",
    }
)
_NAME = frozenset({"name", "identifier", "variable_name", "simple_identifier"})
_CALL = frozenset(
    {
        "call",
        "call_expression",
        "function_call_expression",
        "invocation_expression",
        "method_invocation",
        "member_call_expression",
        "scoped_call_expression",
    }
)
_NESTED = fp.FUNCTIONS | {"method", "singleton_method"}
_UNSUPPORTED = "文件类型不支持函数片段核对"
_EMPTY = "未找到可检查的函数体"
_LIMIT = "词元或函数数量超过片段核对上限"
_PARSE = "缺少或无法加载对应语法解析器"
_INVALID = "不是可解析的 UTF-8 源码"
_BUDGET = "重复位置过多，已限制候选展开"


@dataclass(slots=True)
class _Token:
    # shape == b"" means an identifier with a binding to check later.
    raw: bytes
    shape: bytes
    first: int
    last: int
    depth: int


@dataclass(slots=True)
class _Part:
    name: str
    start: int
    end: int
    params: dict
    stream: list[_Token]
    offset: int
    # Prefix counts turn slices of an ordered token stream into half-open
    # positions on a dense, punctuation-free coverage axis.
    counts: list[int]
    full: bool
    digest: bytes
    first_byte: int

    def count(self, a, b):
        return self.counts[b] - self.counts[a]


def _leaves(body, lines, language, params):
    """Walk once, without constant folding or code execution.

    In particular do not mask a changed literal, method or field name. Keep
    parentheses when aligning expressions but never count punctuation as work.
    """
    stack = [(body, 0)]
    while stack:
        node, depth = stack.pop()
        kind = node.type
        if "comment" in kind or kind == "line_continuation" or node.end_byte <= node.start_byte:
            continue
        if node is not body and kind in _NESTED:
            # Queried separately. A nested declaration must not be counted a
            # second time, nor may a run bridge across it.
            yield None
            continue
        if (
            language == "Python"
            and kind == "expression_statement"
            and node.named_child_count == 1
            and node.named_child(0).type in ("string", "concatenated_string")
        ):
            continue
        if kind in _LITERAL:
            # Treat strings as atomic. Hash literal contents so repeated use
            # of a large literal cannot dominate dictionary operations.
            raw = b"str:" + sha256(node.text).digest()
            shape = raw
        elif kind in _NAME:
            raw = node.text
            parent = node.parent
            preserve = False
            if parent and raw not in params:
                if parent.type in _CALL:
                    preserve = any(
                        parent.child_by_field_name(field) == node
                        for field in ("function", "name", "method")
                    )
                elif parent.type in {
                    "attribute",
                    "member_expression",
                    "member_access_expression",
                    "navigation_expression",
                }:
                    preserve = parent.named_child(parent.named_child_count - 1) == node
            shape = b"api:" + raw if preserve else b""
        elif node.child_count:
            if language == "Python" and kind == "block":
                depth += 1
            stack.extend((c, depth) for c in reversed(node.children))
            continue
        else:
            raw = shape = node.text
        yield _Token(
            raw,
            shape,
            bisect_left(lines, node.start_byte) + 1,
            bisect_left(lines, node.end_byte - 1) + 1,
            depth,
        )


def _parts(ext, data, start, end, gaps):
    language = fp.LANGUAGES[ext]
    try:
        funcs, lines, deltas, errors = fp._parse(ext, data)
    except (ImportError, AttributeError, TypeError, OSError) as exc:
        raise ValueError(_PARSE) from exc
    except ValueError as exc:
        raise ValueError(_INVALID) from exc
    if errors:
        gaps.add("文件含语法错误，未检查损坏的函数")
    used = offset = scanned = 0
    for fn in funcs:
        if fn.has_error:
            continue
        if start is not None and (
            bisect_left(lines, fn.end_byte) + 1 < start
            or bisect_left(lines, fn.start_byte) + 1 > end
        ):
            continue
        body = fp._body(fn)
        if not body:
            continue
        if body.end_byte - body.start_byte > fp.MAX_BODY_BYTES:
            gaps.add("部分函数体超过字节限制")
            continue
        used += 1
        if used > fp.MAX_FUNCTIONS:
            gaps.add(_LIMIT)
            return
        record = fp._record(fn, lines, deltas)
        params = fp._params(fn)
        tokens = list(islice(_leaves(body, lines, language, params), fp.MAX_TOKENS + 1))
        if len(tokens) > fp.MAX_TOKENS:
            gaps.add(_LIMIT)
            continue
        if tokens and tokens[0] and tokens[0].raw == b"{" and tokens[-1] and tokens[-1].raw == b"}":
            tokens = tokens[1:-1]
        full = start is None or (start <= record["start"] and end >= record["end"])
        if start is not None:
            tokens = [t for t in tokens if t is None or start <= t.first <= t.last <= end]
        # A nested function boundary separates independent runs.
        if not tokens:
            continue
        chunks = [[]]
        for t in tokens:
            if t is None:
                chunks.append([])
            else:
                chunks[-1].append(t)
        digest = sha256(data[record["first"] : record["last"]]).digest()
        for seq in chunks:
            if not seq:
                continue
            scanned += len(seq)
            if scanned > (MAX_ANCHOR if start is not None else fp.MAX_FILE_TOKENS):
                gaps.add(_LIMIT)
                return
            prefix = [0]
            for token in seq:
                prefix.append(prefix[-1] + int(token.raw not in _PUNCT))
            if not prefix[-1]:
                continue
            yield _Part(
                record["name"],
                record["start"],
                record["end"],
                params,
                seq,
                offset,
                prefix,
                full and len(chunks) == 1,
                digest,
                record["first"],
            )
            offset += prefix[-1]


def _informative(tokens):
    """Decline generic calls, repetitive assignment lists and stock guards."""
    ops = set()
    names = set()
    literals = set()
    ordered = []
    for t in tokens:
        if t.raw in _PUNCT:
            continue
        ordered.append(t.shape)
        if t.raw in _LOGIC:
            ops.add(t.raw)
        if not t.shape or t.shape.startswith(b"api:"):
            names.add(t.raw)
        if t.raw.startswith(b"str:") or t.raw[:1].isdigit():
            literals.add(t.raw)
    if len(ordered) < MIN_PARTIAL:
        return False
    repeats = Counter(tuple(ordered[i : i + K]) for i in range(len(ordered) - K + 1))
    if (
        len(repeats) < 4
        or len(repeats) * 5 < len(ordered)
        or max(repeats.values()) * 3 > len(ordered)
    ):
        return False
    if not names or len(names) + len(literals) < 3:
        return False
    if len(names) == 1 and literals <= {b"0", b"1"}:
        return False
    if (
        b"if" in ordered
        and literals <= {b"0", b"1"}
        and not (ops & {b"+", b"-", b"*", b"/", b"%", b"//"})
        and b"=" not in ordered
    ):
        return False
    if not (ops or b"=" in ordered or b"return" in ordered):
        # A list of calls with varying labels (e.g. logging) isn't a
        # distinctive implementation just because each message differs.
        return False
    if ops and (len(ops) >= 2 or literals or len(names) >= 4):
        return True
    return (len(literals) >= 2 and len(names) >= 2) or (
        len(names) >= 5 and len(set(ordered)) >= 6 and len(ordered) >= 16
    )


def _windows(part):
    shapes = [t.shape for t in part.stream]
    for i in range(len(shapes) - K + 1):
        yield tuple(shapes[i : i + K]), i


def _trim(a, b, i, j, size):
    """Drop whole physical lines cut by edits, on both sides at once."""
    stop = i + size
    while i < stop:
        if (i and a[i - 1].last >= a[i].first) or (j and b[j - 1].last >= b[j].first):
            i += 1
            j += 1
        else:
            break
    while i < stop:
        end = j + (stop - i)
        if (stop < len(a) and a[stop - 1].last >= a[stop].first) or (
            end < len(b) and b[end - 1].last >= b[end].first
        ):
            stop -= 1
        else:
            break
    return i, j, stop - i


def _bindings(part, other, i, j, size, forward, reverse):
    """Return a bijection or the first index at which the binding failed."""
    a, b = part.stream, other.stream
    mapping = {}
    inverse = {}
    same_slots = len(part.params) == len(other.params)
    depth = a[i].depth - b[j].depth
    for k in range(size):
        x, y = a[i + k], b[j + k]
        if x.shape != y.shape or x.depth - y.depth != depth:
            return k
        if x.shape:
            continue
        p, q = part.params.get(x.raw), other.params.get(y.raw)
        if same_slots and p is not None and q is not None and p != q:
            return k
        if (
            forward.get(x.raw, y.raw) != y.raw
            or reverse.get(y.raw, x.raw) != x.raw
            or mapping.setdefault(x.raw, y.raw) != y.raw
            or inverse.setdefault(y.raw, x.raw) != x.raw
        ):
            return k
    return mapping, inverse


class Fragment:
    """Reusable read-only query over one or several selected function bodies."""

    def __init__(self, path: str, data: bytes, start: int, end: int):
        ext = PurePosixPath(path).suffix.lower()
        self.language = fp.LANGUAGES.get(ext)
        if not self.language:
            raise ValueError(_UNSUPPORTED)
        if len(data) > fp.MAX_BYTES:
            raise ValueError("文件超过片段核对大小限制")
        rows = data.removeprefix(b"\xef\xbb\xbf").splitlines()
        if type(start) is not int or type(end) is not int or not 1 <= start <= end <= len(rows):
            raise ValueError("请选择原件内有效的起止行，行号从 1 开始")
        self.start, self.end = start, end
        self._rows = rows
        gaps = set()
        self._parts = list(_parts(ext, data, start, end, gaps))
        if gaps:
            raise ValueError("所选源码无法完整检查：" + "；".join(sorted(gaps)))
        self.name = self._parts[0].name if len({p.first_byte for p in self._parts}) == 1 else ""
        self.token_count = sum(p.counts[-1] for p in self._parts)
        if self.token_count < MIN_TOKENS:
            raise ValueError("所选区间为空、未包含函数体或过短，请至少选择 10 个有效词元")
        if not _informative(t for p in self._parts for t in p.stream):
            raise ValueError("所选片段重复或接近通用模板，请补充有辨识度的计算或业务逻辑")
        windows = defaultdict(list)
        for index, part in enumerate(self._parts):
            for key, i in _windows(part):
                windows[key].append((index, i))
        self._index = {k: v for k, v in windows.items() if len(v) <= MAX_POSTINGS}
        self._full = defaultdict(list)
        for index, part in enumerate(self._parts):
            self._full[tuple(t.shape for t in part.stream)].append(index)
        if not self._index:
            raise ValueError("重复片段过多，无法可靠定位，请缩小选区")

    def coverage(self, hits):
        """Measure the union, not the sum of per-hit coverage or line lengths."""
        seen = 0
        end = 0
        for i, j in sorted(span for hit in hits for span in hit["anchor_tokens"]):
            if not 0 <= i < j <= self.token_count:
                raise ValueError("词元区间与所选片段不符")
            seen += max(0, j - max(i, end))
            end = max(end, j)
        return seen / self.token_count

    def _runs(self, target, gaps, budget):
        """Merge matching k-grams into diagonal runs before verifying bindings."""

        def preference(index):
            part = self._parts[index]
            return (
                part.digest != target.digest,
                part.name != target.name,
                abs(part.start - target.start),
                index,
            )

        # Exact shape hits, including the selected file itself, cannot be
        # lost solely because some k-grams are too common for the sparse pass.
        whole = self._full.get(tuple(t.shape for t in target.stream), ())
        for index in sorted(whole, key=preference):
            part = self._parts[index]
            if isinstance(_bindings(part, target, 0, 0, len(part.stream), {}, {}), tuple):
                return [(index, 0, 0, len(part.stream))]
        active = {}
        runs = []
        for key, j in _windows(target):
            for index, i in self._index.get(key, ()):
                budget[0] -= 1
                if budget[0] < 0:
                    gaps.add(_BUDGET)
                    return []
                diagonal = (index, i - j)
                run = active.get(diagonal)
                if run and j <= run[2] + run[3]:
                    run[3] = j + K - run[2]
                else:
                    if len(runs) >= MAX_RUNS:
                        gaps.add(_BUDGET)
                        return []
                    run = [index, i, j, K]
                    active[diagonal] = run
                    runs.append(run)
        # A seed can end at a suppressed, hot window. Extend only up to
        # K-1 tokens on each side; do not perform an unbounded suffix search.
        b = target.stream
        for run in runs:
            index, i, j, n = run
            a = self._parts[index].stream
            for _ in range(K - 1):
                if not i or not j or a[i - 1].shape != b[j - 1].shape:
                    break
                i -= 1
                j -= 1
                n += 1
            for _ in range(K - 1):
                if i + n >= len(a) or j + n >= len(b) or a[i + n].shape != b[j + n].shape:
                    break
                n += 1
            run[1:] = _trim(a, b, i, j, n)
        candidates = []
        for index, i, j, n in runs:
            a = self._parts[index]
            # A change in reuse or parameter direction can leave a long run
            # of equal shapes. Exclude the edited line, not the whole run.
            while n >= K:
                match = _bindings(a, target, i, j, n, {}, {})
                if isinstance(match, tuple):
                    candidates.append((index, i, j, n))
                    break
                left = _trim(a.stream, b, i, j, match)
                if left[-1] >= K:
                    candidates.append((index, *left))
                step = match + 1
                i, j, n = _trim(a.stream, b, i + step, j + step, n - step)
        return sorted(candidates, key=lambda run: (-run[3], preference(run[0]), run[1], run[2]))

    def _hit(self, target, rows, gaps, budget):
        covered = set()
        occupied = set()
        bindings = defaultdict(lambda: ({}, {}))
        kept = []
        for index, i, j, size in self._runs(target, gaps, budget):
            if size <= 0:
                continue
            part = self._parts[index]
            if part.count(i, i + size) < 3:
                continue
            if any(k in occupied for k in range(j, j + size)) or any(
                (index, k) in covered for k in range(i, i + size)
            ):
                continue
            forward, reverse = bindings[index]
            pair = _bindings(part, target, i, j, size, forward, reverse)
            if not isinstance(pair, tuple):
                continue
            if len(kept) >= MAX_RANGES:
                gaps.add("单个函数的对应区间达到上限")
                break
            forward.update(pair[0])
            reverse.update(pair[1])
            occupied.update(range(j, j + size))
            covered.update((index, k) for k in range(i, i + size))
            kept.append((index, i, j, size))
        if not kept:
            return None
        kept.sort()
        spans = []
        positions = []
        verified = []
        for index, i, j, size in kept:
            part = self._parts[index]
            a, b = part.stream, target.stream
            spans.append(
                {
                    "left": [a[i].first, a[i + size - 1].last],
                    "right": [b[j].first, b[j + size - 1].last],
                }
            )
            positions.append([part.offset + part.counts[i], part.offset + part.counts[i + size]])
            verified.extend(a[i : i + size])
        count = sum(end - start for start, end in positions)
        if count < MIN_PARTIAL or not _informative(verified):
            return None
        # Do not surface small boilerplate in a much longer selection. A
        # substantive continuous segment can represent a genuine split.
        if count < min(28, self.token_count * 0.25) or max(e - s for s, e in positions) < 5:
            return None
        method = "partial"
        if len(kept) == 1 and count == self.token_count:
            index, i, j, size = kept[0]
            source = self._parts[index]
            span = spans[0]
            if not source.full or (j == 0 and size == len(target.stream)):
                left, right = span["left"], span["right"]
                same = (
                    source.name == target.name and source.digest == target.digest
                    if source.full
                    else (self._rows[left[0] - 1 : left[1]] == rows[right[0] - 1 : right[1]])
                )
                method = "exact" if same else "normalized"
        return {
            "name": target.name,
            "start": target.start,
            "end": target.end,
            "method": method,
            "coverage": count / self.token_count,
            "matched_tokens": count,
            "ranges": spans,
            "anchor_tokens": positions,
        }

    def _join(self, owner, extra, gaps):
        """Nested declarations split the stream, not the owning function."""
        pairs = list(zip(owner["anchor_tokens"], owner["ranges"], strict=True))
        pairs.extend(zip(extra["anchor_tokens"], extra["ranges"], strict=True))
        kept = []
        for (i, j), span in sorted(pairs, key=lambda p: p[0][0] - p[0][1]):
            if any(i < end and j > start for (start, end), _ in kept):
                continue
            if len(kept) >= MAX_RANGES:
                gaps.add("单个函数的对应区间达到上限")
                break
            kept.append(([i, j], span))
        kept.sort(key=lambda p: p[0])
        owner["anchor_tokens"] = [p[0] for p in kept]
        owner["ranges"] = [p[1] for p in kept]
        owner["method"] = "partial"
        owner["matched_tokens"] = sum(j - i for (i, j), _ in kept)
        owner["coverage"] = owner["matched_tokens"] / self.token_count

    def scan(self, path: str, data: bytes):
        """Never infer disappearance from unsupported, incomplete or invalid input."""
        ext = PurePosixPath(path).suffix.lower()
        if ext not in fp.EXTENSIONS:
            return {"hits": [], "gaps": [_UNSUPPORTED]}
        if fp.LANGUAGES[ext] != self.language:
            return {"hits": [], "gaps": ["目标语言不同，未做跨语言片段核对"]}
        if len(data) > fp.MAX_BYTES:
            return {"hits": [], "gaps": ["文件超过片段核对大小限制"]}
        if not data:
            return {"hits": [], "gaps": ["目标文件为空"]}
        gaps = set()
        owners = {}
        checked = False
        budget = [MAX_SEEDS]
        rows = data.removeprefix(b"\xef\xbb\xbf").splitlines()
        try:
            for part in _parts(ext, data, None, None, gaps):
                checked = True
                if part.counts[-1] < MIN_PARTIAL:
                    continue
                result = self._hit(part, rows, gaps, budget)
                if budget[0] < 0:
                    break
                if result:
                    if part.first_byte in owners:
                        self._join(owners[part.first_byte], result, gaps)
                    elif len(owners) >= MAX_HITS:
                        gaps.add("文件内命中函数达到上限")
                        break
                    else:
                        owners[part.first_byte] = result
        except ValueError as exc:
            gaps.add(str(exc))
        if not checked and not gaps:
            gaps.add(_EMPTY)
        hits = sorted(
            owners.values(), key=lambda h: (-h["matched_tokens"], h["start"], h["end"], h["name"])
        )
        return {"hits": hits, "gaps": sorted(gaps)}
