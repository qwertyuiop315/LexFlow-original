"""Deterministic local archaeology, also shipped in the offline verification kit."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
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


def test_file(path):
    p = PurePosixPath(path.lower())
    return bool(
        set(p.parts) & {"test", "tests", "__tests__", "spec", "specs"}
        or re.search(r"(^test_|[._]tests?$|[._]spec$)", p.stem)
        or re.search(r"Tests?$", PurePosixPath(path).stem)
    )


def scan(snapshot):
    functions, info = ir.collect(snapshot)
    counts = Counter()
    languages = Counter()
    tests = []
    sizes = {}
    hashes = {}
    anchors = defaultdict(list)
    for path, raw in sorted(ir.sources(*snapshot)):
        languages[ir.LANGUAGES[PurePosixPath(path).suffix.lower()]] += 1
        sizes[path] = len(raw)
        hashes[path] = sha256(raw).hexdigest()
        if test_file(path):
            tests.append(path)
    for fn in functions:
        counts[fn.path] += 1
        if fn.size >= 12 and not test_file(fn.path):
            anchors[fn.key].append(fn)
    ranked = sorted(sizes, key=lambda p: (-counts[p], -sizes[p], p))
    info.update(
        languages=dict(languages),
        tests=len(tests),
        bytes=sum(sizes.values()),
        indexed=len(functions),
        largest=[dict(path=p, functions=counts[p], bytes=sizes[p]) for p in ranked[:5]],
    )
    return info, anchors, hashes


def focus(snapshot, fn, hashes):
    hits = []
    if fn.name != "〈匿名〉" and fn.name.isidentifier():
        pattern = re.compile(r"(?<!\w)" + re.escape(fn.name) + r"\s*\(")
        for path, raw in sorted(ir.sources(*snapshot)):
            if not test_file(path):
                continue
            for n, line in enumerate(
                raw.decode("utf-8-sig", "replace").splitlines(), 1
            ):
                if pattern.search(line):
                    hits.append([path, n])
                    break
            if len(hits) >= 5:
                break
    return dict(
        name=fn.name,
        path=fn.path,
        line=fn.line,
        key=fn.key.hex(),
        sha256=hashes[fn.path],
        tests=hits,
    )


def local(snapshots):
    scans = [scan(s) for s in snapshots]
    a, b = [s[1] for s in scans[:2]]
    shared = a.keys() & b.keys()
    excluded = shared & scans[2][1].keys() if len(scans) == 3 else set()
    candidates = [k for k in shared - excluded if len(a[k]) == len(b[k]) == 1]
    key = min(candidates, key=lambda k: (-a[k][0].size, k), default=None)
    sides = []
    for snapshot, (info, anchors, hashes) in zip(snapshots[:2], scans):
        # In the absence of a shared anchor, track an independent example per side.
        choices = [
            k
            for k, v in anchors.items()
            if len(v) == 1 and (len(scans) < 3 or k not in scans[2][1])
        ]
        selected = key or min(
            choices, key=lambda k: (-anchors[k][0].size, k), default=None
        )
        info["focus"] = (
            focus(snapshot, anchors[selected][0], hashes) if selected else None
        )
        sides.append(info)
    return dict(
        sides=sides,
        shared=len(candidates),
        excluded=len(excluded),
        partial=any(i["skipped"] or i["omitted"] for i, _, _ in scans),
    )


def historical(path, raw, anchor):
    # Never treat a remote file as an archive or use it as a filesystem path.
    if PurePosixPath(path).suffix.lower() not in ir.LANGUAGES:
        return dict(sha256=sha256(raw).hexdigest(), state="unknown")
    funcs, info = ir.collect((path, raw))
    result = dict(sha256=sha256(raw).hexdigest(), state="unknown")
    if info["skipped"] or info["omitted"]:
        return result
    exact = [x for x in funcs if x.key.hex() == anchor["key"]]
    named = [x for x in funcs if x.name == anchor["name"] and x.name != "〈匿名〉"]
    choices = exact or named
    if len(choices) == 1:
        fn = choices[0]
        result.update(
            name=fn.name,
            line=fn.line,
            key=fn.key.hex(),
            state=("same" if fn.name == anchor["name"] else "renamed")
            if exact
            else "modified",
        )
    else:
        result["state"] = "ambiguous" if choices else "absent"
    return result


if __name__ == "__main__":
    request = json.load(sys.stdin)
    if "snapshots" in request:
        result = local(
            [(name, Path(file).read_bytes()) for name, file in request["snapshots"]]
        )
    else:
        result = [
            historical(name, Path(file).read_bytes(), anchor)
            for name, file, anchor in request["versions"]
        ]
    print(json.dumps(result))


def validate(data, snapshots, profiles):
    if (
        data["version"] != "p5-v1"
        or local(snapshots) != data["local"]
        or len(data["history"]) != 2
    ):
        raise ValueError("P5 本地画像或历史数量不一致")
    for profile, side, trace in zip(profiles, data["local"]["sides"], data["history"]):
        expected = profile.get("github", {}).get("commit")
        seen = set()
        anchor = side["focus"]
        if (
            len(trace["events"]) > 5
            or len(trace["refs"]) > 3
            or (not expected and trace["status"] != "local")
        ):
            raise ValueError("历史范围不一致")
        for i, event in enumerate(trace["events"]):
            if (
                not expected
                or expected != event["commit"]
                or expected in seen
                or not re.fullmatch("[a-f0-9]{40}", expected)
            ):
                raise ValueError("提交父链不一致")
            if (
                i == 0
                and anchor
                and any(
                    event[k] != anchor[k]
                    for k in ("name", "path", "line", "key", "sha256")
                )
            ):
                raise ValueError("快照定位不一致")
            if event["state"] in ("same", "renamed", "head") and (
                not anchor or event["key"] != anchor["key"]
            ):
                raise ValueError("历史结构引用不一致")
            seen.add(expected)
            expected = next(iter(event["parents"]), None)
        for ref in trace["refs"]:
            if (
                ref["commit"] not in seen
                or ref["kind"] not in ("pull", "issues")
                or not 0 < ref["number"] < 10**9
            ):
                raise ValueError("未收录的提交引用")
