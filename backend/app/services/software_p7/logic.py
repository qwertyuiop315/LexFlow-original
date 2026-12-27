"""Bounded intraprocedural dependency slices. No execution of input code."""

from bisect import bisect_left
from collections import Counter, defaultdict
from hashlib import sha256
import importlib
import json
from pathlib import Path, PurePosixPath
import sys

HERE = Path(__file__).resolve().parent
if __package__:
    from ..software_p3 import correspondence as ir
    from ..software_p0 import flow
    from ..software_worker import intermediate, lineage
else:
    sys.path[:0] = [
        str(HERE),
        str(HERE.parent / "software_p3"),
        str(HERE.parent / "software_p0"),
    ]
    import correspondence as ir
    import flow
    from software_worker import intermediate, lineage


def key(value):
    return sha256(repr(value).encode()).hexdigest()[:32]


def slice_graph(body, params, lines):
    nodes = []
    control, data = flow.graph(body, params, ir.walk, nodes)
    # Fixed-point postdominators on the reachable CFG, followed by edge control dependence.
    edges = defaultdict(set)
    for a, _, _, b in control:
        edges[a].add(b)
    all_ids = set(range(len(nodes)))
    post = [all_ids.copy() if edges[i] else {i} for i in all_ids]
    for _ in range(len(nodes) + 1):
        changed = False
        for i in reversed(range(len(nodes))):
            if not edges[i]:
                continue
            reach = {i} | set.intersection(*(post[j] for j in edges[i]))
            if reach != post[i]:
                changed = True
                post[i] = reach
        if not changed:
            break
    incoming = defaultdict(list)
    for a, _, label, b in control:
        if label != "next":
            for target in sorted(post[b] - post[a]):
                incoming[target].append(("control", label, a))
    for origin, dest, slot in data:
        incoming[dest].append(
            ("use", slot, int(origin) if origin.isdigit() else origin)
        )
    queue = [i for i, (kind, _) in enumerate(nodes) if kind == "return"]
    seen = set()
    parameters = set()
    used = []
    controls = 0
    while queue:
        v = queue.pop()
        if v in seen:
            continue
        seen.add(v)
        for kind, label, u in incoming[v]:
            controls += int(kind == "control")
            used.append([kind, u, v, label])
            if isinstance(u, int):
                queue.append(u)
            else:
                parameters.add(u)
    # Order-independent node labels, operand slots and branch direction remain significant.
    labels = {
        i: key(
            (
                nodes[i][0],
                list(intermediate(nodes[i][1], params.copy())) if nodes[i][1] else [],
            )
        )
        for i in seen
    }
    dag = sorted((kind, labels.get(u, u), labels[v], slot) for kind, u, v, slot in used)
    return dict(
        signature=key((sorted(labels.values()), dag)),
        parameters=sorted(parameters),
        control=controls,
        uses=len(used) - controls,
        lines=sorted(
            {
                1 + bisect_left(lines, nodes[i][1].start_byte)
                for i in seen
                if nodes[i][1]
            }
        )[:32],
        edges=used[:48],
        edge_count=len(used),
    )


