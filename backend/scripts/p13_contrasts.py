"""Controlled synthetic contrasts: every distractor occurs in the supplied evidence."""

from app.services.p12_governance import digest, validate_dataset

# Fact, observed result, positive question, unsupported question, target, distractor.
# Every pair of questions from a scenario stays in the same partition.
SCENARIOS = (
    (
        "诉请退回预付款42万元",
        "调解协议载明应退预付款17万元",
        "调解约定的退款额是多少",
        "退回的款项中已有多少进入收款账户",
        "17万元",
        "42万元",
    ),
    (
        "订购计划列明机柜29台",
        "卸货回执确认收妥机柜23台",
        "回执载明收妥机柜多少台",
        "已通电验收合格的机柜有几台",
        "23台",
        "29台",
    ),
    (
        "摊位营业额为56万元",
        "支出表仅列明摊位租金4万元",
        "场地租用成本是多少",
        "摊位扣除全部成本后获利多少",
        "4万元",
        "56万元",
    ),
    (
        "报价书要求预交保证金13万元",
        "出纳记录保证金入账8万元",
        "财务确认保证金进账多少",
        "合同终止后实际返还的保证金是多少",
        "8万元",
        "13万元",
    ),
    (
        "监管部门作出限制从业6年的决定",
        "裁判文书另处缓刑考验期2年",
        "刑事判决的考验期是多久",
        "当事人已经在监狱服刑多久",
        "2年",
        "6年",
    ),
    (
        "二审判决附加罚金19万元",
        "收款凭证仅记录退缴违法所得5万元",
        "凭证记载退缴的违法所得为多少",
        "罚金已有多少实际缴清",
        "5万元",
        "19万元",
    ),
    (
        "许可方允许在80台终端部署",
        "清点记录显示正在运行的终端为36台",
        "现场运行终端合计多少台",
        "存在未授权安装的终端有几台",
        "36台",
        "80台",
    ),
    (
        "起诉时主张专利损失72万元",
        "判决支持合理开支9万元",
        "裁判认可的合理开支有多少",
        "律师已收取多少代理费",
        "9万元",
        "72万元",
    ),
    (
        "一审判令赔付24万元",
        "终审改判赔付15万元",
        "终审确定赔付多少",
        "终审后申请执行到位多少",
        "15万元",
        "24万元",
    ),
    (
        "采购方报修了44套门禁",
        "技术部门检测出11套故障设备",
        "检测确认的故障门禁共几套",
        "故障门禁中几套已完成更换",
        "11套",
        "44套",
    ),
    (
        "方案要求在32日内提交设计稿",
        "收件记录确认第18日收到初稿",
        "设计初稿在第几日收到",
        "终稿验收通过发生在第几日",
        "18日",
        "32日",
    ),
    (
        "复制服务预算为98万元",
        "中标通知书写明成交价61万元",
        "招标成交价为多少",
        "最终完成结算且支付多少",
        "61万元",
        "98万元",
    ),
    (
        "展厅有待售无人机65台",
        "仓库调拨单另记载调出12台",
        "仓库调出的无人机数量是多少",
        "消费者已经购入多少台无人机",
        "12台",
        "65台",
    ),
    (
        "保全申请拟冻结存款69万元",
        "协助执行通知载明应冻结34万元",
        "通知书要求冻结多少资金",
        "银行实际成功冻结多少存款",
        "34万元",
        "69万元",
    ),
    (
        "约定总开发周期为90天",
        "补充条款载明测试周期为14天",
        "约定测试阶段有多长",
        "开发团队实际延误工期多少天",
        "14天",
        "90天",
    ),
    (
        "分公司应收管理费27万元",
        "总公司回款流水显示到账16万元",
        "总公司收到的款项有多少",
        "分公司本期已经收回多少管理费",
        "16万元",
        "27万元",
    ),
    (
        "发行计划拟印制画册59册",
        "签收清单记载样书7册",
        "样书实际签收的数量为多少",
        "正式出版后读者购入几册画册",
        "7册",
        "59册",
    ),
    (
        "庭审中请求支付技术费83万元",
        "和解备忘录拟减免技术费21万元",
        "备忘录拟减免多少费用",
        "双方最终实际向对方支付多少技术费",
        "21万元",
        "83万元",
    ),
    (
        "原审判决支付违约金31万元",
        "再审改判违约金37.5万元",
        "再审确定的违约金是多少",
        "执行部门实际划转的违约金为多少",
        "37.5万元",
        "31万元",
    ),
    (
        "停车场营业收入为46万元",
        "凭证显示设备维修花费3万元",
        "设备维修支出了多少",
        "扣除所有税费及运营成本后停车场净赚多少",
        "3万元",
        "46万元",
    ),
)


def package():
    rows = []
    for i, (decoy, fact, q, missing, good, bad) in enumerate(SCENARIOS):
        a, b = (1, 2) if i % 2 == 0 else (2, 1)
        materials = {a: decoy, b: fact}
        context = "材料\n" + "".join(f"[E{k}] {materials[k]}。\n" for k in (1, 2)) + "问题\n"
        chosen = f"{good}[E{b}]。"
        wrong = f"{bad}[E{a}]。"
        # Alternate answerable and underdetermined examples without changing the split.
        pairs = [(q, chosen, wrong), (missing, "材料不足", wrong if i % 3 else chosen)]
        for j, (question, target, negative) in enumerate(pairs):
            rows.append(
                {
                    "id": f"contrast-{i}-{j}",
                    "source_id": f"scenario-{i}",
                    "split": "train" if i < 16 else "dev",
                    "prompt": context + question + "？",
                    "chosen": target,
                    "rejected": negative,
                }
            )
    return {"synthetic": True, "rows": rows}


def audited(cases):
    data = package()
    if digest(data) != FROZEN:
        raise ValueError("困难负样本版本已改变。")
    return validate_dataset(data, {}, cases), data["rows"]


FROZEN = "a2e90e91f40ebc1e5c68eea01809c79d64db0ffa6d6db7b600c0cc2fb5aa5487"
