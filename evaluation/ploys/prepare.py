"""把公开的诈骗语料整理成一行一条，给测评工具用。

    python -I prepare.py 语料目录 corpus.tsv

去掉重复的，按内容哈希分成两半：改规则时只看 rules，报数只用 held。
"""

import csv
import hashlib
import sys
from pathlib import Path

KINDS = ("普通短信", "冒充公检法", "贷款诈骗", "冒充客服", "冒充领导、熟人")


def decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("既不是 UTF-8，也不是 GB 18030")


def main(folder: Path, out: Path) -> None:
    texts: dict[str, str] = {}
    for number, kind in enumerate(KINDS):
        rows = csv.reader(decode((folder / f"label0{number}-last.csv").read_bytes()).splitlines())
        next(rows)
        for row in rows:
            if row and row[0].strip():
                texts.setdefault(row[0].strip(), kind)
    with out.open("w", encoding="utf-8") as file:
        for text, kind in texts.items():
            half = "held" if hashlib.sha256(text.encode()).digest()[-1] % 2 else "rules"
            file.write("\t".join((half, kind, " ".join(text.split()))) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