def index(snapshot, fragments=None):
    from tree_sitter import Language, Parser

    rows = []
    info = Counter()
    imports = Counter()
    budget = 12 * 1024 * 1024
    files = sorted(ir.sources(*snapshot))
    names = {PurePosixPath(p).stem for p, _ in files}
    names.update(part for p, _ in files for part in PurePosixPath(p).parts[:-1])
    refs = []
    defs = Counter()
    for path, raw in files:
        ext = PurePosixPath(path).suffix.lower()
        lang = ir.LANGUAGES[ext]
        grammar = ir.GRAMMARS[lang]
        try:
            mod = importlib.import_module("tree_sitter_" + grammar)
            get = (
                "language_tsx"
                if ext == ".tsx"
                else "language_typescript"
                if grammar == "typescript"
                else "language"
            )
            blob = (
                raw.decode("utf-8-sig")
                .replace("\r\n", "\n")
                .replace("\r", "\n")
                .encode()
            )
            tree = Parser(Language(getattr(mod, get)())).parse(blob)
            if tree.root_node.has_error:
                raise ValueError
        except (ImportError, TypeError, AttributeError, ValueError):
            info["skipped"] += 1
            continue
        lines = [i for i, c in enumerate(blob) if c == 10]
        for fn in ir.walk(tree.root_node):
            if fn.type in {
                "call",
                "call_expression",
                "method_invocation",
                "invocation_expression",
            }:
                target = fn.child_by_field_name("function") or fn.child_by_field_name(
                    "name"
                )
                if (
                    not target
                    or target.type != "identifier"
                    or fn.child_by_field_name("object")
                ):
                    imports["dynamic"] += 1
                else:
                    refs.append((lang, target.text[:160]))
            if fn.type in {
                "import_from_statement",
                "import_statement",
                "import_declaration",
                "import_spec",
                "preproc_include",
            }:
                target = (
                    fn.child_by_field_name("module_name")
                    or fn.child_by_field_name("source")
                    or fn.child_by_field_name("path")
                    or next(iter(fn.named_children), None)
                )
                if target:
                    name = target.text[:240].decode("utf8", "ignore").strip("\"'<>`")
                    root = name.split(".")[0].split("/")[0]
                    label = (
                        "internal"
                        if root in names
                        else "standard"
                        if grammar == "python"
                        and root in sys.stdlib_module_names
                        or grammar == "java"
                        and root == "java"
                        else "relative"
                        if name.startswith(".")
                        else "external"
                    )
                    imports[label] += 1
            if fn.type not in ir.FUNCTIONS:
                continue
            body = fn.child_by_field_name("body")
            if not body:
                continue
            info["found"] += 1
            name = fn.child_by_field_name("name") or fn.child_by_field_name(
                "declarator"
            )
            while name and not name.type.endswith("identifier"):
                name = name.child_by_field_name(
                    "declarator"
                ) or name.child_by_field_name("name")
            if name:
                defs[lang, name.text[:160]] += 1
            size = body.end_byte - body.start_byte
            if len(rows) >= 20000 or size > min(65536, budget):
                info["omitted"] += 1
                continue
            budget -= size
            seq = list(ir.tokens(body))
            params = lineage.parameters(fn)
            if fragments is not None:
                fragments.add(path, body, params, lang, lines)
            strict = list(intermediate(body, params.copy()))
            binding_order = [v for v in strict if v.startswith("p") and v[1:].isdigit()]
            nums = [v for v in seq if v[:1].isdigit()]
            loose = [b"NUM" if v[:1].isdigit() else v for v in seq]
            calls = any(x in strict for x in ("call",))
            template = len(seq) < 12 and (calls or len(seq) < 5)
            if template:
                info["templates"] += 1
            if len(seq) < 5:
                continue
            rows.append(
                dict(
                    path=path,
                    line=1 + bisect_left(lines, fn.start_byte),
                    lang=lang,
                    name=name.text[:120].decode("utf8", "ignore") if name else "匿名",
                    raw=key((seq, binding_order)),
                    strict=key(strict),
                    loose=key((loose, binding_order)),
                    numbers=[key(n) for n in nums[:24]],
                    count=len(nums),
                    size=len(seq),
                    template=template,
                    ops=sum(
                        v
                        in (
                            b"+",
                            b"-",
                            b"*",
                            b"/",
                            b"%",
                            b"<",
                            b">",
                            b"<=",
                            b">=",
                            b"==",
                            b"!=",
                        )
                        for v in seq
                    ),
                    path_index=fn.start_byte,
                )
            )
    for ref in refs:
        count = defs[ref]
        imports["unique" if count == 1 else "ambiguous" if count else "unresolved"] += 1
    return rows, dict(
        found=info["found"],
        indexed=len(rows),
        skipped=info["skipped"],
        omitted=info["omitted"],
        templates=info["templates"],
        references=dict(imports),
    )


def enrich(snapshot, selected):
    from tree_sitter import Parser, Language

    todo = defaultdict(dict)
    for row in selected:
        todo[row["path"]][row["path_index"]] = row
    for path, raw in ir.sources(*snapshot):
        if path not in todo:
            continue
        ext = PurePosixPath(path).suffix.lower()
        g = ir.GRAMMARS[ir.LANGUAGES[ext]]
        get = (
            "language_tsx"
            if ext == ".tsx"
            else "language_typescript"
            if g == "typescript"
            else "language"
        )
        blob = (
            raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").encode()
        )
        tree = Parser(
            Language(getattr(importlib.import_module("tree_sitter_" + g), get)())
        ).parse(blob)
        lines = [i for i, c in enumerate(blob) if c == 10]
        for fn in ir.walk(tree.root_node):
            if fn.type not in ir.FUNCTIONS or fn.start_byte not in todo[path]:
                continue
            row = todo[path][fn.start_byte]
            try:
                row["slice"] = slice_graph(
                    fn.child_by_field_name("body"), lineage.parameters(fn), lines
                )
            except (ValueError, RecursionError):
                pass


