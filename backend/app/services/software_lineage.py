"""Bounded structural anchors and counter-evidence for source snapshots."""

from collections import defaultdict
from hashlib import sha256


def signature(tokens):
    return sha256("\0".join(tokens).encode()).hexdigest()


def declarator_child(node):
    # C++ reference_declarator contains an unlabelled name or function declarator.
    child = node.child_by_field_name("declarator") or node.child_by_field_name("name")
    if not child and node.type in ("reference_declarator", "parenthesized_declarator"):
        child = next(
            (c for c in node.named_children if c.type not in ("comment", "type_qualifier")), None
        )
    return child


def parameters(function):
    params = function.child_by_field_name("parameters") or function.child_by_field_name("parameter")
    declarator = function.child_by_field_name("declarator")
    while not params and declarator:
        params = declarator.child_by_field_name("parameters")
        declarator = declarator_child(declarator)
    if not params:
        return {}
    result = {}
    for arg in [params] if params.type == "identifier" else params.named_children:
        node = arg
        while node and node.type != "identifier":
            node = (
                node.child_by_field_name("declarator")
                or node.child_by_field_name("pattern")
                or node.child_by_field_name("name")
                or node.child_by_field_name("left")
                or next((c for c in node.named_children if c.type == "identifier"), None)
            )
        if node:
            result[node.text] = f"p{len(result)}"
    return result


def winnow(tokens):
    # Prefix to keep OS's whitespace tokenizer from masking our canonical IDs again.
    words = ["@" + token for token in tokens]
    if len(words) < 16:
        return set()
    try:
        from os_compare_agent.minhash import winnowing_fingerprints
    except ImportError:
        from hashlib import sha1

        grams = [
            sha1(" ".join(words[i : i + 12]).encode()).hexdigest()[:24]
            for i in range(len(words) - 11)
        ]
        return {min(grams[i : i + 5]) for i in range(len(grams) - 4)}
    return winnowing_fingerprints(" ".join(words), window_size=5, hash_length=24, min_gram_size=12)


def features():
    return {"strict": {}, "variants": {}, "blocks": {}, "anchors": {}, "capped": False}


def add(features, group, key, value):
    pool = features[group]
    if len(pool) < 4096:
        pool.setdefault(key, value)
    elif key not in pool:
        features["capped"] = True


def compare_sources(facts, profiles):
    sources = [item.get("trace", features()) for item in facts]
    left, right = sources[:2]
    base = sources[2] if len(sources) == 3 else features()
    partial = any(
        item.get("skipped") or src["capped"] for item, src in zip(facts, sources, strict=False)
    )
    labels = {
        "strict": "参数与常量敏感的函数结构",
        "blocks": "局部语法子树",
        "anchors": "抗局部编辑指纹",
    }
    rows, pairs = [], []
    for group, label in labels.items():
        a, b, up = set(left[group]), set(right[group]), set(base[group])
        hits = (a & b) - up
        union = (a | b) - up
        valid = not partial and (a - up) and (b - up) and union
        rows.append(
            {
                "label": label,
                "left": len(a),
                "right": len(b),
                "excluded": len(a & b & up),
                "remaining": len(hits),
                "similarity": round(len(hits) / len(union), 6) if valid else None,
            }
        )
        seen = set()
        for key in sorted(hits):
            locations = (left[group][key], right[group][key])
            identity = tuple(tuple(loc) for loc in locations)
            if identity in seen:
                continue
            seen.add(identity)
            pairs.append(
                {
                    "kind": label,
                    "fingerprint": group + "-" + key,
                    "left": locations[0],
                    "right": locations[1],
                }
            )
            if len(seen) >= 3:
                break
    # A coarse IR can group distinct functions. Only flag unambiguous disagreements.
    groups = []
    for src in sources[:2]:
        index = defaultdict(list)
        for strict, (coarse, loc) in src["variants"].items():
            if strict not in base["variants"]:
                index[coarse].append((strict, loc))
        groups.append(index)
    conflicts = []
    for coarse in sorted(groups[0].keys() & groups[1].keys()):
        a, b = (g[coarse] for g in groups)
        if len(a) == len(b) == 1 and a[0][0] != b[0][0]:
            conflicts.append(
                {
                    "kind": "结构差异",
                    "fingerprint": "diff-" + coarse,
                    "left": a[0][1],
                    "right": b[0][1],
                }
            )
    origins = [item.get("github", {}).get("commit") for item in profiles]
    same_commit = bool(origins[0] and origins[0] == origins[1])
    same_bytes = profiles[0]["sha256"] == profiles[1]["sha256"]
    if same_commit:
        conclusion = "两侧 GitHub 快照指向同一提交。"
    elif same_bytes:
        conclusion = "两份输入的原件 SHA-256 相同。"
    elif partial:
        conclusion = "结构分析覆盖不完整，暂缓来源判断。"
    elif any(row["remaining"] for row in rows[:2]):
        conclusion = "存在可复查的共同实现片段，请核对提交历史与公共模板。"
    elif rows[2]["remaining"]:
        conclusion = "仅发现局部归一化指纹重合，证据不足，需核对原文。"
    elif any(row["excluded"] for row in rows):
        conclusion = "已匹配的结构线索均见于所给上游。"
    else:
        conclusion = "缺少足够的结构线索，无法判断共同来源。"
    if conflicts:
        conclusion += f" 有 {len(conflicts)} 组粗略结构相同，但参数使用、标识符关系或常量不同。"
    if len(facts) == 2:
        conclusion += " 未提供共同上游。"
    if partial and (same_bytes or same_commit):
        conclusion += " 结构分析覆盖不完整。"
    return {
        "rows": rows,
        "pairs": conflicts[:4] + pairs,
        "conflicts": len(conflicts),
        "partial": partial,
        "same_commit": same_commit,
        "same_bytes": same_bytes,
        "conclusion": conclusion,
        "limit": "比例按扣除上游后的不同结构指纹计算。短函数、公共模板及同形算法可能重合，不能确定复制方向、作者或授权。",
    }
