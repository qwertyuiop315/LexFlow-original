"""Offline, deterministic line attribution benchmark.

python scripts/benchmark_p1_attribution.py --check --output report.json

Labels are attached when constructing each snapshot, before importing the
algorithm. No prediction, substring search or algorithm threshold supplies
labels. Each copied line carries its exact upstream origin. The three labels
are public (can deduct), own (original or rewritten), and hold (nonunique
or missing origin). Ambiguous source lines are not treated as self-authored.
The same scenario across languages is correlated, not independent field data.
"""

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = ("js", "ts", "py")
# Four small arithmetic fragments. These files are never executed.
PROJECTS = {
    "warehouse": (
        ("incoming", "received + transferred"),
        ("sellable", "incoming - damaged"),
        ("onHand", "opening + sellable"),
        ("committed", "orders + holds"),
        ("remaining", "onHand - committed"),
        ("safety", "leadDays * dailyDemand"),
        ("reorder", "safety - remaining"),
        ("grossOrder", "reorder + reserve"),
        ("cost", "grossOrder * unitCost"),
    ),
    "thermal": (
        ("temperature", "rawReading * scale"),
        ("corrected", "temperature + bias"),
        ("gap", "setPoint - corrected"),
        ("slope", "gap - lastGap"),
        ("area", "elapsed * gap"),
        ("integral", "previousArea + area"),
        ("response", "gap * gain + slope * damping"),
        ("adjustment", "integral * inertia"),
        ("drive", "response + adjustment"),
    ),
    "render": (
        ("zoom", "scaleX * scaleY"),
        ("padding", "frameWidth + borderWidth"),
        ("usableWidth", "width - padding"),
        ("usableHeight", "height - padding"),
        ("scaledArea", "zoom * usableWidth * usableHeight"),
        ("pixels", "scaledArea * density"),
        ("encoded", "pixels * bytesPerPixel"),
        ("header", "layerCount * layerBytes"),
        ("storage", "header + encoded"),
    ),
    "transit": (
        ("boarded", "onlineSales + walkIns"),
        ("passengers", "boarded - absences"),
        ("vacancies", "seats - passengers"),
        ("load", "passengers * allowance"),
        ("freight", "cargo + load"),
        ("distance", "route + detour"),
        ("fuel", "distance * consumption"),
        ("fuelCost", "fuel * price"),
        ("tripCost", "fuelCost + wages + tolls"),
    ),
}
SCENARIOS = (
    "copy",
    "relocated",
    "transport",
    "joint_rewrite",
    "right_rewrite",
    "short_custom",
    "second_package",
    "short_copy",
    "no_upstream",
    "name_only",
    "two_upstreams",
    "duplicate_left",
    "split_across_files",
)
FROZEN = "21d3d5c7be216df004f82d9b2a765ba8fe5e9efd033d2d8839182ebc4d11f629"


@dataclass
class Example:
    id: str
    scenario: str
    language: str
    sources: tuple[dict, dict, dict | None]
    # Side -> (source path, physical line) -> (tag, upstream path or "", upstream line)
    labels: tuple[dict, dict]


def _line(lang, name, expression):
    if lang == "js":
        return f"const {name} = {expression};"
    if lang == "ts":
        return f"const {name}: number = {expression};"
    return f"{name} = {expression}"


