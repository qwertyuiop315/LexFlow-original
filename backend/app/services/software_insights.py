"""Bounded, source-free summaries for software comparisons and case-local recall."""

from collections import Counter, defaultdict


def sketch(item):
    return {
        "keys": sorted(item["fingerprints"])[:256],
        "tokenizer": item.get("tokenizer", "os"),
        "window": item["window"],
        "limit": item["limit"],
    }


def estimate(query, candidate):
    if not candidate or any(
        query[key] != candidate.get(key) for key in ("tokenizer", "window", "limit")
    ):
        return None
    left, right = set(query["keys"]), set(candidate["keys"])
    sample = set(sorted(left | right)[:256])
    return round(len(left & right & sample) / len(sample), 6) if sample else None


def local_matches(left, right, baseline):
    index = defaultdict(list)
    sizes = {}
    for path, keys in right.get("by_file", {}).items():
        usable = set(keys) - baseline
        sizes[path] = len(usable)
        for key in usable:
            index[key].append(path)
    matches = []
    for path, keys in left.get("by_file", {}).items():
        usable = set(keys) - baseline
        hits = Counter(target for key in usable for target in index.get(key, ()))
        for target, shared in hits.items():
            matches.append(
                {
                    "left": path,
                    "right": target,
                    "shared": shared,
                    "exact": left["files"][path] == right["files"][target],
                    "coverage_a": round(shared / len(usable), 6),
                    "coverage_b": round(shared / sizes[target], 6),
                }
            )
    return sorted(
        matches, key=lambda row: (-row["shared"], -row["exact"], row["left"], row["right"])
    )[:12]


def graph(facts, key):
    sets = [{tuple(edge) for edge in item.get(key, [])} for item in facts]
    first, second = sets[:2]
    upstream = sets[2] if len(sets) == 3 else set()
    groups = {
        "共同": (first & second) - upstream,
        "上游": (first & second) & upstream,
        "仅 A": (first - second) - upstream,
        "仅 B": (second - first) - upstream,
    }
    return [
        {"group": label, "count": len(edges), "edges": sorted(edges)[:12]}
        for label, edges in groups.items()
    ]


def insights(facts, baseline, remaining):
    left, right = facts[:2]
    coverage = []
    for item in facts[:2]:
        total = len(set(item["fingerprints"]) - baseline)
        coverage.append(
            round(len(remaining) / total, 6)
            if total and left["fingerprints"] and right["fingerprints"]
            else None
        )
    packages = [set(item.get("inventory", {}).get("packages", [])) for item in facts]
    common = packages[0] & packages[1]
    upstream = packages[2] if len(packages) == 3 else set()
    resources = []
    for item in facts:
        paths = {}
        for path, digest in sorted(item.get("inventory", {}).get("resources", {}).items()):
            paths.setdefault(digest, path)
        resources.append(paths)
    shared_assets = resources[0].keys() & resources[1].keys()
    excluded_assets = shared_assets & resources[2].keys() if len(resources) == 3 else set()
    matches = sorted(shared_assets - excluded_assets)
    return {
        "coverage": coverage,
        "files": local_matches(left, right, baseline),
        "calls": graph(facts, "calls"),
        "assets": [
            {"left": resources[0][key], "right": resources[1][key], "sha256": key}
            for key in matches[:20]
        ],
        "asset_count": len(matches),
        "excluded_assets": len(excluded_assets),
        "modules": graph(facts, "modules"),
        "common_packages": sorted(common - upstream)[:40],
        "package_count": len(common - upstream),
        "upstream_packages": len(common & upstream),
    }
