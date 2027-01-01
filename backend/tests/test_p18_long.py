from sqlalchemy.orm import Session
from test_p8_dossier import URL, add_doc, ok, post
from test_p8_dossier import local as local

from app import models
from app.services import p18_long

PATH = "evidence/layers"
Q = "甲方是否已支付货款？"


def test_counter_recall_only_links_the_requested_payment(local):
    client, engine = local
    with Session(engine) as db:
        add_doc(db, 1, "甲方已支付货款30万元。甲方已支付货款40万元。")
        add_doc(db, 1, "乙方否认收到货款40万元。")
        db.commit()
    rev = ok(post(client, "build"))["revision"]
    unrelated = ok(post(client, PATH, rev, query="甲方是否已支付货款300000元？"))
    assert unrelated["items"] and not unrelated["pairs"]
    assert all(item["direct"] for item in unrelated["items"])
    related = ok(post(client, PATH, rev, query="甲方是否已支付货款400000元？"))
    assert any(pair["reason"] == "同额款项收付表述相反" for pair in related["pairs"])


def test_tail_denial_and_bounded_coverage(local):
    client, engine = local
    with Session(engine) as db:
        add_doc(db, 1, ("甲方已支付货款30万元。" + "附录" * 380 + "。") * 145, raw="未脱敏标识")
        add_doc(db, 1, "乙方否认收到货款30万元。")
        db.commit()
    initial = ok(post(client, "build"))
    value = ok(post(client, PATH, initial["revision"], query=Q))
    assert value["characters"] == initial["characters"] > 100000
    assert value["documents"] == 5 and value["segments"] == initial["segments"]
    assert len(value["items"]) == 24 and value["omitted_hits"] > 0
    assert value["pairs"] and value["limited"]
    assert any("乙方否认" in i["span"]["quote"] for i in value["items"][:4])
    assert ok(client.get(URL)) == initial


def test_window_and_no_other_case(local):
    client, engine = local
    with Session(engine) as db:
        add_doc(db, 1, "甲" * 798 + "海洋勘探许可" + "乙" * 800)
        db.commit()
    rev = ok(post(client, "build"))["revision"]
    value = ok(post(client, PATH, rev, query="海洋勘探许可"))
    assert value["windows"] and any("海洋勘探许可" in x["span"]["quote"] for x in value["items"])
    assert not ok(post(client, PATH, rev, query="船舶保险"))["items"]
    assert post(client, PATH, rev, query=Q, passages=[1]).status_code == 422


def test_review_and_revision(local):
    client, _ = local
    initial = ok(post(client, "build"))
    rev = initial["revision"]

    def result():
        return ok(post(client, PATH, rev, query="A项目交付日期是何时？"))

    assert result()["pairs"]
    for i in range(len(initial["conflicts"])):
        rev = ok(post(client, "review", rev, index=i, decision="distinct"))["revision"]
    assert not result()["pairs"]
    assert post(client, PATH, initial["revision"], query=Q).status_code == 409


def test_withdrawal_during_analysis(local, monkeypatch):
    client, engine = local
    rev = ok(post(client, "build"))["revision"]
    analyze = p18_long.analyze

    def withdraw(*args):
        with Session(engine) as db:
            db.get(models.RedactionRecord, 1).status = "cancelled"
            db.commit()
        return analyze(*args)

    monkeypatch.setattr(p18_long, "analyze", withdraw)
    response = post(client, PATH, rev, query="A项目交付日期是何时？")
    assert response.status_code == 409 and "A项目" not in response.text


def test_no_unrelated_date_conflict_and_document_limit(local):
    client, engine = local
    with Session(engine) as db:
        add_doc(db, 1, "甲方已支付货款30万元。甲方与乙方约定A项目交付日期为2026年7月10日。")
        for _ in range(14):
            add_doc(db, 1, "甲方已支付货款30万元。")
        db.commit()
    initial = ok(post(client, "build"))
    value = ok(post(client, PATH, initial["revision"], query=Q))
    assert not value["pairs"]
    assert value["matched_documents"] == 15 and value["omitted_documents"] == 3
    assert len(value["summaries"]) == 12
