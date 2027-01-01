import pytest
from sqlalchemy.orm import Session
from test_p8_dossier import URL, add_doc, ok, post
from test_p8_dossier import local as local

from app.services import p17_argument as engine
from app.services.p12_governance import digest
from scripts import p17_bench as bench
from scripts import p17_grade
from scripts import p17_predict as predict

POS = "甲方已支付货款30万元"
NEG = "乙方否认收到货款30万元"
LAW = "《示例测试法》第十条仅作为测试"
Q = "甲方是否已支付货款？"


@pytest.fixture
def invoke(local):
    client, engine_db = local
    with Session(engine_db) as db:
        for text in (POS + "。" + NEG + "。", LAW + "。"):
            add_doc(db, 1, text, raw="未脱敏标识" + text)
        db.commit()
    rev = ok(post(client, "build"))["revision"]

    def call(**kwargs):
        return post(client, "evidence/argument", rev, **{"passages": [4, 5], "query": Q, **kwargs})

    return call


def test_worksheet(invoke, local):
    start = invoke()
    assert "no-store" in start.headers["cache-control"]
    first = ok(start)
    assert [s["quote"] for s in first["sources"].values()] == [POS, NEG, LAW]
    roles = {"S1": "support", "S2": "oppose", "S3": "law"}
    result = ok(invoke(roles=roles, selection=first["selection"], draft=f"{POS}[S1]。{NEG}[S2]。"))
    assert not result["gaps"] and len(result["checks"]) == 2
    assert result["comparisons"][0]["left"] == "S1"
    assert "主体" in result["comparisons"][0]["differences"]
    assert ok(local[0].get(URL))["feedback_count"] == 0
    assert "未脱敏标识" not in str(result)
    assert invoke(roles=roles, selection=first["selection"], passages=[5, 4]).status_code == 422
    assert (
        invoke(roles=roles, selection=first["selection"], query="乙方是否收到货款？").status_code
        == 422
    )
    for kw in [
        {"roles": {"S7": "oppose"}},
        {"roles": {"S1": "law"}},
        {"roles": {"S1": "unknown"}},
        {"passages": [4, 4]},
        {"draft": "联系电话13800000000"},
    ]:
        assert invoke(selection=first["selection"], **kw).status_code == 422
    assert invoke(draft=POS + "[S1]").status_code == 422


def test_recheck(invoke, monkeypatch):
    original = engine.outline
    from app.services import dossier

    def tamper(*args):
        result = original(*args)
        monkeypatch.setattr(dossier, "_quote", lambda *_: {})
        return result

    monkeypatch.setattr(engine, "outline", tamper)
    assert invoke().status_code == 409


@pytest.mark.parametrize(
    "line,flag",
    [
        (POS + "[S1]", ""),
        (POS.replace("甲", "乙") + "[S1]", "主体"),
        (POS.replace("30", "20") + "[S1]", "数字或日期"),
        (POS.replace("已", "未") + "[S1]", "否定"),
        ("已支付货款30万元[S1]", "主体"),
        (POS + "[S9]", "编号"),
        (POS, "每句"),
        (POS + "[S1][S2]", "每句"),
        (LAW + "[S1]", "条文引用"),
        (POS + "并且已验收[S1]", "立场"),
        ("甲方已支付货款30万元整[S1]", "措辞"),
    ],
)
def test_exact_only(line, flag):
    row = engine.inspect_draft(line, {"S1": POS})[0]
    assert row["matched"] == (not flag)
    assert flag in "".join(row["flags"])


def test_cut_and_caps():
    assert list(engine.sentences("截断。 甲方。结尾", cut_left=True, cut_right=True)) == [
        (4, "甲方")
    ]
    for draft in ("。", "原句。" * 61):
        with pytest.raises(ValueError):
            engine.inspect_draft(draft, {})
    assert engine.outline(Q, {"S1": POS, "S2": POS}, {"S1": "support", "S2": "oppose"})["gaps"] == [
        "依据原文及适用版本",
        "重复引文的来源与独立性",
    ]
    with pytest.raises(ValueError):
        engine.outline(Q, dict.fromkeys(range(11), POS), dict.fromkeys(range(11), "support"))


