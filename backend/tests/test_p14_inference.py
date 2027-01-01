import itertools

import pytest
from test_p8_dossier import local as local
from test_p8_dossier import ok, post

from app.services import p14_inference as gate
from scripts import p14_nli, p14_pairs, p14_review

Q = "林某达被判拘役几个月？"
A = "2个月[E1]。"
TEXT = "一审以危险驾驶罪判林某达拘役2个月、罚金8000元。"


def test_no_family_or_question_leakage():
    splits = []
    for name in p14_pairs.FAMILIES:
        rows = p14_pairs.examples(name)
        assert len(rows) == len(set(rows))
        for _, triples in itertools.groupby(rows, lambda r: r[:2]):
            assert [row[-1] for row in triples] == [0, 1, 2]
        splits.append({r[0] for r in rows})
    assert all(a.isdisjoint(b) for a, b in itertools.combinations(splits, 2))
    assert len(p14_nli.recipe()) == 64


@pytest.mark.parametrize(
    "text",
    [
        TEXT + "二审撤销原判。",
        TEXT + "后改判拘役3个月。",
        TEXT * 2,
        "建议" + TEXT,
        TEXT.replace("林", "胡"),
        TEXT.replace("2个月", "12个月"),
        TEXT.replace("拘役", "缓刑"),
        TEXT.replace("。", "？"),
    ],
)
def test_typed_block(text):
    assert gate.typed_span(Q, {"E1": text}, A) is None


@pytest.mark.parametrize(
    "answer", ["2个月[E2]", "2个月[E1][E2]", "2个月[E3]", "2年[E1]", "材料不足", "被判2个月[E1]"]
)
def test_value_and_key(answer):
    assert gate.typed_span(Q, {"E1": TEXT, "E2": "收到通知。"}, answer) is None


def test_dates_sentence_and_fine():
    q = "示例法院作出判决的日期是哪天？"
    for day, expected in [("2024年2月29日", True), ("2023年2月29日", False)]:
        assert (
            bool(gate.typed_span(q, {"E1": day + "，示例法院驳回甲的诉讼请求。"}, day + "[E1]"))
            is expected
        )
    ev = {"E1": "判处林某达拘役2个月10日，并处罚金800元。"}
    assert gate.typed_span("林某达被判处罚金多少元？", ev, "800元[E1]")
    assert gate.typed_span("林某达被判拘役的期限是多久？", ev, "2个月10日[E1]")
    assert not gate.typed_span(Q, ev, A)


def test_no_gold_input_or_wrong_id():
    row = {"question": Q, "answer": A, "id": "1", "evidence": {"E1": TEXT}}
    for rows in ([], [row, row], [dict(row, basis=["E1"])]):
        with pytest.raises(ValueError):
            p14_review.review(rows, None)
    for eligible in (False, True):

        def predict(batch, eligible=eligible):
            assert batch == [(Q, "2个月", TEXT[:-1])]
            return [{"eligible": eligible, "label": "支持", "support": 0.99}]

        result = p14_review.review([row], predict)["1"]
        assert result["answer"] == (A if eligible else "材料不足")
        assert bool(result["spans"]) is eligible


def test_policy_rejects_sparse_or_risky():
    import numpy as np

    scores = np.array([0.9] * 24 + [0.71] * 4)
    labels = np.array([0] * 24 + [1] * 4)
    assert p14_nli.choose(scores, labels) == 0.72
    assert p14_nli.choose(scores[:22], labels[:22]) > 1
    assert p14_nli.selection(scores, labels, 1)["risk"] is None


def test_http_supplement_rechecks(local, monkeypatch, tmp_path):
    from sqlalchemy.orm import Session

    from app import models

    client, engine = local
    with Session(engine) as db:
        db.get(models.RedactionRecord, 1).redacted_text = TEXT
        db.commit()
    rev = ok(post(client, "build"))["revision"]

    def check():
        return post(client, "evidence/check", rev, query=Q, answer=A, passages=[1])

    monkeypatch.delenv("LEXFLOW_P14_HEAD", raising=False)
    assert ok(check())["status"] == "withheld"
    head = tmp_path / "head.json"
    head.touch()
    monkeypatch.setenv("LEXFLOW_P14_HEAD", str(head))
    monkeypatch.setenv("LEXFLOW_P13_MODEL", str(tmp_path))
    monkeypatch.setenv("LEXFLOW_P13_DEVICE", "cuda")
    monkeypatch.setenv("LEXFLOW_P14_PIN", "invalid")
    assert check().status_code == 503
    monkeypatch.setenv("LEXFLOW_P14_PIN", "0" * 64)

    def worker(name, args, triple):
        assert triple == [Q, "2个月", TEXT[:-1]]
        return {"support": 0.99, "eligible": True, "label": "支持"}

    monkeypatch.setattr(gate, "run_worker", worker)
    assert ok(check())["spans"][0]["quote"] == TEXT[:-1]

    def withdraw(*args):
        with Session(engine) as db:
            db.get(models.RedactionRecord, 1).status = "cancelled"
            db.commit()
        return worker(*args)

    monkeypatch.setattr(gate, "run_worker", withdraw)
    assert check().status_code == 409
