"""Offline P3 regression and scoring-contract tests."""

import json
import math
from datetime import date
from hashlib import sha256

import pytest

from app.services.case_retrieval.errors import CaseRetrievalError
from app.services.case_retrieval.normalizer import normalize_records
from app.services.case_retrieval.schemas import CaseSearchRequest
from app.services.legal_research.errors import LegalResearchError
from app.services.legal_research.normalizer import normalize_sources
from app.services.legal_research.query_builder import build_case_queries
from app.services.legal_research.schemas import LegalSearchRequest
from app.services.legal_research.validator import validate_sources
from app.services.software_research import corpus, ranking
from app.services.verified_legal_catalog import (
    VerifiedCaseRetrievalProvider,
    VerifiedLegalResearchProvider,
)
from scripts import benchmark_p3_research as bench
from tests.legal_research_helpers import add_research_case
from tests.test_legal_research_query_builder import db as db


@pytest.fixture
def docs():
    return corpus.passages()


@pytest.mark.parametrize("mode", ranking.MODES)
def test_ranking_deterministic_without_mutating_verified_passages(mode, docs):
    query = "许可使用合同的地域范围"
    first = ranking.rank(query, docs, mode=mode, limit=2)
    assert first and len(first) <= 2
    assert ranking.rank(query, docs[::-1], mode=mode, limit=2) == first
    assert not ranking.rank(query, [], mode=mode)
    assert not ranking.rank("", docs, mode=mode)
    assert not ranking.rank("软件著作权", docs, mode=mode)
    assert not ranking.rank("ABC 私有云数字证书的许可使用合同期限", docs, mode=mode)
    assert all("score" not in item for item in docs)
    assert all(hit["text"][hit["start"] : hit["end"]] == hit["excerpt"] for hit in first)
    assert first[0]["term_coverage"] >= ranking.MIN_CONFIDENCE
    assert bench._check_hits(first, {r["id"]: r for r in docs}) == 0


def test_reselects_the_relevant_sentence_without_losing_original_offsets(docs):
    article = next(r for r in docs if r["id"] == "sw-8")
    (selected,) = ranking.rank("出租权", [article])
    assert selected["id"] == article["id"] and "出租权" in selected["excerpt"]
    assert article["text"][selected["start"] : selected["end"]] == selected["excerpt"]
    assert selected["sha256"] == sha256(article["text"].encode()).hexdigest()
    assert selected["url"] == article["url"]
    bad = {**selected, "start": selected["start"] + 1}
    assert bench._check_hits([bad], {article["id"]: article}) == 1
    with pytest.raises(ValueError):
        ranking.rank("其他", [article], mode="remote")


def test_require_exact_article_text_and_type_limits(db):
    case, issue = add_research_case(db, text="【企业_001】委托开发软件，验收时交付源代码。")
    case.case_type = "软件著作权纠纷"
    issue.title = "委托开发软件未约定著作权归谁"
    db.commit()
    (built,), _ = build_case_queries(db, case)
    request = built.request
    assert "ADMINISTRATIVE_REGULATION" in request.document_types
    provider = VerifiedLegalResearchProvider()
    records = provider.search_laws(request)
    hit = records[0]
    assert hit.provider_record_id == "software-catalog:sw-11"
    assert hit.article_number == "第十一条"
    assert hit.article_text.startswith("第十一条") and "由受托人享有" in hit.article_text
    assert hit.raw_response_reference == "sha256:" + sha256(hit.article_text.encode()).hexdigest()
    assert provider.get_law_article(hit.provider_record_id) == hit
    assert provider.get_law_version_status(hit.provider_record_id) == hit
    assert all(
        v.status == "VALID" for _, v in validate_sources(normalize_sources(records), request)
    )
    with pytest.raises(LegalResearchError):
        provider.get_law_article("software-catalog:missing")
    for overrides in ({"document_types": ["LOCAL_REGULATION"]}, {"effective_at": date(1900, 1, 1)}):
        assert not provider.search_laws(request.model_copy(update=overrides))
    other = request.model_copy(update={"issue_title": "电子数据原件打印件", "max_results": 1})
    (evidence,) = provider.search_laws(other)
    assert evidence.provider_record_id == "software-catalog:evidence-15"
    with pytest.raises(LegalResearchError):
        provider.search_laws(other.model_copy(update={"abstract_facts": ["SENTINEL_RAW_CONTRACT"]}))


def test_invalid_local_snapshot_fails_closed_without_fallback(monkeypatch, tmp_path):
    monkeypatch.setattr(corpus, "DATA", tmp_path / "missing.json")
    with pytest.raises(LegalResearchError) as error:
        VerifiedLegalResearchProvider().search_laws(
            LegalSearchRequest(
                case_type="软件著作权",
                issue_title="许可范围",
                abstract_facts=["程序已交付"],
            )
        )
    assert error.value.status_code == 503
    with pytest.raises(CaseRetrievalError) as error:
        VerifiedCaseRetrievalProvider().search_cases(
            CaseSearchRequest(
                case_type="软件著作权",
                confirmed_terms=["实质性相似"],
            )
        )
    assert error.value.status_code == 503


