import pytest

from app.services import p19_rank as rank
from scripts import p18_bench, p19_eval, p19_select
from scripts import p19_contrasts as corpus


@pytest.mark.parametrize(
    "claim,text,index",
    [
        ("金河归还了电脑", "金禾归还了电脑", 0),
        ("甲方向乙方交付了机器", "乙方尚未向甲方交付机器", 1),
        ("兴业社收到了退款", "兴业社已支付退款", 1),
        ("小李收到催款单", "邮局已寄出催款单", 2),
        ("周某许可使用照片", "广告商制作了印有照片的画册", 3),
        ("赵某授权展览作品", "收藏人授权展览赵某作品", 3),
        ("某厂支付了利息", "某厂支付了违约金", 4),
    ],
)
def test_structural_conflicts(claim, text, index):
    info = p19_select.fitted().explain(claim, text)
    assert info["veto"] and rank.SIGNALS[index] in info["conflicts"]


@pytest.mark.parametrize(
    "claim,text",
    [
        ("金河归还了电脑", "本人归还了电脑"),
        ("甲方向乙方交付了机器", "乙方称机器已由甲方交付"),
        ("蓝松厂一次性支付了设备款", "蓝松厂一次性支付设备款"),
        ("小李收到催款单", "寄出的催款单小李已签收"),
        ("周某许可使用照片", "周某准许使用照片"),
        ("钱某收到尾款", "钱某未收到对方支付的尾款"),
    ],
)
def test_reporting_style_does_not_require_keywords(claim, text):
    assert not p19_select.fitted().explain(claim, text)["veto"]


def test_family_dedup_and_signal_ablation():
    rows = corpus.rows()
    model = rank.fit(rows)
    repeated = rank.fit(rows + rows)
    assert repeated.weights == model.weights and repeated.pairs == model.pairs
    # If only one family supports this feature, withholding it leaves no separation.
    assert not rank.fit(rows[1:]).explain("金河归还了电脑", "金禾归还了电脑")["veto"]
    rows[0]["evidence"]["E1"] = "杜杭移交钥匙"
    assert not rank.fit(rows).explain("金河归还了电脑", "金禾归还了电脑")["veto"]


def test_no_holdout_or_conflicting_labels():
    with pytest.raises(ValueError, match="留出"):
        rank.fit(p18_bench.cases())
    rows = corpus.rows()
    rows[0]["rubric"]["oppose"] = ["E1"]
    with pytest.raises(ValueError, match="立场"):
        rank.fit(rows)
    rows = corpus.rows()
    rows[0]["evidence"]["E1"] = rows[0]["evidence"]["E3"]
    with pytest.raises(ValueError, match="标签"):
        rank.fit(rows)


def example():
    ev = {"E1": "苏某交付了展品", "E2": "苏某未交付展品", "E3": "孙某交付了展品"}
    votes = {"E1": "A", "E2": "B", "E3": "A"}
    return {"focus": "苏某交付了展品", "evidence": ev, "forward": votes, "reverse": votes.copy()}


def test_local_review_only():
    q = example()
    r = p19_select.select(q)
    assert r["status"] == "manual_review" and r["answer"] == {
        "support": ["E1"],
        "oppose": ["E2"],
        "abstain": False,
    }
    assert r["order"][-1] == "E3" and "展品" not in str(r)
    q["reverse"]["E2"] = "C"
    assert p19_select.select(q)["answer"] == {"support": [], "oppose": [], "abstain": True}


@pytest.mark.parametrize(
    "bad",
    [
        {"rubric": {}},
        {"focus": " "},
        {"evidence": {"L1": "摘要"}},
        {"forward": {}},
        {"reverse": None},
    ],
)
def test_cli_rejects_invalid(bad):
    with pytest.raises(ValueError):
        p19_select.select({**example(), **bad})


def test_frozen_replay(monkeypatch):
    prev = p19_eval.prev
    qs = prev.questions()
    votes = list("ABCCC" * (len(qs) // 2) + "CCCBA" * (len(qs) // 2))
    run = {
        "questions": prev.digest(qs),
        "prompts": prev.digest(prev.predict.individual(qs)),
        "model": "test",
        "labels": votes,
        "answers": prev.predict.decode_single(qs, votes),
    }
    monkeypatch.setattr(p19_eval.p19_stability, "check", lambda rows, select: {"stable": False})
    g = p19_eval.grade(run)
    assert len(g["answers"]) == 34 and g["gate"]["status"] == "blocked"
    assert g["ranker"]["training"] == p19_select.fitted().training
    with pytest.raises(ValueError, match="题面"):
        p19_eval.grade({**run, "questions": "wrong"})
