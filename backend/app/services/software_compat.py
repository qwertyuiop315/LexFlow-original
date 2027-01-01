"""Bounded, static language hints. Never load project code or run a build tool."""

import re
import zipfile
import zlib
from collections import Counter
from pathlib import PurePosixPath

# Only return the matched version, never arbitrary lines from project files.
CONFIG = {
    "pyproject.toml": [
        ("Python", r"""^[ \t]*requires-python\s*=\s*["']([\d.*,<>=!~ \t]{1,48})["']""")
    ],
    "setup.cfg": [("Python", r"^[ \t]*python_requires\s*=\s*([\d.*,<>=!~ \t]{1,48})")],
    ".python-version": [("Python", r"^[ \t]*(\d{1,2}(?:\.\d{1,3}){0,2})\b")],
    "cmakelists.txt": [
        ("C++", r'\b(?:CMAKE_CXX_STANDARD\s+["\x27]?|cxx_std_)(\d{2})\b'),
        ("C", r'\bCMAKE_C_STANDARD\s+["\x27]?(\d{2})\b'),
    ],
    "makefile": [
        ("C++", r"-std=(?:gnu|c)\+\+(\d{2}|2[abc]|1[zyx])\b"),
        ("C", r"-std=(?:gnu|c)(\d{2}|2x)\b"),
    ],
    "go.mod": [("Go", r"^go\s+(\d{1,2}\.\d{1,3}(?:\.\d{1,3})?)\b")],
    "cargo.toml": [("Rust", r"""^[ \t]*edition\s*=\s*["'](20\d\d)["']""")],
    "pom.xml": [
        ("Java", r"<(?:maven\.compiler\.(?:release|source)|java\.version)>\s*([\d.]{1,8})\s*<")
    ],
    "tsconfig.json": [("TypeScript", r'"target"\s*:\s*"(es(?:\d{1,4}|next))"')],
    ".csproj": [("C#", r"<LangVersion>\s*([\d.]{1,8}|latest|preview)\s*<")],
}


def cpp_features(text):
    patterns = [
        ("C++17 · 结构化绑定", r"\bauto\s*(?:&{1,2}\s*)?\[\s*\w+\s*[,\]]"),
        ("C++20 · requires", r"\brequires\b\s*[\w({]"),
        ("C++20 · concept", r"\bconcept\s+\w+\s*="),
        ("C++20 · coroutine", r"\bco_(?:await|return|yield)\b"),
        ("C++23 · if consteval", r"\bif\s*(?:!\s*)?\bconsteval\s*\{"),
        ("C++23 · 显式对象参数", r"\(\s*this\s+\w+"),
    ]
    return [label for label, pattern in patterns if re.search(pattern, text, re.M)]


def version_note(row):
    hints = row["features"]
    config = row["declaration"]
    if not hints:
        return None
    if row["language"] == "Python":
        old = any(h.startswith("Python 2 ·") for h in hints)
        recent = max(
            (int(m[1]) for h in hints if (m := re.match(r"Python 3\.(\d+)", h))), default=0
        )
        if old and recent:
            return "同时出现 Python 2 和 3 的语法，请核对分支及运行环境。"
        if config:
            match = re.fullmatch(r"(?:==|>=)?\s*([23])\.(\d+)(?:\.(?:\d+|\*))?", config["version"])
            if match and (
                (old and match[1] == "3")
                or (recent and (match[1] == "2" or recent > int(match[2])))
            ):
                return "语法线索与声明的 Python 版本或最低版本可能不兼容。"
    elif config and config["language"] == "C++":
        standard = config["version"].lower()
        ranks = {
            "98": 0,
            "03": 1,
            "11": 11,
            "14": 14,
            "17": 17,
            "20": 20,
            "23": 23,
            "26": 26,
            "1z": 17,
            "1y": 14,
            "1x": 11,
            "2a": 20,
            "2b": 23,
            "2c": 26,
        }
        recent = max((int(h[3:5]) for h in hints), default=0)
        if recent > ranks.get(standard, 99):
            return "检测到晚于项目声明的 C++ 语法，请核对目标配置。"
    return None


def declarations(archive, entries):
    """Entries supplied by the worker have already passed archive path checks."""
    hints = {}
    budget = 512 * 1024
    for path, entry in entries:
        patterns = CONFIG.get(path.name.lower()) or CONFIG.get(path.suffix.lower())
        if (
            not patterns
            or entry.file_size > min(65536, budget)
            or entry.compress_type not in (0, 8)
        ):
            continue
        budget -= entry.file_size
        try:
            text = archive.read(entry).decode("utf-8-sig")
        except (UnicodeError, OSError, zlib.error, zipfile.BadZipFile, EOFError):
            continue
        text = re.sub(r"(?m)^[ \t]*(?:#|//).*$", "", text)
        for language, pattern in patterns:
            match = re.search(pattern, text, re.I | re.M)
            if match:
                hints.setdefault(
                    (path.parent, language), {"path": str(path), "version": match[1].strip()}
                )
    return hints


def describe(path, language, text):
    return {
        "path": path,
        "language": language,
        "features": [],
        "adaptations": [],
        "parser": None,
        "error_lines": [],
        "functions": 0,
    }


def summarize(rows, hints):
    for row in rows:
        kinds = ["C++", "C"] if row["language"] == "C/C++ header" else [row["language"]]
        row["declaration"] = next(
            (
                {**hints[parent, kind], "language": kind}
                for parent in PurePosixPath(row["path"]).parents
                for kind in kinds
                if (parent, kind) in hints
            ),
            None,
        )
        row["version_note"] = version_note(row)
    counts = Counter(row["mode"] for row in rows)
    return {
        "engine": "dialects-v1",
        "files": rows,
        "counts": {mode: counts[mode] for mode in ("full", "partial", "tokens", "none")},
        "token_files": sum(row["fingerprints"] > 0 for row in rows),
    }
