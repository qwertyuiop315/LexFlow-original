"""Static function correspondence. This file also ships in the offline kit."""

from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import importlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE if (HERE / "software_worker.py").exists() else HERE.parent
if not __package__:
    sys.path.insert(0, str(ROOT))
    from software_worker import sources, walk, GRAMMARS, LANGUAGES
else:
    from ..software_worker import sources, walk, GRAMMARS, LANGUAGES
sys.path.append(
    str(
        (HERE if ROOT == HERE else ROOT.parents[2] / ".local-tools")
        / "software-parsers"
    )
)

FUNCTIONS = {
    "function_definition",
    "function_item",
    "function_declaration",
    "method_declaration",
    "method_definition",
    "constructor_declaration",
    "arrow_function",
    "function_expression",
    "local_function_statement",
    "generator_function_declaration",
}
MAX_FUNCTIONS = 2048
MAX_COMPONENT = 64
LIMIT = "仅表示结构候选。覆盖按去标识符后相同的函数体或语句字节区间并集计算，分母为扣除上游后的已索引函数体。短函数、重复模式及并列候选需复核，无法推断复制方向或权属。"


@dataclass
class Function:
    path: str
    name: str
    line: int
    start: int
    end: int
    key: bytes
    size: int
    grams: set
    blocks: dict
    calls: set

    def span(self):
        return (self.path, self.start, self.end)


def digest(tokens):
    return sha256(b"\0".join(tokens)).digest()[:16]


def tokens(root):
    # Preserve operators, literals and repeated identifier spellings within this subtree.
    names = {}
    stack = [root]
    while stack:
        node = stack.pop()
        if "comment" in node.type:
            continue
        if node.type.endswith("identifier"):
            yield names.setdefault(node.text, b"#" + str(len(names)).encode())
        elif node.type in {
            "string",
            "string_literal",
            "character_literal",
            "template_string",
        }:
            yield node.text
        elif node.child_count:
            stack.extend(reversed(node.children))
        else:
            yield node.text


def describe(path, fn, body, newlines):
    name = fn.child_by_field_name("name") or fn.child_by_field_name("declarator")
    if not name and fn.parent and fn.parent.type == "variable_declarator":
        name = fn.parent.child_by_field_name("name")
    while name and not name.type.endswith("identifier"):
        name = name.child_by_field_name("declarator") or name.child_by_field_name(
            "name"
        )
    label = name.text[:160].decode("utf8", "ignore") if name else "〈匿名〉"
    seq = list(tokens(body))
    # Deterministic selection bounds storage even on generated sources.
    grams = {digest(seq[i : i + 6]) for i in range(max(0, len(seq) - 5))}
    blocks = defaultdict(list)
    calls = set()
    for node in walk(body):
        if node.type in {
            "call",
            "call_expression",
            "method_invocation",
            "invocation_expression",
        }:
            target = node.child_by_field_name("function") or node.child_by_field_name(
                "name"
            )
            if target and target.end_byte - target.start_byte < 160:
                calls.add(target.text)
        if node.type in {
            "expression_statement",
            "return_statement",
            "return_expression",
            "local_variable_declaration",
            "declaration",
            "let_declaration",
            "lexical_declaration",
            "short_var_declaration",
            "assignment_statement",
            "variable_declaration",
            "throw_statement",
            "raise_statement",
        }:
            part = list(tokens(node))
            if len(part) >= 7:
                blocks[digest(part)].append(
                    (
                        path,
                        node.start_byte,
                        node.end_byte,
                        bisect_left(newlines, node.start_byte) + 1,
                    )
                )
    return Function(
        path,
        label,
        bisect_left(newlines, fn.start_byte) + 1,
        body.start_byte,
        body.end_byte,
        digest(seq),
        len(seq),
        set(sorted(grams)[:192]),
        dict(blocks),
        calls,
    )


