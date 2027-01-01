"""Local, parser-versioned position fingerprints. No source code is executed.

Retrieval and verification are deliberately separate. The sparse index masks
local identifier spelling and retains literal/operator differences. A hit must
survive a fresh parse and an independent comparison in the original files.
"""

import importlib
import re
from bisect import bisect_left
from collections import Counter, deque
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from itertools import islice
from pathlib import PurePosixPath
from threading import local

from .. import software_dialects, software_lineage
from ..software_p3.correspondence import FUNCTIONS
from ..software_p7 import alignment, expression
from ..software_worker import GRAMMARS as LEGACY_GRAMMARS
from ..software_worker import LANGUAGES as LEGACY_LANGUAGES
from ..software_worker import parse_source

# Extend only repository workflows. Changing the shared worker maps would
# change what an old, independently replayed ZIP comparison considers input.
_EXTRA = {
    "PHP": ("php", "0.26.0", ("function_definition", "method_declaration")),
    "Ruby": ("ruby", "0.23.1", ("method", "singleton_method")),
    "Kotlin": ("kotlin", "1.2.0", ("function_declaration",)),
}
LANGUAGES = {**LEGACY_LANGUAGES, ".php": "PHP", ".rb": "Ruby", ".kt": "Kotlin", ".kts": "Kotlin"}
GRAMMARS = {**LEGACY_GRAMMARS, **{k: v[0] for k, v in _EXTRA.items()}}
EXTENSIONS = set(LANGUAGES)
K = 7
WINDOW = 5
# Minima density is roughly 2/(w+1) on distinct random hashes. Leave room
# below the hard cap for anchor points and less uniform real code.
TARGET_MARKS = 416
MAX_BYTES = 512 * 1024
MAX_BODY_BYTES = 65536
MAX_FUNCTIONS = 2048
MAX_TOKENS = 16384
MAX_FILE_TOKENS = 160000
MAX_FINGERPRINTS = 512
MAX_FILE_FINGERPRINTS = 16384
MAX_RANGES = 64
MAX_BLOCKS = 16
_CACHE = local()


def _version():
    """Invalidate a cached result when either the grammar or the rules change."""
    parts = [
        "repo-winnow-v1",
        "ranges-v4",
        alignment.VERSION,
        K,
        WINDOW,
        TARGET_MARKS,
        MAX_BYTES,
        MAX_BODY_BYTES,
        MAX_FUNCTIONS,
        MAX_TOKENS,
        MAX_FILE_TOKENS,
        MAX_FINGERPRINTS,
        MAX_FILE_FINGERPRINTS,
        "outside-functions-v1",
        MAX_BLOCKS,
    ]
    for name in [
        "tree-sitter",
        *("tree-sitter-" + g.replace("_", "-") for g in sorted(set(LEGACY_GRAMMARS.values()))),
    ]:
        try:
            installed = version(name)
        except PackageNotFoundError:
            installed = "missing"
        parts.append((name, installed))
    return "repo-winnow-v1-" + sha256(repr(parts).encode()).hexdigest()[:20]


VERSION = _version()
HEADER_VERSION = "header-v1"


def require_parser(ext):
    """Validate pinned optional grammars before persisting newly supported input."""
    lang = LANGUAGES.get(ext)
    if lang not in _EXTRA:
        return
    grammar, expected, _ = _EXTRA[lang]
    try:
        _parser(ext)
    except (ImportError, OSError, AttributeError, TypeError, ValueError) as exc:
        raise ValueError(
            f"请安装 tree-sitter-{grammar}=={expected} 后再导入 {lang} 源码。"
        ) from exc


