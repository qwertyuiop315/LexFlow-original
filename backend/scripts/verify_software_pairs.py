"""Compare same-task repositories without executing external source."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "samples", type=Path, help="Directory containing Java and Algorithms checkouts"
    )
    folder = parser.parse_args().samples
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from app.services.software_p7 import logic

    manifest = json.loads((root / "tests/software_java_pairs.json").read_bytes())
    rows = []
    for task, files in manifest["tasks"].items():
        inputs = []
        for source, entry in zip(manifest["sources"], files, strict=True):
            path = folder / source["repo"].split("/")[1] / entry["path"]
            raw = path.read_bytes()
            if sha256(raw).hexdigest() != entry["sha256"]:
                raise ValueError(f"SHA-256 mismatch: {path}")
            inputs.append((path.name, raw))
        row = dict(task=task)
        for version in ("ranges-v1", "ranges-v2", "ranges-v3"):
            result = logic.analyze(inputs, True, range_version=version)["expression"]
            row[version] = dict(
                partial=result["partial"],
                pairs=result["pairs"],
                filters=result["filters"],
                indexed=[s["indexed"] for s in result["sides"]],
            )
        rows.append(row)
    summary = {}
    for version in ("ranges-v1", "ranges-v2", "ranges-v3"):
        scored = [r[version] for r in rows if not r[version]["partial"]]
        summary[version] = dict(
            total=len(rows),
            assessed=len(scored),
            flagged=sum(bool(s["pairs"]) for s in scored),
            unavailable=len(rows) - len(scored),
        )
    print(
        json.dumps(
            dict(sources=manifest["sources"], summary=summary, rows=rows), indent=2
        )
    )


if __name__ == "__main__":
    main()