def collect(snapshot):
    from tree_sitter import Parser, Language

    items = []
    remaining = 8 * 1024 * 1024
    info = dict(files=0, skipped=0, found=0, omitted=0, excluded=0)
    for path, raw in sorted(sources(*snapshot)):
        info["files"] += 1
        suffix = Path(path).suffix.lower()
        grammar = GRAMMARS[LANGUAGES[suffix]]
        try:
            module = importlib.import_module("tree_sitter_" + grammar)
            getter = (
                "language_tsx"
                if suffix == ".tsx"
                else "language_typescript"
                if grammar == "typescript"
                else "language"
            )
            data = (
                raw.decode("utf-8-sig")
                .replace("\r\n", "\n")
                .replace("\r", "\n")
                .encode()
            )
            root = Parser(Language(getattr(module, getter)())).parse(data).root_node
            if root.has_error:
                raise ValueError("parse")
        except (ImportError, AttributeError, ValueError, TypeError):
            info["skipped"] += 1
            continue
        newlines = [i for i, c in enumerate(data) if c == 10]
        for fn in walk(root):
            if fn.type not in FUNCTIONS:
                continue
            body = fn.child_by_field_name("body")
            if not body:
                continue
            info["found"] += 1
            if len(items) >= MAX_FUNCTIONS or body.end_byte - body.start_byte > min(
                65536, remaining
            ):
                info["omitted"] += 1
                continue
            remaining -= body.end_byte - body.start_byte
            items.append(describe(path, fn, body, newlines))
    return items, info


def assign(weights):
    """Maximum-weight rectangular assignment with zero-cost unmatched columns."""
    n = len(weights)
    m = len(weights[0]) + n
    u, v, p, prev = [0] * (n + 1), [0] * (m + 1), [0] * (m + 1), [0] * (m + 1)
    for row in range(1, n + 1):
        p[0] = row
        j = 0
        best = [10**9] * (m + 1)
        used = set()
        while p[j]:
            used.add(j)
            i = p[j]
            step = 10**9
            for k in range(1, m + 1):
                if k in used:
                    continue
                cost = -(weights[i - 1][k - 1] if k <= m - n else 0) - u[i] - v[k]
                if cost < best[k]:
                    best[k], prev[k] = cost, j
                if best[k] < step:
                    step, next_col = best[k], k
            for k in range(m + 1):
                if k in used:
                    u[p[k]] += step
                    v[k] -= step
                else:
                    best[k] -= step
            j = next_col
        while j:
            p[j] = p[prev[j]]
            j = prev[j]
    return [
        (p[j] - 1, j - 1)
        for j in range(1, m - n + 1)
        if p[j] and weights[p[j] - 1][j - 1] > 0
    ]


def components(edges):
    graph = defaultdict(set)
    for i, j in edges:
        graph[i].add(~j)
        graph[~j].add(i)
    while graph:
        queue = [next(iter(graph))]
        members = set()
        while queue:
            node = queue.pop()
            if node in members:
                continue
            members.add(node)
            queue.extend(graph.pop(node) - members)
        yield sorted(x for x in members if x >= 0), sorted(~x for x in members if x < 0)


def union_size(spans):
    ends = defaultdict(int)
    total = 0
    for path, start, end in sorted(spans):
        total += max(0, end - max(ends[path], start))
        ends[path] = max(end, ends[path])
    return total


def candidates(a, b):
    index = defaultdict(list)
    repeats = Counter(x.key for x in a + b)
    for j, y in enumerate(b):
        for key in y.grams | {y.key}:
            index[key].append(j)
    edges = {}
    dropped = 0
    for i, x in enumerate(a):
        votes = Counter(
            j for key in x.grams | {x.key} if len(index[key]) <= 32 for j in index[key]
        )
        if len(index[x.key]) > 32:
            dropped += 1
        ranked = sorted(votes, key=lambda j: (b[j].key != x.key, -votes[j], j))
        dropped += max(0, len(ranked) - 48)
        for j in ranked[:48]:
            y = b[j]
            exact = x.key == y.key
            if min(x.size, y.size) < 5:
                continue
            common = x.grams & y.grams
            dice = 2 * len(common) / max(1, len(x.grams) + len(y.grams))
            if not exact and (dice < 0.62 or len(common) < 6):
                continue
            score = (
                100
                if exact
                else round(
                    90 * dice
                    + 10 * len(x.calls & y.calls) / max(1, len(x.calls | y.calls))
                )
            )
            if min(x.size, y.size) < 12:
                score -= 25
            if max(repeats[x.key], repeats[y.key]) > 2:
                score -= 15
            if score >= 55:
                edges[i, j] = score
    return edges, dropped