def _parser(ext):
    """Parsers are mutable. Share grammar/query cost only within one thread."""
    from tree_sitter import Language, Parser, Query

    label = LANGUAGES[ext]
    grammar = GRAMMARS[label]
    key = "tsx" if ext == ".tsx" else grammar
    if not hasattr(_CACHE, key):
        kinds = FUNCTIONS
        if label in _EXTRA:
            _, expected, kinds = _EXTRA[label]
            if version("tree-sitter-" + grammar) != expected:
                raise ImportError("Parser version mismatch")
        module = importlib.import_module("tree_sitter_" + grammar)
        method = "language_" + key if grammar == "typescript" else "language"
        if grammar == "php":
            method = "language_php"
        lang = Language(getattr(module, method)())
        query = Query(
            lang,
            " ".join(
                f"({kind}) @fn" for kind in sorted(kinds) if lang.id_for_node_kind(kind, True)
            ),
        )
        setattr(_CACHE, key, (Parser(lang), query))
    return getattr(_CACHE, key)


def _parse(ext, data):
    from tree_sitter import QueryCursor

    if len(data) > MAX_BYTES or b"\0" in data:
        raise ValueError
    normalized = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").encode()
    if ext == ".h":
        # Header files can contain C-only definitions. Match the comparison
        # worker's grammar choice, including the query bound to that grammar.
        detail = {}
        root = parse_source("source.h", normalized, detail).root_node
        _, query = _parser(".c" if detail["parser"] == "c" else ext)
    else:
        parser, query = _parser(ext)
        root = software_dialects.parse(parser, GRAMMARS[LANGUAGES[ext]], normalized).root_node
    funcs = sorted(QueryCursor(query).captures(root).get("fn", ()), key=lambda n: n.start_byte)
    lines = [m.start() for m in re.finditer(b"\n", normalized)]
    # The parser receives LF-only UTF-8. Map node offsets back to raw input.
    delta = 3 if data.startswith(b"\xef\xbb\xbf") else 0
    deltas = [delta]
    for match in re.finditer(rb"\r\n|[\r\n]", data):
        delta += len(match[0]) - 1
        deltas.append(delta)
    errors = root.has_error
    if ext == ".php" and not any(node.type == "php_tag" for node in root.named_children):
        # The mixed HTML/PHP grammar sees a tagless fragment as plain HTML.
        errors = True
    return funcs, lines, deltas, errors


def _body(fn):
    body = fn.child_by_field_name("body")
    if body is None and fn.type == "function_declaration":
        # Kotlin uses an unnamed child for both block and expression bodies.
        return next((c for c in fn.named_children if c.type == "function_body"), None)
    return body


def _params(fn):
    """Keep parameter slots distinct even when a method renames its locals."""
    params = fn.child_by_field_name("parameters")
    if fn.type == "function_declaration" and params is None:
        params = next((c for c in fn.named_children if c.type == "function_value_parameters"), None)
        if params is not None:
            result = {}
            for child in params.named_children:
                if child.type == "parameter":
                    name = next((n for n in child.named_children if n.type == "identifier"), None)
                    if name:
                        result[name.text] = f"p{len(result)}"
            return result
    if (
        params
        and params.type == "formal_parameters"
        and fn.type in {"function_definition", "method_declaration"}
    ):
        variables = [node.child_by_field_name("name") for node in params.named_children]
        if any(node and node.type == "variable_name" for node in variables):
            return {
                node.text: f"p{i}"
                for i, node in enumerate(variables)
                if node and node.type == "variable_name"
            }
    return software_lineage.parameters(fn)


def _name(fn):
    node = fn.child_by_field_name("name") or fn.child_by_field_name("declarator")
    if not node and fn.parent and fn.parent.type == "variable_declarator":
        node = fn.parent.child_by_field_name("name")
    while node and not (
        node.type.endswith("identifier") or node.type in {"name", "operator", "setter"}
    ):
        node = software_lineage.declarator_child(node)
    return node.text[:160].decode("utf-8", "ignore") if node else "匿名"


def _record(fn, lines, deltas):
    # Use the same byte-based lookup as P0. Do not depend on transient
    # parser Point objects for large files on Windows.
    a, b = bisect_left(lines, fn.start_byte), bisect_left(lines, fn.end_byte)
    return {
        "name": _name(fn),
        "start": a + 1,
        "end": b + 1,
        "first": fn.start_byte + deltas[a],
        "last": fn.end_byte + deltas[b],
    }


def _tokens(fn, body, language, lines):
    return expression.tokens(body, _params(fn), language, Counter(), lines, "ranges-v4")


