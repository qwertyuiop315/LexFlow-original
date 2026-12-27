"""真实案例：观点逐字来自官网快照，案情和结果里的数字也要在原页上找得到。

用法（在 backend 目录下运行）：

    python scripts/everyday/precedents.py --fetch all            联网重抓，只比较摘录还在不在
    python scripts/everyday/precedents.py --fetch all --write    联网重抓，更新快照和指纹

离线核对由 validate.py 一起做。
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import time
from datetime import date
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.everyday import build_laws
from scripts.everyday.build_laws import DATA, dump_json, pack_snapshot, read_json, write_text
from scripts.everyday.pages import NUMERALS, page_lines

PUBLISHED = re.compile(r"发布时间：(\d{4}-\d{2}-\d{2})")
AMOUNT = re.compile(
    rf"\d[\d.,]*(?:万|亿)?(?:元|年|次|个月|%|％)?|[{NUMERALS}两]+(?:个月|年|万元|千元|倍)"
)


def page_text(raw: bytes) -> str:
    return "".join("".join(page_lines(raw)).split())


def case_problems(case: dict, raw: bytes) -> list[str]:
    """拿官网页面核对一个案例。"""
    page, found = page_text(raw), []
    if "".join(case["holding"].split()) not in page:
        found.append("摘录的观点和官网页面对不上，要一字不差")
    if case["number"] and case["number"] not in page:
        found.append(f"官网页面上没有案号 {case['number']}")
    published = PUBLISHED.search(page)
    if not published or published.group(1) != case["published_on"]:
        found.append("发布日期和官网页面对不上")
    for name in ("facts", "result"):
        for amount in AMOUNT.findall("".join(case[name].split())):
            if amount not in page:
                found.append(f"{name} 里的「{amount}」在官网页面上找不到")
    return found


def check_cases(cases: dict, data: Path = DATA) -> list[str]:
    found = []
    for case in cases["cases"]:
        try:
            raw = build_laws.read_snapshot(case, data)
        except (build_laws.ExtractionError, OSError) as error:
            found.append(f"{case['id']}：{error}")
            continue
        found += [f"{case['id']}：{problem}" for problem in case_problems(case, raw)]
    return found


def refetch(cases: dict, wanted: list[str], *, write: bool, data: Path = DATA) -> bool:
    """联网重抓，返回摘录是否都还在官网页面上。"""
    chosen = [case for case in cases["cases"] if wanted == ["all"] or case["id"] in wanted]
    same = True
    for case in chosen:
        raw = build_laws.download(case["url"])
        time.sleep(build_laws.FETCH_INTERVAL_SECONDS)
        problems = case_problems(case, raw)
        same = same and not problems
        print(f"{case['id']}：{'；'.join(problems) or '和官网一致'}")
        if write and not problems:
            (data / "snapshots" / case["snapshot"]).write_bytes(pack_snapshot(raw))
            # 一页上有几个案例时，它们共用一个快照文件，要一起更新。
            for other in cases["cases"]:
                if other["snapshot"] == case["snapshot"]:
                    other["sha256"] = hashlib.sha256(raw).hexdigest()
                    other["bytes"] = len(raw)
                    other["retrieved_at"] = date.today().isoformat()
    if write:
        write_text(data / "cases.json", dump_json(cases))
    return same


def main() -> int:
    parser = argparse.ArgumentParser(description="重新核对案例的官网原页")
    parser.add_argument("--fetch", nargs="+", metavar="案例", required=True, help="填 id 或 all")
    parser.add_argument("--write", action="store_true", help="更新快照和指纹；不加只核对")
    options = parser.parse_args()
    return 0 if refetch(read_json(DATA / "cases.json"), options.fetch, write=options.write) else 1


if __name__ == "__main__":
    raise SystemExit(main())