@pytest.mark.parametrize("single", [True, False])
def test_replay_and_input_separation(single):
    rows = bench.questions()
    raw = (
        ["A", "B", "C", "C", "C"] * len(rows)
        if single
        else ["正反无无无", "无无无反正"] * len(rows)
    )
    prompts = predict.individual(rows) if single else predict.prompts(rows)
    assert "rubric" not in str(prompts)
    ans = predict.decode_single(rows, raw) if single else predict.replay(rows, raw)
    run = {"questions": digest(rows), "prompts": digest(prompts), "answers": ans, "labels": raw}
    report = p17_grade.grade(run)
    assert report["changed"] == (None if single else 0)
    assert all(r["answered"] == len(rows) for r in report["results"].values())
    for key, other in [
        ("questions", "bad"),
        ("prompts", "bad"),
        ("labels", raw[1:]),
        ("labels", ["z"] * len(raw)),
    ]:
        with pytest.raises(ValueError):
            p17_grade.grade({**run, key: other})
    next(iter(ans.values()))[rows[0]["id"]]["support"] = []
    with pytest.raises(ValueError):
        p17_grade.grade(run)


def test_order_disagreement():
    result = predict.replay([{"id": "test"}], ["正反无无无", "无无无正反"])
    assert result["consensus"]["test"] == {"abstain": True, "support": [], "oppose": []}
    assert result["reverse"]["test"]["support"] == ["E2"]


def test_counter_recall():
    anchor = "《采购合同》甲方已支付第一期货款30万元。"
    counter = "《采购合同》乙方否认收到第一期货款300000元。"
    texts = [
        anchor,
        counter.replace("采购", "加工"),
        counter.replace("第一", "第二"),
        counter.replace("300000", "350000"),
        counter.replace("货款", "租金"),
        counter.replace("否认", "已"),
        counter,
    ]
    passages = [{"id": i, "text": v} for i, v in enumerate(texts, 1)]
    assert engine.counter_passages(Q, passages, [{"passage_id": 1}]) == [{"passage_id": 7}]
    assert engine.counter_passages(Q, passages, [{"passage_id": 7}]) == [
        {"passage_id": 1},
        {"passage_id": 6},
    ]
    assert engine.counter_passages(Q, passages, []) == []
    assert engine.counter_passages("甲方何时交付？", passages, [{"passage_id": 1}]) == []


@pytest.mark.parametrize(
    "question",
    [
        "谁已交付？",
        "网络许可有效吗？",
        "甲方是否已支付？",
        "聊天记录完整吗？",
        "通知何时送达？",
        "发生何事？",
    ],
)
def test_conditional_path(question):
    out = engine.outline(
        question,
        {"S1": POS, "S2": NEG, "S3": "目录摘要" + LAW},
        {"S1": "support", "S2": "oppose", "S3": "law"},
    )
    assert len(out["steps"]) == 2 and "[S3]" in out["steps"][1]
    assert out["gaps"] == ["目录摘要对应的完整条文"]
    assert "单侧" in engine.outline(question, {"S1": POS}, {"S1": "support"})["steps"][0]


def test_generated_comparison():
    from scripts.p17_report import render

    rows = bench.questions()

    def make(single):
        raw = ["C"] * 5 * len(rows) if single else ["正反无无无", "无无无反正"] * len(rows)
        prompts = predict.individual if single else predict.prompts
        decode = predict.decode_single if single else predict.replay
        return {
            "model": "demo",
            "questions": digest(rows),
            "prompts": digest(prompts(rows)),
            "answers": decode(rows, raw),
            "labels": raw,
        }

    batch, single = make(False), make(True)
    page = render(batch, single)
    assert page.count("<article ") == 18 and page.count("<section>") == 90 and "<script" not in page
    with pytest.raises(ValueError):
        render(batch, {**single, "model": "other"})


def test_all_frozen_quotes_and_one_change_controls():
    for row in bench.questions():
        sources = {f"S{i}": row["evidence"][k] for i, k in enumerate(predict.KEYS, 1)}
        for i, (k, text) in enumerate(sources.items()):
            draft = f"{text}[{k}]。{text}已证实[{k}]。{text}[S{(i + 1) % 5 + 1}]。"
            assert [c["matched"] for c in engine.inspect_draft(draft, sources)] == [
                True,
                False,
                False,
            ]