def window_size(tokens):
    grams = max(1, tokens - K + 1)
    adaptive = (2 * grams + TARGET_MARKS - 1) // TARGET_MARKS - 1
    return min(grams, max(WINDOW, adaptive))


def _winnow(stream):
    """K-grams with deterministic rightmost minimizers, plus boundary anchors.

    Keep every selected position, including repeated hashes. The retrieval
    layer decides how frequent a feature is across other functions.
    """
    if len(stream) < K:
        return []
    # The exact pass enforces bindings. In the index a logging call introducing
    # a fresh local identifier must not renumber all following k-grams.
    values = [b"id:v" if token.startswith(b"id:v") else token for token, _, _ in stream]
    queue = deque()
    chosen = []
    width = window_size(len(values))
    for i in range(len(values) - K + 1):
        digest = sha256(b"\0".join(values[i : i + K])).digest()[:16]
        while queue and queue[0][1] <= i - width:
            queue.popleft()
        while queue and queue[-1][0] >= digest:
            queue.pop()
        queue.append((digest, i))
        if not i:
            chosen.append([digest.hex(), stream[0][1], 0])
        if i >= width - 1 and queue[0][1] != chosen[-1][2]:
            key, pos = queue[0]
            chosen.append([key.hex(), stream[pos][1], pos])
    if chosen[-1][2] != queue[-1][1]:
        digest, pos = queue[-1]
        chosen.append([digest.hex(), stream[pos][1], pos])
    return chosen


