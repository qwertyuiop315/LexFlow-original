import pytest
from test_p8_dossier import local as local
from test_p8_dossier import ok
from test_p17_argument import NEG, POS
from test_p17_argument import invoke as invoke

from app.services.p17_argument import inspect_draft


@pytest.mark.parametrize(
    "source,text,expected",
    [
        (POS, "甲方已经支付货款300000元", "paraphrase"),
        ("若验收合格，则甲方应支付尾款", "甲方应支付尾款", "unsupported"),
        ("甲方已付货物30万元", "甲方已支付货物30万元", "review"),
        (POS, "甲方已付货款30.00万元", "paraphrase"),
        ("【企业_1】尚未交付软件", "【企业_1】还未交付软件", "paraphrase"),
        ("乙方已收到0.001万元", "乙方已经收到10元", "paraphrase"),
        (POS, "甲方尚未支付货款30万元", "contradiction"),
        ("甲方未签收货物", "甲方已经签收货物", "contradiction"),
        (POS, "甲方已支付货款300001元", "contradiction"),
        ("甲方已向乙方支付尾款", "乙方已向甲方支付尾款", "contradiction"),
        (NEG, "乙方已收到货款30万元", "unsupported"),
        ("甲方称" + POS, POS, "unsupported"),
        ("甲方应当支付货款30万元", POS, "unsupported"),
        ("甲方拟交付软件", "甲方已交付软件", "unsupported"),
        (POS, POS + "，因此合同已经履行完毕", "unsupported"),
        (POS, "乙方已支付货款30万元", "review"),
        (POS, "甲方已支付货款30万美元", "review"),
        (POS, "甲方已支付货款约30万元", "review"),
        (POS, "甲方已支付货款", "review"),
        (POS, "甲方并非未支付货款30万元", "review"),
        (POS, "甲方尚未支付货款20万元", "review"),
        ("甲方已支付定金", "甲方已支付订金", "review"),
        ("甲方于2024年1月1日已交付软件", "甲方于2024年1月2日已交付软件", "review"),
        ("甲方已交付软件，乙方未验收", "甲方已经交付软件", "review"),
        ("《示例法》第一条", "《示例法》第二条规定应当赔偿", "review"),
    ],
)
def test_citation_advice(source, text, expected):
    (row,) = inspect_draft(text + "[S1]", {"S1": source})
    assert row["flags"] and not row["matched"]
    assert row["semantic"]["status"] == expected
    assert row["semantic"]["reasons"]


def test_never_guess_reference():
    rows = inspect_draft(f"{POS}[S1]。{POS}。{NEG}[S9]。{NEG}[S1][S2]", {"S1": POS, "S2": NEG})
    assert [r["matched"] for r in rows] == [True, False, False, False]
    assert all(r["semantic"] is None for r in rows)


def test_worksheet_keeps_strict_gate(invoke):
    selection = ok(invoke())["selection"]
    options = {"roles": {"S1": "support", "S2": "oppose", "S3": "law"}, "selection": selection}
    result = ok(invoke(**options, draft="甲方已经支付货款300000元[S1]。"))
    assert result["checks"][0]["semantic"]["status"] == "paraphrase"
    assert result["gaps"] and "暂缓形成意见" in result["conclusion"]
    draft = "甲方已经支付货款300000元[S1]。甲方未支付货款30万元[S1]。甲方已支付货款30万元，因此合同已经履行完毕[S1]。"
    result = ok(invoke(**options, draft=draft))
    assert [row["semantic"]["status"] for row in result["checks"]] == [
        "paraphrase",
        "contradiction",
        "unsupported",
    ]
    assert "未脱敏标识" not in str(result)
