"""Repeatable controlled edits to pinned Java methods, without running the inputs."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("samples", type=Path)
    parser.add_argument(
        "--version", choices=["ranges-v1", "ranges-v2", "ranges-v3"], default="ranges-v3"
    )
    args = parser.parse_args()
    folder = args.samples
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from app.services.software_p7 import logic
    from tree_sitter import Language, Parser
    import tree_sitter_java

    java = Parser(Language(tree_sitter_java.language()))
    manifest = json.loads((root / "tests/realworld_p3.json").read_text(encoding="utf8"))
    rows = []
    for path, expected in manifest["files"].items():
        sample = folder / path
        if not sample.is_file():
            sample = folder / (path.split("/")[1] + ".java")
        raw = sample.read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError(path)
        tree = java.parse(raw)
        for method in logic.ir.walk(tree.root_node):
            if method.type != "method_declaration" or not method.child_by_field_name(
                "body"
            ):
                continue
            original = method.text
            modified = original
            mapping = {}
            for node in reversed(list(logic.ir.walk(method))):
                if node.type != "identifier":
                    continue
                replacement = mapping.setdefault(
                    node.text, f"_0x{len(mapping):04x}".encode()
                )
                modified = (
                    modified[: node.start_byte - method.start_byte]
                    + replacement
                    + modified[node.end_byte - method.start_byte :]
                )
            left = ("A.java", b"class A {\n" + original + b"\n}")
            right = ("B.java", b"class B {\n\n" + modified + b"\n}")
            for label, inputs in [
                ("rename", [left, right]),
                ("upstream", [left, right, left]),
            ]:
                start = perf_counter_ns()
                result = logic.analyze(inputs, True, range_version=args.version)[
                    "expression"
                ]
                elapsed = perf_counter_ns() - start
                hits = result["pairs"]
                expected_hit = label == "rename"
                outcome = (
                    "NA"
                    if result["partial"]
                    else ("T" if bool(hits) == expected_hit else "F")
                    + ("P" if hits else "N")
                )
                aligned = all(
                    pair["right"][1] == pair["left"][1] + 1
                    and pair["ends"][1] == pair["ends"][0] + 1
                    for pair in hits
                )
                rows.append(
                    dict(
                        sample=sample.name,
                        line=raw.count(b"\n", 0, method.start_byte) + 1,
                        kind=label,
                        outcome=outcome,
                        aligned=aligned,
                        elapsed_ns=elapsed,
                    )
                )
    times = sorted(row["elapsed_ns"] for row in rows)
    if not times:
        raise ValueError("缺少可解析的 Java 方法")
    summary = {
        key: sum(row["outcome"] == key for row in rows)
        for key in ("TP", "TN", "FP", "FN", "NA")
    }
    print(
        json.dumps(
            dict(
                revision=manifest["revision"],
                version=args.version,
                summary=summary,
                misaligned=sum(not row["aligned"] for row in rows),
                median_ns=median(times),
                p95_ns=times[(95 * len(times) - 1) // 100],
                rows=rows,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