def example(project, lang, scenario):
    sid = SCENARIOS.index(scenario)
    key = f"{project}/{lang}/{scenario}"
    path = f"{project}/calc.{lang}"
    u_path = f"snapshot-{sid}/lib/calc.{lang}"
    lines = [_line(lang, name, expr) for name, expr in PROJECTS[project]]
    # Each scenario has a distinct input pair even when only U changes.
    lines[0] = lines[0].replace(";", "") + f" + {sid}" + (";" if lang != "py" else "")
    common = [(line, ("public", u_path, i)) for i, line in enumerate(lines, 1)]
    left = {path: common[:]}
    right = {path: common[:]}
    upstream = {u_path: lines}
    own = ("own", "", 0)
    hold = ("hold", "", 0)
    rewrite = _line(lang, PROJECTS[project][4][0], "customBase * coefficient")
    if scenario == "relocated":
        left = {f"v1/{path}": [(_line(lang, "seed", "inputValue"), own), *common]}
        right = {
            f"renamed/{project}/new.{lang}": [*common, (_line(lang, "result", "outputValue"), own)]
        }
    elif scenario in {"joint_rewrite", "right_rewrite"}:
        right[path][4] = (rewrite, own)
        if scenario == "joint_rewrite":
            left[path][4] = (rewrite, own)
        else:
            # A still has this upstream line but B no longer does.
            left[path][4] = (lines[4], hold)
    elif scenario == "short_custom":
        for side in (left, right):
            side[path][4:4] = [(_line(lang, "x", "0"), own)]
        right[path].append((_line(lang, "y", "x + 1"), own))
    elif scenario == "second_package":
        # Shared private module should stay, even next to a valid upstream copy.
        for side in (left, right):
            side["local/" + path] = [
                (_line(lang, f"private{n}", f"before * {n} + delta"), own) for n in range(5)
            ]
    elif scenario == "short_copy":
        # Count *all* planted copies, including the short edge before a rewrite.
        for side in (left, right):
            side[path][2] = (_line(lang, PROJECTS[project][2][0], "manual + reserve"), own)
    elif scenario in {"no_upstream", "two_upstreams", "duplicate_left"}:
        for side in (left, right):
            side[path] = [(line, hold) for line in lines]
        if scenario == "no_upstream":
            upstream = None
        elif scenario == "two_upstreams":
            upstream[f"archive/{path}"] = lines
        else:
            left[f"duplicate/{path}"] = left[path][:]
    elif scenario == "name_only":
        # Same layout, file name, manifest and local text; U has unrelated bodies.
        upstream = {path: [_line(lang, f"other{n}", f"privateInput + {n}") for n in range(9)]}
        for side in (left, right):
            side[path] = [(line, own) for line in lines]
    elif scenario == "split_across_files":
        right = {f"first/{path}": common[:5], f"second/{path}": common[5:]}
    elif scenario not in {"copy", "transport"}:
        raise ValueError(scenario)

    transport = scenario == "transport"
    snapshots, labels = [], []
    for i, side in enumerate((left, right)):
        files, tag_map = {}, {}
        for file, rows in side.items():
            body = "\n".join(value for value, _ in rows)
            if transport:
                body = (
                    "\ufeff" + body.replace("\n", "\t\r\n")
                    if i == 0
                    else body.replace("\n", "\r") + "\r"
                )
            files[file] = body.encode()
            for number, (_, label) in enumerate(rows, 1):
                tag_map[file, number] = label
        snapshots.append(files)
        labels.append(tag_map)
    u = (
        None
        if upstream is None
        else {p: ("\n".join(seq) + "\n").encode() for p, seq in upstream.items()}
    )
    if scenario == "name_only":
        for side in (*snapshots, u):
            side["package.json"] = json.dumps({"name": project, "version": "1.0.0"}).encode()
    return Example(key, scenario, lang, (*snapshots, u), tuple(labels))


def examples():
    return [
        example(project, lang, scenario)
        for project in PROJECTS
        for lang in LANGUAGES
        for scenario in SCENARIOS
    ]


