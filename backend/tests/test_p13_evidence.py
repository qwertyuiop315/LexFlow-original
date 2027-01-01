"""Chinese evidence verification. Inputs are synthetic except the frozen P12 replay."""

import pytest

from app.services.p13_evidence import verify
from scripts.p12 import all_cases


@pytest.mark.parametrize(
    ("question", "text", "claim"),
    [
        ("甲公司实际支付了多少元？", "甲公司已支付80万元。", "80万元"),
        ("甲方实际向乙方支付了多少元？", "甲方已向乙方支付80万元。", "80万元"),
        ("甲方已收到多少元？", "甲方已收到30万元。", "30万元"),
        (
            "二审判赔了多少元经济损失？",
            "二审判令被告赔偿经济损失40万元，另支持合理开支5万元。",
            "40万元",
        ),
        ("一审判赔合计多少万元？", "一审判令支付损失与费用合计30万元。", "30万元"),
        ("被告人实际缴纳罚金多少元？", "被告人已缴纳罚金3万元。", "3万元"),
        ("张某被判处的刑期是多久？", "张某被判处有期徒刑3年。", "3年"),
        ("甲公司净利润是多少？", "甲公司销售额为30万元，净利润为5万元。", "5万元"),
        ("甲公司2023年净利润是多少？", "甲公司2023年净利润为1.78亿元。", "1.78亿元"),
        ("原告诉请多少元违约金？", "原告主张违约金100,000元。", "100,000元"),
        ("被告实际售出了多少台？", "被告实际售出13台。", "13台"),
        ("实际支付的日期是哪天？", "甲方于2026年3月4日已支付3万元。", "2026年3月4日"),
        ("源代码是否通过验收？", "源代码通过验收。", "源代码通过验收"),
        ("甲方实际交付了几份源代码？", "甲方实际交付了两份源代码。", "两份"),
        ("合同约定违约金是多少元？", "合同约定违约金8万元。", "8万元"),
        ("二审法院如何处理上诉？", "二审驳回上诉，维持原判。", "二审驳回上诉，维持原判"),
        (
            "再审撤销了哪一审、维持了哪一审？",
            "再审撤销二审判决，维持一审判决。",
            "再审撤销二审判决，维持一审判决",
        ),
        ("签收记录列明几份副本？", "签收记录确认交付两份副本。", "两份"),
    ],
)
def test_grounded_short_answer(question, text, claim):
    evidence = {"E1": "无关资料。\n" + text}
    result = verify(question, evidence, claim + "[E1]。")
    assert result["status"] == "review_required", result
    assert result["relation"] and result["reason"]
    assert result["answer"] == claim + "[E1]。"
    for span in result["spans"]:
        assert (
            evidence[span["key"]][span["start"] : span["end"]] == span["text"] == text.rstrip("。")
        )


