"""Source-range comparison with explicit exclusions and original evidence hashes."""

import json
import re
from bisect import bisect_left
from collections import Counter, defaultdict
from hashlib import sha256

WINDOW = 24
INDEX_LIMIT = 60000
PREVIEW_LIMIT = 32
DISGUISED = re.compile(rb"(?:_?0x[0-9a-fA-F]{4,}|[IlO_]{4,}|_[a-f0-9]{8,})\Z")
LITERAL = re.compile(rb"0[xX][0-9a-fA-F]{1,7}\Z")
STRINGS = {
    "string",
    "string_literal",
    "template_string",
    "character_literal",
    "raw_string_literal",
}


def constant(node, language, depth=0):
    if depth > 8 or node.end_byte - node.start_byte > 512:
        return None
    if node.type in ("string", "string_literal"):
        raw = node.text
        if raw.startswith(b'"') and raw.endswith(b'"'):
            try:
                value = json.loads(raw)
                if isinstance(value, str) and value.isascii() and "\\" not in value:
                    return value
            except ValueError:
                pass
        return None
    if node.type in (
        "number",
        "integer",
        "decimal_integer_literal",
        "hex_integer_literal",
    ) and re.fullmatch(rb"(?:0|[1-9][0-9]{0,7}|0[xX][0-9a-fA-F]{1,7})", node.text):
        return int(node.text, 0)
    if node.type == "parenthesized_expression" and node.named_child_count == 1:
        return constant(node.named_children[0], language, depth + 1)
    if node.type not in ("binary_expression", "binary_operator") or node.child_count != 3:
        return None
    a, op, b = node.children
    x, y = constant(a, language, depth + 1), constant(b, language, depth + 1)
    if isinstance(x, str) and isinstance(y, str) and op.text == b"+":
        return x + y
    if type(x) is int and type(y) is int:
        value = {
            b"+": x + y,
            b"-": x - y,
            b"*": x * y,
            b"^": x ^ y,
            b"&": x & y,
            b"|": x | y,
        }.get(op.text)
        if value is not None and 0 <= value <= 2147483647:
            return value
    return None


def tokens(body, params, language, counts, lines, version, positions=None):
    names = dict(params)
    types = {}
    stack = [body]
    while stack:
        node = stack.pop()
        if "comment" in node.type:
            continue
        folded = None
        if version in ("ranges-v3", "ranges-v4"):
            if (
                node.type in ("while_statement", "for_statement", "do_statement")
                and node.end_byte - node.start_byte <= 16384
                and re.search(rb"\bswitch\s*\(", node.text)
                and node.text.count(b"case ") >= 3
            ):
                counts["dispatch"] += 1
            if language in (
                "Java",
                "JavaScript",
                "TypeScript",
                "Python",
            ) and node.type in (
                "binary_expression",
                "binary_operator",
                "parenthesized_expression",
                "string",
                "string_literal",
            ):
                folded = constant(node, language)
        if isinstance(folded, str):
            raw = json.dumps(folded).encode()
            if raw != node.text:
                counts["strings"] += 1
            value = b"string:" + sha256(raw).digest()
        elif type(folded) is int:
            counts["arithmetic"] += 1
            value = str(folded).encode()
        elif node.type in STRINGS:
            value = b"string:" + sha256(node.text).digest()
        elif version != "ranges-v1" and language == "Java" and node.type == "type_identifier":
            value = b"type:" + types.setdefault(node.text, str(len(types))).encode()
        elif node.type.endswith("identifier") or (
            language == "PHP" and node.type == "variable_name"
        ):
            if DISGUISED.fullmatch(node.text):
                counts["masked"] += 1
            value = b"id:" + names.setdefault(node.text, f"v{len(names)}").encode()
        elif node.child_count:
            stack.extend(reversed(node.children))
            continue
        else:
            value = node.text
            if LITERAL.fullmatch(value) and language in {
                "Python",
                "JavaScript",
                "TypeScript",
                "Java",
            }:
                value = str(int(value, 16)).encode()
                counts["hex"] += 1
        if positions is not None:
            positions.append((node.start_byte, node.end_byte))
        yield (
            value,
            bisect_left(lines, node.start_byte) + 1,
            bisect_left(lines, max(node.start_byte, node.end_byte - 1)) + 1,
        )