def freeze(rows):
    values = [
        {
            "id": row.id,
            "inputs": [
                {path: sha256(data).hexdigest() for path, data in (files or {}).items()}
                for files in row.sources
            ],
            "labels": [sorted(labels.items()) for labels in row.labels],
        }
        for row in rows
    ]
    return sha256(json.dumps(values, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _recover(files, location, size):
    data = files[location["path"]]
    start, end = location["start"], location["end"]
    rows = data.splitlines(keepends=True)
    if not 1 <= start <= end <= len(rows) or end - start + 1 != size:
        raise ValueError("line_range")
    excerpt = rows[start - 1 : end]
    if sha256(data).hexdigest() != location["sha256"]:
        raise ValueError("file_hash")
    if sha256(b"".join(excerpt)).hexdigest() != location["excerpt_sha256"]:
        raise ValueError("excerpt_hash")
    return [line.decode("utf-8").removeprefix("\ufeff").rstrip(" \t\r\n") for line in excerpt]


def _verify(row, region):
    if region["source_count"] != 1 or len(region["sources"]) != 1:
        raise ValueError("source_count")
    locations = [region["left"], region["right"], region["sources"][0]]
    a, b, u = [
        _recover(files, where, region["lines"])
        for files, where in zip(row.sources, locations, strict=True)
    ]
    if a != b or b != u:
        raise ValueError("contents")
    return locations


def evaluate(row, prediction):
    counts = Counter(cases=1, partial=int(prediction["partial"]))
    audit = []
    predicted = [{}, {}]
    for region in prediction["regions"]:
        if region["eligible"] is not True:
            continue
        counts["deductions"] += 1
        if row.scenario in {"no_upstream", "name_only", "two_upstreams", "duplicate_left"}:
            counts[row.scenario + "_deductions"] += 1
        try:
            left, right, origin = _verify(row, region)
            counts["verified"] += 1
        except (ValueError, KeyError, IndexError, TypeError) as error:
            audit.append({"error": str(error), "id": region.get("id")})
            counts["invalid_regions"] += 1
            continue
        for i, loc in enumerate((left, right)):
            for offset in range(region["lines"]):
                pos = (loc["path"], loc["start"] + offset)
                if pos in predicted[i]:
                    counts["overlap"] += 1
                predicted[i][pos] = ("public", origin["path"], origin["start"] + offset)
    for side, labels, found in zip(("A", "B"), row.labels, predicted, strict=True):
        expected = {p: label for p, label in labels.items() if label[0] == "public"}
        own = {p for p, label in labels.items() if label[0] == "own"}
        correct = {p for p, label in found.items() if label == expected.get(p)}
        counts.update(
            {
                f"{side}_expected": len(expected),
                f"{side}_deducted": len(found),
                f"{side}_correct": len(correct),
                f"{side}_own": len(own),
                f"{side}_own_lost": len(own & found.keys()),
            }
        )
        for error, positions in [
            ("missed", expected.keys() - correct),
            ("false", found.keys() - correct),
        ]:
            if positions:
                audit.append({"side": side, "error": error, "positions": sorted(positions)})
    return counts, audit


def ratio(a, b):
    return round(a / b, 6) if b else None


def summary(c):
    output = {
        "cases": c["cases"],
        "partial": c["partial"],
        "deductions": c["deductions"],
        "verified": c["verified"],
        "trace_rate": ratio(c["verified"], c["deductions"]),
        "invalid_regions": c["invalid_regions"],
        "overlap": c["overlap"],
        "forbidden_deductions": {
            key: c[key + "_deductions"]
            for key in ("no_upstream", "name_only", "two_upstreams", "duplicate_left")
        },
    }
    for side in ("A", "B"):
        expected, found, correct, own, lost = (
            c[side + "_" + key] for key in ("expected", "deducted", "correct", "own", "own_lost")
        )
        output[side] = {
            "public": expected,
            "deducted": found,
            "correct": correct,
            "precision": ratio(correct, found),
            "recall": ratio(correct, expected),
            "own": own,
            "own_lost": lost,
            "retained": ratio(own - lost, own),
        }
    return output


def run():
    rows = examples()
    observed = freeze(rows)
    if observed != FROZEN:
        raise ValueError(f"P1 source and label fingerprint changed: {observed}")
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from app.services.software_attribution.regions import analyze

    total = Counter()
    by_scenario = {key: Counter() for key in SCENARIOS}
    by_language = {key: Counter() for key in LANGUAGES}
    audit = []
    for row in rows:
        result = analyze(*row.sources)
        counts, notes = evaluate(row, result)
        total.update(counts)
        by_scenario[row.scenario].update(counts)
        by_language[row.language].update(counts)
        if notes or result["partial"]:
            audit.append({"case": row.id, "issues": result["issues"], "audit": notes})
    overall = summary(total)
    checks = {
        "deductions_have_originals": overall["trace_rate"] == 1 and not total["overlap"],
        "no_unjustified_deductions": not any(overall["forbidden_deductions"].values()),
        "self_authored_retention": all(
            (overall[side]["retained"] or 0) >= 0.95 for side in ("A", "B")
        ),
        "precise": all(overall[side]["precision"] == 1 for side in ("A", "B")),
        "complete_snapshots": not total["partial"],
        "retrieves_intact_copies": all(
            summary(by_scenario["copy"])[side]["recall"] == 1 for side in ("A", "B")
        ),
    }
    return {
        "corpus": "p1-independent-lines-v1",
        "input_label_sha256": observed,
        "algorithm": result["version"],
        "checks": checks,
        "overall": overall,
        "by_scenario": {k: summary(v) for k, v in by_scenario.items()},
        "by_language": {k: summary(v) for k, v in by_language.items()},
        "audit": audit,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="exit nonzero if a release gate fails")
    parser.add_argument(
        "--output", type=Path, help="write full JSON, including all missed source lines"
    )
    args = parser.parse_args()
    report = run()
    if args.output:
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    print(
        json.dumps(
            {"overall": report["overall"], "checks": report["checks"]}, ensure_ascii=False, indent=2
        )
    )
    if args.check and not all(report["checks"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
