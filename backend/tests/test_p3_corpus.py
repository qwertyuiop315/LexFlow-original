"""Offline regression tests for the P3 official text snapshot."""

import json
from collections import Counter
from hashlib import sha256

import pytest

from app.services.software_research import corpus


def test_catalogue_and_unicode_ranges():
    rows = corpus.passages()
    assert len(rows) == len({row["id"] for row in rows}) == 51
    assert Counter(row["document_type"] for row in rows) == {
        "法律": 21,
        "行政法规": 20,
        "司法解释": 6,
        "案例": 4,
    }
    for row in rows:
        text = row["text"]
        assert sha256(text.encode("utf-8")).hexdigest() == row["sha256"]
        assert text[row["start"] : row["end"]] == row["excerpt"]
        assert row["url"].startswith(("https://www.gov.cn/", "https://www.court.gov.cn/"))
        assert "\ufffd" not in text
        if row["kind"] == "law":
            assert text.startswith(row["article"])
            assert row["date_kind"] == "施行" and row["number"]
        else:
            assert row["date_kind"] == "发布" and row["status"] == "案例参考"
            assert row["authority"] == "最高人民法院" and row["court"]
    rows[0]["keywords"].clear()
    assert corpus.passages()[0]["keywords"]


def test_distinct_questions_and_exceptions():
    rows = {row["id"]: row for row in corpus.passages()}
    for key, phrase in (
        ("sw-4", "独立开发"),
        ("sw-6", "不延及"),
        ("sw-10", "不能分割使用"),
        ("sw-11", "受托人享有"),
        ("sw-13", "明确指定的开发目标"),
        ("sw-29", "表达方式有限"),
        ("copyright-18", "作者享有署名权"),
        ("civil-859", "申请专利的权利"),
        ("civil-861", "技术秘密成果"),
        ("civil-876", "计算机软件著作权"),
        ("evidence-15", "视为电子数据的原件"),
        ("evidence-94", "相反证据"),
        ("case-279", "相反证据足以反驳的除外"),
        ("case-49", "无正当理由"),
        ("case-48", "捆绑销售"),
    ):
        assert phrase in rows[key]["text"]
    assert rows["case-279"]["article"] == "（2020）最高法知民终155号"
    assert rows["case-49"]["date"] == "2015-04-15"
    assert rows["case-48"]["court"] == "上海市高级人民法院"


@pytest.mark.parametrize("fault", ["missing", "metadata", "body", "offset", "duplicate", "kind"])
def test_corrupt_catalogue_fails_closed(tmp_path, monkeypatch, fault):
    rows = corpus.passages()
    path = tmp_path / "records.json"
    monkeypatch.setattr(corpus, "DATA", path)
    if fault == "missing":
        with pytest.raises(OSError):
            corpus.passages()
        return
    if fault == "metadata":
        rows[0]["number"] = "其他文号"
    if fault == "body":
        rows[0]["text"] += "附加说明"
    if fault == "offset":
        rows[0]["end"] += 1
    if fault == "duplicate":
        rows.append(rows[0])
    if fault == "kind":
        rows[-1]["kind"] = "law"
    data = json.dumps(rows, ensure_ascii=False)
    path.write_text(data, encoding="utf-8")
    if fault != "metadata":
        # Even a newly pinned snapshot must satisfy passage-level invariants.
        monkeypatch.setattr(corpus, "SHA256", sha256(data.encode("utf-8")).hexdigest())
    with pytest.raises(ValueError):
        corpus.passages()


def test_annual_case_is_distinct_from_guiding_cases():
    cases = [row for row in corpus.passages() if row["kind"] == "case"]
    assert len(cases) == 4
    row = cases[-1]
    assert row["id"] == "case-gplv3"
    assert row["article"] == "（2019）粤73知民初207号"
    assert row["court"] == "广州知识产权法院" and row["authority"] == "最高人民法院"
    assert row["date_kind"] == "发布" and row["date"] == "2022-04-21"
    assert "非指导性案例" in row["version"]
    assert "GPLV3" in row["text"] and "会员费" in row["text"] and "提供" in row["excerpt"]
    assert "355881.html" in row["url"]