def array_swap(stream):
    values = [value for value, _, _ in stream]
    if len(values) != 27:
        return False
    temp, array, first, second = (values[i] for i in (2, 4, 6, 16))
    names = {temp, array, first, second}
    if len(names) != 4 or not all(name.startswith(b"id:") for name in names):
        return False
    a = [array, b"[", first, b"]"]
    b = [array, b"[", second, b"]"]
    return values[2:] == [
        temp,
        b"=",
        *a,
        b";",
        *a,
        b"=",
        *b,
        b";",
        *b,
        b"=",
        temp,
        b";",
        b"}",
    ]


class Fragments:
    def __init__(self, version="ranges-v3"):
        if version not in ("ranges-v1", "ranges-v2", "ranges-v3", "ranges-v4"):
            raise ValueError("不支持的表达片段版本")
        self.version = version
        self.bank = defaultdict(list)
        self.counts = Counter(masked=0, hex=0, short=0, indexed=0, omitted=0)
        if version in ("ranges-v3", "ranges-v4"):
            self.counts.update(strings=0, arithmetic=0, dispatch=0)
        self.alignment = None
        if version == "ranges-v4":
            # Older offline replay kits contain only the exact matcher.
            if __package__:
                from . import alignment
            else:
                import alignment
            self.alignment = alignment.Index()
        self.streams = []
        self.offsets = []
        self.boundaries = []
        self.swaps = set()

    def add(self, path, body, params, language, lines):
        full = self.counts["indexed"] >= INDEX_LIMIT
        if full and self.alignment is None:
            self.counts["omitted"] += 1
            return
        positions = [] if self.alignment is not None else None
        stream = list(
            tokens(
                body,
                params,
                language,
                Counter() if full else self.counts,
                lines,
                self.version,
                positions,
            )
        )
        if self.alignment is not None:
            boundaries = self.alignment.add(path, body, language, stream, positions)
        if full:
            self.counts["omitted"] += 1
            return
        if len(stream) < WINDOW:
            self.counts["short"] += 1
            return
        encoded = [sha256(value).digest()[:16] for value, _, _ in stream]
        index = len(self.streams)
        if self.version != "ranges-v1" and language == "Java" and array_swap(stream):
            self.swaps.add(index)
        self.streams.append((path, stream, encoded))
        if positions is not None:
            self.offsets.append(positions)
            self.boundaries.append(boundaries)
        for start in range(len(stream) - WINDOW + 1):
            if self.counts["indexed"] >= INDEX_LIMIT:
                self.counts["omitted"] += 1
                break
            key = sha256(b"".join(encoded[start : start + WINDOW])).digest()
            if len(self.bank[key]) < 2:
                self.bank[key].append((index, start))
            self.counts["indexed"] += 1


def _blocked(pairs, side):
    """All non-matching edits are disjoint half-open intervals per source file."""
    blocked = defaultdict(list)
    for pair in pairs:
        for edit in pair["edits"]:
            if edit["kind"] != "match" and edit[side] is not None:
                blocked[pair[side][0]].append(tuple(edit[side]["bytes"]))
    return {path: sorted(spans) for path, spans in blocked.items()}


def _overlaps(index, stream, start, blocked):
    spans = blocked.get(index.streams[stream][0])
    if not spans:
        return False
    offsets = index.offsets[stream]
    lo, hi = offsets[start][0], offsets[start + WINDOW - 1][1]
    k = bisect_left(spans, (hi,))
    return k > 0 and spans[k - 1][1] > lo


