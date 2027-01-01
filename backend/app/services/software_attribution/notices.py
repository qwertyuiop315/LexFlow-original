"""Bounded, offline inventory of statements, not a license determination."""

import hashlib
import heapq
import json
import re
from pathlib import PurePosixPath

MAX_FILES = 2048
MAX_BYTES = 16 * 1024 * 1024
MAX_FILE = 2 * 1024 * 1024
MAX_PREFIX = 128 * 1024
MAX_LINES = 1500
MAX_LINE = 4096
MAX_VALUE = 240
MAX_NOTICES = 120
MAX_ISSUES = 40

DOC = re.compile(
    r"^(licen[sc]e|copying|notice|copyright|版权声明|版权|许可证|许可协议)(?:$|[-._ ]|s\.)", re.I
)
SOURCE = frozenset(
    [
        ".c",
        ".h",
        ".hpp",
        ".hxx",
        ".hh",
        ".cc",
        ".cpp",
        ".cxx",
        ".m",
        ".mm",
        ".rs",
        ".py",
        ".pyi",
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".mjs",
        ".cjs",
        ".java",
        ".kt",
        ".kts",
        ".go",
        ".cs",
        ".swift",
        ".php",
        ".rb",
        ".sh",
        ".bash",
        ".pl",
        ".vue",
        ".svelte",
        ".css",
        ".scss",
        ".sql",
        ".lua",
        ".dart",
        ".scala",
        ".html",
        ".xml",
        ".yaml",
        ".yml",
        ".toml",
        ".md",
    ]
)
SPDX = re.compile(r"^SPDX-License-Identifier\s*:\s*(.+)$", re.I)
COPYRIGHT = re.compile(
    r"^(?:SPDX-FileCopyrightText\s*:|copyright\b|©|\(c\)\s*\d{4}|版权所有|版权声明)", re.I
)
# Compare only recognized, unambiguous identifiers. Preserve complex expressions verbatim.
ID = re.compile(r"[A-Za-z][A-Za-z0-9.-]{1,80}\+?$")
HEADING = re.compile(
    r"(?:the )?(?P<mit>MIT)(?: license(?: \(MIT\))?)?|"
    r"(?P<apache>Apache)(?:[ -]license)?[, ]*(?:version |v|-)?2\.0|"
    r"(?P<bsd>BSD)[ -](?P<n>[23])[- ]clause(?: license)?|"
    r"(?P<isc>ISC)(?: license)?",
    re.I,
)
SPACE = re.compile(r"\s*")


def _category(path):
    name = PurePosixPath(path).name.casefold()
    if name == "package.json":
        return "manifest"
    suffix = PurePosixPath(name).suffix
    # A source file named license.py or copyright.js need not contain a notice.
    if suffix in SOURCE and suffix != ".md":
        return "source"
    match = DOC.match(name)
    if match:
        if match[1] == "notice":
            return "notice"
        if match[1] in {"copyright", "版权声明", "版权"}:
            return "copyright"
        return "license"
    if suffix == ".md" or name in {"makefile", "dockerfile"}:
        return "source"
    return None


def _manifest(text):
    """Decode only top-level properties, retaining their exact physical lines."""
    decoder = json.JSONDecoder()
    pos = SPACE.match(text).end()
    if text[pos : pos + 1] != "{":
        raise ValueError
    pos = SPACE.match(text, pos + 1).end()
    values = []
    if text[pos : pos + 1] != "}":
        while True:
            key, end = decoder.raw_decode(text, pos)
            end = SPACE.match(text, end).end()
            if not isinstance(key, str) or text[end : end + 1] != ":":
                raise ValueError
            value, end = decoder.raw_decode(text, SPACE.match(text, end + 1).end())
            if key == "license":
                if isinstance(value, dict):
                    value = value.get("type")
                if not isinstance(value, str) or not value.strip() or "\0" in value:
                    raise ValueError
                value.encode("utf-8")  # Reject unpaired surrogate escapes in JSON strings.
                values.append((pos, value.strip()))
            pos = SPACE.match(text, end).end()
            if text[pos : pos + 1] != ",":
                break
            pos = SPACE.match(text, pos + 1).end()
    if text[pos:].strip() != "}" or len(values) > 1:
        raise ValueError
    if values:
        offset, value = values[0]
        return text.count("\n", 0, offset) + 1, value
    return None


def _identifier(kind, value):
    if kind not in {"manifest", "license", "spdx"}:
        return None
    if match := HEADING.fullmatch(value.strip()):
        if match["apache"]:
            return "Apache-2.0"
        if match["bsd"]:
            return f"BSD-{match['n']}-Clause"
        return "MIT" if match["mit"] else "ISC"
    if kind in {"manifest", "spdx"} and ID.fullmatch(value):
        return value
    if (
        kind == "license"
        and re.fullmatch(r"(?:A?GPL|LGPL|MPL|EPL)-[0-9].*", value)
        and ID.fullmatch(value)
    ):
        return value
    return None