@pytest.mark.parametrize(
    ("question", "text", "claim"),
    [
        ("甲方实际支付了多少元？", "甲方应于合同签订时支付80万元。", "80万元"),
        ("甲方实际支付了多少元？", "乙方已向甲方支付80万元。", "80万元"),
        ("甲方实际支付了多少元？", "甲方尚未支付80万元。", "80万元"),
        ("甲方实际支付了多少元？", "甲方主张已支付80万元。", "80万元"),
        ("甲方实际支付了多少元？", "甲方拟实际支付80万元。", "80万元"),
        ("甲方实际支付了多少元？", "甲方已支付50万元，乙方实际支付80万元。", "80万元"),
        ("甲方实际支付了多少元？", "甲方已支付50万元，余款80万元。", "80万元"),
        ("甲方实际支付了多少元？", "甲方签订合同，乙方已支付80万元。", "80万元"),
        ("甲方实际支付了多少元？", "甲方已支付50万元及80万元。", "80万元"),
        ("甲方实际支付了多少元？", "甲方已支付超过80万元。", "80万元"),
        ("甲方实际支付了多少元？", "甲方已支付80万元。", "80元"),
        ("甲方实际支付了多少元？", "甲方已支付180万元。", "80万元"),
        ("甲方实际支付了多少元？", "甲方已支付80万元。", "乙方已支付80万元"),
        ("甲方实际支付了多少元？", "甲方已支付80万元。", "80"),
        ("甲方实际支付了多少元？", "甲方已支付80万元。", "80万元，判决已经生效"),
        ("甲方实际支付了多少元？", "甲方已支付80万元。", "80万元，未履行"),
        ("甲方实际支付了多少元？", "甲方已支付80万元。", "80万元，依据第七条"),
        ("二审判赔经济损失多少元？", "一审判令赔偿经济损失3万元，二审改判5万元。", "3万元"),
        ("二审判赔经济损失多少元？", "二审判令赔偿经济损失3万元，另赔合理开支5万元。", "5万元"),
        ("法院判赔多少元？", "原告诉请法院判赔30万元。", "30万元"),
        ("一审判赔多少元？", "一审判决原告主张赔偿30万元。", "30万元"),
        ("被告人实际缴纳罚金多少元？", "法院判处被告人有期徒刑1年，附加罚金30万元。", "30万元"),
        ("实际支付日期是哪天？", "一审判决生效后15日内支付30万元。", "15日"),
        ("甲公司净利润是多少？", "甲公司销售额为30万元。", "30万元"),
        ("甲公司2023年净利润是多少？", "甲公司2024年净利润为30万元。", "30万元"),
        ("张某的刑期为几年？", "监管机关决定对张某采取3年市场禁入措施。", "3年"),
        ("乙方已交付几份源代码？", "乙方已交付两份目标代码。", "两份"),
        ("甲方已交付几份源代码？", "甲方应当交付两份源代码。", "两份"),
        ("甲方是否通过验收？", "甲方尚未通过验收。", "通过验收"),
        ("甲方被判处多少元罚金？", "甲方被判处罚款80万元。", "80万元"),
        ("甲方被判处多少元罚金？", "乙方被判处罚金80万元。", "80万元"),
        ("实际销售多少台？", "厂家计划售出100台。", "100台"),
        ("实际销售多少台？", "网站展示100台，认定存在许诺销售行为。", "100台"),
        (
            "再审撤销了哪一审、维持了哪一审？",
            "再审撤销二审判决，维持一审判决。",
            "再审撤销一审判决，维持二审判决",
        ),
        ("二审如何处理判决？", "二审未撤销一审判决。", "撤销一审判决"),
        ("谁应承担风险？", "甲方承担风险。", "甲方"),
    ],
)
def test_semantic_mismatch_is_suppressed(question, text, claim):
    result = verify(question, {"E1": text}, claim + "[E1]。")
    assert result["status"] == "withheld", result
    assert result["spans"] == [] and result["answer"] == "材料不足"


@pytest.mark.parametrize(
    "answer",
    [
        "",
        None,
        "30万元",
        "30万元[E4]",
        "30万元[E1][E1]",
        "30万元[E1][E2]",
        "[E1]30万元",
        "30万元[E1]另有证据",
        "30万元[E1]\n补充",
    ],
)
def test_invalid_tags(answer):
    assert (
        verify("实际支付多少元？", {"E1": "实际支付30万元。", "E2": "支付另案。"}, answer)["status"]
        == "withheld"
    )


def test_abstention_and_limits():
    assert verify("实际支付多少元？", {}, "材料不足。")["status"] == "abstained"
    for evidence in [
        {},
        {"E1": ""},
        {"E1": None},
        {"E0": "实际支付30万元。"},
        {"E1": "文" * 2_000_001},
    ]:
        assert verify("实际支付多少元？", evidence, "30万元[E1]")["status"] == "withheld"


@pytest.mark.parametrize(
    ("question", "one", "two", "answer"),
    [
        ("甲方实际支付多少元？", "甲方已支付30万元。", "甲方已支付40万元。", "30万元"),
        ("甲方实际支付多少元？", "甲方已支付30万元。", "甲方没有支付。", "30万元"),
        ("二审法院如何处理？", "二审撤销一审判决。", "二审维持一审判决。", "二审撤销一审判决"),
    ],
)
def test_conflicts_in_uncited_material(question, one, two, answer):
    assert verify(question, {"E1": one, "E2": two}, answer + "[E1]")["status"] == "withheld"


def test_long_evidence_exact_offsets_and_conflict():
    lead = "背景材料，不涉及具体款项。\n" * 12000
    body = "甲方已支付30万元"
    tail = "。甲方已支付40万元。"

    def run(text):
        return verify("甲方实际支付多少元？", {"E1": text}, "30万元[E1]")

    assert run(lead + body)["spans"] == [
        {"key": "E1", "text": body, "start": len(lead), "end": len(lead + body)}
    ]
    assert run(body + "。" + lead + tail)["status"] == "withheld"