def _whole_statements(runs, left, right, counts):
    """An equal edge token may be an unrelated identifier in a new statement.
    Trim both sides to shared syntactic boundaries even when there is no
    accepted approximate pair. Keep the ordinary exact layer for other languages.
    """
    for group, start, end in runs:
        i, j, delta = group
        a, b = left.boundaries[i], right.boundaries[j]
        if not a or not b:
            yield group, start, end
            continue
        original = end - start - WINDOW + 1
        while end - start >= WINDOW and (start not in a or start + delta not in b):
            start += 1
        while end - start >= WINDOW and (end not in a or end + delta not in b):
            end -= 1
        dropped = original - max(0, end - start - WINDOW + 1)
        if dropped:
            counts["alignment"] += dropped
            counts["retained"] -= dropped
        if end - start >= WINDOW:
            yield group, start, end


def compare(indexes, partial):
    left, right = indexes[:2]
    alignment = None
    if left.alignment is not None:
        alignment = left.alignment.compare([item.alignment for item in indexes], partial)
        blocked_a = _blocked(alignment["pairs"], "left")
        blocked_b = _blocked(alignment["pairs"], "right")
    upstream = indexes[2].bank if len(indexes) == 3 else {}
    shared = left.bank.keys() & right.bank.keys()
    counts = Counter(upstream=0, repeated=0, simple=0, retained=0)
    if left.version != "ranges-v1":
        counts["idiom"] = 0
    positions = []
    for key in shared:
        if key in upstream:
            counts["upstream"] += 1
        elif len(left.bank[key]) > 1 or len(right.bank[key]) > 1:
            counts["repeated"] += 1
        else:
            first, offset = left.bank[key][0]
            second, other = right.bank[key][0]
            if first in left.swaps or second in right.swaps:
                counts["idiom"] += 1
                continue
            if len(set(left.streams[first][2][offset : offset + WINDOW])) < 10:
                counts["simple"] += 1
                continue
            # v4 only: a matching delimiter may belong to an inserted line.
            # Drop overlapping windows *before* joining, so a trimmed or split
            # run must independently satisfy the full 24-token threshold.
            if alignment is not None and (
                _overlaps(left, first, offset, blocked_a)
                or _overlaps(right, second, other, blocked_b)
            ):
                counts["alignment"] += 1
                continue
            counts["retained"] += 1
            positions.append((first, second, other - offset, offset))
    runs = []
    for first, second, delta, start in sorted(positions):
        group = (first, second, delta)
        if runs and runs[-1][0] == group and runs[-1][2] == start + WINDOW - 1:
            runs[-1][2] += 1
        else:
            runs.append([group, start, start + WINDOW])
    if alignment is not None:
        runs = list(_whole_statements(runs, left, right, counts))
    pairs = []
    for (first, second, delta), start, end in sorted(runs, key=lambda run: run[1] - run[2])[
        :PREVIEW_LIMIT
    ]:
        path_a, stream_a, encoded = left.streams[first]
        path_b, stream_b, _ = right.streams[second]
        pairs.append(
            {
                "left": [path_a, stream_a[start][1]],
                "right": [path_b, stream_b[start + delta][1]],
                "ends": [stream_a[end - 1][2], stream_b[end + delta - 1][2]],
                "tokens": end - start,
                "fingerprint": sha256(b"".join(encoded[start:end])).hexdigest(),
                "kind": "表达复核",
            }
        )
    incomplete = partial or any(
        item.counts["omitted"] or not item.counts["indexed"] for item in indexes
    )
    result = {
        "version": left.version,
        "window": WINDOW,
        "shared": len(shared),
        "filters": dict(counts),
        "sides": [dict(item.counts) for item in indexes],
        "partial": incomplete,
        "baseline": bool(len(indexes) == 3),
        "total": len(runs),
        "pairs": pairs,
    }
    if alignment is not None:
        alignment["excluded_windows"] = counts["alignment"]
        result["alignment"] = alignment
    return result