def _sample(items, limit):
    # Evenly space retained locations; a long function must not monopolize
    # the index or silently turn into a prefix-only search.
    if len(items) <= limit:
        return items
    if limit < 2:
        return items[:limit]
    return [items[i * (len(items) - 1) // (limit - 1)] for i in range(limit)]


def _blocks(data, funcs, lines, ext=None):
    """Conservative exact text anchors outside every parsed function.

    Hash complete paragraphs, normalizing only the UTF-8 BOM and line endings.
    Adjacent functions, blank lines and standalone comment headers are boundaries.
    These anchors do not enter the function rankings or expression proofs.
    """
    spans = iter(
        (bisect_left(lines, f.start_byte) + 1, bisect_left(lines, f.end_byte) + 1) for f in funcs
    )
    span = next(spans, None)
    para = []
    end = 0
    prefixes = (b"#", b"//", b"/*", b"*/")
    if ext in (".php", ".kt", ".kts"):
        # PHPDoc and KDoc occupy many paragraphs outside declarations.
        prefixes += (b"* ", b"*\t")
    for i, line in enumerate(data.removeprefix(b"\xef\xbb\xbf").splitlines() + [b""], 1):
        while span and i >= span[0]:
            end = max(end, span[1])
            span = next(spans, None)
        text = line.strip()
        if i > end and text and not text.startswith(prefixes):
            para.append(line)
            continue
        if len(para) >= 3:
            raw = b"\n".join(para)
            if len(raw) >= 40 and len({x.strip() for x in para if len(x.strip()) > 3}) >= 3:
                yield {"start": i - len(para), "end": i - 1, "digest": sha256(raw).hexdigest()}
        para.clear()


def extract(path: str, data: bytes) -> dict:
    """Extract declaration positions and function-body sparse fingerprints."""
    ext = PurePosixPath(path).suffix.lower()

    def failure(message):
        return {"functions": [], "partial": True, "issues": [message], "failed": True}

    if ext not in EXTENSIONS:
        return failure("未支持该源码类型")
    if len(data) > MAX_BYTES:
        return failure("文件超过索引大小限制")
    try:
        funcs, lines, deltas, errors = _parse(ext, data)
    except (ImportError, AttributeError, TypeError, OSError):
        return failure("缺少或无法加载对应语法解析器")
    except ValueError:
        return failure("文件不是可解析的 UTF-8 文本")
    issues = set()
    if errors:
        issues.add("文件含语法错误，跳过无法解析的函数")
    functions = []
    remaining = MAX_FILE_FINGERPRINTS
    tokens = MAX_FILE_TOKENS
    for fn in funcs:
        body = _body(fn)
        if not body or fn.has_error:
            continue
        if not remaining or not tokens or len(functions) >= MAX_FUNCTIONS:
            issues.add("达到文件级函数、词元或位置指纹上限")
            break
        if body.end_byte - body.start_byte > MAX_BODY_BYTES:
            issues.add("部分函数体超过字节限制")
            continue
        record = _record(fn, lines, deltas)
        limit = min(MAX_TOKENS, tokens)
        seq = list(islice(_tokens(fn, body, LANGUAGES[ext], lines), limit + 1))
        tokens -= min(len(seq), limit)
        record["window"] = window_size(min(len(seq), limit))
        points = _winnow(seq[:limit])
        if LANGUAGES[ext] in _EXTRA:
            # Separate new grammars from each other and from legacy postings.
            # Existing language keys, scores and proofs remain untouched.
            prefix = LANGUAGES[ext].encode() + b"\0"
            for point in points:
                point[0] = sha256(prefix + bytes.fromhex(point[0])).hexdigest()[:32]
        selected = _sample(points, min(remaining, MAX_FINGERPRINTS))
        remaining -= len(selected)
        truncated = len(seq) > limit or len(points) != len(selected)
        if truncated:
            issues.add("部分函数达到词元或指纹上限")
        functions.append({**record, "fingerprints": selected, "truncated": truncated})
    blocks = [] if errors else list(islice(_blocks(data, funcs, lines, ext), MAX_BLOCKS + 1))
    if len(blocks) > MAX_BLOCKS:
        issues.add("函数外段落超过上限，仅记录前 16 段")
    extra = {}
    if LANGUAGES[ext] in _EXTRA:
        grammar, expected, _ = _EXTRA[LANGUAGES[ext]]
        extra["parser"] = f"tree-sitter-{grammar}=={expected}"
    return {
        **extra,
        "functions": functions,
        "blocks": blocks[:MAX_BLOCKS],
        "partial": bool(issues),
        "issues": sorted(issues),
        "failed": errors and not functions,
    }


def _resolve(path, raw, record):
    """Reject stale coordinates; never interpret arbitrary byte slices as functions."""
    ext = PurePosixPath(path).suffix.lower()
    if ext not in EXTENSIONS or len(raw) > MAX_BYTES:
        return None
    funcs, lines, deltas, _ = _parse(ext, raw)
    for fn in funcs:
        if (
            fn.has_error
            or fn.start_byte + deltas[bisect_left(lines, fn.start_byte)] != record["first"]
        ):
            continue
        if any(record.get(k) != v for k, v in _record(fn, lines, deltas).items()):
            continue
        body = _body(fn)
        if not body or body.end_byte - body.start_byte > MAX_BODY_BYTES:
            return None
        seq = list(islice(_tokens(fn, body, LANGUAGES[ext], lines), MAX_TOKENS + 1))
        if (
            len(seq) > MAX_TOKENS
            or len(seq) < alignment.MIN_TOKENS
            or len({v for v, _, _ in seq}) < 8
        ):
            return None
        return fn, body, lines, seq
    return None


def _result(method, ranges, count):
    return {"method": method, "ranges": ranges, "matched_tokens": count}


def _focus(ext, data, record):
    """Reparse only standalone C/Python definitions on large-file hits.

    The caller checks the original file digest. Recheck byte bounds and
    prefix line count before making any relative coordinate absolute again.
    Other grammars may depend on class/context syntax, so keep those intact.
    """
    if ext not in (".c", ".py"):
        return data, record, 0
    first, last = record["first"], record["last"]
    if not 0 <= first < last <= len(data) <= MAX_BYTES:
        raise ValueError
    if first and (data[first - 1 : first].isalnum() or data[first - 1 : first] == b"_"):
        raise ValueError
    offset = (
        data.count(b"\n", 0, first) + data.count(b"\r", 0, first) - data.count(b"\r\n", 0, first)
    )
    if offset + 1 != record["start"]:
        raise ValueError
    return (
        data[first:last],
        {**record, "first": 0, "last": last - first, "start": 1, "end": record["end"] - offset},
        offset,
    )


def _verified_edits(edits):
    """A line containing an edit is never presented as wholly preserved."""
    blocked = {"left": set(), "right": set()}
    for edit in edits:
        if edit["kind"] != "match":
            for side, lines in blocked.items():
                if edit[side]:
                    start, end = edit[side]["lines"]
                    lines.update(range(start, end + 1))
    ranges = []
    count = 0
    for edit in edits:
        if edit["kind"] != "match":
            continue
        span = {s: edit[s]["lines"] for s in blocked}
        if any(
            lines.intersection(range(span[s][0], span[s][1] + 1)) for s, lines in blocked.items()
        ):
            continue
        count += edit["left"]["tokens"]
        if ranges and all(span[s][0] == ranges[-1][s][1] + 1 for s in blocked):
            for s in blocked:
                ranges[-1][s][1] = span[s][1]
        elif not ranges or span != ranges[-1]:
            ranges.append(span)
    if count < alignment.MIN_TOKENS or len(ranges) > MAX_RANGES:
        return None
    return _result("ranges-v4", ranges, count)


def verify(
    left_path: str,
    left_bytes: bytes,
    left_fn: dict,
    right_path: str,
    right_bytes: bytes,
    right_fn: dict,
) -> dict | None:
    """Verify a retrieved pair against current input. No code, paths or text in result."""
    exts = [PurePosixPath(path).suffix.lower() for path in (left_path, right_path)]
    if exts[0] not in EXTENSIONS or LANGUAGES[exts[0]] != LANGUAGES.get(exts[1]):
        return None
    try:
        left_bytes, left_fn, lo = _focus(exts[0], left_bytes, left_fn)
        right_bytes, right_fn, ro = _focus(exts[1], right_bytes, right_fn)
        a = _resolve(left_path, left_bytes, left_fn)
        b = (
            a
            if exts[0] == exts[1] and left_fn == right_fn and left_bytes == right_bytes
            else _resolve(right_path, right_bytes, right_fn)
        )
    except (ValueError, TypeError, KeyError, ImportError, AttributeError, OSError):
        return None
    if not a or not b:
        return None
    result = _compare(left_path, left_bytes, a, right_path, right_bytes, b, exts)
    if result:
        if LANGUAGES[exts[0]] in _EXTRA:
            grammar, expected, _ = _EXTRA[LANGUAGES[exts[0]]]
            result["parser"] = f"tree-sitter-{grammar}=={expected}"
        for span in result["ranges"]:
            span["left"] = [i + lo for i in span["left"]]
            span["right"] = [i + ro for i in span["right"]]
    return result


def _compare(left_path, left_bytes, a, right_path, right_bytes, b, exts):
    x, y = a[3], b[3]
    if [v for v, _, _ in x] == [v for v, _, _ in y]:
        method = "exact" if a[1].text == b[1].text else "ranges-v4-exact"
        return _result(
            method, [{"left": [x[0][1], x[-1][2]], "right": [y[0][1], y[-1][2]]}], len(x)
        )
    indexes = []
    for path, data, (fn, body, lines, _), ext in zip(
        (left_path, right_path), (left_bytes, right_bytes), (a, b), exts, strict=True
    ):
        index = expression.Fragments("ranges-v4")
        language = LANGUAGES[ext]
        index.alignment.file(path, data, language)
        index.add(path, body, _params(fn), language, lines)
        indexes.append(index)
    exact = expression.compare(indexes, False)
    approx = exact["alignment"]
    if approx["pairs"]:
        return _verified_edits(approx["pairs"][0]["edits"])
    if not exact["pairs"] or exact["total"] > MAX_RANGES:
        return None
    # Keep only disjoint intervals to avoid counting repeated source lines.
    ranges = []
    count = 0
    for pair in exact["pairs"]:
        span = {s: [pair[s][1], pair["ends"][i]] for i, s in enumerate(("left", "right"))}
        if any(old[s][0] <= span[s][1] and span[s][0] <= old[s][1] for old in ranges for s in span):
            continue
        ranges.append(span)
        count += pair["tokens"]
    return _result("ranges-v4-exact", ranges, count) if ranges else None
