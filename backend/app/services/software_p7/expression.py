"""Source-range comparison with explicit exclusions and original evidence hashes."""

from bisect import bisect_left
from collections import Counter, defaultdict
from hashlib import sha256
import re
import json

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
    if (
        node.type not in ("binary_expression", "binary_operator")
        or node.child_count != 3
    ):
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


def tokens(body, params, language, counts, lines, version):
    names = dict(params)
    types = {}
    stack = [body]
    while stack:
        node = stack.pop()
        if "comment" in node.type:
            continue
        folded = None
        if version == "ranges-v3":
            if (
                node.type in ("while_statement", "for_statement", "do_statement")
                and node.end_byte - node.start_byte <= 16384
            ):
                if (
                    re.search(rb"\bswitch\s*\(", node.text)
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
        elif (
            version != "ranges-v1"
            and language == "Java"
            and node.type == "type_identifier"
        ):
            value = b"type:" + types.setdefault(node.text, str(len(types))).encode()
        elif node.type.endswith("identifier"):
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
        if version not in ("ranges-v1", "ranges-v2", "ranges-v3"):
            raise ValueError("不支持的表达片段版本")
        self.version = version
        self.bank = defaultdict(list)
        self.counts = Counter(masked=0, hex=0, short=0, indexed=0, omitted=0)
        if version == "ranges-v3":
            self.counts.update(strings=0, arithmetic=0, dispatch=0)
        self.streams = []
        self.swaps = set()

    def add(self, path, body, params, language, lines):
        if self.counts["indexed"] >= INDEX_LIMIT:
            self.counts["omitted"] += 1
            return
        stream = list(tokens(body, params, language, self.counts, lines, self.version))
        if len(stream) < WINDOW:
            self.counts["short"] += 1
            return
        encoded = [sha256(value).digest()[:16] for value, _, _ in stream]
        index = len(self.streams)
        if self.version != "ranges-v1" and language == "Java" and array_swap(stream):
            self.swaps.add(index)
        self.streams.append((path, stream, encoded))
        for start in range(len(stream) - WINDOW + 1):
            if self.counts["indexed"] >= INDEX_LIMIT:
                self.counts["omitted"] += 1
                break
            key = sha256(b"".join(encoded[start : start + WINDOW])).digest()
            if len(self.bank[key]) < 2:
                self.bank[key].append((index, start))
            self.counts["indexed"] += 1


def compare(indexes, partial):
    left, right = indexes[:2]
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
            counts["retained"] += 1
            positions.append((first, second, other - offset, offset))
    runs = []
    for first, second, delta, start in sorted(positions):
        group = (first, second, delta)
        if runs and runs[-1][0] == group and runs[-1][2] == start + WINDOW - 1:
            runs[-1][2] += 1
        else:
            runs.append([group, start, start + WINDOW])
    pairs = []
    for (first, second, delta), start, end in sorted(
        runs, key=lambda run: run[1] - run[2]
    )[:PREVIEW_LIMIT]:
        path_a, stream_a, encoded = left.streams[first]
        path_b, stream_b, _ = right.streams[second]
        pairs.append(
            dict(
                left=[path_a, stream_a[start][1]],
                right=[path_b, stream_b[start + delta][1]],
                ends=[stream_a[end - 1][2], stream_b[end + delta - 1][2]],
                tokens=end - start,
                fingerprint=sha256(b"".join(encoded[start:end])).hexdigest(),
                kind="表达复核",
            )
        )
    incomplete = partial or any(
        item.counts["omitted"] or not item.counts["indexed"] for item in indexes
    )
    return dict(
        version=left.version,
        window=WINDOW,
        shared=len(shared),
        filters=dict(counts),
        sides=[dict(item.counts) for item in indexes],
        partial=incomplete,
        baseline=bool(len(indexes) == 3),
        total=len(runs),
        pairs=pairs,
    )
