"""Static dependency graph. Run in the isolated worker or from the offline kit."""

from bisect import bisect_left
from collections import Counter, defaultdict
from hashlib import sha256
import importlib
import json
from pathlib import Path, PurePosixPath
import posixpath
import sys

HERE = Path(__file__).resolve().parent
if __package__:
    from ..software_p3 import correspondence as ir
else:
    sys.path.insert(
        0,
        str(
            HERE
            if (HERE / "correspondence.py").exists()
            else HERE.parent / "software_p3"
        ),
    )
    import correspondence as ir

LIMIT = "按源码目录聚合，单目录按文件展开。仅比较已对齐组件之间可定位的静态依赖。调用按唯一名称推断，动态绑定、别名及外部服务可能遗漏。共同架构不能单独证明同源。"
MAX_EDGES = 1024
MAX_SITES = 16384


def parse(path, raw):
    from tree_sitter import Parser, Language

    suffix = PurePosixPath(path).suffix.lower()
    grammar = ir.GRAMMARS[ir.LANGUAGES[suffix]]
    mod = importlib.import_module("tree_sitter_" + grammar)
    getter = (
        "language_tsx"
        if suffix == ".tsx"
        else "language_typescript"
        if grammar == "typescript"
        else "language"
    )
    data = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").encode()
    tree = Parser(Language(getattr(mod, getter)())).parse(data)
    if tree.root_node.has_error:
        raise ValueError("syntax")
    lines = [i for i, c in enumerate(data) if c == 10]
    defs = []
    sites = []
    budget = 2**20
    omitted = 0
    for node in ir.walk(tree.root_node):
        line = 1 + bisect_left(lines, node.start_byte)
        if node.type in ir.FUNCTIONS:
            body = node.child_by_field_name("body")
            if body is None:
                continue
            size = body.end_byte - body.start_byte
            if len(defs) >= 2048 or size > min(65536, budget):
                omitted += 1
                continue
            budget -= size
            fn = ir.describe(path, node, body, lines)
            defs.append((fn.name, fn.key, fn.size, line))
            continue
        kind = "call"
        target = None
        if node.type in {
            "call",
            "call_expression",
            "method_invocation",
            "invocation_expression",
        }:
            target = node.child_by_field_name("function") or node.child_by_field_name(
                "name"
            )
            if (
                not target
                or target.type != "identifier"
                or node.child_by_field_name("object")
            ):
                target = None
        elif node.type in {
            "import_statement",
            "export_statement",
            "import_from_statement",
            "preproc_include",
            "import_spec",
            "import_declaration",
        }:
            kind = "import"
            target = (
                node.child_by_field_name("source")
                or node.child_by_field_name("module_name")
                or node.child_by_field_name("path")
            )
            if not target and grammar in {"python", "java"}:
                for child in node.named_children:
                    if child.type in {
                        "dotted_name",
                        "scoped_identifier",
                        "aliased_import",
                    }:
                        part = child.child_by_field_name("name") or child
                        if part.end_byte - part.start_byte <= 240:
                            sites.append((kind, part.text.decode(), line))
                continue
            if not target:
                continue
        else:
            continue
        if len(sites) >= MAX_SITES:
            omitted += 1
            continue
        value = (
            target.text.decode().strip("\"'`")
            if target and target.end_byte - target.start_byte <= 240
            else ""
        )
        sites.append((kind, value, line))
    return defs, sites, omitted


def snapshot(snapshot, cache, prior):
    records = {}
    info = dict(skipped=[], omitted=0, reused=0, files=0)
    for path, raw in sorted(ir.sources(*snapshot)):
        info["files"] += 1
        key = PurePosixPath(path).suffix.lower() + sha256(raw).hexdigest()
        if key in cache:
            info["reused"] += 1
        elif key in prior:
            cache[key] = prior[key]
        else:
            try:
                cache[key] = parse(path, raw)
            except (ImportError, TypeError, AttributeError, ValueError):
                cache[key] = None
        if cache[key] is None:
            info["skipped"].append(path)
            continue
        defs, sites, omitted = cache[key]
        records[path] = (defs, sites)
        info["omitted"] += omitted
    return records, info


def cycles(n, edges):
    # Tarjan SCCs. Archive validation limits the graph to 256 source files.
    adj = defaultdict(list)
    for a, b in sorted(edges):
        adj[a].append(b)
    seen = {}
    low = {}
    stack = []
    active = set()
    groups = []

    def visit(v):
        low[v] = seen[v] = len(seen)
        stack.append(v)
        active.add(v)
        for w in adj[v]:
            if w not in seen:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in active:
                low[v] = min(low[v], seen[w])
        if low[v] == seen[v]:
            group = []
            while True:
                w = stack.pop()
                active.remove(w)
                group.append(w)
                if w == v:
                    break
            if len(group) > 1:
                groups.append(sorted(group))

    for v in range(n):
        if v not in seen:
            visit(v)
    return sorted(groups)