def groups(a, b, used, excluded):
    """Only unique statement subtrees can support split and merge hypotheses."""
    locations = []
    for side, items in enumerate((a, b)):
        index = defaultdict(list)
        for i, x in enumerate(items):
            for key, spans in x.blocks.items():
                if key not in excluded:
                    index[key].extend((i, span) for span in spans)
        locations.append(index)
    links = defaultdict(list)
    for key in sorted(locations[0].keys() & locations[1].keys()):
        if any(len(index[key]) != 1 for index in locations):
            continue
        (i, left), (j, right) = [index[key][0] for index in locations]
        if i not in used[0] and j not in used[1]:
            links[i, j].append((left, right))
    for rows, cols in components(links):
        if min(len(rows), len(cols)) != 1 or not 2 <= max(len(rows), len(cols)) <= 12:
            continue
        pairs = [(i, j, links[i, j]) for i in rows for j in cols]
        # Require substantial coverage of the original and each proposed part.
        if any(
            union_size(
                s[side][:3]
                for i, j, matches in pairs
                if (i, j)[side] == k
                for s in matches
            )
            < 0.35 * (items[k].end - items[k].start)
            for side, items, ids in ((0, a, rows), (1, b, cols))
            for k in ids
        ):
            continue
        yield ("疑似拆分" if len(rows) == 1 else "疑似合并"), pairs


def analyze(snapshots):
    pools, stats = zip(*(collect(s) for s in snapshots))
    base = pools[2] if len(pools) == 3 else []
    excluded = {x.key for x in base}
    blocks = {k for x in base for k in x.blocks}
    a, b = ([x for x in items if x.key not in excluded] for items in pools[:2])
    partial = any(info["skipped"] or info["omitted"] for info in stats)
    edges, dropped = candidates(a, b)
    used = [set(), set()]
    spans = [[], []]
    pairs = []
    skipped_groups = 0

    def add(i, j, kind, matches, score=None, gap=None, group=None):
        x, y = a[i], b[j]
        for side, index in enumerate((i, j)):
            used[side].add(index)
            spans[side].extend(s[side][:3] for s in matches)
        left, right = matches[0] if matches else (None, None)
        pairs.append(
            dict(
                left=[x.path, left[3] if left else x.line],
                right=[y.path, right[3] if right else y.line],
                names=[x.name, y.name],
                starts=[x.start, y.start],
                kind=kind,
                points=score,
                gap=gap,
                group=group,
                blocks=len(matches),
                fingerprint="p3-" + str(len(pairs) + 1),
            )
        )

    for rows, cols in components(edges):
        if max(len(rows), len(cols)) > MAX_COMPONENT:
            skipped_groups += 1
            continue
        weights = [[edges.get((i, j), 0) for j in cols] for i in rows]
        for r, c in assign(weights):
            i, j = rows[r], cols[c]
            score = weights[r][c]
            alt = max(
                [w for k, w in enumerate(weights[r]) if k != c]
                + [row[c] for k, row in enumerate(weights) if k != r]
                + [0]
            )
            x, y = a[i], b[j]
            exact = x.key == y.key
            labels = []
            if x.name != y.name:
                labels.append("异名")
            if x.path != y.path:
                labels.append("跨文件")
            labels.append("结构一致" if exact else "局部改写")
            if exact:
                matches = [((*x.span(), x.line), (*y.span(), y.line))]
            else:
                matches = [
                    pair
                    for k in sorted((x.blocks.keys() & y.blocks.keys()) - blocks)
                    for pair in zip(x.blocks[k], y.blocks[k])
                ]
            add(i, j, " · ".join(labels), matches, score, score - alt if alt else None)
    singles = len(pairs)
    counts = Counter()
    for group, (kind, links) in enumerate(groups(a, b, used, blocks), 1):
        counts[kind] += 1
        for i, j, matches in links:
            add(i, j, kind, matches, group=group)
    partial = bool(partial or skipped_groups or dropped)
    for side, items in enumerate((a, b)):
        total = union_size(x.span() for x in items)
        covered = union_size(spans[side])
        stats[side].update(
            indexed=len(items),
            excluded=len(pools[side]) - len(items),
            matched=len(used[side]),
            covered=covered,
            total=total,
            coverage=round(covered / total, 6)
            if total and a and b and not partial
            else None,
        )
    pairs.sort(
        key=lambda p: (
            p["group"] is None,
            p["group"] or 0,
            -(p["points"] or 0),
            p["left"],
            p["right"],
        )
    )
    return dict(
        version="p3-v1",
        sides=list(stats),
        partial=partial,
        skipped_groups=skipped_groups,
        pruned=dropped,
        singles=singles,
        splits=counts["疑似拆分"],
        merges=counts["疑似合并"],
        ambiguous=sum(p["gap"] is not None and p["gap"] < 5 for p in pairs),
        pairs=pairs[:32],
        links=len(pairs),
        limit=LIMIT,
    )


if __name__ == "__main__":
    print(
        json.dumps(
            analyze(
                [(name, Path(path).read_bytes()) for name, path in json.load(sys.stdin)]
            )
        )
    )