def test_replay_frozen_p12():
    cases = all_cases()
    results = [verify(c["question"], c["evidence"], c["reference"]) for c in cases]
    assert sum(r["status"] == "review_required" for r in results) >= 10
    assert sum(r["status"] == "abstained" for r in results) == 6
    for case in cases:
        if not case["basis"]:
            continue
        replaced = case["reference"].replace(f"[{case['basis'][0]}]", "[E99]")
        assert verify(case["question"], case["evidence"], replaced)["status"] == "withheld"


def test_software_rights_owner_is_not_licensee():
    question = "合同约定软件著作权归谁？"
    evidence = {"E1": "软件著作权归甲方所有，乙方仅获得使用许可。"}
    assert verify(question, evidence, "甲方[E1]")["status"] == "review_required"
    assert verify(question, evidence, "乙方[E1]")["status"] == "withheld"
    evidence["E2"] = "软件著作权归乙方所有。"
    assert verify(question, evidence, "甲方[E1]")["status"] == "withheld"


def test_combined_award_does_not_establish_component():
    assert (
        verify(
            "判赔的经济损失是多少元？", {"E1": "判赔经济损失及合理开支共40万元。"}, "40万元[E1]"
        )["status"]
        == "withheld"
    )


def test_date_guard_for_actual_payment():
    evidence = {"E1": "甲公司已于2026年8月9日支付80万元。"}
    question = "甲公司实际支付了多少？"
    assert verify(question, evidence, "80万元[E1]")["status"] == "review_required"
    assert verify(question, evidence, "2026年8月9日[E1]")["status"] == "withheld"


@pytest.mark.parametrize(
    ("question", "text", "good", "bad"),
    [
        ("甲的刑期是几年？", "法院判处乙有期徒刑8年，对甲判处有期徒刑3年。", "3年", "8年"),
        ("丁已缴纳多少元？", "丙已缴纳700元，丁已缴纳500元。", "500元", "700元"),
        ("初版标价是多少元？", "初版标价600元，成交价500元。", "600元", "500元"),
        (
            "软件开发完成日是哪天？",
            "开发完成于2024年7月9日，登记时间为2025年1月1日。",
            "2024年7月9日",
            "2025年1月1日",
        ),
        (
            "合同约定二期开发费是多少元？",
            "一期开发费合同金额为800元，二期开发费合同金额为300元。",
            "300元",
            "800元",
        ),
        ("软件内置于什么设备？", "软件内置于显微镜，配套显示器。", "显微镜", "显示器"),
        ("安装包标称什么版本？", "安装包标称社区版，附企业版介绍。", "社区版", "企业版"),
        ("甲的住所地在哪？", "甲住所地位于南昌，公司总部位于武汉。", "南昌", "武汉"),
        ("反诉要求支付什么？", "开发方反诉要求支付尾款，另案涉及利息。", "尾款", "利息"),
        ("销售额超过多少元？", "销售金额超过900元。", "超过900元", "900元"),
    ],
)
def test_scope(question, text, good, bad):
    assert verify(question, {"E1": text}, good + "[E1]")["status"] == "review_required"
    assert verify(question, {"E1": text}, bad + "[E1]")["status"] == "withheld"


@pytest.mark.parametrize(
    ("question", "text", "answer"),
    [
        ("甲的刑期是几年？", "乙被判处有期徒刑6年，对甲另案处理。", "6年"),
        ("丙已缴纳多少元？", "甲已缴纳500元，丙未提供收据。", "500元"),
        ("甲已缴纳多少元？", "甲与乙被判处罚金，乙已缴纳800元。", "800元"),
        ("甲向个人账户实际转款多少元？", "合同约定甲需转款500元至个人账户。", "500元"),
    ],
)
def test_no_borrowing_subject(question, text, answer):
    assert verify(question, {"E1": text}, answer + "[E1]")["status"] == "withheld"


def test_negative_question_cannot_borrow_positive_fact():
    assert (
        verify("未支付的货款金额是多少元？", {"E1": "已支付货款30万元。"}, "30万元[E1]")["status"]
        == "withheld"
    )


@pytest.mark.parametrize("prefix", ["负", "−", "－", "约为", "10到", "10万～"])
def test_detached_qualifiers_do_not_ground_exact_positive_amounts(prefix):
    evidence = {"E1": f"甲公司净利润为{prefix}30万元。"}
    assert verify("甲公司净利润是多少？", evidence, "30万元[E1]。")["status"] == "withheld"
