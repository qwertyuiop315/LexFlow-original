"""从官网网页快照抽取法规条文，生成手机知识包的 laws.json。

用法（在 backend 目录下运行）：

    python scripts/everyday/build_laws.py                    离线重建，和仓库里的 laws.json 核对
    python scripts/everyday/build_laws.py --write            离线重建并写入 laws.json
    python scripts/everyday/build_laws.py --fetch civil-code 联网重抓一个来源，只比较条文有没有变
    python scripts/everyday/build_laws.py --fetch civil-code --write
                                                             联网重抓，更新快照、指纹和 laws.json

来源填 all 表示全部重抓。

抽取只删排版用的空白、章节标题和网页页脚，不改条文里的任何一个字和标点。
官网每次返回的网页可能带不同的页面代码，所以重抓时比较的是抽出来的条文，不是网页字节。
有的法律官网上只有修改前的全文和后来的修改决定。这时逐份核对修改决定：用到的条没有被改过，
条号顺延以后正好是现在的条号，才算现行条文。
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from functools import partial
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.everyday.amendments import amending_changes, check_still_current
from scripts.everyday.articles import ExtractionError, extract

DATA = BACKEND_DIR / "app" / "data" / "everyday"
ALLOWED_HOSTS = frozenset({"www.gov.cn", "www.court.gov.cn"})
FETCH_INTERVAL_SECONDS = 1.5
MAX_PAGE_BYTES = 8 * 1024 * 1024

LAW_FIELDS = (
    "id",
    "title",
    "issuer",
    "number",
    "kind",
    "effective_from",
    "status",
    "url",
    "sha256",
    "retrieved_at",
    # 条文取自较早的文本或者别的文件时，说明为什么仍然是现行条文。只有这几部有这一项。
    "note",
)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def dump_json(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def write_text(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))


def read_snapshot(page: dict, data: Path = DATA) -> bytes:
    """读出快照并核对指纹；内容被动过就不能用。"""
    raw = gzip.decompress((data / "snapshots" / page["snapshot"]).read_bytes())
    if len(raw) != page["bytes"] or hashlib.sha256(raw).hexdigest() != page["sha256"]:
        raise ExtractionError(f"{page['snapshot']}：快照和 sources.json 里登记的指纹对不上")
    return raw


def pack_snapshot(raw: bytes) -> bytes:
    """同样的网页总是压成同样的字节，方便看版本差异。"""
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, compresslevel=9, mtime=0) as file:
        file.write(raw)
    return buffer.getvalue()


def build(sources: dict, data: Path = DATA) -> dict:
    """只用本地快照生成 laws.json 的内容，不联网。"""
    laws, articles = [], []
    for source in sources["sources"]:
        laws.append({field: source[field] for field in LAW_FIELDS if field in source})
        texts = extract(read_snapshot(source, data), source)
        check_still_current(source, partial(read_snapshot, data=data))
        articles += [
            {
                "id": article["id"],
                "law": source["id"],
                "label": article["label"],
                "text": texts[article["id"]],
                "plain": article["plain"],
                "asked": article["asked"],
            }
            for article in source["articles"]
        ]
    return {
        "version": sources["checked_at"].replace("-", "."),
        "checked_at": sources["checked_at"],
        "review_after_days": sources["review_after_days"],
        "laws": laws,
        "articles": articles,
    }


def _check_url(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise ExtractionError(f"只抓取官方网站 {'、'.join(sorted(ALLOWED_HOSTS))}，不访问：{url}")


class _SameSiteRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str) -> bytes:
    _check_url(url)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    opener = urllib.request.build_opener(_SameSiteRedirects)
    with opener.open(request, timeout=60) as response:
        raw = response.read(MAX_PAGE_BYTES + 1)
    if len(raw) > MAX_PAGE_BYTES:
        raise ExtractionError(f"网页太大，不像法规页面：{url}")
    return raw


def pages_of(source: dict) -> list[dict]:
    """一个来源用到的全部网页：条文所在的页，加上后来的修改决定。"""
    return [source, *source.get("amendments", [])]


def _content(raw: bytes, page: dict, source: dict) -> dict:
    """网页里真正要用的内容，重抓时拿来比较。"""
    if page is source:
        return extract(raw, source)
    changes = amending_changes(raw, source["title"])
    return {page["title"]: f"改动 {sorted(changes.touched | changes.removed | changes.added)}"}


def refetch(sources: dict, wanted: list[str], *, write: bool, data: Path = DATA) -> bool:
    """联网重抓指定来源，报告每一条有没有变。返回是否全都没变。"""
    by_id = {source["id"]: source for source in sources["sources"]}
    names = list(by_id) if wanted == ["all"] else wanted
    unknown = [name for name in names if name not in by_id]
    if unknown:
        raise ExtractionError(f"sources.json 里没有这个来源：{'、'.join(unknown)}")
    same = True
    for name in names:
        source = by_id[name]
        for page in pages_of(source):
            raw = download(page["url"])
            time.sleep(FETCH_INTERVAL_SECONDS)
            fresh = _content(raw, page, source)
            saved = _content(read_snapshot(page, data), page, source)
            changed = [key for key, text in fresh.items() if text != saved[key]]
            same = same and not changed
            print(f"{name}（{page['title']}）：核对 {len(fresh)} 项，{len(changed)} 项有变化")
            for key in changed:
                print(f"  {key}\n    原来：{saved[key]}\n    现在：{fresh[key]}")
            if write:
                _save_page(raw, page, sources, data)
    if write:
        write_text(data / "sources.json", dump_json(sources))
    return same


def _save_page(raw: bytes, page: dict, sources: dict, data: Path) -> None:
    (data / "snapshots" / page["snapshot"]).write_bytes(pack_snapshot(raw))
    # 一页上登记了几部法规时，它们共用一个快照文件，要一起更新。
    for source in sources["sources"]:
        for other in pages_of(source):
            if other["snapshot"] == page["snapshot"]:
                other["sha256"] = hashlib.sha256(raw).hexdigest()
                other["bytes"] = len(raw)
                other["retrieved_at"] = date.today().isoformat()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成并核对手机知识包的法规条文")
    parser.add_argument(
        "--fetch", nargs="+", metavar="来源", help="联网重抓这些来源（填 id 或 all）"
    )
    parser.add_argument("--write", action="store_true", help="把结果写进仓库；不加只核对")
    options = parser.parse_args(argv)
    sources = read_json(DATA / "sources.json")
    try:
        unchanged = refetch(sources, options.fetch, write=options.write) if options.fetch else True
        built = dump_json(build(sources))
    except ExtractionError as error:
        print(error, file=sys.stderr)
        return 1
    target = DATA / "laws.json"
    if options.write:
        write_text(target, built)
        print(f"已写入 {target}")
        return 0
    current = target.read_text(encoding="utf-8") if target.exists() else ""
    if current != built:
        print("laws.json 和快照重建的结果不一致，请运行 build_laws.py --write", file=sys.stderr)
        return 1
    count = len(json.loads(built)["articles"])
    print(f"laws.json 和 {len(sources['sources'])} 个官网快照一致，共 {count} 条")
    return 0 if unchanged else 1


if __name__ == "__main__":
    raise SystemExit(main())
