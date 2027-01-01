"""Issue retrieval over retained official sources, never fabricated records."""

import re
from functools import lru_cache
from html.parser import HTMLParser

from .ai_legal_workbench import DATA, catalog
from .local_vision import VisionError
from .source_snapshots import snapshot_digest


class SourceText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.parts.append(data.strip())


@lru_cache(maxsize=12)
def source_articles(snapshot, sha256):
    payload = (DATA / "ai-law-sources" / snapshot).read_bytes()
    if snapshot_digest(payload) != sha256:
        raise VisionError("法律来源快照校验失败", 409)
    parser = SourceText()
    parser.feed(payload.decode("utf-8"))
    text = "\n".join(parser.parts)
    matches = list(re.finditer(r"(?m)^\s*(第[一二三四五六七八九十百千零〇]+条)", text))
    result = {}
    for index, match in enumerate(matches):
        body = text[
            match.start() : matches[index + 1].start() if index + 1 < len(matches) else len(text)
        ].strip()
        result.setdefault(match.group(1), body)
    return result


def chinese_number(number):
    digits = "零一二三四五六七八九"
    if number < 10:
        return digits[number]
    if number < 20:
        return "十" + (digits[number % 10] if number % 10 else "")
    if number < 100:
        return digits[number // 10] + "十" + (digits[number % 10] if number % 10 else "")
    if number < 1000:
        return (
            digits[number // 100]
            + "百"
            + (
                ("零" + chinese_number(number % 100))
                if 0 < number % 100 < 10
                else ("一" if 10 <= number % 100 < 20 else "") + chinese_number(number % 100)
                if number % 100
                else ""
            )
        )
    remainder = number % 1000
    if not remainder:
        return digits[number // 1000] + "千"
    return (
        digits[number // 1000]
        + "千"
        + ("零" if remainder < 100 else "")
        + ("一" if 10 <= remainder < 20 else "")
        + chinese_number(remainder)
    )


GROUPS = {
    "copyright": (
        [3, 10, 24, 52, 53, 54],
        "LAW",
        "2021-06-01",
        ["著作权", "版权", "作品", "二创", "文生图", "图片", "短视频"],
    ),
    "personality": (
        [1018, 1019, 1023],
        "LAW",
        "2021-01-01",
        ["肖像", "声音", "仿声", "换脸", "人格", "陪伴"],
    ),
    "platform": (
        [1165, 1195, 1196, 1197],
        "LAW",
        "2021-01-01",
        ["侵权", "平台", "通知", "责任", "幻觉", "损害"],
    ),
    "evidence": (
        [14, 19, 93, 94, 95],
        "JUDICIAL_INTERPRETATION",
        "2020-05-01",
        ["证据", "取证", "原件", "电子", "保全", "哈希"],
    ),
}


_SOFTWARE = re.compile(r"软件|计算机程序|源程序|源代码|源码|目标程序|软著|代码仓库|程序著作权")
_KINDS = {
    "法律": "LAW",
    "行政法规": "ADMINISTRATIVE_REGULATION",
    "司法解释": "JUDICIAL_INTERPRETATION",
}
_PREFIX = "software-catalog:"


def _software_entries(kind):
    from .software_research.corpus import passages

    try:
        return [r for r in passages() if r["kind"] == kind]
    except (ValueError, OSError, TypeError, KeyError) as exc:
        message = "本机软件研究语料未通过校验，请核对版本。"
        if kind == "law":
            from .legal_research.errors import SOURCE_VALIDATION_FAILED, LegalResearchError

            raise LegalResearchError(SOURCE_VALIDATION_FAILED, message, status_code=503) from exc
        from .case_retrieval.errors import INVALID_PROVIDER_RESULT, CaseRetrievalError

        raise CaseRetrievalError(INVALID_PROVIDER_RESULT, message, status_code=503) from exc


def _software_law(provider, row):
    from .legal_research.schemas import ProviderSource

    return ProviderSource(
        provider=provider,
        provider_record_id=_PREFIX + row["id"],
        title=row["title"],
        document_type=_KINDS[row["document_type"]],
        issuing_authority=row["authority"],
        jurisdiction="CN_MAINLAND",
        article_number=row["article"],
        article_text=row["text"],
        effective_date=row["date"],
        status="effective" if row["status"] == "现行有效" else "unknown",
        version_label=row["version"],
        source_url=row["url"],
        raw_response_reference="sha256:" + row["sha256"],
        content_kind="ARTICLE_TEXT",
    )


class VerifiedLegalResearchProvider:
    provider_name = "VERIFIED_CATALOG"
    tool_names = {
        "search": "search_official_articles",
        "article": "read_retained_article",
        "version": "read_source_version",
    }

    def _records(self):
        from .legal_research.schemas import ProviderSource

        data = catalog()
        rows = []
        for law in data["laws"]:
            if law["id"] not in GROUPS:
                continue
            numbers, kind, effective, terms = GROUPS[law["id"]]
            articles = source_articles(law["source"]["snapshot"], law["source"]["sha256"])
            for number in numbers:
                label = "第" + chinese_number(number) + "条"
                if label not in articles:
                    raise VisionError(f"官方来源未提取到{label}", 409)
                rows.append(
                    (
                        law["id"],
                        terms,
                        ProviderSource(
                            provider=self.provider_name,
                            provider_record_id=f"{law['id']}-article-{number}",
                            title=law["title"].split(" · ")[0],
                            document_type=kind,
                            issuing_authority=law["authority"],
                            jurisdiction="CN_MAINLAND",
                            article_number=label,
                            article_text=articles[label],
                            effective_date=effective,
                            status="effective",
                            version_label=law["version"],
                            source_url=law["source"]["url"],
                            raw_response_reference="sha256:" + law["source"]["sha256"],
                            content_kind="ARTICLE_TEXT",
                        ),
                    )
                )
        return rows

    def search_laws(self, request):
        from .legal_research.privacy import guarded_payload

        payload = guarded_payload(request)
        text = " ".join(
            [
                payload.get("case_type", ""),
                payload.get("issue_title", ""),
                *payload.get("abstract_facts", []),
                *payload.get("confirmed_terms", []),
            ]
        )
        if _SOFTWARE.search(payload["case_type"] + " " + payload["issue_title"]):
            from .software_research.ranking import rank

            allowed = [
                r
                for r in _software_entries("law")
                if _KINDS[r["document_type"]] in request.document_types
                and (not request.effective_at or r["date"] <= request.effective_at.isoformat())
            ]
            # Do not let identical background facts drown out this issue, or
            # silently fall back to an unrelated article on a weak match.
            matches = rank(payload["issue_title"], allowed, limit=request.max_results)
            return [_software_law(self.provider_name, row) for row in matches]
        general = any(term in text for term in ["人工智能", "AI", "深伪", "合成"])
        ranked = []
        for _group, terms, record in self._records():
            relevance = sum(term in text for term in terms)
            if record.document_type in request.document_types and (relevance or general):
                ranked.append((relevance, record))
        ranked.sort(key=lambda row: -row[0])
        return [record for _, record in ranked[: request.max_results]]

    def get_law_article(self, provider_record_id, **kwargs):
        if provider_record_id.startswith(_PREFIX):
            for row in _software_entries("law"):
                if _PREFIX + row["id"] == provider_record_id:
                    return _software_law(self.provider_name, row)
        for _, _, record in self._records():
            if record.provider_record_id == provider_record_id:
                return record
        from .legal_research.errors import LegalResearchError

        raise LegalResearchError(
            "LEGAL_RESEARCH_SOURCE_VALIDATION_FAILED", "官方来源目录不存在该条文", status_code=404
        )

    def get_law_version_status(self, provider_record_id, **kwargs):
        return self.get_law_article(provider_record_id, **kwargs)


class VerifiedCaseRetrievalProvider:
    provider_name = "VERIFIED_CASE_CATALOG"

    def search_cases(self, request):
        from .case_retrieval.privacy import guarded_payload
        from .case_retrieval.schemas import ProviderCaseRecord

        payload = guarded_payload(request)
        if request.jurisdiction and request.jurisdiction not in {"CN_MAINLAND", "CN", "中国"}:
            return []
        text = " ".join(
            [
                payload.get("case_type") or "",
                payload.get("cause_of_action") or "",
                *payload.get("abstract_facts", []),
                *payload.get("confirmed_terms", []),
                *payload.get("base_terms", []),
            ]
        )
        if _SOFTWARE.search(" ".join([request.case_type or "", request.cause_of_action or ""])):
            from .software_research.ranking import rank

            # Publication dates and publishers do not establish judgment dates,
            # court levels or the contents of a complete judgment.
            if request.date_range or request.court_levels:
                return []
            query = " ".join(
                [request.cause_of_action or "", *(request.confirmed_terms or request.base_terms)]
            ).strip()
            records = _software_entries("case")
            return [
                ProviderCaseRecord(
                    provider=self.provider_name,
                    provider_record_id=_PREFIX + row["id"],
                    case_name=row["title"],
                    case_number=row["article"] or None,
                    court_name=row.get("court"),
                    jurisdiction="CN_MAINLAND",
                    document_type=row["document_type"],
                    facts_summary=row["excerpt"] + "\n原文片段所在上下文 SHA-256：" + row["sha256"],
                    source_url=row["url"],
                )
                for row in rank(query or text, records, limit=request.max_results)
            ]
        terms = [
            "著作权",
            "版权",
            "作品",
            "二创",
            "文生图",
            "图片",
            "短视频",
            "肖像",
            "声音",
            "仿声",
            "换脸",
            "人格",
            "陪伴",
            "平台",
            "幻觉",
        ]
        tokens = [term for term in terms if term in text]
        general = any(term in text for term in ["人工智能", "AI", "深伪", "合成"])
        ranked = []
        for case in catalog()["cases"]:
            body = " ".join([case["title"], case["topic"], case["holding"], *case["facts"]])
            score = sum(term in body for term in tokens)
            if not score and not general:
                continue
            # Published summaries do not disclose every judgment date or court.
            # Retain blanks; never turn a retrieval date into a judgment date.
            court = None if case["court"] == "审理法院未披露" else case["court"]
            source = case["sources"][0]
            level = (
                "基层人民法院"
                if court in {"北京互联网法院", "广州互联网法院", "上海市嘉定区人民法院"}
                else None
            )
            record = ProviderCaseRecord(
                provider=self.provider_name,
                provider_record_id=case["id"],
                case_name=case["title"],
                case_number=case["case_number"] or None,
                court_name=court,
                court_level=level,
                jurisdiction="CN_MAINLAND",
                document_type=case["source_kind"],
                cause_of_action=case["topic"],
                outcome=case["holding"],
                facts_summary="\n".join(
                    [*case["facts"], case["holding"], "来源快照 SHA-256：" + source["sha256"]]
                ),
                issue="；".join(case["issues"]),
                source_url=source["url"],
            )
            if request.court_levels and level not in request.court_levels:
                continue
            if request.date_range:
                continue  # No invented judgment dates for filtering.
            ranked.append((score, record))
        ranked.sort(key=lambda row: -row[0])
        return [record for _, record in ranked[: request.max_results]]
