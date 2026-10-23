from __future__ import annotations

from .schemas import BenchmarkCase, ExpectedFactLink


def _link(claim_type: str, element_key: str, fact_index: int) -> ExpectedFactLink:
    return ExpectedFactLink(claim_type=claim_type, element_key=element_key, fact_index=fact_index)


CONTRACT_REASONING_BENCHMARK_CASES = (
    BenchmarkCase(
        key="sale-delayed-delivery-damages", title="虚构零部件延期交付损失案", category="sale", case_type="买卖合同纠纷",
        claims="请求赔偿替代采购差价损失", defenses="卖方主张差价不可预见且买方未合理减损", procedural_posture="一审审理中",
        facts=("合同约定四月十日前交付标准零部件。", "卖方逾期二十日仍未交付。", "买方另行采购同规格零部件并主张差价。"),
        expected_claim_types=("BREACH_DAMAGES",),
        expected_fact_links=(_link("BREACH_DAMAGES", "contractual_obligation", 0), _link("BREACH_DAMAGES", "breach", 1), _link("BREACH_DAMAGES", "loss", 2)),
        expected_issue_concepts=("违约", "损失", "因果关系", "可预见"),
    ),
    BenchmarkCase(
        key="sale-unpaid-price", title="虚构设备价款拖欠案", category="sale", case_type="买卖合同纠纷",
        claims="请求支付到期设备价款", defenses="买方主张尚未收到完整验收资料", procedural_posture="一审审理中",
        facts=("双方签订设备买卖合同并约定验收后十日付款。", "设备已经签收并形成验收记录。", "付款期限届满后尚有价款未支付。"),
        expected_claim_types=("PAYMENT_OBLIGATION",),
        expected_fact_links=(_link("PAYMENT_OBLIGATION", "contract_binding", 0), _link("PAYMENT_OBLIGATION", "payment_due", 1), _link("PAYMENT_OBLIGATION", "payment_outstanding", 2)),
        expected_issue_concepts=("付款义务", "付款期限", "未支付"),
    ),
    BenchmarkCase(
        key="sale-defect-liquidated", title="虚构包装设备质量违约金案", category="sale", case_type="买卖合同纠纷",
        claims="请求按合同约定支付质量违约金", defenses="卖方请求以实际损失较低为由调减违约金", procedural_posture="一审审理中",
        facts=("合同约定设备未达到验收标准时按价款一定比例支付违约金。", "设备连续两次未通过约定的精度测试。", "卖方提出违约金明显高于实际损失。"),
        expected_claim_types=("LIQUIDATED_DAMAGES",),
        expected_fact_links=(_link("LIQUIDATED_DAMAGES", "liquidated_clause", 0), _link("LIQUIDATED_DAMAGES", "triggering_breach", 1), _link("LIQUIDATED_DAMAGES", "adjustment", 2)),
        expected_issue_concepts=("违约金", "违约情形", "调整"),
    ),
    BenchmarkCase(
        key="sale-specific-performance", title="虚构定制货物继续履行案", category="sale", case_type="买卖合同纠纷",
        claims="请求卖方继续交付尚未交付的定制货物", defenses="卖方主张原材料短缺导致继续履行困难", procedural_posture="一审审理中",
        facts=("合同约定分三批交付定制货物。", "前两批已经交付，第三批期限已经届满。", "卖方仍拥有完成第三批生产所需的主要设备。"),
        expected_claim_types=("SPECIFIC_PERFORMANCE",),
        expected_fact_links=(_link("SPECIFIC_PERFORMANCE", "performance_obligation", 0), _link("SPECIFIC_PERFORMANCE", "nonperformance", 1), _link("SPECIFIC_PERFORMANCE", "performance_possible", 2)),
        expected_issue_concepts=("继续履行", "未履行", "可行"),
    ),
    BenchmarkCase(
        key="sale-termination-restitution", title="虚构样机买卖解除返还案", category="sale", case_type="买卖合同纠纷",
        claims="请求确认合同解除并返还已付预付款", defenses="卖方主张延期不影响合同目的", procedural_posture="一审审理中",
        facts=("合同约定样机须在展会前交付。", "展会结束后样机仍未交付。", "买方发送解除通知并已支付预付款。"),
        expected_claim_types=("TERMINATION_FOR_BREACH", "RESTITUTION_AFTER_TERMINATION"),
        expected_fact_links=(_link("TERMINATION_FOR_BREACH", "material_breach", 1), _link("TERMINATION_FOR_BREACH", "termination_notice", 2), _link("RESTITUTION_AFTER_TERMINATION", "performance_received", 2)),
        expected_issue_concepts=("解除", "合同目的", "返还"),
    ),
    BenchmarkCase(
        key="construction-progress-payment", title="虚构厂房工程进度款案", category="construction", case_type="建设工程施工合同纠纷",
        claims="请求支付已确认工程量对应的进度款", defenses="发包方主张付款条件尚未成就", procedural_posture="一审审理中",
        facts=("施工合同约定按监理确认工程量支付进度款。", "监理已签署本期工程量确认单。", "约定付款日届满后发包方未支付本期款项。"),
        expected_claim_types=("PAYMENT_OBLIGATION",),
        expected_fact_links=(_link("PAYMENT_OBLIGATION", "payment_obligation", 0), _link("PAYMENT_OBLIGATION", "payment_due", 1), _link("PAYMENT_OBLIGATION", "payment_outstanding", 2)),
        expected_issue_concepts=("工程价款", "付款条件", "未支付"),
    ),
    BenchmarkCase(
        key="construction-delay-liquidated", title="虚构办公楼工期违约金案", category="construction", case_type="建设工程施工合同纠纷",
        claims="请求支付逾期竣工违约金", defenses="承包方主张发包方变更设计导致工期顺延并请求调减", procedural_posture="一审审理中",
        facts=("合同约定竣工日期及每日逾期违约金。", "工程在约定日期后六十日完成。", "施工期间发包方发出两次设计变更。"),
        expected_claim_types=("LIQUIDATED_DAMAGES",),
        expected_fact_links=(_link("LIQUIDATED_DAMAGES", "liquidated_clause", 0), _link("LIQUIDATED_DAMAGES", "triggering_breach", 1), _link("LIQUIDATED_DAMAGES", "adjustment", 2)),
        expected_issue_concepts=("工期", "违约金", "顺延", "调整"),
    ),
    BenchmarkCase(
        key="construction-quality-repair", title="虚构防水工程质量损失案", category="construction", case_type="建设工程施工合同纠纷",
        claims="请求赔偿防水工程返修费用", defenses="承包方主张渗漏由后续使用不当造成", procedural_posture="一审审理中",
        facts=("合同约定地下室防水应达到无渗漏标准。", "交付后验收记录载明多处渗漏。", "发包方委托第三方返修并形成费用清单。"),
        expected_claim_types=("BREACH_DAMAGES",),
        expected_fact_links=(_link("BREACH_DAMAGES", "contractual_obligation", 0), _link("BREACH_DAMAGES", "breach", 1), _link("BREACH_DAMAGES", "loss", 2)),
        expected_issue_concepts=("质量", "损失", "因果关系"),
    ),
    BenchmarkCase(
        key="construction-completion", title="虚构收尾工程继续履行案", category="construction", case_type="建设工程施工合同纠纷",
        claims="请求承包方完成合同约定的收尾工程", defenses="承包方主张发包方欠付进度款并行使同时履行抗辩", procedural_posture="一审审理中",
        facts=("施工合同列明尚需完成的消防收尾项目。", "约定收尾期限已经届满但项目未完成。", "现场条件允许继续施工，双方对一笔进度款存在争议。"),
        expected_claim_types=("SPECIFIC_PERFORMANCE",),
        expected_fact_links=(_link("SPECIFIC_PERFORMANCE", "performance_obligation", 0), _link("SPECIFIC_PERFORMANCE", "nonperformance", 1), _link("SPECIFIC_PERFORMANCE", "performance_possible", 2)),
        expected_issue_concepts=("继续履行", "同时履行", "未完成"),
    ),
    BenchmarkCase(
        key="construction-material-breach-termination", title="虚构停工解除施工合同案", category="construction", case_type="建设工程施工合同纠纷",
        claims="请求解除施工合同并清算已完成工程", defenses="承包方主张停工因现场未交付", procedural_posture="一审审理中",
        facts=("合同约定承包方持续停工超过三十日构成解除事由。", "现场记录显示连续停工四十五日。", "发包方发出解除通知，现场已有部分工程完成。"),
        expected_claim_types=("TERMINATION_FOR_BREACH", "RESTITUTION_AFTER_TERMINATION"),
        expected_fact_links=(_link("TERMINATION_FOR_BREACH", "termination_ground", 0), _link("TERMINATION_FOR_BREACH", "material_breach", 1), _link("RESTITUTION_AFTER_TERMINATION", "restitution_scope", 2)),
        expected_issue_concepts=("停工", "解除", "清算"),
    ),
    BenchmarkCase(
        key="tech-service-unpaid-fee", title="虚构数据迁移服务费案", category="technical_service", case_type="技术服务合同纠纷",
        claims="请求支付已经验收阶段的技术服务费", defenses="委托方主张最终文档尚未交付", procedural_posture="一审审理中",
        facts=("技术服务合同约定每阶段验收后支付对应费用。", "第二阶段成果已经双方邮件确认通过。", "第二阶段付款日届满后委托方未付款。"),
        expected_claim_types=("PAYMENT_OBLIGATION",),
        expected_fact_links=(_link("PAYMENT_OBLIGATION", "payment_obligation", 0), _link("PAYMENT_OBLIGATION", "payment_due", 1), _link("PAYMENT_OBLIGATION", "payment_outstanding", 2)),
        expected_issue_concepts=("服务费", "验收", "付款"),
    ),
    BenchmarkCase(
        key="tech-service-defect-damages", title="虚构接口开发返工损失案", category="technical_service", case_type="技术服务合同纠纷",
        claims="请求赔偿接口不符合约定造成的返工损失", defenses="服务方主张需求变更导致接口调整", procedural_posture="一审审理中",
        facts=("合同附件列明接口并发和响应时间指标。", "交付接口未通过双方约定的并发测试。", "委托方委托第三方重写接口并主张费用。"),
        expected_claim_types=("BREACH_DAMAGES",),
        expected_fact_links=(_link("BREACH_DAMAGES", "contractual_obligation", 0), _link("BREACH_DAMAGES", "breach", 1), _link("BREACH_DAMAGES", "loss", 2)),
        expected_issue_concepts=("约定标准", "违约", "返工", "因果关系"),
    ),
    BenchmarkCase(
        key="tech-service-sla-liquidated", title="虚构运维服务等级违约金案", category="technical_service", case_type="技术服务合同纠纷",
        claims="请求按照服务等级条款支付违约金", defenses="服务方主张故障属于约定免责事件并请求调减", procedural_posture="仲裁审理中",
        facts=("运维合同约定月可用率不足标准时支付违约金。", "监控记录显示争议月份可用率低于约定值。", "服务方提出上游网络故障属于免责事件。"),
        expected_claim_types=("LIQUIDATED_DAMAGES",),
        expected_fact_links=(_link("LIQUIDATED_DAMAGES", "liquidated_clause", 0), _link("LIQUIDATED_DAMAGES", "triggering_breach", 1), _link("LIQUIDATED_DAMAGES", "adjustment", 2)),
        expected_issue_concepts=("服务等级", "违约金", "免责", "调整"),
    ),
    BenchmarkCase(
        key="tech-service-specific-performance", title="虚构源代码交付继续履行案", category="technical_service", case_type="技术服务合同纠纷",
        claims="请求服务方继续交付合同约定的源代码和部署文档", defenses="服务方主张委托方尚欠尾款", procedural_posture="一审审理中",
        facts=("合同明确约定验收后交付源代码和部署文档。", "项目已验收但服务方未交付上述文件。", "服务方仍保存完整代码仓库和文档。"),
        expected_claim_types=("SPECIFIC_PERFORMANCE",),
        expected_fact_links=(_link("SPECIFIC_PERFORMANCE", "performance_obligation", 0), _link("SPECIFIC_PERFORMANCE", "nonperformance", 1), _link("SPECIFIC_PERFORMANCE", "performance_possible", 2)),
        expected_issue_concepts=("继续履行", "交付", "尾款"),
    ),
    BenchmarkCase(
        key="tech-service-termination-refund", title="虚构咨询服务解除退款案", category="technical_service", case_type="技术服务合同纠纷",
        claims="请求解除合同并返还未履行部分服务费", defenses="服务方主张已经完成主要工作", procedural_posture="一审审理中",
        facts=("合同约定分四阶段提交咨询成果。", "服务方仅提交第一阶段成果后长期停止工作。", "委托方发送解除通知并已预付全部服务费。"),
        expected_claim_types=("TERMINATION_FOR_BREACH", "RESTITUTION_AFTER_TERMINATION"),
        expected_fact_links=(_link("TERMINATION_FOR_BREACH", "material_breach", 1), _link("TERMINATION_FOR_BREACH", "termination_notice", 2), _link("RESTITUTION_AFTER_TERMINATION", "performance_received", 2)),
        expected_issue_concepts=("解除", "主要义务", "返还"),
    ),
    BenchmarkCase(
        key="termination-cure-period", title="虚构催告期届满解除案", category="termination", case_type="合同纠纷",
        claims="请求确认解除通知有效", defenses="相对方主张催告期限过短", procedural_posture="一审审理中",
        facts=("合同一方未在约定期限完成核心交付。", "守约方书面催告其在十五日内履行。", "催告期届满仍未履行，守约方随后发送解除通知。"),
        expected_claim_types=("TERMINATION_FOR_BREACH",),
        expected_fact_links=(_link("TERMINATION_FOR_BREACH", "termination_ground", 1), _link("TERMINATION_FOR_BREACH", "termination_notice", 2)),
        expected_issue_concepts=("催告", "解除通知", "解除生效"),
    ),
    BenchmarkCase(
        key="termination-purpose-frustrated", title="虚构节庆供货合同目的落空案", category="termination", case_type="买卖合同纠纷",
        claims="请求解除合同并返还预付款", defenses="卖方主张货物仍可在节庆后交付", procedural_posture="一审审理中",
        facts=("合同写明货物专用于五月一日当天活动。", "活动结束时货物仍未交付。", "买方已支付预付款并于活动后发送解除通知。"),
        expected_claim_types=("TERMINATION_FOR_BREACH", "RESTITUTION_AFTER_TERMINATION"),
        expected_fact_links=(_link("TERMINATION_FOR_BREACH", "material_breach", 0), _link("TERMINATION_FOR_BREACH", "material_breach", 1), _link("RESTITUTION_AFTER_TERMINATION", "performance_received", 2)),
        expected_issue_concepts=("合同目的", "解除", "预付款"),
    ),
    BenchmarkCase(
        key="termination-notice-dispute", title="虚构解除通知送达争议案", category="termination", case_type="合同纠纷",
        claims="请求确认合同已经解除", defenses="相对方主张从未收到解除通知", procedural_posture="二审审理中",
        facts=("合同约定严重违约时守约方可解除。", "相对方发生合同列明的严重违约行为。", "守约方提交电子送达记录，但相对方否认收悉。"),
        expected_claim_types=("TERMINATION_FOR_BREACH",),
        expected_fact_links=(_link("TERMINATION_FOR_BREACH", "termination_ground", 0), _link("TERMINATION_FOR_BREACH", "material_breach", 1), _link("TERMINATION_FOR_BREACH", "termination_notice", 2)),
        expected_issue_concepts=("解除事由", "通知", "送达"),
    ),
    BenchmarkCase(
        key="termination-settlement-offset", title="虚构解除后费用抵扣案", category="termination", case_type="技术服务合同纠纷",
        claims="请求返还解除后未对应履行的预付款", defenses="服务方主张应扣除已完成工作和合理成本", procedural_posture="一审审理中",
        facts=("双方已经书面确认合同解除。", "委托方曾预付全部项目费用。", "服务方提交已完成部分工作的工时和成本清单。"),
        expected_claim_types=("RESTITUTION_AFTER_TERMINATION",),
        expected_fact_links=(_link("RESTITUTION_AFTER_TERMINATION", "termination_effective", 0), _link("RESTITUTION_AFTER_TERMINATION", "performance_received", 1), _link("RESTITUTION_AFTER_TERMINATION", "settlement_offsets", 2)),
        expected_issue_concepts=("返还", "清算", "抵扣"),
    ),
    BenchmarkCase(
        key="termination-multiple-relief", title="虚构独家供货解除赔偿并存案", category="termination", case_type="买卖合同纠纷",
        claims="请求解除合同、返还预付款并赔偿替代交易损失", defenses="供应方主张解除与赔偿不得同时主张", procedural_posture="仲裁审理中",
        facts=("独家供货合同约定连续两期不交货构成重大违约。", "供应方连续两期未交货，采购方另行采购产生差价。", "采购方发送解除通知且此前已支付预付款。"),
        expected_claim_types=("TERMINATION_FOR_BREACH", "RESTITUTION_AFTER_TERMINATION", "BREACH_DAMAGES"),
        expected_fact_links=(_link("TERMINATION_FOR_BREACH", "material_breach", 1), _link("RESTITUTION_AFTER_TERMINATION", "performance_received", 2), _link("BREACH_DAMAGES", "loss", 1)),
        expected_issue_concepts=("解除", "返还", "损失", "并存"),
    ),
)

assert len(CONTRACT_REASONING_BENCHMARK_CASES) == 20
assert {case.category for case in CONTRACT_REASONING_BENCHMARK_CASES} == {"sale", "construction", "technical_service", "termination"}
