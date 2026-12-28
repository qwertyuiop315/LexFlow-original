#!/usr/bin/env python3
"""从仓库里保存的官方法律文本快照取句子，作为合成截图里的文字。

这些句子只用来检验「字认得对不对」「这句话是谁说的」，与聊天内容无关。
用法：python3 evaluation/screens/build_corpus.py
"""

from __future__ import annotations

import html
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "backend/app/data/ai-law-sources"
OUTPUT = Path(__file__).with_name("corpus.txt")
CHINESE = re.compile(r"[\u4e00-\u9fff]")


def visible_text(page: str) -> str:
    page = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", page)
    page = re.sub(r"(?i)<br\s*/?>|</(?:p|div|tr|li|h\d)>", "\n", page)
    return html.unescape(re.sub(r"<[^>]+>", "", page))


def fragments(text: str) -> set[str]:
    """按标点切成 4 到 60 个字的片段，长短都有。"""
    found = set()
    for line in text.splitlines():
        line = re.sub(r"\s+", "", line)
        if len(CHINESE.findall(line)) < 12:
            continue
        for sentence in re.split(r"(?<=[。；])", line):
            clauses = [clause for clause in re.split(r"(?<=[，、])", sentence) if clause]
            for size in (1, 2, 4):
                for start in range(0, len(clauses), size):
                    piece = "".join(clauses[start : start + size]).rstrip("，、；")
                    if 4 <= len(piece) <= 60 and len(CHINESE.findall(piece)) >= 0.7 * len(piece):
                        found.add(piece)
    return found


def main() -> None:
    pieces: set[str] = set()
    for name in ("civil.html", "copyright.html", "evidence.html", "personality.html"):
        raw = (SOURCES / name).read_bytes()
        charset = "gb18030" if re.search(rb"charset=[\"']?gb", raw[:4000], re.I) else "utf-8"
        pieces |= fragments(visible_text(raw.decode(charset, errors="ignore")))
    ordered = sorted(pieces)
    random.Random(2027).shuffle(ordered)
    OUTPUT.write_text("\n".join(sorted(ordered[:2400])) + "\n", encoding="utf-8")
    print(f"{OUTPUT.name}：{min(len(ordered), 2400)} 句，取自 {len(ordered)} 句")


if __name__ == "__main__":
    main()
