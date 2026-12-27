"""Seed a complete internal case set without external network calls."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Iterable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def load_env(path: Path) -> None:
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        os.environ[key.strip()] = value


def _preload_env_from_argv() -> None:
    if "--env-file" not in sys.argv:
        return
    index = sys.argv.index("--env-file")
    if index + 1 >= len(sys.argv):
        return
    load_env(Path(sys.argv[index + 1]).resolve())


_preload_env_from_argv()

from app import models
from app.agents.p1_workflow import render_analysis
from app.clock import utc_now
from app.database import SessionLocal
from app.presenters import serialize_fact, serialize_issue
from app.services.case_comparison.prompts import DISCLAIMER
from app.services.case_comparison.service import CaseComparisonService
from app.services.case_retrieval.providers.fake import FakeCaseRetrievalProvider
from app.services.case_retrieval.schemas import CaseSearchRequest, ProviderCaseRecord
from app.services.case_retrieval.service import CaseRetrievalService
from app.services.facts.publishing import FACT_VERSION_PUBLISHED_EVENT
from app.services.issues.publishing import ISSUE_VERSION_PUBLISHED_EVENT
from app.services.legal_research.client import LegalResearchClient
from app.services.legal_research.providers.fake import FakeLegalResearchProvider
from app.services.legal_research.schemas import LegalSearchRequest, ProviderSource
from app.services.legal_research.service import LegalResearchService
from app.services.redaction_gateway import confirmed_redacted_material
from app.services.reports.generation import generate_legal_report
from app.services.versioning import publish_analysis_version, publish_report_version
from app.services.work_units.provisioning import sync_analysis_units
from app.services.work_units.status import reconcile_ai_case_workflow
from app.utils import join_tags, to_json


class ShowcaseSeedError(RuntimeError):
    pass


@dataclass(frozen=True)
class AnalysisFixture:
    title: str
    description: str
    conclusion: str
    risk_level: str
    reasons: tuple[str, ...]
    counter_arguments: tuple[str, ...]
    uncertainties: tuple[str, ...]
    evidence_needs: tuple[str, ...]
    next_actions: tuple[str, ...]


@dataclass(frozen=True)
class ShowcaseCase:
    case_no: str
    title: str
    claimant: str
    respondent: str
    case_type: str
    claim_amount: str
    procedural_posture: str
    summary: str
    claims: str
    defenses: str
    facts: tuple[tuple[str, str, str], ...]
    analyses: tuple[AnalysisFixture, ...]
    tags: tuple[str, ...]


SHOWCASE_CASES: tuple[ShowcaseCase, ...] = (
    ShowcaseCase(
        case_no="LF-2026-101",
        title="晨星科技违法解除劳动合同争议",
        claimant="林某（虚构）",
        respondent="晨星科技有限公司（虚构）",
        case_type="劳动争议",
        claim_amount="328,000 元",
        procedural_posture="劳动仲裁开庭前",
        summary="虚构劳动者连续任职四年，用人单位以绩效不达标为由单方解除。现有绩效记录、改进计划、解除通知、工资流水和沟通记录已完成脱敏核验。",
        claims="请求确认解除违法并支付违法解除赔偿金、未休年休假工资及年度奖金。",
        defenses="公司主张劳动者连续两个季度未达绩效目标，已完成培训、改进计划和工会通知程序。",
        facts=(
            (
                "劳动关系",
                "委托方于2022年3月入职并连续工作至2026年4月，离职前十二个月平均工资为27,300元。",
                "劳动合同与工资流水",
            ),
            (
                "绩效过程",
                "2025年第四季度绩效被评为待改进，但评分表缺少委托方签字，后续改进计划仅执行三周。",
                "绩效材料",
            ),
            (
                "解除程序",
                "相对方于2026年4月18日发出解除通知，通知载明的理由为不能胜任工作。",
                "解除通知",
            ),
            (
                "证据状态",
                "工作群记录显示解除前仍安排委托方负责核心项目，现有聊天记录已保全原始载体。",
                "电子数据保全记录",
            ),
        ),
        analyses=(
            AnalysisFixture(
                "以不能胜任工作解除是否具备实体条件",
                "审查绩效标准、考核过程、培训或调岗以及再次不能胜任的证据链。",
                "现有材料不足以形成完整的不能胜任工作证据链，解除被认定违法的风险较高。",
                "高",
                (
                    "绩效标准是否明确并已向劳动者公示仍有缺口。",
                    "改进计划持续时间较短，尚不足以证明培训或调岗后的再次不能胜任。",
                ),
                ("相对方可能主张岗位具有高度结果导向，连续未达指标足以证明不能胜任。",),
                ("需核验绩效制度的民主制定与公示记录。",),
                ("绩效制度原件", "培训或调岗安排", "完整项目交付记录"),
                ("固定绩效制度版本与送达证据。", "按月工资口径复核赔偿金上限。"),
            ),
            AnalysisFixture(
                "年度奖金与未休年休假请求是否成立",
                "审查奖金条件、往年发放惯例以及未休年休假天数和工资基数。",
                "年休假请求具备较明确的计算基础；年度奖金仍取决于制度条件与同类人员发放情况。",
                "中",
                (
                    "考勤与工资流水能够交叉证明未休假天数。",
                    "奖金制度未明确规定解除即当然丧失全部奖金。",
                ),
                ("相对方可能以奖金属于酌情激励且考核未达标为由抗辩。",),
                ("同岗位员工2025年度奖金发放口径尚待核验。",),
                ("年度奖金制度", "同岗位发放记录", "年休假台账"),
                ("申请仲裁调查同岗位奖金发放情况。",),
            ),
        ),
        tags=("劳动", "违法解除", "绩效"),
    ),
    ShowcaseCase(
        case_no="LF-2026-102",
        title="星河数据企业软件实施合同争议",
        claimant="星河数据有限公司（虚构）",
        respondent="远景商业管理有限公司（虚构）",
        case_type="合同纠纷",
        claim_amount="1,860,000 元",
        procedural_posture="诉前谈判阶段",
        summary="虚构企业软件采购项目分三阶段实施。采购方在实施期新增多项报表需求，最终试运行存在一般缺陷，双方对工期顺延、验收条件和尾款支付发生争议。",
        claims="支付合同尾款、需求变更费用及逾期付款违约金。",
        defenses="系统未达到验收条件，延期构成根本违约，并造成替代采购损失。",
        facts=(
            ("合同履行", "合同约定分三阶段交付，最终验收后十日内支付尾款。", "软件采购合同"),
            (
                "需求变更",
                "项目群记录与三份确认单显示采购方在实施期新增报表和接口需求。",
                "变更确认单",
            ),
            (
                "试运行",
                "试运行报告列明五项一般缺陷，但未记载系统无法使用或核心功能缺失。",
                "试运行报告",
            ),
            ("付款情况", "前两阶段款项已支付，争议尾款占合同总价的百分之三十。", "付款凭证"),
        ),
        analyses=(
            AnalysisFixture(
                "新增需求是否构成工期顺延事由",
                "审查基准需求、书面变更、关键路径影响及双方协商记录。",
                "三份书面确认单能够支持工期顺延，但顺延天数仍应结合关键路径进行量化。",
                "中",
                ("新增接口超出原需求清单。", "采购方项目经理参与确认并持续使用新增功能。"),
                ("采购方可能主张供应方未及时提交正式工期调整申请。",),
                ("各项变更对关键路径的具体影响尚未由项目计划表量化。",),
                ("原始项目计划", "变更工时记录", "版本发布日志"),
                ("制作需求版本与关键路径影响对照表。",),
            ),
            AnalysisFixture(
                "一般缺陷是否足以拒绝整体付款",
                "区分核心功能缺失、一般瑕疵与可修复缺陷，并审查验收条款。",
                "现有试运行记录更接近可修复的一般瑕疵，采购方拒付全部尾款的依据偏弱。",
                "中",
                ("核心模块已经投入试运行。", "缺陷清单未触发合同约定的重大缺陷标准。"),
                ("采购方可能依据验收先决条件主张付款条件尚未成就。",),
                ("需确认双方是否签署阶段性验收或上线确认。",),
                ("上线确认邮件", "缺陷关闭记录", "用户使用日志"),
                ("提出尾款与缺陷修复保证金分离的谈判方案。",),
            ),
        ),
        tags=("合同", "软件", "验收"),
    ),
    ShowcaseCase(
        case_no="LF-2026-103",
        title="海岳建设工程结算与优先受偿权争议",
        claimant="海岳建设有限公司（虚构）",
        respondent="景峰置业有限公司（虚构）",
        case_type="建设工程合同纠纷",
        claim_amount="12,600,000 元",
        procedural_posture="一审举证期限内",
        summary="虚构建设项目已交付使用，双方签署阶段结算单但未完成最终审价。承包方主张工程款、逾期利息及建设工程价款优先受偿权。",
        claims="支付工程款、逾期利息，并确认在法定范围内享有建设工程价款优先受偿权。",
        defenses="部分签证未经授权，工程存在质量缺陷，最终结算条件尚未成就。",
        facts=(
            ("合同关系", "双方签订施工总承包合同并约定按月计量、竣工结算。", "施工合同"),
            ("工程交付", "项目于2025年9月完成竣工验收并于同月交付使用。", "竣工验收记录"),
            ("结算资料", "双方签署十二份月度计量单和一份阶段结算确认书。", "计量与结算资料"),
            (
                "付款催告",
                "承包方在交付后连续三次书面催告，发包方未否认已确认工程量。",
                "催款函与送达记录",
            ),
        ),
        analyses=(
            AnalysisFixture(
                "阶段结算资料能否支持工程款请求",
                "审查计量单签章权限、工程量确认和未决审价范围。",
                "已签署的计量单可作为已确认工程量的重要依据，未决部分仍需鉴定或补充审价。",
                "中",
                (
                    "月度计量单连续且与付款记录能够相互印证。",
                    "阶段结算确认书明确保留的仅是部分变更价款。",
                ),
                ("发包方可能以签署人员无授权及质量扣款为由否认结算效力。",),
                ("签署人员的授权链仍需补充。",),
                ("项目授权文件", "质量整改闭环资料", "未决签证原件"),
                ("区分无争议款与待审价款分别提出请求。",),
            ),
            AnalysisFixture(
                "优先受偿权主张是否仍在法定期间内",
                "审查工程交付、应付款时间、催告及权利行使节点。",
                "按现有时间线，优先受偿权主张尚处于可论证期间，但应尽快通过诉讼请求明确行使。",
                "中",
                ("工程已验收并交付使用。", "承包方已持续催告并在诉讼中明确提出优先受偿请求。"),
                ("相对方可能争议应付款时间及优先权范围。",),
                ("需核验是否存在商品房消费者等顺位在先权利。",),
                ("销售与交付情况", "抵押登记信息", "起诉材料送达日期"),
                ("在诉讼请求中单列优先受偿权范围。",),
            ),
        ),
        tags=("建设工程", "结算", "优先受偿"),
    ),
    ShowcaseCase(
        case_no="LF-2026-104",
        title="清源智能股权回购与资金占用争议",
        claimant="林某（虚构投资人）",
        respondent="清源智能科技有限公司及创始股东（虚构）",
        case_type="公司纠纷",
        claim_amount="5,200,000 元",
        procedural_posture="申请财产保全前",
        summary="虚构投资协议约定目标公司未在期限内完成合格上市时，由创始股东承担回购义务。目标期限届满后，双方就回购条款效力、触发条件和资金占用损失发生争议。",
        claims="支付股权回购价款及资金占用损失。",
        defenses="上市进程受政策变化影响，投资人未配合重组文件签署，且回购安排可能损害公司债权人利益。",
        facts=(
            (
                "协议条款",
                "投资协议明确列明回购义务主体、触发条件、计算公式和履行期限。",
                "投资协议",
            ),
            (
                "触发事实",
                "目标期限届满时公司尚未提交上市申请，董事会已于此前暂停申报准备。",
                "董事会纪要",
            ),
            (
                "催告事实",
                "投资人在触发日后五日发出书面回购通知并取得送达回证。",
                "律师函与送达回证",
            ),
            (
                "资产线索",
                "创始股东持有目标公司及关联企业股权，部分股权尚未设定质押。",
                "企业信息查询",
            ),
        ),
        analyses=(
            AnalysisFixture(
                "回购条款效力及义务主体如何认定",
                "区分创始股东个人义务与目标公司义务，并审查资本维持边界。",
                "对创始股东个人承担的回购义务，现有协议文本具有较强约束力；涉及公司承担责任的部分需结合资本维持规则审查。",
                "中",
                ("义务主体和触发条件表述明确。", "创始股东以个人身份签署并单独承诺履行。"),
                ("相对方可能主张回购安排实质由公司承担并损害债权人利益。",),
                ("目标公司可分配利润与减资程序情况尚待核验。",),
                ("审计报告", "股东会文件", "债权人保护程序资料"),
                ("优先向创始股东个人主张合同责任。",),
            ),
            AnalysisFixture(
                "资金占用损失的起算点和计算标准",
                "审查回购通知、履行期限和逾期损失约定。",
                "损失原则上可从约定履行期限届满次日起计算，过高部分存在调整可能。",
                "中",
                ("回购通知已按协议约定方式送达。", "协议明确约定收到通知后的履行期间。"),
                ("相对方可能申请调减明显高于实际融资成本的损失标准。",),
                ("需核对实际资金成本及可替代收益。",),
                ("资金来源凭证", "同期融资成本材料"),
                ("分别测算合同标准与审慎调整标准。",),
            ),
        ),
        tags=("公司", "投资", "回购"),
    ),
    ShowcaseCase(
        case_no="LF-2026-105",
        title="云岚文化商标与不正当竞争争议",
        claimant="云岚文化传播有限公司（虚构）",
        respondent="云澜生活方式有限公司（虚构）",
        case_type="知识产权",
        claim_amount="800,000 元",
        procedural_posture="公证取证完成，拟提起诉讼",
        summary="虚构权利人在相近服务上持续使用注册商标和特定门店装潢。被诉方使用近似中文标识及相似视觉元素，并通过线上平台经营同类业务。",
        claims="停止侵权、消除影响并赔偿经济损失及合理开支。",
        defenses="被诉标识来源于企业字号，整体视觉存在差异，相关公众不会产生混淆。",
        facts=(
            (
                "权利基础",
                "委托方注册商标核定使用于零售与推广服务，当前处于有效期内。",
                "商标注册证",
            ),
            (
                "持续使用",
                "连续三年的合同、发票、门店照片及广告材料反映稳定商业使用。",
                "品牌使用证据册",
            ),
            ("被诉行为", "公证购买页面显示近似标识用于同类门店、商品包装和线上销售。", "公证书"),
            ("损失线索", "平台销量、门店数量与推广范围可用于估算侵权规模。", "平台数据与门店清单"),
        ),
        analyses=(
            AnalysisFixture(
                "近似标识是否足以造成来源混淆",
                "综合比较标识近似度、服务关联度、显著性、使用强度和实际混淆线索。",
                "在相同或高度关联服务上使用近似核心文字，存在较高的混淆可能性。",
                "中",
                ("双方标识的核心识别文字在读音和字形上接近。", "经营场景与目标消费群体高度重合。"),
                ("相对方可能主张整体视觉差异及字号正当使用。",),
                ("尚缺少消费者实际误认记录。",),
                ("客户咨询记录", "平台搜索联想结果", "品牌知名度材料"),
                ("补充收集实际混淆和品牌影响力证据。",),
            ),
            AnalysisFixture(
                "赔偿数额及合理开支如何证明",
                "审查权利人损失、侵权获利、许可费参照及维权合理开支。",
                "现有数据可支持以侵权规模和合理开支为基础提出赔偿，但金额仍受销量真实性与利润率证据影响。",
                "中",
                (
                    "平台销量和门店范围可以反映持续侵权规模。",
                    "公证、律师及调查费用均有合同和票据。",
                ),
                ("相对方可能主张销量包含其他品牌商品且利润率较低。",),
                ("真实销售额和毛利率需通过平台披露或法院调查取得。",),
                ("平台后台数据", "财务账册调查申请", "合理开支票据"),
                ("申请平台披露交易数据并准备法定赔偿备选方案。",),
            ),
        ),
        tags=("知识产权", "商标", "不正当竞争"),
    ),
)


def _ai_showcase_case(
    *,
    case_no: str,
    title: str,
    claimant: str,
    respondent: str,
    case_type: str,
    procedural_posture: str,
    summary: str,
    claims: str,
    defenses: str,
    issue: str,
    conclusion: str,
    facts: tuple[tuple[str, str, str], ...],
    tags: tuple[str, ...],
) -> ShowcaseCase:
    return ShowcaseCase(
        case_no=case_no,
        title=title,
        claimant=claimant,
        respondent=respondent,
        case_type=case_type,
        claim_amount="待结合传播规模、许可市场与合理开支核定",
        procedural_posture=procedural_posture,
        summary=summary,
        claims=claims,
        defenses=defenses,
        facts=facts,
        analyses=(
            AnalysisFixture(
                issue,
                "审查权利基础、内容来源、模型或传播链、技术比对结果、主观过错与损害范围。",
                conclusion,
                "中",
                (
                    "现有技术报告能够固定内容对应关系、编辑方式和传播节点。",
                    "权利基础、授权范围与平台处置记录已形成初步证据链。",
                ),
                ("相对方可能对技术方法、相似性阈值、合理使用或平台中立地位提出抗辩。",),
                ("最终责任仍取决于原始文件、授权合同、完整传播数据和司法鉴定意见。",),
                (
                    "原始母版及完整性哈希",
                    "模型或编辑过程记录",
                    "平台传播与获利数据",
                ),
                (
                    "申请平台保全上传、推荐、播放与收益记录。",
                    "委托独立机构复核画面、声音或文本技术特征。",
                ),
            ),
        ),
        tags=tags,
    )


AI_SHOWCASE_CASES: tuple[ShowcaseCase, ...] = (
    _ai_showcase_case(
        case_no="LF-2026-201",
        title="AI 换脸短剧肖像及表演权益争议",
        claimant="演员顾某",
        respondent="霁月短剧制作有限公司",
        case_type="AI肖像人格权",
        procedural_posture="诉前证据保全完成",
        summary="短剧制作方将演员公开视频中的面部特征合成至商业短剧角色。权利人否认参演或授权，平台已下架部分剧集。",
        claims="停止使用合成肖像、消除影响、赔礼道歉并赔偿人格利益及商业许可损失。",
        defenses="制作方主张角色由模型随机生成，外观差异足以排除公众识别。",
        issue="合成人脸是否达到特定自然人的可识别性并构成未经许可的商业利用",
        conclusion="如跨帧身份特征、公众评论和制作素材能够共同指向权利人，可识别性与商业使用事实具有较强证明力。",
        facts=(
            (
                "权利基础",
                "顾某长期从事影视表演，其面部形象具有稳定公众识别度。",
                "公开作品与职业资料",
            ),
            (
                "合成内容",
                "涉案短剧共二十四集，主要角色在多个正面镜头中与顾某面部特征高度对应。",
                "剧集母版与换脸技术报告",
            ),
            (
                "传播范围",
                "剧集在三个平台累计播放超过二百万次，并用于会员付费引流。",
                "平台页面与公证记录",
            ),
        ),
        tags=("AI换脸", "短剧", "肖像权", "可识别性"),
    ),
    _ai_showcase_case(
        case_no="LF-2026-202",
        title="AI 仿声带货人格权及虚假宣传争议",
        claimant="教育专家李某",
        respondent="启航文化传媒有限公司",
        case_type="AI声音人格权",
        procedural_posture="一审举证期限内",
        summary="传媒公司截取权利人公开演讲训练合成声音，并配合其肖像制作图书带货视频，消费者误认为权利人参与推荐。",
        claims="停止仿声传播、公开澄清、赔偿声音人格利益损失及合理维权支出。",
        defenses="被告主张合成声音仅属同类音色，不足以识别特定自然人，且视频由外包主播制作。",
        issue="同音色不同文案的合成声音是否足以识别权利人以及委托方是否尽到审核义务",
        conclusion="声纹、语调、停连和公众关联认知可共同证明可识别性；委托推广关系不能当然切断审核责任。",
        facts=(
            (
                "声音来源",
                "训练样本取自李某公开授课视频，未取得声音建模与商业推广授权。",
                "原始授课视频与取证记录",
            ),
            (
                "技术比对",
                "待核声音与基准声在音色嵌入和共振峰轨迹上高度接近，但文案从未由李某录制。",
                "双音轨声纹报告",
            ),
            ("商业使用", "视频直接关联图书购买链接并使用推荐性表述。", "带货页面公证书"),
        ),
        tags=("AI仿声", "声音权", "带货", "声纹"),
    ),
    _ai_showcase_case(
        case_no="LF-2026-203",
        title="AI 微短剧批量盗录及镜像混剪传播争议",
        claimant="云帧影业有限公司",
        respondent="速看数字内容工作室",
        case_type="AI短剧著作权",
        procedural_posture="刑民交叉审查阶段",
        summary="内容工作室批量录屏权利人 AI 微短剧，去除片头后进行竖屏裁切、镜像、变速和字幕替换，并低价销售网盘合集。",
        claims="停止复制传播、披露销售数据、赔偿经济损失并移送涉嫌犯罪线索。",
        defenses="工作室主张短剧主要由 AI 生成，不构成作品；涉案文件均来自用户上传。",
        issue="包含人类编剧、分镜、剪辑与模型控制投入的 AI 短剧能否获得保护以及批量传播如何定责",
        conclusion="应逐项固定人类创作贡献与成片表达；感知哈希、时序对齐和传播链记录可支持同源性与规模认定。",
        facts=(
            ("作品形成", "权利人保留剧本、分镜、提示迭代、配音和剪辑工程文件。", "制作工程归档"),
            (
                "同源比对",
                "盗录版与母版存在连续高相似片段，镜像后关键帧结构和音轨指纹仍可对齐。",
                "视频技术核验报告",
            ),
            ("传播获利", "被诉方通过二手交易平台销售一千七百余部短剧合集。", "交易记录与网盘目录"),
        ),
        tags=("AI短剧", "盗录", "镜像混剪", "信息网络传播权"),
    ),
    _ai_showcase_case(
        case_no="LF-2026-204",
        title="生成音乐训练及旋律变奏著作权争议",
        claimant="澄音音乐版权有限公司",
        respondent="旋律智能科技有限公司",
        case_type="生成音乐著作权",
        procedural_posture="诉前技术鉴定阶段",
        summary="音乐生成平台被指使用受保护录音训练模型，并输出保留核心旋律但更换和声、速度与配器的多个版本。",
        claims="停止训练与生成传播、披露训练来源、赔偿作品许可及录音制品损失。",
        defenses="平台主张训练具有转换性，输出仅包含通用音乐风格和短小动机。",
        issue="AI 改谱、变奏和和声重配是否保留作品具有独创性的旋律表达",
        conclusion="不能仅以整体听感判断，应分别比较旋律轮廓、音高序列、节奏骨架、和声功能与可保护表达。",
        facts=(
            (
                "权利作品",
                "涉案歌曲的词曲与录音权属链完整，并存在稳定商业许可记录。",
                "版权登记与授权合同",
            ),
            (
                "输出样本",
                "多次生成结果在移调和变速后仍保留十二个核心音符及主要节奏骨架。",
                "旋律指纹与乐谱对照",
            ),
            (
                "训练线索",
                "平台输出可稳定复现特定旋律片段，训练数据来源尚待披露。",
                "重复生成实验记录",
            ),
        ),
        tags=("生成音乐", "AI改谱", "旋律指纹", "训练数据"),
    ),
    _ai_showcase_case(
        case_no="LF-2026-205",
        title="AI 新闻抓取与语义洗稿不正当竞争争议",
        claimant="经纬新闻中心",
        respondent="极讯智能搜索有限公司",
        case_type="新闻内容版权",
        procedural_posture="平台数据披露申请阶段",
        summary="AI 搜索产品持续抓取权利人付费新闻，采用同义改写和结构压缩生成答案，用户无需访问原始页面即可获取核心内容。",
        claims="停止抓取与替代性展示、恢复来源标识、赔偿许可市场损失。",
        defenses="被告主张仅展示事实摘要并提供来源链接，不复制受保护表达。",
        issue="低字面相似但高语义与结构重合的生成摘要是否形成实质替代",
        conclusion="应区分事实与表达，综合比较命题选择、论证顺序、独家材料、引证去除和对访问市场的替代效果。",
        facts=(
            (
                "抓取范围",
                "机器人在短时间内访问数千篇付费文章并绕过常规用户浏览路径。",
                "服务器访问日志",
            ),
            (
                "内容比对",
                "待核答案字面相似度较低，但命题顺序、独家事实组合与论证结构高度一致。",
                "文本语义比对报告",
            ),
            (
                "市场影响",
                "AI 答案完整覆盖核心内容，原文点击率在相关查询中明显下降。",
                "流量与订阅数据",
            ),
        ),
        tags=("新闻抓取", "AI洗稿", "语义相似", "市场替代"),
    ),
    _ai_showcase_case(
        case_no="LF-2026-206",
        title="网络小说 AI 换皮及章节扩写著作权争议",
        claimant="作家林晚",
        respondent="星火阅读科技有限公司",
        case_type="网络文学著作权",
        procedural_posture="诉前比对与证据固定阶段",
        summary="阅读平台被指将热门小说压缩为剧情节点，再通过模型替换人物、地点和职业并扩写成新书，核心情节链与反转结构保持一致。",
        claims="下架换皮小说、披露生成记录、赔偿复制改编及平台分成损失。",
        defenses="平台主张人物、文字和题材均不同，相似内容属于不受保护的思想与通用桥段。",
        issue="人物名称和文字均改变时，情节结构、人物关系与关键反转是否构成受保护表达",
        conclusion="应排除通用题材后，比较具体事件排列、角色功能关系、悬念设置、因果链和独特反转组合。",
        facts=(
            ("原作表达", "原作保留连续章节草稿、发布时间和编辑沟通记录。", "创作底稿与平台存证"),
            (
                "换皮模式",
                "待核小说系统替换人名、地点和道具，但四组核心事件顺序与人物功能逐项对应。",
                "章节结构比对表",
            ),
            (
                "生成线索",
                "被诉方后台记录显示先提取原文章节摘要，再批量调用模型扩写。",
                "平台操作日志",
            ),
        ),
        tags=("网络小说", "番茄式洗稿", "情节结构", "AI扩写"),
    ),
    _ai_showcase_case(
        case_no="LF-2026-207",
        title="大模型训练数据来源及输出复现争议",
        claimant="知衡出版集团",
        respondent="启元大模型科技有限公司",
        case_type="训练数据版权",
        procedural_posture="证据开示与数据来源审计阶段",
        summary="出版集团主张其专业图书被从非授权影子库获取并用于模型训练，部分提示可复现长段落及章节结构。",
        claims="披露训练语料来源、停止使用非授权副本、赔偿复制及许可市场损失。",
        defenses="模型方主张训练属于转换性使用，模型不存储作品，输出复现由用户提示诱导。",
        issue="训练用途、资料取得方式、模型记忆与具体输出应如何分层评价",
        conclusion="需分别审查来源副本合法性、训练中间复制、模型可复现性和输出责任，不能以单一合理使用结论覆盖全部行为。",
        facts=(
            (
                "来源线索",
                "训练目录文件名、哈希和影子库版本与权利人电子书高度对应。",
                "数据集清单与哈希对照",
            ),
            (
                "复现实验",
                "离线环境下特定提示可稳定输出多个近似段落和章节标题。",
                "可重复提示与输出记录",
            ),
            ("许可市场", "权利人已向其他模型企业提供专业语料训练许可。", "训练许可合同"),
        ),
        tags=("训练数据", "影子库", "模型记忆", "输出复现"),
    ),
)


SHOWCASE_CASES = (*SHOWCASE_CASES, *AI_SHOWCASE_CASES)


def require_safe_environment(environment: dict[str, str] | None = None) -> None:
    values = environment if environment is not None else os.environ
    runtime = values.get("LEXFLOW_ENV", "development").strip().lower()
    if runtime in {"production", "prod"}:
        raise ShowcaseSeedError("内置案例集不得写入生产环境。")
    database_url = values.get("DATABASE_URL", "").strip()
    if not database_url:
        raise ShowcaseSeedError("DATABASE_URL is required")


@contextmanager
def allow_explicit_fake_case_sources():
    previous = os.environ.get("CASE_RETRIEVAL_ALLOW_FAKE")
    os.environ["CASE_RETRIEVAL_ALLOW_FAKE"] = "true"
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("CASE_RETRIEVAL_ALLOW_FAKE", None)
        else:
            os.environ["CASE_RETRIEVAL_ALLOW_FAKE"] = previous


class ShowcaseLegalResearchProvider(LegalResearchClient):
    provider_name = FakeLegalResearchProvider.provider_name

    def search_laws(self, request: LegalSearchRequest) -> list[ProviderSource]:
        seed = hashlib.sha256(
            to_json(
                {
                    "case_type": request.case_type,
                    "issue_title": request.issue_title,
                    "terms": request.confirmed_terms,
                    "document_types": request.document_types,
                }
            ).encode("utf-8")
        ).hexdigest()[:16]
        document_type = request.document_types[0]
        terms = "、".join(request.confirmed_terms[:4]) or request.issue_title
        return [
            ProviderSource(
                provider="FAKE_MCP",
                provider_record_id=f"roadshow-law-{seed}",
                title=f"争点研究指引：{request.issue_title}",
                document_type=document_type,
                issuing_authority="LexFlow 法律研究资料库",
                jurisdiction=request.jurisdiction,
                article_number="审查要点一",
                article_text=(
                    f"本研究要点用于组织法律检索与律师复核，不替代现行法律规范原文。"
                    f"对于“{request.issue_title}”，应围绕{terms}核验构成要件、证明责任、抗辩和救济范围。"
                ),
                provider_summary="研究资料已绑定当前争点和检索条件，正式引用前应核验现行规范原文。",
                promulgation_date="2025-01-01",
                effective_date="2025-02-01",
                expiry_date=None,
                status="effective",
                version_label="2025 审查版",
                source_url=f"https://example.invalid/lexflow-roadshow/law/{seed}",
                raw_response_reference=f"showcase:{seed}",
                content_kind="ARTICLE_TEXT",
            )
        ]

    def get_law_article(
        self,
        provider_record_id: str,
        *,
        current_source: ProviderSource | None = None,
        timeout_seconds: float = 10.0,
    ) -> ProviderSource:
        del provider_record_id, timeout_seconds
        if current_source is None:
            raise ShowcaseSeedError("showcase source is required")
        return current_source

    def get_law_version_status(
        self,
        provider_record_id: str,
        *,
        current_source: ProviderSource | None = None,
        timeout_seconds: float = 10.0,
    ) -> ProviderSource:
        return self.get_law_article(
            provider_record_id,
            current_source=current_source,
            timeout_seconds=timeout_seconds,
        )


class ShowcaseCaseRetrievalProvider(FakeCaseRetrievalProvider):
    provider_name = FakeCaseRetrievalProvider.provider_name

    def search_cases(self, request: CaseSearchRequest) -> list[ProviderCaseRecord]:
        seed = hashlib.sha256(
            to_json(
                {
                    "case_type": request.case_type,
                    "cause": request.cause_of_action,
                    "terms": request.confirmed_terms,
                }
            ).encode("utf-8")
        ).hexdigest()[:10]
        cause = request.cause_of_action or request.case_type or "民事争议"
        issue = "、".join(request.confirmed_terms[:3]) or cause
        return [
            ProviderCaseRecord(
                provider="FAKE_CASE_PROVIDER",
                provider_record_id=f"roadshow-case-{seed}-a",
                case_name=f"远川公司诉华宁公司{cause}案",
                case_number=f"（2025）参研民终{seed[:4]}号",
                court_name="华东地区中级人民法院案例库",
                court_level="中级人民法院",
                jurisdiction=request.jurisdiction or "CN_MAINLAND",
                document_type="民事判决书",
                cause_of_action=cause,
                procedure="二审",
                judgment_date="2025-06-18",
                outcome="在已查明事实范围内部分支持请求",
                facts_summary=f"案例资料围绕{issue}审查合同或权利义务履行情况。",
                issue=f"如何结合证据判断{issue}。",
                reasoning_excerpt="裁判要旨综合审查书面合同、履行记录和双方抗辩，仅对证据达到证明标准的请求予以支持。",
                source_url=f"https://example.invalid/lexflow-roadshow/case/{seed}/a",
            ),
            ProviderCaseRecord(
                provider="FAKE_CASE_PROVIDER",
                provider_record_id=f"roadshow-case-{seed}-b",
                case_name=f"启衡公司诉明卓公司{cause}案",
                case_number=f"（2024）参研民初{seed[4:8]}号",
                court_name="华南地区基层人民法院案例库",
                court_level="基层人民法院",
                jurisdiction=request.jurisdiction or "CN_MAINLAND",
                document_type="民事判决书",
                cause_of_action=cause,
                procedure="一审",
                judgment_date="2024-11-02",
                outcome="因关键事实或证据差异未全部支持请求",
                facts_summary=f"案例资料同样涉及{issue}，但关键履行证据存在缺口。",
                issue=f"{issue}的证明责任和证据充分性。",
                reasoning_excerpt="裁判要旨认为部分核心事实缺乏原始证据，故对相应请求不予支持，并提示应区别适用。",
                source_url=f"https://example.invalid/lexflow-roadshow/case/{seed}/b",
            ),
        ][: request.max_results]


def _comparison_payload(context: list[dict], fixture: ShowcaseCase) -> dict:
    items = []
    for entry in context:
        source = entry["source"]
        items.append(
            {
                "citation_id": entry["citation_id"],
                "source_record_id": entry["source_record_id"],
                "issue_id": entry["issue_id"],
                "case_name": source.get("case_name"),
                "case_number": source.get("case_number"),
                "court": source.get("court_name"),
                "judgment_date": source.get("judgment_date"),
                "similarity": {
                    "similar_facts": ["均围绕当前争点审查核心履行事实和证据链。"],
                    "similar_issues": ["均涉及请求基础、抗辩成立与证明责任。"],
                    "similar_legal_relationships": [fixture.case_type],
                    "key_fact_differences": ["参考案例的证据完整度和履行节点与本案不同。"],
                    "procedural_differences": ["参考案例已进入裁判阶段，本案程序阶段不同。"],
                    "legal_application_differences": ["仍需以本案已确认事实和正式法规来源为准。"],
                },
                "difference": {
                    "similar_facts": [],
                    "similar_issues": [],
                    "similar_legal_relationships": [],
                    "key_fact_differences": ["关键证据的形成时间、原始载体和证明强度不同。"],
                    "procedural_differences": ["审级、举证期限和救济路径不同。"],
                    "legal_application_differences": ["裁判要旨不能替代本案律师对适用规则的判断。"],
                },
                "legal_value": (
                    entry["legal_treatment"]
                    if entry["legal_treatment"]
                    in {"supporting", "adverse", "distinguished", "neutral"}
                    else "neutral"
                ),
                "risk": {
                    "usage_risks": ["来源为内置类案资料，正式引用前必须回查裁判文书原文。"],
                    "applicability_limits": ["仅用于类案因素比较、版本追踪和人工采用复核。"],
                },
            }
        )
    return {
        "items": items,
        "disclaimer": DISCLAIMER,
        "_llm": {"provider": "FAKE_CASE_AI", "execution_mode": "deterministic"},
    }


def _create_case(db: Session, fixture: ShowcaseCase) -> models.Case:
    material_text = "\n".join(
        [
            fixture.summary,
            f"诉讼请求：{fixture.claims}",
            f"主要抗辩：{fixture.defenses}",
            *(fact[1] for fact in fixture.facts),
        ]
    )
    digest = hashlib.sha256(material_text.encode("utf-8")).hexdigest()
    case = models.Case(
        title=fixture.title,
        claimant=fixture.claimant,
        employer=fixture.respondent,
        status="completed",
        summary=fixture.summary,
        raw_facts=material_text,
        claims=fixture.claims,
        defenses=fixture.defenses,
        procedural_posture=fixture.procedural_posture,
        claim_amount=fixture.claim_amount,
        case_no=fixture.case_no,
        case_type=fixture.case_type,
        stage="意见书已发布",
        handler="专业服务一组",
        next_follow_up_at="2026-09-01",
        next_action="查看正式意见书、类案比较和完整审计链。",
        workflow_mode="ai_case",
        material_version=1,
        material_digest=digest,
        fact_version=1,
        issue_version=1,
    )
    db.add(case)
    db.flush()

    document = models.Document(
        case_id=case.id,
        filename=f"{fixture.case_no}-已脱敏案情.txt",
        original_filename=f"{fixture.case_no}-已脱敏案情.txt",
        file_type="txt",
        mime_type="text/plain",
        file_size=len(material_text.encode("utf-8")),
        checksum=digest,
        storage_provider="inline_text",
        raw_text=material_text,
        processing_status="ready",
        parsed_json=to_json({"synthetic": True, "showcase": True}),
    )
    db.add(document)
    db.flush()
    db.add(
        models.RedactionRecord(
            case_id=case.id,
            document_id=document.id,
            source_checksum=digest,
            version=1,
            status="confirmed",
            redacted_text=material_text,
            analysis_mode="redacted",
            detection_mode="REGEX_ONLY",
            policy="BALANCED",
            source_material_version=1,
            confirmed_at=utc_now(),
        )
    )

    facts: list[models.CaseFact] = []
    for category, text, source in fixture.facts:
        fact = models.CaseFact(
            case_id=case.id,
            category=category,
            ai_fact=text,
            human_fact=text,
            source_document=source,
            status="已确认",
            confidence="高",
            material_version=1,
            fact_version=1,
        )
        db.add(fact)
        facts.append(fact)
    db.flush()

    issues: list[models.CaseIssue] = []
    fact_ids = [str(item.id) for item in facts]
    for index, analysis in enumerate(fixture.analyses):
        issue = models.CaseIssue(
            case_id=case.id,
            title=analysis.title,
            description=analysis.description,
            analysis_hint="围绕请求权基础、构成要件、举证责任、抗辩和救济范围进行双向论证。",
            source="律师预置",
            status="人工确认",
            importance="高" if index == 0 else "中",
            issue_type="请求权基础与抗辩",
            elements_json=to_json(["权利基础", "构成要件", "抗辩", "损失或救济"]),
            burden_of_proof_json=to_json(["主张方证明请求基础事实", "抗辩方证明免责或减责事实"]),
            related_facts=to_json([item.human_fact for item in facts]),
            related_fact_ids=to_json(fact_ids),
            fact_version=1,
            issue_version=1,
        )
        db.add(issue)
        issues.append(issue)
    db.flush()

    fact_unit = models.WorkUnit(
        case_id=case.id,
        code="fact_extraction",
        title="事实提取",
        description="案件事实已经律师确认并形成正式版本。",
        sequence=1,
        status="已完成",
        version=1,
    )
    issue_unit = models.WorkUnit(
        case_id=case.id,
        code="issue_identification",
        title="争点识别",
        description="案件争点已经律师确认并形成正式版本。",
        sequence=2,
        status="已完成",
        version=1,
    )
    db.add_all([fact_unit, issue_unit])
    db.add_all(
        [
            models.WorkflowEvent(
                case_id=case.id,
                event_type=FACT_VERSION_PUBLISHED_EVENT,
                message="案件事实版本已发布为 V1",
                payload_json=to_json(
                    {
                        "old_version": 0,
                        "new_version": 1,
                        "material_version": 1,
                        "fact_ids": [item.id for item in facts],
                        "reason": "承办律师已核验并确认当前事实。",
                        "source": "showcase_seed",
                        "operation_id": f"{fixture.case_no}:facts:publish",
                    }
                ),
            ),
            models.WorkflowEvent(
                case_id=case.id,
                event_type=ISSUE_VERSION_PUBLISHED_EVENT,
                message="案件争点版本已发布为 V1",
                payload_json=to_json(
                    {
                        "old_version": 0,
                        "new_version": 1,
                        "fact_version": 1,
                        "issue_ids": [item.id for item in issues],
                        "reason": "承办律师已核验并确认当前争点。",
                        "source": "showcase_seed",
                        "operation_id": f"{fixture.case_no}:issues:publish",
                    }
                ),
            ),
        ]
    )
    db.add_all(
        [
            models.Evidence(
                case_id=case.id,
                name="核心合同、通知及附件",
                category="书证",
                fact_to_prove="证明法律关系、主要义务、履行节点及责任约定。",
                source_document=document.original_filename,
                strength="strong",
                notes="已完成目录、页码和关键条款核对。",
            ),
            models.Evidence(
                case_id=case.id,
                name="往来沟通与履行记录",
                category="电子数据",
                fact_to_prove="证明履行过程、通知、异议和争议形成时间。",
                source_document=document.original_filename,
                strength="medium",
                notes="已标记原始载体和完整上下文核验要求。",
            ),
            models.Evidence(
                case_id=case.id,
                name="金额、损失与救济计算表",
                category="计算资料",
                fact_to_prove="证明请求金额、计算口径、损失范围及合理开支。",
                source_document=document.original_filename,
                strength="strong",
                notes="已与请求项目、计算口径和证据来源逐项对应。",
            ),
            models.CaseTodo(
                case_id=case.id,
                title="完成正式法律意见书复核",
                due_date="2026-08-28",
                priority="高",
                completed=True,
            ),
            models.CaseTodo(
                case_id=case.id,
                title="归档类案与法规来源核验记录",
                due_date="2026-08-29",
                priority="普通",
                completed=True,
            ),
            models.CaseWorkRecord(
                case_id=case.id,
                content="已完成材料脱敏、事实确认、争点发布、法规研究、类案比较、逐项分析及意见书发布。",
            ),
            models.CaseFollowUp(
                case_id=case.id,
                progress="案件已形成完整正式版本链。",
                next_action=case.next_action,
                follow_up_at=case.next_follow_up_at,
                stage=case.stage,
            ),
        ]
    )
    db.flush()
    return case


def _publish_research(
    db: Session, case: models.Case, operation_prefix: str
) -> models.LegalResearchRun:
    service = LegalResearchService(db, client=ShowcaseLegalResearchProvider())
    run = service.generate_queries(
        case,
        effective_at=None,
        reason="围绕正式争点生成完整法规研究。",
        operation_id=f"{operation_prefix}:research:generate",
    )
    for plan in sorted(run.support_plans, key=lambda item: item.id):
        service.review_support_plan(
            case,
            plan.id,
            support_requirement=None,
            reason=None,
            slots=None,
            review_reason="承办律师确认法律支撑计划。",
            reviewer="专业服务一组",
            operation_id=f"{operation_prefix}:research:plan:{plan.id}",
        )
    queries = sorted(service._latest_queries(run.id).values(), key=lambda item: item.id)
    for query in queries:
        service.confirm_query(
            case,
            query.id,
            reason="承办律师确认检索条件。",
            operation_id=f"{operation_prefix}:research:confirm:{query.id}",
        )
        service.run_query(
            case,
            query.id,
            operation_id=f"{operation_prefix}:research:run:{query.id}",
        )
        valid = [
            item
            for item in sorted(query.citations, key=lambda item: item.id)
            if item.source.validation_status != "INVALID"
        ]
        if not valid:
            raise ShowcaseSeedError(f"{case.case_no} 研究资料未通过校验")
        for citation in query.citations:
            service.select_citation(
                case,
                citation.id,
                selection_status="adopted" if citation.id == valid[0].id else "rejected",
                reason="承办律师采用最相关的研究资料。",
                selected_excerpt=None,
                acknowledge_warning=citation.source.validation_status != "VALID",
                operation_id=f"{operation_prefix}:research:citation:{citation.id}",
            )
    published, _ = service.publish_run(
        case,
        run.id,
        reason="承办律师发布法规研究正式版本。",
        operation_id=f"{operation_prefix}:research:publish",
    )
    return published


def _publish_case_retrieval(
    db: Session,
    case: models.Case,
    fixture: ShowcaseCase,
    operation_prefix: str,
) -> models.CaseRetrievalRun:
    service = CaseRetrievalService(db, client=ShowcaseCaseRetrievalProvider())
    run = service.generate_queries(
        case,
        reason="围绕正式争点生成完整类案检索。",
        operation_id=f"{operation_prefix}:retrieval:generate",
        max_results=2,
    )
    for query in sorted(run.queries, key=lambda item: item.id):
        service.confirm_query(
            case,
            query.id,
            reason="承办律师确认类案检索条件。",
            operation_id=f"{operation_prefix}:retrieval:confirm:{query.id}",
        )
        service.run_query(
            case,
            query.id,
            operation_id=f"{operation_prefix}:retrieval:run:{query.id}",
        )
        service.rank_query_cases(
            case,
            query.id,
            operation_id=f"{operation_prefix}:retrieval:rank:{query.id}",
        )
        citations = sorted(
            query.citations, key=lambda item: (item.provider_rank or 10_000, item.id)
        )
        for index, citation in enumerate(citations):
            service.decide_citation(
                case,
                citation.id,
                selection_status="adopted" if index == 0 else "rejected",
                legal_treatment="supporting" if index == 0 else "distinguished",
                reason="承办律师按因素比较结果作出采用决定。",
                similarity_notes="请求基础、履行事实和证据类型具有可比较性。",
                difference_notes="证据完整度、程序阶段和具体履行节点不同。",
                applicability_limits="内置类案资料仅用于因素比较，正式引用前必须回查裁判文书原文。",
                operation_id=f"{operation_prefix}:retrieval:citation:{citation.id}",
            )
    published, _ = service.publish_run(
        case,
        run.id,
        reason="承办律师发布类案研究正式版本。",
        operation_id=f"{operation_prefix}:retrieval:publish",
    )
    comparison = CaseComparisonService(
        db,
        ai_generator=lambda context: _comparison_payload(context, fixture),
    ).generate_comparison(
        case,
        reason="基于已采用案例形成可审查类案比较矩阵。",
        operation_id=f"{operation_prefix}:comparison:generate",
    )
    comparison.review_status = "已接受"
    return published


def _publish_analysis_and_report(
    db: Session,
    case: models.Case,
    fixture: ShowcaseCase,
    operation_prefix: str,
) -> None:
    research = LegalResearchService(db)
    redacted_input = confirmed_redacted_material(db, case)
    units = sync_analysis_units(db, case)
    fixtures = {item.title: item for item in fixture.analyses}
    outputs: list[models.AIOutput] = []
    for unit in units:
        issue = db.get(models.CaseIssue, unit.parent_issue_id)
        if issue is None:
            raise ShowcaseSeedError(f"{case.case_no} 分析任务缺少争点")
        analysis = fixtures[issue.title]
        run, citations = research.analysis_context(case, issue.id)
        structured = {
            "core_conclusion": analysis.conclusion,
            "risk_level": analysis.risk_level,
            "main_reasons": list(analysis.reasons),
            "legal_directions": [
                f"{item.title}{' ' + item.article_number if item.article_number else ''}"
                for item in citations
            ],
            "counter_arguments": list(analysis.counter_arguments),
            "uncertainties": list(analysis.uncertainties),
            "evidence_needs": list(analysis.evidence_needs),
            "next_actions": list(analysis.next_actions),
            "confidence": "高" if analysis.risk_level == "低" else "中",
            "_llm": {
                "provider": "LEXFLOW_CURATED",
                "model": "curated-reference-v1",
                "execution_mode": "deterministic",
                "provider_mode": "CURATED_REFERENCE",
            },
        }
        snapshot = {
            "fact_version": case.fact_version,
            "issue_version": case.issue_version,
            "facts": [serialize_fact(item) for item in case.facts],
            "issue": serialize_issue(issue),
            "issue_id": issue.id,
            "redaction_versions": redacted_input.references,
            "provider_mode": "CURATED_REFERENCE",
            "provider": "LEXFLOW_CURATED",
            "legal_research_run_id": run.id,
            "legal_research_published_version": run.published_version,
            "legal_research_digest": run.query_set_digest,
            "query_ids": sorted({item.query_id for item in citations}),
            "citation_ids": sorted(item.citation_id for item in citations),
            "source_record_ids": sorted(item.source_record_id for item in citations),
            "source_content_hashes": {
                str(item.source_record_id): item.content_hash for item in citations
            },
            "validation_statuses": {
                str(item.source_record_id): item.validation_status for item in citations
            },
        }
        snapshot["input_hash"] = hashlib.sha256(to_json(snapshot).encode("utf-8")).hexdigest()
        output = models.AIOutput(
            case_id=case.id,
            work_unit_id=unit.id,
            output_type="legal_analysis",
            title=f"法律分析：{issue.title}",
            content=render_analysis(structured),
            meta_json=to_json(
                {
                    "structured": structured,
                    "llm": structured["_llm"],
                    "legal_citations": [item.model_dump(mode="json") for item in citations],
                }
            ),
            review_status="已接受",
            version=1,
            material_version=case.material_version,
            fact_version=case.fact_version,
            issue_version=case.issue_version,
            input_snapshot_json=to_json(snapshot),
        )
        db.add(output)
        db.flush()
        unit.ai_output_id = output.id
        unit.status = "已批准"
        unit.output_json = to_json({"output_id": output.id, "structured": structured})
        issue.status = "已完成"
        db.add(
            models.DecisionTrace(
                case_id=case.id,
                work_unit_id=unit.id,
                ai_output_id=output.id,
                ai_suggestion=output.content,
                human_revision=output.content,
                revision_reason="承办律师已复核并接受当前分析。",
                tags="AI复核,接受",
                action="接受",
                object_type="AI输出",
                object_id=output.id,
            )
        )
        outputs.append(output)

    publication = publish_analysis_version(
        db,
        case.id,
        analysis_ids=[item.id for item in outputs],
        reason="发布经律师复核的分析集合。",
        source="showcase_seed",
        operation_id=f"{operation_prefix}:analysis:publish",
    )
    report = generate_legal_report(db, case)
    report.review_status = "已接受"
    db.add(
        models.DecisionTrace(
            case_id=case.id,
            work_unit_id=report.work_unit_id,
            ai_output_id=report.id,
            ai_suggestion=report.content,
            human_revision=report.content,
            revision_reason="承办律师已完成意见书复核。",
            tags="意见书,发布",
            action="接受",
            object_type="AI输出",
            object_id=report.id,
        )
    )
    publish_report_version(
        db,
        case.id,
        report_id=report.id,
        reason="承办律师发布正式法律意见书。",
        source="showcase_seed",
        operation_id=f"{operation_prefix}:report:publish",
    )
    memory_title = f"{fixture.case_type}案件审查方法"
    if (
        not db.query(models.LegalMemory)
        .filter(
            models.LegalMemory.title == memory_title,
            models.LegalMemory.category == "办案方法",
        )
        .first()
    ):
        db.add(
            models.LegalMemory(
                title=memory_title,
                scenario=fixture.summary,
                legal_issue=fixture.analyses[0].title,
                rule_summary=fixture.analyses[0].conclusion,
                decision_pattern="先固定正式事实与争点，再核验法规来源、比较类案差异并形成双向分析。",
                tags=join_tags(fixture.tags),
                category="办案方法",
                status="已沉淀",
                review_reason="承办律师复核后沉淀。",
            )
        )
    db.add(
        models.WorkflowEvent(
            case_id=case.id,
            event_type="SHOWCASE_CASE_COMPLETED",
            message="案件已形成完整正式版本链",
            payload_json=to_json(
                {
                    "synthetic": True,
                    "analysis_version": publication.new_version,
                    "report_version": case.report_version,
                    "operation_id": f"{operation_prefix}:complete",
                }
            ),
        )
    )
    reconcile_ai_case_workflow(db, case)


def _remove_incomplete_showcase_case(db: Session, case: models.Case) -> None:
    completion = (
        db.query(models.WorkflowEvent)
        .filter(
            models.WorkflowEvent.case_id == case.id,
            models.WorkflowEvent.event_type == "SHOWCASE_CASE_COMPLETED",
        )
        .first()
    )
    if completion and case.report_version > 0:
        return
    db.delete(case)
    db.flush()


def seed_showcase_dataset(
    db: Session,
    *,
    fixtures: Sequence[ShowcaseCase] = SHOWCASE_CASES,
    reset: bool = False,
) -> list[int]:
    require_safe_environment()
    seeded_ids: list[int] = []
    if reset:
        for legacy in db.query(models.Case).filter(models.Case.case_no.like("ROADSHOW-%")).all():
            db.delete(legacy)
        for legacy_memory in (
            db.query(models.LegalMemory).filter(models.LegalMemory.category == "路演模拟方法").all()
        ):
            db.delete(legacy_memory)
        db.flush()
    with allow_explicit_fake_case_sources():
        for fixture in fixtures:
            existing = (
                db.query(models.Case).filter(models.Case.case_no == fixture.case_no).one_or_none()
            )
            if existing and reset:
                db.delete(existing)
                db.flush()
                existing = None
            if existing and existing.report_version > 0:
                seeded_ids.append(existing.id)
                continue
            try:
                if existing:
                    _remove_incomplete_showcase_case(db, existing)
                case = _create_case(db, fixture)
                prefix = f"showcase:{fixture.case_no}"
                _publish_research(db, case, prefix)
                _publish_case_retrieval(db, case, fixture, prefix)
                _publish_analysis_and_report(db, case, fixture, prefix)
                db.commit()
                seeded_ids.append(case.id)
            except Exception:
                db.rollback()
                raise
    return seeded_ids


def seed(*, reset: bool = False) -> tuple[list[int], int]:
    require_safe_environment()
    with SessionLocal() as db:
        case_ids = seed_showcase_dataset(db, reset=reset)
        memory_count = (
            db.query(models.LegalMemory).filter(models.LegalMemory.category == "办案方法").count()
        )
        return case_ids, memory_count


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="幂等生成带完整版本链的内部案例集；拒绝生产环境。",
    )
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument(
        "--reset",
        action="store_true",
        help="仅删除并重建内置案例集，不影响其他案件。",
    )
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    load_env(args.env_file.resolve())
    case_ids, memory_count = seed(reset=args.reset)
    print(
        json.dumps(
            {
                "status": "SHOWCASE_SEEDED",
                "case_ids": case_ids,
                "case_count": len(case_ids),
                "memory_count": memory_count,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
