from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FictionalContractCase:
    key: str
    title: str
    case_type: str
    claims: str
    defenses: str
    procedural_posture: str
    facts: tuple[str, ...]


FICTIONAL_CONTRACT_CASES = (
    FictionalContractCase(
        key="sale-delivery-delay",
        title="虚构买卖合同延期交付案",
        case_type="买卖合同纠纷",
        claims="请求赔偿替代采购产生的合理差价损失",
        defenses="卖方主张延期时间较短且差价并非必然损失",
        procedural_posture="一审审理中",
        facts=(
            "买卖合同约定于2026年4月10日前交付一批标准零部件。",
            "卖方在约定日期后仍未完成交付，买方另行采购同类货物。",
            "买方主张替代采购价格高于原合同价格。",
        ),
    ),
    FictionalContractCase(
        key="construction-payment-overdue",
        title="虚构建设工程价款拖欠案",
        case_type="建设工程施工合同纠纷",
        claims="请求支付已确认工程价款及逾期履行损失",
        defenses="发包方主张部分工程量和结算条件仍需复核",
        procedural_posture="一审审理中",
        facts=(
            "双方签订施工合同并约定按已确认工程量分期结算。",
            "承包方提交了阶段工程量确认资料和付款申请。",
            "发包方在约定付款期届满后仍有部分款项未支付。",
        ),
    ),
    FictionalContractCase(
        key="service-quality-breach",
        title="虚构技术服务质量违约案",
        case_type="技术服务合同纠纷",
        claims="请求赔偿服务成果未达到约定标准造成的返工损失",
        defenses="服务方主张成果偏差由需求多次变更造成",
        procedural_posture="一审审理中",
        facts=(
            "技术服务合同约定成果应通过双方确认的验收指标。",
            "首轮交付成果未通过约定指标中的稳定性测试。",
            "委托方安排第三方修复并主张因此发生返工费用。",
        ),
    ),
)