def module_keys(path):
    stem = posixpath.splitext(path)[0]
    yield path
    yield stem
    if stem.endswith(("/index", "/__init__")):
        yield posixpath.dirname(stem)
    if path.startswith("repos/"):
        yield stem[6:]
    if path.endswith((".py", ".java")):
        parts = stem.split("/")
        for i in range(1, min(len(parts), 16)):
            yield "/".join(parts[i:])


def resolve(path, name, modules):
    if not name:
        return set()
    folder = posixpath.dirname(path)
    if path.endswith((".py", ".java")):
        local = len(name) - len(name.lstrip("."))
        name = name[local:].replace(".", "/")
        if local:
            name = posixpath.normpath(
                posixpath.join(folder, "../" * (local - 1) + name)
            )
    elif name.startswith(".") or path.endswith(
        (".c", ".cpp", ".h", ".hpp", ".cc", ".hh", ".cxx")
    ):
        name = posixpath.normpath(posixpath.join(folder, name))
    return modules.get(name, set())


def graph(records, info, base):
    flat = len({posixpath.dirname(p) for p in records}) <= 1
    labels = sorted({p if flat else posixpath.dirname(p) or "." for p in records})
    ids = {label: i for i, label in enumerate(labels)}
    components = {p: ids[p if flat else posixpath.dirname(p) or "."] for p in records}
    nodes = [dict(label=label, files=[], functions=0, anchors=0) for label in labels]
    definitions = defaultdict(list)
    modules = defaultdict(set)
    anchors = defaultdict(list)
    excluded = 0
    for path, (defs, _) in records.items():
        i = components[path]
        node = nodes[i]
        node["files"].append(path)
        for key in module_keys(path):
            modules[key].add(path)
        for name, key, size, line in defs:
            node["functions"] += 1
            if name != "〈匿名〉":
                definitions[
                    ir.LANGUAGES[PurePosixPath(path).suffix.lower()], name
                ].append(path)
            if key in base:
                excluded += 1
            elif size >= 12:
                anchors[key].append((i, path, line, name, size))
    unique = {k: v[0] for k, v in anchors.items() if len(v) == 1}
    for i, *_ in unique.values():
        nodes[i]["anchors"] += 1
    edges = {}
    counts = Counter()
    sites = 0
    for path, (_, refs) in records.items():
        language = ir.LANGUAGES[PurePosixPath(path).suffix.lower()]
        for kind, name, line in refs:
            sites += 1
            if sites > MAX_SITES:
                info["omitted"] += 1
                continue
            matches = (
                definitions.get((language, name), [])
                if kind == "call"
                else resolve(path, name, modules)
            )
            if len(matches) != 1:
                counts["ambiguous" if matches else "unresolved"] += 1
                continue
            target = next(iter(matches))
            # Unique bare names alone cannot establish a call across independent repositories.
            if kind == "call" and repository(path) != repository(target):
                counts["unresolved"] += 1
                continue
            a, b = components[path], components[target]
            counts["resolved"] += 1
            if a == b:
                continue
            if (a, b) not in edges and len(edges) >= MAX_EDGES:
                info["omitted"] += 1
                continue
            edge = edges.setdefault(
                (a, b),
                dict(src=a, dst=b, sites=0, kinds=[], at=[path, line], target=target),
            )
            edge["sites"] += 1
            if kind not in edge["kinds"]:
                edge["kinds"].append(kind)
    info.update(
        nodes=nodes,
        edges=[edges[k] for k in sorted(edges)],
        cycles=cycles(len(nodes), edges),
        excluded=excluded,
        resolved=counts["resolved"],
        unresolved=counts["unresolved"],
        ambiguous=counts["ambiguous"],
        mode="file" if flat else "directory",
    )
    return unique, edges


def repository(path):
    parts = path.split("/")
    return parts[1] if len(parts) > 2 and parts[0] == "repos" else None


def align(left, right):
    votes = defaultdict(list)
    for key in sorted(left.keys() & right.keys()):
        (i, *a), (j, *b) = left[key], right[key]
        votes[i, j].append((a, b))
    mapping = {}
    links = []
    conflicts = 0
    for rows, cols in ir.components(votes):
        weights = [
            [sum(min(128, a[-1]) for a, b in votes.get((i, j), ())) for j in cols]
            for i in rows
        ]
        for r, c in ir.assign(weights):
            i, j = rows[r], cols[c]
            value = weights[r][c]
            other = max(
                [w for k, w in enumerate(weights[r]) if k != c]
                + [row[c] for k, row in enumerate(weights) if k != r]
                + [0]
            )
            if other * 5 >= value * 4:
                conflicts += 1
                continue
            mapping[i] = j
            a, b = max(votes[i, j], key=lambda pair: pair[0][-1])
            links.append(
                dict(
                    a=i,
                    b=j,
                    count=len(votes[i, j]),
                    names=[a[2], b[2]],
                    left=a[:2],
                    right=b[:2],
                )
            )
    return mapping, sorted(links, key=lambda x: (-x["count"], x["a"])), conflicts