def _statements(lines, category):
    heading = False
    apache = False
    for number, line in enumerate(lines, 1):
        if len(line) > MAX_LINE:
            continue
        stripped = line.strip().removeprefix("<!--").removesuffix("-->")
        clean = stripped.lstrip("/#*;! \t").removesuffix("*/").strip()
        if not clean:
            continue
        if match := SPDX.match(clean):
            yield number, "spdx", match[1].strip()
        elif COPYRIGHT.match(clean):
            yield number, "copyright", clean
        elif category == "license":
            if (
                apache
                and re.fullmatch(r"Version 2\.0(?:,.*)?", clean, re.I)
                or not heading
                or HEADING.fullmatch(clean)
            ):
                yield number, "license", clean
            heading = True
            apache = clean.casefold() == "apache license"
        elif category in {"notice", "copyright"} and not heading:
            yield number, category, clean
            heading = clean.casefold() not in {"notice", "notices", "版权声明"}


def _priority(path):
    # Prioritize declarations even when the number of source paths exceeds the cap.
    if len(path) > 512:
        return (3, path)
    cat = _category(path)
    return (2 if cat is None else int(cat == "source"), path)


def analyze(files: dict[str, bytes]) -> dict:
    """Use the nearest package or license directory, respecting archive prefixes."""
    partial = len(files) > MAX_FILES
    paths = heapq.nsmallest(MAX_FILES, files, key=_priority)
    paths = [p for p in paths if len(p) <= 512]
    partial |= len(paths) != min(MAX_FILES, len(files))
    categories = {p: _category(p) for p in paths}
    roots = {
        PurePosixPath(path).parent
        for path, cat in categories.items()
        if cat in {"manifest", "license"}
    }
    notices, issues = [], []
    identifiers, scanned, license_files = {}, set(), set()
    total = 0

    def warn(reason):
        nonlocal partial
        if len(issues) < MAX_ISSUES - 1:
            issues.append(reason)
        else:
            partial = True

    for path in paths:
        category = categories[path]
        if category is None:
            continue
        if len(notices) >= MAX_NOTICES:
            partial = True
            break
        component = str(next((p for p in PurePosixPath(path).parents if p in roots), "."))
        scanned.add(component)
        data = files[path]
        if len(data) > MAX_FILE or total + len(data) > MAX_BYTES:
            partial = True
            continue
        total += len(data)
        prefix = data[:MAX_PREFIX]
        if len(data) > MAX_PREFIX:
            partial = True
            prefix = prefix[: prefix.rfind(b"\n") + 1]
        try:
            text = prefix.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
            if "\0" in text:
                raise ValueError
            if category == "manifest":
                if len(data) > MAX_PREFIX:
                    continue
                entry = _manifest(text)
                if not entry:
                    warn(f"{path} 未见顶层 license 声明，请核对随附许可文件。")
                    continue
                statements = [(entry[0], "manifest", entry[1])]
            else:
                lines = text.split("\n", MAX_LINES)
                if len(lines) > MAX_LINES or any(len(line) > MAX_LINE for line in lines):
                    partial = True
                statements = _statements(lines[:MAX_LINES], category)
        except (ValueError, RecursionError):
            partial = True
            warn(f"{path} 无法完整读取，请核对文本编码与声明格式。")
            continue

        sha = None
        apache_heading = False
        for number, kind, value in statements:
            if len(notices) >= MAX_NOTICES:
                partial = True
                break
            if sha is None:
                sha = hashlib.sha256(data).hexdigest()
            if category == "license" and kind in {"license", "spdx"}:
                license_files.add(component)
            identifier = _identifier(kind, value)
            if apache_heading and re.fullmatch(r"Version 2\.0(?:,.*)?", value, re.I):
                identifier = "Apache-2.0"
            apache_heading = kind == "license" and value.casefold() == "apache license"
            if identifier:
                identifiers.setdefault(component, {})[identifier.casefold()] = identifier
            partial |= len(value) > MAX_VALUE
            notices.append(
                {
                    "path": path,
                    "line": number,
                    "sha256": sha,
                    "kind": kind,
                    "value": " ".join(value[:MAX_VALUE].split()),
                    "component": component,
                }
            )

    if not any(row["kind"] in {"manifest", "license", "spdx"} for row in notices):
        warn("已扫描内容中未见明确许可声明，请核对完整发布包和授权材料。")
    for component in sorted(scanned):
        ids = identifiers.get(component, {})
        if len(ids) > 1:
            names = "、".join(sorted(ids.values())[:4])
            warn(f"{component} 有不同的许可标识（{names}），请核对多重许可、文件范围与版本。")
        if component not in license_files and (ids or PurePosixPath(component) in roots):
            warn(f"{component} 未读取到独立 LICENSE 或 COPYING 正文，请核对分发材料。")
    if partial:
        issues.append("部分文件、行或声明未完整扫描或展示，请核对原件。")
    return {"notices": notices, "issues": issues, "partial": partial}
