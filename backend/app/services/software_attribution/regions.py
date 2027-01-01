"""Bounded, offline attribution of shared source lines to a supplied snapshot.

Paths and package declarations are never evidence of a source match. We use
exact nonblank lines (ignoring UTF-8 BOM, line endings and trailing horizontal
space) and verify uniqueness in all three inputs. No source text is returned.
Intervals are zero-based, half-open internally and 1-based inclusive in JSON.
"""

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import PurePosixPath

VERSION = "source-lines-v1"
MAX_FILES = 512
MAX_BYTES = 8 * 1024 * 1024
MAX_FILE_BYTES = 512 * 1024
MAX_LINES = 50000
MAX_OCCURRENCES = 32
MAX_JOINS = 160000
MAX_RUNS = 30000
MAX_REGIONS = 128
MAX_SOURCES = 8
MIN_LINES = 3
MIN_CHARS = 40
EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".cjs",
    ".java",
    ".c",
    ".cc",
    ".cpp",
    ".cxx",
    ".h",
    ".hh",
    ".hpp",
    ".cs",
    ".rs",
    ".go",
}
WORD = re.compile(r"[^\W\d]\w*|\d+(?:\.\d+)?")
COMMENT = re.compile(r"^(?://|/\*|\*|\*/)")
FAMILIES = {
    ext: lang
    for lang, exts in {
        "js": ".js .jsx .ts .tsx .mjs .cjs",
        "c": ".c .cc .cpp .cxx .h .hh .hpp",
    }.items()
    for ext in exts.split()
}


@dataclass
class Source:
    path: str
    digest: str
    raw: list[bytes]
    keys: list
    normalized: list[str]

    def location(self, start, n):
        return {
            "path": self.path,
            "start": start + 1,
            "end": start + n,
            "sha256": self.digest,
            "excerpt_sha256": sha256(b"".join(self.raw[start : start + n])).hexdigest(),
        }

    def informative(self, start, n):
        if n < MIN_LINES:
            return False
        rows = self.normalized[start : start + n]
        useful = {r.strip() for r in rows if len(WORD.findall(r)) >= 2}
        return (
            len(useful) >= 2
            and sum(len(row) for row in useful) >= MIN_CHARS
            and len(set(WORD.findall("\n".join(rows)))) >= 5
        )


def _keys(rows, ext):
    """Break at blanks, comment-only lines or punctuation without source tokens."""
    language = FAMILIES.get(ext, ext)
    comment_end = ""
    for row in rows:
        text = row.lstrip()
        if comment_end:
            if comment_end in text:
                comment_end = ""
            yield None
            continue
        if ext == ".py":
            if text.startswith(('"""', "'''")):
                if text[:3] not in text[3:]:
                    comment_end = text[:3]
                yield None
                continue
            skip = text.startswith("#")
        else:
            if text.startswith("/*") and "*/" not in text[2:]:
                comment_end = "*/"
            skip = bool(COMMENT.match(text))
        yield None if skip or not WORD.search(text) else (language, row)


class Corpus:
    def __init__(self, files, role, issues):
        self.issues = issues
        self.docs = []
        self.index = defaultdict(list)
        self.lines = 0
        size = 0
        for path in sorted(files):
            ext = PurePosixPath(path).suffix.lower()
            if ext not in EXTENSIONS:
                continue
            data = files[path]
            if len(data) > MAX_FILE_BYTES:
                issues.add(f"{role} 存在超过单文件上限的源码")
                continue
            size += len(data)
            if len(self.docs) >= MAX_FILES or size > MAX_BYTES:
                issues.add(f"{role} 源码数量或字节数达到上限")
                break
            if max(data.count(b"\n"), data.count(b"\r")) > MAX_LINES - self.lines:
                issues.add(f"{role} 源码行数达到上限")
                break
            raw = data.splitlines(keepends=True)
            if len(raw) > MAX_LINES - self.lines:
                issues.add(f"{role} 源码行数达到上限")
                break
            try:
                rows = [line.decode("utf-8").rstrip("\r\n \t") for line in raw]
            except UnicodeDecodeError:
                issues.add(f"{role} 存在非 UTF-8 源码")
                continue
            if b"\0" in data:
                issues.add(f"{role} 存在二进制内容")
                continue
            if rows:
                rows[0] = rows[0].removeprefix("\ufeff")
            keys = list(_keys(rows, ext))
            for pos, key in enumerate(keys):
                if key is not None:
                    self.index[key].append((len(self.docs), pos))
            self.docs.append(Source(path, sha256(data).hexdigest(), raw, keys, rows))
            self.lines += len(rows)

    def locate(self, keys):
        # Search from the rarest line, verifying the entire span. All keys are
        # present on both A and B by construction, but U may have no occurrence.
        anchor = min(range(len(keys)), key=lambda i: len(self.index.get(keys[i], ())))
        postings = self.index.get(keys[anchor], ())
        if len(postings) > MAX_OCCURRENCES:
            self.issues.add("无法穷举全部重复位置，不能确定区间唯一性")
        return [
            (doc, pos - anchor)
            for doc, pos in postings[:MAX_OCCURRENCES]
            if pos >= anchor
            and self.docs[doc].keys[pos - anchor : pos - anchor + len(keys)] == keys
        ]


