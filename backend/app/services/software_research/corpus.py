"""Read a pinned, offline selection of official Chinese software-law passages.

Offsets are Unicode code points in the stored text, not HTML byte offsets.
No local private input is used to retrieve or to validate this material.
"""

from __future__ import annotations

import json
import re
from datetime import date
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

DATA = Path(__file__).with_name("passages.json")
VERSION = "software-cn-20261231-v2"
SHA256 = "041dda5419736069f25954f4c4cc030ca75ad2eac3fbb947d3a8b0a838119fed"
_DOCUMENTS = {
    "civil-code": ("civil", "法律"),
    "copyright-law": ("copyright", "法律"),
    "civil-evidence": ("evidence", "司法解释"),
    "software-regulations": ("sw", "行政法规"),
}
_HEX = re.compile("[0-9a-f]{64}")


def _valid(row: dict) -> bool:
    fields = (
        "id",
        "title",
        "article",
        "authority",
        "version",
        "number",
        "date",
        "url",
        "text",
        "excerpt",
        "sha256",
        "document_id",
        "document_type",
        "date_kind",
        "status",
        "locator",
        "source_sha256",
        "checked_at",
    )
    if not isinstance(row, dict) or not all(
        isinstance(row.get(key), str) and row[key].strip() for key in fields
    ):
        return False
    if not isinstance(row.get("keywords"), list) or not all(
        isinstance(term, str) and term.strip() for term in row["keywords"]
    ):
        return False
    start, end, text = row.get("start"), row.get("end"), row["text"]
    if (
        type(start) is not int
        or type(end) is not int
        or not 0 <= start < end <= len(text)
        or text[start:end] != row["excerpt"]
        or sha256(text.encode("utf-8")).hexdigest() != row["sha256"]
        or not _HEX.fullmatch(row["source_sha256"])
        or date.fromisoformat(row["date"]) > date.fromisoformat(row["checked_at"])
    ):
        return False
    url = urlsplit(row["url"])
    if url.scheme != "https" or url.netloc not in {"www.gov.cn", "www.court.gov.cn"}:
        return False
    if row.get("kind") == "case":
        return (
            row["id"] == row["document_id"]
            and row["document_type"] == "案例"
            and row["status"] == "案例参考"
            and row["date_kind"] == "发布"
            and row["authority"] == "最高人民法院"
            and bool(row.get("court"))
            and row["article"].endswith("号")
            and (
                row["title"].startswith(row["number"])
                or (
                    row["id"] == "case-gplv3"
                    and row["article"] == "（2019）粤73知民初207号"
                    and "非指导性案例" in row["version"]
                )
            )
            and url.netloc == "www.court.gov.cn"
        )
    if row.get("kind") == "law" and row["document_id"] in _DOCUMENTS:
        prefix, category = _DOCUMENTS[row["document_id"]]
        return (
            row["id"].startswith(prefix + "-")
            and row["document_type"] == category
            and row["status"] == "现行有效"
            and row["date_kind"] == "施行"
            and not row.get("court")
            and text.startswith(row["article"])
        )
    return False


def passages() -> list[dict]:
    """Return an independent list or fail closed on missing or modified data."""
    # Universal-newline decoding also accepts a Windows Git checkout.
    data = DATA.read_text(encoding="utf-8")
    if sha256(data.encode("utf-8")).hexdigest() != SHA256:
        raise ValueError("本机软件研究语料的完整性检查未通过，请核对版本。")
    rows = json.loads(data)
    if not isinstance(rows, list) or not rows:
        raise ValueError("本机软件研究语料为空或格式异常。")
    seen = set()
    for row in rows:
        if not _valid(row) or row["id"] in seen:
            raise ValueError("软件研究条目存在重复编号、来源信息或原文定位错误。")
        seen.add(row["id"])
    return rows
