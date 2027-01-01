"""Generate an offline verifier distribution using only a fixed file allowlist."""

import base64
import io
import json
import zipfile
from pathlib import Path

from ..software_comparison import report_digest

HERE = Path(__file__).resolve().parent


def restore(value, key=""):
    # JSON.stringify drops trailing .0. Restore only schema-defined float fields.
    if isinstance(value, dict):
        return {k: restore(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [restore(v, key) for v in value]
    if type(value) is int and key in (
        "similarity",
        "coverage",
        "coverage_a",
        "coverage_b",
        "score",
    ):
        return float(value)
    return value


def package(report):
    if report_digest(report) != report.get("sha256"):
        report = restore(report)
    if report_digest(report) != report.get("sha256"):
        raise ValueError("报告摘要不一致，请重新读取报告。")
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for file in (
            HERE / "verify.py",
            HERE / "semantic.py",
            HERE / "README.txt",
            HERE.parent / "software_worker.py",
            HERE.parent / "software_lineage.py",
            HERE.parent / "software_compat.py",
            HERE.parent / "software_dialects.py",
            HERE.parents[2] / "requirements-software.txt",
            HERE / "requirements-semantic.txt",
        ):
            bundle.write(file, file.name)
        if "attribution" in report:
            for name in ("__init__.py", "regions.py", "notices.py", "dependencies.py"):
                bundle.write(
                    HERE.parent / "software_attribution" / name, "software_attribution/" + name
                )
        if "architecture" in report:
            bundle.write(HERE.parent / "software_p4" / "topology.py", "topology.py")
        if "archaeology" in report:
            bundle.write(HERE.parent / "software_p5" / "archaeology.py", "archaeology.py")
        if "professional" in report:
            if "expression" in report["professional"]:
                bundle.write(HERE.parent / "software_p7" / "expression.py", "expression.py")
                if report["professional"]["expression"].get("version") == "ranges-v4":
                    bundle.write(HERE.parent / "software_p7" / "alignment.py", "alignment.py")
            for src in ("software_p7/logic.py", "software_p7/rules.py", "software_p0/flow.py"):
                bundle.write(HERE.parent / src, Path(src).name)
        if (
            "professional" in report
            or "refactoring" in report
            or "architecture" in report
            or "archaeology" in report
        ):
            bundle.write(HERE.parent / "software_p3" / "correspondence.py", "correspondence.py")
        bundle.writestr("report.json", json.dumps(report, ensure_ascii=False, indent=2))
    return {"archive": base64.b64encode(data.getvalue()).decode("ascii")}
