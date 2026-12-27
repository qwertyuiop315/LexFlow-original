"""Source-bound AI dispute materials and lawyer document generation."""

from __future__ import annotations

import hashlib
import json
import uuid
from copy import deepcopy
from datetime import UTC
from pathlib import Path

from ..clock import utc_now
from .forensic_runs import atomic_json, canonical, root_dir
from .local_vision import VisionError
from .source_snapshots import snapshot_is_intact

DATA = Path(__file__).resolve().parents[1] / "data"


def catalog():
    result = json.loads((DATA / "ai-law-catalog.json").read_text(encoding="utf-8"))
    for case in result["cases"]:
        for source in case["sources"]:
            path = DATA / "ai-law-sources" / source["snapshot"]
            if not snapshot_is_intact(path, source["sha256"]):
                raise VisionError("法律资料来源校验失败", 409)
    for law in result["laws"]:
        source = law["source"]
        path = DATA / "ai-law-sources" / source["snapshot"]
        if not snapshot_is_intact(path, source["sha256"]):
            raise VisionError("法律依据来源校验失败", 409)
    return result


def reference_case(case_id):
    for case in catalog()["cases"]:
        if case["id"] == case_id:
            return case
    raise VisionError("未找到该公开案例", 404)


def case_digest(case):
    lines = [case["title"], f"审理法院：{case['court']}"]
    if case["case_number"]:
        lines.append(f"案号：{case['case_number']}")
    lines += [
        "",
        "公开事实",
        *case["facts"],
        "",
        "裁判要点",
        case["holding"],
        "",
        "实务适用",
        case["applicability"],
        "",
        "来源",
    ]
    lines += [source["url"] for source in case["sources"]]
    return "\n".join(lines)


def legal_focus(case):
    """Choose the proof tasks for the referenced dispute, without finding facts."""
    if case["id"] == "cn-ai-voice-yin":
        return {
            "basis": "声音权益：核查本人身份、原始录音及声音的可识别性，区分录音制品权利与自然人声音权益。",
            "proof": "对照本人录音与被诉合成录音，结合音色、语调、发音风格及相关公众识别材料审查可识别性；合成检测分数不证明声音身份。",
            "conduct": "核查录音合同是否包含 AI 化使用声音许可，追溯素材提供、合成制作、销售和下游使用主体。",
            "defenses": "分别核对本人同意、AI 化使用许可范围、各主体过错及合法授权信赖，不能把录音制品许可等同于声音许可。",
            "capture": "保存本人录音、被诉合成录音、录音合同、授权文件与文本转语音操作记录。",
            "model": "保存合成检测模型、参数及完整输出，并登记对应音频片段；声音身份与可识别性另行核验。",
        }
    if case["id"] in {"cn-ai-portrait-peng", "cn-ai-companion-he"}:
        companion = case["id"] == "cn-ai-companion-he"
        return {
            "basis": "人格权益：核查本人身份、原始肖像、声音或姓名材料，以及具体使用所需的同意和授权。",
            "proof": "保存虚拟角色的姓名、肖像、声音、互动及推荐页面，审查是否能够关联到特定自然人。"
            if companion
            else "保存原视频、换脸模板与软件操作过程，核对制作模板时使用本人肖像的具体行为。",
            "conduct": "固定角色创建、推荐、互动、传播和获利过程，区分用户操作与平台组织行为。"
            if companion
            else "固定模板提供、付费使用及生成服务，核查运营主体的实际参与和获利。",
            "defenses": "核对本人同意及用途、期限、媒介和 AI 化使用范围，分别审查合理使用情形与各主体过错。",
            "capture": "保存原始人格识别材料、被诉页面、生成配置、服务版本以及同意和授权记录。",
            "model": "保存合成检测与画面对应记录；将结果与实际使用行为、人物可识别性及授权材料分别核对。",
        }
    if case["id"] == "cn-ai-hallucination-liang":
        return {
            "basis": "请求基础：明确错误信息涉及的权益、服务关系和具体损害，不因输出错误直接推定服务提供者责任。",
            "proof": "核对完整提示词、上下文、原始回答与客观材料，登记模型和服务版本、生成时间及重复测试条件。",
            "conduct": "核查服务协议、功能提示、可靠性保障、约定注意义务、纠错渠道以及收到通知后的处置。",
            "defenses": "分别审查注意义务、过错、实际使用方式、损害及因果关系；保留使用者核查和纠错过程。",
            "capture": "保存完整对话、提示词、服务版本、协议、功能提示、纠错通知和损害材料。",
            "model": "记录输出复现条件并与客观材料核对；图片、视频或音频的合成检测不能证明回答内容错误或服务过错。",
        }
    if case["id"] == "cn-shanghai-ai-face-copyright":
        proof = "将匹配画面的场景、动作、镜头及编排对应受保护表达，审查局部换脸后整体表达是否保留，区别共同素材与创作表达。"
    elif case["id"] == "cn-bic-ai-image":
        proof = "核对提示词、参数、迭代版本与选图记录中的人类创作贡献，比较被诉图片及署名、水印和传播记录。"
    else:
        proof = "核查受保护形象及具体表达，保留可复现提示词、生成版本和输出，并与权利作品逐项对照。"
    return {
        "basis": "著作权基础：核对原始文件、创作贡献、首次发布及完整授权链，审查具体表达的独创性。",
        "proof": proof,
        "conduct": "固定生成服务、实际使用和传播行为，核查服务提供者控制能力、参与程度、获利与必要措施。",
        "defenses": "逐项核实授权、合理使用、独创性差异、技术中立抗辩和平台通知处置资料。",
        "capture": "保存原始文件、创作工程、提示词和迭代记录，以及权属与授权材料。",
        "model": "保存检测、比对模型、参数和完整输入输出，将对应画面或时间段与具体受保护表达逐项核对。",
    }