def analyze(snapshots, prior=None, cache=None):
    if cache is None:
        cache = {}
    inputs = [snapshot(s, cache, prior or {}) for s in snapshots]
    base = (
        {key for defs, _ in inputs[2][0].values() for _, key, _, _ in defs}
        if len(inputs) == 3
        else set()
    )
    sides = [info for _, info in inputs[:2]]
    (left, a), (right, b) = [graph(records, info, base) for records, info in inputs[:2]]
    mapping, links, conflicts = align(left, right)
    inverse = {j: i for i, j in mapping.items()}
    partial = any(s["omitted"] or s["skipped"] for _, s in inputs)
    uncertain = partial or any(s["ambiguous"] or s["unresolved"] for s in sides)
    pairs = []

    def preview(item, kind):
        if len(pairs) >= 32:
            return
        item["preview"] = len(pairs)
        pairs.append(
            dict(
                left=item["left"],
                right=item["right"],
                kind=kind,
                fingerprint="p4-" + str(len(pairs) + 1),
            )
        )

    for link in links[:16]:
        preview(link, "组件锚点")
    for side, edges, other, match in [
        (sides[0], a, b, mapping),
        (sides[1], b, a, inverse),
    ]:
        side["cross_repo"] = 0
        for (src, dst), e in edges.items():
            repo = repository(e["at"][0])
            target = repository(e["target"])
            e["cross"] = bool(repo and target and repo != target)
            side["cross_repo"] += int(e["cross"])
            counterpart = other.get((match.get(src), match.get(dst)))
            if counterpart:
                e["state"] = "common"
                if side is sides[0]:
                    ref = dict(left=e["at"], right=counterpart["at"])
                    preview(ref, "架构依赖")
                    if "preview" in ref:
                        e["preview"] = counterpart["preview"] = ref["preview"]
            elif src not in match or dst not in match:
                e["state"] = "unaligned"
            else:
                e["state"] = "unknown" if uncertain else "only"
        side["eligible"] = sum(e["state"] != "unaligned" for e in edges.values())
        side["shared"] = sum(e["state"] == "common" for e in edges.values())
        side["coverage"] = (
            round(side["shared"] / side["eligible"], 6)
            if side["eligible"] and not uncertain
            else None
        )
    common = sides[0]["shared"]
    union = sum(s["eligible"] for s in sides) - common
    preserved = sum(
        all(i in mapping for i in group)
        and sorted(mapping[i] for i in group) in sides[1]["cycles"]
        for group in sides[0]["cycles"]
    )
    return dict(
        version="p4-v1",
        sides=sides,
        upstream=inputs[2][1] if len(inputs) == 3 else None,
        links=links,
        conflicts=conflicts,
        partial=partial,
        uncertain=uncertain,
        common=common,
        union=union,
        cycle_groups=preserved,
        similarity=round(common / union, 6)
        if union and not uncertain and all(s["eligible"] for s in sides)
        else None,
        pairs=pairs,
        limit=LIMIT,
    )


def worker(payload):
    # Cache only parse facts from the last request. Rebuild graph and links on every run.
    from importlib.metadata import version, PackageNotFoundError

    versions = []
    for pkg in ["tree-sitter"] + [
        "tree-sitter-" + g for g in sorted(set(ir.GRAMMARS.values()))
    ]:
        try:
            versions.append(version(pkg))
        except PackageNotFoundError:
            versions.append(None)
    signature = sha256(
        json.dumps(versions).encode()
        + Path(__file__).read_bytes()
        + Path(ir.__file__).read_bytes()
        + (ir.ROOT / "software_worker.py").read_bytes()
    ).hexdigest()
    cached = payload.get("cache", {})
    prior = {}
    if cached.get("signature") == signature:
        for key, (defs, sites, omitted) in cached["items"].items():
            prior[key] = (
                [(n, bytes.fromhex(d), s, line) for n, d, s, line in defs],
                sites,
                omitted,
            )
    cache = {}
    result = analyze(
        [(name, Path(path).read_bytes()) for name, path in payload["files"]],
        prior,
        cache,
    )
    items = {}
    remaining = 2 * 1024 * 1024
    for key, record in cache.items():
        if record is None:
            continue
        defs, sites, omitted = record
        entry = ([(n, d.hex(), s, line) for n, d, s, line in defs], sites, omitted)
        cost = len(json.dumps(entry)) + len(key) + 8
        if cost <= remaining:
            items[key] = entry
            remaining -= cost
    return dict(result=result, cache=dict(signature=signature, items=items))


if __name__ == "__main__":
    print(json.dumps(worker(json.load(sys.stdin))))