class Budget:
    def __init__(self, issues):
        self.issues = issues
        self.joins = MAX_JOINS
        self.runs = MAX_RUNS

    def scan(self, doc, start, end, other):
        """Advance all exact matching diagonals, closing each run at the first gap."""
        previous = {}
        for i in range(start, end + 1):
            current = {}
            hits = other.index.get(doc.keys[i], ()) if i < end else ()
            if len(hits) > MAX_OCCURRENCES:
                self.issues.add("高频行超过候选上限，未跨越该行匹配")
                hits = ()
            if self.joins < len(hits):
                self.issues.add("行定位计算预算耗尽")
                return
            self.joins -= len(hits)
            for k, j in hits:
                current[k, j] = previous.pop((k, j - 1), i)
            for (k, j), a in previous.items():
                if not self.runs:
                    self.issues.add("共同区间候选达到上限")
                    return
                self.runs -= 1
                yield a, i, k, j + 1 - (i - a)
            previous = current


def _shared(left, right, budget):
    # Longest spans first; ties are broken by sorted paths, then source offsets.
    # Each physical line on either side participates in at most one result.
    runs = []
    for i, doc in enumerate(left.docs):
        for a, b, k, j in budget.scan(doc, 0, len(doc.keys), right):
            runs.append((a - b, i, a, k, j))
    used_l, used_r = set(), set()
    for neg, i, start, k, pos in sorted(runs):
        offset = 0
        for delta in range(-neg + 1):
            if delta == -neg or (i, start + delta) in used_l or (k, pos + delta) in used_r:
                if offset < delta:
                    used_l.update((i, start + t) for t in range(offset, delta))
                    used_r.update((k, pos + t) for t in range(offset, delta))
                    yield i, start + offset, k, pos + offset, delta - offset
                offset = delta + 1


def _segments(doc, start, n, upstream, budget):
    # Split where a substantial upstream occurrence starts or ends. A stray
    # common line must not divide a longer verified segment. Short remnants
    # remain visible but cannot be automatically subtracted.
    cuts = {start, start + n}
    for a, b, _, _ in budget.scan(doc, start, start + n, upstream):
        if b - a >= MIN_LINES:
            cuts.update((a, b))
    cuts = sorted(cuts)
    for p, q in zip(cuts, cuts[1:], strict=False):
        yield p, q - p


def _region(a, b, u, i, p, k, q, n):
    x, y = a.docs[i], b.docs[k]
    keys = x.keys[p : p + n]
    candidates = u.locate(keys)
    repeated = len(a.locate(keys)) != 1 or len(b.locate(keys)) != 1
    reason = "已在双方和上游各定位到唯一的连续源码区间"
    eligible = False
    if repeated:
        reason = "一侧或双方存在重复片段，无法唯一对应"
    elif len(candidates) > 1:
        reason = "上游存在多个来源位置，需人工核对"
    elif not x.informative(p, n):
        reason = "连续源码过短或信息量不足，保留待核"
    elif not u.docs:
        reason = "未提供可核查的上游源码，来源待查"
    elif not candidates:
        reason = "在所给上游中未定位到完整连续区间，保留待核"
    else:
        eligible = True
    left, right = x.location(p, n), y.location(q, n)
    sources = [u.docs[r].location(s, n) for r, s in candidates[:MAX_SOURCES]]
    descriptor = [VERSION, left, right, sources, len(candidates)]
    identity = sha256(
        json.dumps(descriptor, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    # A closing brace or a header comment alone is not an attributable code
    # line. Identical complete files can still be identified by raw digest.
    whole = n == len(x.keys) == len(y.keys) or (
        x.digest == y.digest and n == sum(key is not None for key in x.keys)
    )
    return {
        "id": identity,
        "kind": "file" if whole else "fragment",
        "left": left,
        "right": right,
        "sources": sources,
        "source_count": len(candidates),
        "lines": n,
        "eligible": eligible,
        "reason": reason,
    }


def analyze(
    left: dict[str, bytes], right: dict[str, bytes], upstream: dict[str, bytes] | None
) -> dict:
    """Return evidence only. No archive extraction, network, code execution or scoring."""
    issues = set()
    a, b, u = (
        Corpus(files, role, issues)
        for files, role in ((left, "A"), (right, "B"), (upstream or {}, "上游"))
    )
    if not a.index or not b.index:
        issues.add("一侧或双方缺少可比较的有效源码行")
    if upstream is not None and not u.index:
        issues.add("提供的上游缺少可核查的有效源码行")
    budget = Budget(issues)
    regions = []
    truncated = False
    for i, start, k, pos, n in _shared(a, b, budget):
        for p, size in _segments(a.docs[i], start, n, u, budget):
            if len(regions) >= MAX_REGIONS:
                issues.add("共同区间达到展示上限")
                truncated = True
                break
            region = _region(a, b, u, i, p, k, pos + p - start, size)
            if region["source_count"] > MAX_SOURCES:
                issues.add("同一区间的上游候选超过展示上限")
            regions.append(region)
        if truncated:
            break
    if issues:
        # Incomplete enumeration cannot establish uniqueness in all three corpora.
        for region in regions:
            if region["eligible"]:
                region.update(eligible=False, reason="扫描或展示存在缺口，暂不自动扣除")
    return {
        "version": VERSION,
        "regions": regions,
        "issues": sorted(issues),
        "partial": bool(issues),
        "coverage": [
            {"files": len(c.docs), "lines": c.lines, "indexed": sum(map(len, c.index.values()))}
            for c in (a, b, u)
        ],
    }