def build_document(
    reference_id,
    template_id,
    *,
    matter_title="",
    client="",
    opponent="",
    facts="",
    comparison_run_id=None,
    forensic_run_id=None,
    rights_status="unknown",
    adopted_explanations=(),
):
    data = catalog()
    case = reference_case(reference_id)
    template = next((item for item in data["templates"] if item["id"] == template_id), None)
    if not template:
        raise VisionError("文书类型不存在", 422)
    laws = [item for item in data["laws"] if item["id"] in case["law_ids"]]
    focus = legal_focus(case)
    technical = []
    records = []
    if comparison_run_id:
        from .video_comparison import read_result

        result = read_result(comparison_run_id, True)
        if result["state"] != "complete":
            raise VisionError("视频比对尚未完成，不能形成法律文书", 409)
        records.append(
            {"kind": "video_comparison", "id": result["id"], "sha256": result["result_sha256"]}
        )
        technical += [
            f"T01 原始视频：{result['source']['filename']}；SHA-256：{result['source']['sha256']}。",
            f"T02 比对记录：{result['id']}；方法：{result['method']}；结果 SHA-256：{result['result_sha256']}。",
        ]
        for index, item in enumerate(result["comparisons"]):
            asset = result["suspects"][item["suspect_index"]]
            technical += [
                f"T{index + 3:02d} 被比对文件：{asset['filename']}；SHA-256：{asset['sha256']}。",
                f"已比对 {item['compared_samples']} 个采样画面，匹配 {item['matched_samples']} 个；视觉相似时段覆盖估计 {item['suspect_coverage_estimate']:.1%}，约 {item['matched_seconds_estimate']:.3f} 秒。",
            ]
            for segment in item["segments"][:20]:
                technical.append(
                    f"片段对应：原件 {segment['source_start']:.3f}—{segment['source_end']:.3f} 秒 对应 被比对文件 {segment['suspect_start']:.3f}—{segment['suspect_end']:.3f} 秒；变形：{'、'.join(segment['transforms'])}；相似指标 {segment['similarity']:.4f}。"
                )
            if not item["segments"]:
                technical.append("未形成连续对应片段；不得据此排除所有二创、换脸或其他侵权行为。")
            if item.get("ai_analysis"):
                summary = item["ai_analysis"]["summary"]
                technical.append(
                    f"双模型合成线索：{summary['title']}；高分 {summary.get('high', 0)} 个、低分 {summary.get('low', 0)} 个、需复核 {summary.get('uncertain', 0)} 个。"
                )
        technical.append(
            "采样覆盖估计用于定位保留的具体表达；不能直接换算为侵权比例。应逐段审查独创性、授权和合理使用。"
        )
    if forensic_run_id:
        from .forensic_runs import get_run

        result = get_run(forensic_run_id, True)
        if result["state"] != "complete":
            raise VisionError("检测记录尚未完成，不能形成法律文书", 409)
        records.append(
            {"kind": "content_detection", "id": result["id"], "sha256": result["result_sha256"]}
        )
        technical += [
            f"D01 检测原件：{result['filename']}；SHA-256：{result['source_sha256']}。",
            f"D02 真实模型记录：{result['id']}；模型：{result['model']['name']}；结果 SHA-256：{result['result_sha256']}。",
            f"检测线索：{result['summary']['title']}。技术检测仅处理合成线索，不证明权属、可识别性、授权或违法性。",
        ]
    sections = [
        {
            "title": "一、事项与事实范围",
            "items": [
                matter_title or case["title"],
                f"委托人：{client or '待填写'}；相对方：{opponent or '待填写'}",
                "客户材料：" + facts
                if facts.strip()
                else "参考事实来源：公开案例摘要；客户具体事实待录入。",
            ],
        },
        {
            "title": "二、参考案例与裁判规则",
            "items": [
                f"{case['title']} · {case['case_number'] or case['court']}",
                *case["facts"],
                case["holding"],
                "适用差异：" + case["applicability"],
            ],
        },
        {
            "title": "三、争点与证据分析",
            "items": [f"争点 {index + 1}：{issue}" for index, issue in enumerate(case["issues"])]
            + [
                f"待收集或核验 E{index + 1:02d}：{item}；核对来源、取得过程与对应证明对象。"
                for index, item in enumerate(case["evidence"])
            ],
        },
        {
            "title": "四、法律依据",
            "items": [
                f"{law['title']} · {law['articles']}（{law['version']}）：{law['summary']}\n来源：{law['source']['url']}"
                for law in laws
            ],
        },
    ]
    if technical:
        sections.insert(3, {"title": "技术记录与证据对应", "items": technical})
        statements = {
            "unknown": "权利基础与授权尚未完成核对，应补充与争议权益对应的身份、创作或授权材料。",
            "owned": "承办人录入委托人主张有关权利，应核验权利主体、权利基础及具体使用授权。",
            "authorized": "承办人录入存在许可，应核验地域、期限、媒介、AI化使用和转授权范围。",
            "none": "承办人录入尚未取得相关权利，应先确认请求主体和权利基础，再决定是否提出相应请求。",
        }
        sections.insert(
            4,
            {
                "title": "初步法律研判与补证优先级",
                "items": [
                    statements[rights_status],
                    "优先级1：固定被诉URL、账号、发布时间及购买/下载过程，保存源文件和哈希。",
                    "优先级2：" + focus["proof"],
                    "优先级3：" + focus["conduct"],
                    "优先级4：" + focus["defenses"] + "就持续传播评估通知处置及证据保全。",
                ],
            },
        )
    if template_id == "platform-notice":
        content = [
            f"通知人：{client or '[姓名/单位、身份及联系方式]'}",
            f"被通知平台或服务主体：{opponent or '[填写]'}",
            "权利或请求基础：" + focus["basis"],
            "被诉内容：[平台、账号、URL、内容ID、具体时间段]",
            "请求：[删除/屏蔽/停止生成/保存有关日志]",
            "初步证据：按 E01 起编号，附原件、被诉内容、传播或使用记录及对应证明材料。",
            "请核实涉案内容并保留通知与处置回执。",
        ]
    elif template_id == "preservation":
        content = [
            f"申请人：{client or '[填写]'}；被申请人：{opponent or '[填写]'}",
            "拟保全证据：[文件、账号记录、生成日志、交易记录及存储位置]",
            "证明对象：[逐项对应争议事实]",
            "紧迫性：[内容可能删除、覆盖或难以取得的具体原因]",
            "必要范围：[限制时间、账号、记录类型，避免无关数据]",
            "拟采用方式：[原件复制、现场记录、日志导出等]",
            "附件：[权属资料、链接、截图、技术比对记录]；申请法院、案号及担保事项按具体程序补齐。",
        ]
    elif template_id == "evidence-list":
        content = [
            f"E{index + 1:02d} | {item} | 状态：待补充核验 | 来源：[填写] | 取得时间：[填写] | 原件及SHA-256：[填写] | 证明对象：[填写]"
            for index, item in enumerate(case["evidence"])
        ]
        content += [
            f"技术记录 | {record['kind']} | 已保存 | 记录编号：{record['id']} | JSON SHA-256：{record['sha256']} | 证明范围：见技术记录与证据对应章节"
            for record in records
        ]
    elif template_id == "case-analysis":
        content = [
            "类案规则：" + case["holding"],
            "本案事实：" + (facts or "客户事实尚未提供，暂按公开案例开展研读。"),
            *[
                f"对照点 {index + 1}：{issue}；分别填写本案的已知事实、对应材料和差异。"
                for index, issue in enumerate(case["issues"])
            ],
            "可区分点：" + case["applicability"],
            "先核查案由、主体、具体使用方式与裁判版本，再决定该参考案例支持、不利或仅供比较的范围。",
        ]
    elif template_id == "evidence-plan":
        content = [
            "第一步：" + focus["capture"] + "分别计算原件哈希并登记取得时间。",
            "第二步：固定被诉页面、账号、URL、内容ID、购买与下载过程；保留操作过程和平台回执。",
            *[
                f"取证任务 {index + 1}：{item}；登记获取渠道、负责人、证明对象及缺口。"
                for index, item in enumerate(case["evidence"])
            ],
            "第三步：" + focus["model"],
            "第四步：先处理可能删除、覆盖的记录，再完善权属、授权、使用范围、获利和损害材料；申请保全时说明紧迫性与必要范围。",
        ]
    else:
        content = [
            focus["basis"],
            "行为：" + focus["conduct"],
            "证明对应：" + focus["proof"],
            "抗辩与责任：" + focus["defenses"],
            "救济：依证据考虑通知删除、证据保全、停止侵权、赔礼道歉或损害赔偿；金额依据另附。",
        ]
        content += ["本案重点：" + issue for issue in case["issues"]]
        content += [
            "类案适用边界：" + case["applicability"],
            "对尚未取得的证据分别列明缺口；具体使用许可、主体过错及损害因果关系不能由模型分数直接推定。",
        ]
    sections += [
        {"title": "五、" + template["title"], "items": content},
        {
            "title": "六、办理步骤与补证",
            "items": [
                "先固定公开传播及原始文件，再记录提取环境、时间和完整性。",
                focus["basis"],
                focus["model"],
                "复核主体参与、获利与通知处置记录，再确定请求与程序。",
            ],
        },
        {
            "title": "七、参考来源",
            "items": [
                f"{source['url']}\n来源快照 SHA-256：{source['sha256']}；核对日期：{source['retrieved_at']}"
                for source in case["sources"]
            ],
        },
    ]
    import re

    for index, section in enumerate(sections):
        section["title"] = (
            "一二三四五六七八九十"[index]
            + "、"
            + re.sub(r"^[一二三四五六七八九十]+、", "", section["title"])
        )
    if adopted_explanations:
        from .evidence_cards import adopted_lines

        current_records = {(record["id"], record["sha256"]) for record in records}
        if any(
            (item["run_id"], item["result_sha256"]) not in current_records
            for item in adopted_explanations
        ):
            raise VisionError("技术记录与已采纳的解释版本不一致，请重新复核。", 409)
        sections.append(
            {
                "title": "人工采纳的技术解释",
                "items": [line for exp in adopted_explanations for line in adopted_lines(exp)],
            }
        )
    report = {
        "id": str(uuid.uuid4()),
        "title": template["title"],
        "created_at": utc_now().replace(tzinfo=UTC).isoformat(),
        "reference_case_id": reference_id,
        "template_id": template_id,
        "matter_title": matter_title or case["title"],
        "catalog_version": data["version"],
        "execution": "verified_source_rules",
        "sections": sections,
        "sources": deepcopy(case["sources"]),
        "laws": laws,
        "client_facts_provided": bool(facts.strip()),
        "technical_records": records,
        "rights_status": rights_status,
        "inputs": {
            "matter_title": matter_title,
            "client": client,
            "opponent": opponent,
            "facts": facts,
        },
    }
    if adopted_explanations:
        report["adopted_explanations"] = adopted_explanations
    report["sha256"] = hashlib.sha256(canonical(report)).hexdigest()
    path = root_dir().parent / "legal-reports" / report["id"]
    path.mkdir(parents=True, exist_ok=False)
    atomic_json(path / "report.json", report)
    return report


def read_document(report_id):
    try:
        if str(uuid.UUID(report_id)) != report_id:
            raise ValueError()
        path = root_dir().parent / "legal-reports" / report_id / "report.json"
        result = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        raise VisionError("文书记录不存在", 404) from None
    digest = result.pop("sha256", "")
    if hashlib.sha256(canonical(result)).hexdigest() != digest:
        raise VisionError("文书记录校验失败", 409)
    return {**result, "sha256": digest}


def markdown_document(report):
    lines = [
        f"# {report['title']}",
        "",
        f"事项：{report['matter_title']}",
        f"形成时间：{report['created_at']}",
        "",
    ]
    for section in report["sections"]:
        lines += ["## " + section["title"], ""] + ["- " + item for item in section["items"]] + [""]
    lines += ["记录内容 SHA-256（JSON）：" + report["sha256"]]
    return "\n".join(lines)