def test_policy_filters_and_irrelevant_matters_are_retained():
    request = LegalSearchRequest(
        case_type="软件著作权纠纷",
        issue_title="外包软件版权没约定",
        document_types=["LAW"],
        abstract_facts=["委托开发合同"],
    )
    provider = VerifiedLegalResearchProvider()
    rows = provider.search_laws(request)
    assert rows and all(r.document_type == "LAW" for r in rows)
    assert (
        provider.search_laws(request.model_copy(update={"issue_title": "交通事故营养费标准"})) == []
    )
    ai = request.model_copy(update={"case_type": "AI声音合成", "issue_title": "仿声权益"})
    assert all(
        not r.provider_record_id.startswith("software-catalog:") for r in provider.search_laws(ai)
    )


def test_opensource_case_smoke_outside_the_frozen_benchmark(docs):
    query = "违反开源软件许可条款是否构成著作权侵权"
    assert query not in {r["query"] for r in bench.questions(docs)}
    hits = ranking.rank(query, docs, limit=5)
    item = next(row for row in hits if row["id"] == "case-gplv3")
    assert item["kind"] == "case" and "GPL" in item["text"].upper()
    assert item["article"] == "（2019）粤73知民初207号"
    assert item["text"][item["start"] : item["end"]] == item["excerpt"]
    assert "指导案例" not in item["title"]
    for term in ("GPLv3", "GPLV3", "gplv3", "ＧＰＬｖ３", "GPLV3 开源许可协议"):
        assert ranking.rank(term, docs)[0]["id"] == item["id"]
    for unsupported in ("GPLV4", "LGPLv3", "ABC", "abc"):
        assert not ranking.rank(unsupported + " 开源许可协议", docs)


def test_mixed_alphanumeric_uses_the_whole_identifier(docs):
    doc = {**docs[0], "keywords": ["EXAMPLEv2"]}
    for term in ("EXAMPLEv2", "examplev2", "ExampleV2"):
        assert ranking.rank(term, [doc])[0]["id"] == doc["id"]
    assert not ranking.rank("EXAMPLE", [doc])


def test_no_court_or_judgment_date_inferred_from_publication_metadata():
    provider = VerifiedCaseRetrievalProvider()
    query = CaseSearchRequest(case_type="软件著作权侵权", confirmed_terms=["实质性相似"])
    rows = provider.search_cases(query)
    assert rows[0].provider_record_id == "software-catalog:case-279"
    assert rows[0].case_number and rows[0].court_name
    assert all(row.judgment_date is None and row.court_level is None for row in rows)
    assert all(row.content_kind == "SUMMARY_ONLY" for row in normalize_records(rows))
    for filters in (
        {"jurisdiction": "US"},
        {"court_levels": ["基层人民法院"]},
        {"date_range": {"from": "2022-01-01"}},
    ):
        assert provider.search_cases(query.model_copy(update=filters)) == []


def test_benchmark_gold_is_frozen_locatable_disjoint_by_case_and_cited_id(docs):
    rows = bench.questions(docs)
    digest = sha256(bench.QUESTIONS.read_text("utf-8").encode()).hexdigest()
    assert digest == "ca58781e6a82a8e274a246324f0a1aebb98887c0cda7b55640e6adc0df4ebca5"
    assert sum(bool(r["gold"]) for r in rows) >= 50
    assert sum(not r["gold"] for r in rows) >= 20
    dev, test = [[r for r in rows if r["split"] == split] for split in ("dev", "test")]
    assert {r["case"] for r in dev}.isdisjoint(r["case"] for r in test)
    assert {k for r in dev for k in r["gold"]}.isdisjoint(k for r in test for k in r["gold"])
    summary = bench.evaluate(ranking.DEFAULT_MODE, test, docs)
    assert summary["metrics"]["provenance_errors_at_10"] == 0
    assert summary["metrics"]["recall_at_5"] > 0.8
    assert summary["metrics"]["correct_abstention_rate"] > 0.7
    json.dumps(summary)


def test_scoring_counts_abstentions_and_wrong_record_even_for_identical_characters():
    gold = {"a": (3, 8), "b": (0, 6)}
    no_answer = bench.measure(gold, [])
    assert no_answer["recall_at_5"] == no_answer["ndcg_at_10"] == no_answer["char_f1"] == 0
    first = {"id": "a", "start": 5, "end": 10}
    correct = bench.measure(gold, [first])
    assert correct["recall_at_5"] == 0.5
    assert correct["ndcg_at_10"] == pytest.approx(1 / (1 + 1 / math.log2(3)))
    assert correct["char_f1"] == pytest.approx(0.6)
    wrong = bench.measure(gold, [{**first, "id": "different"}])
    assert wrong["char_f1"] == 0
    assert bench.measure({}, [])["correct_abstention"]
    assert not bench.measure({}, [first])["correct_abstention"]
    with pytest.raises(ValueError):
        bench.measure(gold, [first, first])