def analyze(snapshots, with_ranges=False, *, range_version="ranges-v3"):
    if with_ranges:
        if __package__:
            from . import expression
        else:
            import expression
        indexes = [expression.Fragments(range_version) for snapshot in snapshots]
        pools, stats = zip(
            *(
                index(snapshot, fragments)
                for snapshot, fragments in zip(snapshots, indexes)
            )
        )
    else:
        pools, stats = zip(*(index(snapshot) for snapshot in snapshots))
    base = pools[2] if len(pools) == 3 else []
    excluded = {r["strict"] for r in base}
    groups = []
    for pool, side in zip(pools[:2], stats):
        items = [r for r in pool if r["strict"] not in excluded and not r["template"]]
        side["excluded"] = sum(r["strict"] in excluded for r in pool)
        groups.append(items)
    candidates = []
    used = [set(), set()]
    repeated = 0
    for field in ("raw", "strict", "loose", "signature"):
        if field == "signature":
            for side, (pool, snap) in enumerate(zip(groups, snapshots)):
                ranked = sorted(
                    enumerate(pool),
                    key=lambda t: (
                        t[0] not in used[side],
                        -min(256, t[1]["size"]),
                        t[1]["raw"],
                    ),
                )[:384]
                enrich(snap, [r for _, r in ranked])
                stats[side]["sliced"] = sum("slice" in r for r in pool)
                stats[side]["slice_budget"] = len(ranked)
        maps = []
        for side, pool in enumerate(groups):
            bank = defaultdict(list)
            for i, row in enumerate(pool):
                value = (
                    row.get(field)
                    if field != "signature"
                    else row.get("slice", {}).get("signature")
                )
                if value:
                    bank[value].append(i)
            maps.append(bank)
        for k in sorted(maps[0].keys() & maps[1].keys()):
            if any(len(m[k]) != 1 for m in maps):
                if field == "raw":
                    repeated += 1
                continue
            i, j = maps[0][k][0], maps[1][k][0]
            if i in used[0] or j in used[1]:
                continue
            x, y = groups[0][i], groups[1][j]
            if field == "loose" and (
                x["count"] > 24
                or x["ops"] < 2
                or sum(a != b for a, b in zip(x["numbers"], y["numbers"])) != 1
            ):
                continue
            if field == "strict" and (
                x["lang"] == y["lang"] or min(x["size"], y["size"]) < 8 or x["ops"] < 1
            ):
                continue
            if field == "signature" and (
                x["count"] > 24
                or y["count"] > 24
                or sorted(x["numbers"]) != sorted(y["numbers"])
                or x["slice"]["uses"] < 3
                or len(x["slice"]["lines"]) < 2
            ):
                continue
            used[0].add(i)
            used[1].add(j)
            candidates.append((field, x, y))
    pairs = []
    for field, x, y in sorted(
        candidates, key=lambda t: (t[0] != "loose", -t[1]["size"], t[1]["path"])
    )[:32]:
        pairs.append(
            dict(
                left=[x["path"], x["line"]],
                right=[y["path"], y["line"]],
                names=[x["name"], y["name"]],
                kind={
                    "raw": "归一化结构",
                    "strict": "跨语言 IR",
                    "loose": "常量差异",
                    "signature": "返回切片",
                }[field],
                fingerprint="p7-" + str(len(pairs) + 1),
                slices=[x.get("slice"), y.get("slice")],
            )
        )
    result = dict(
        sides=list(stats),
        pairs=pairs,
        matched=len(candidates),
        changed=sum(f == "loose" for f, _, _ in candidates),
        repeated=repeated,
        strong=sum(
            f == "raw" and x["size"] >= 18 and not x["template"]
            for f, x, y in candidates
        ),
        partial=any(s["skipped"] or s["omitted"] for s in stats),
    )
    if with_ranges:
        result["expression"] = expression.compare(indexes, result["partial"])
    return result


if __name__ == "__main__":
    print(
        json.dumps(
            analyze(
                [(n, Path(p).read_bytes()) for n, p in json.load(sys.stdin)],
                with_ranges=True,
            )
        )
    )
