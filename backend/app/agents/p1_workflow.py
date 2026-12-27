from __future__ import annotations

import re
from typing import Any

from .. import models
from ..services.issue_quality import (
    IssueQualityError,
    normalize_issue_candidates,
    policy_for_case_type,
)
from .llm_provider import StructuredOutputError, generate_structured
from .structured_schemas import FactExtractionOutput, IssueIdentificationOutput, LegalAnalysisOutput

P1_INITIAL_WORKFLOW = [
    ("fact_extraction", "事实提取", "读取现场输入与上传材料，生成可人工确认的事实框架。"),
]


def fact_extraction(case: models.Case, material_text: str) -> dict[str, Any]:
    context = (
        f"案件类型：{case.case_type}\n案件标识：已脱敏案件\n"
        f"已确认脱敏材料：\n{material_text[:14000]}"
    )
    result = generate_structured(
        task="fact_extraction",
        instructions=(
            "请提取可供律师审阅的事实框架，不作法律结论。每条事实必须是一个完整的"
            "主体-行为/事件-时间或结果命题，保留必要上下文，不要把同一事件的主体、日期、金额、"
            "行为拆成多条碎片，也不要把法律评价写成事实。相同或高度重叠的事实只输出一次；"
            "关键事实最多输出 12 条，待核验事项单独放入 pending_facts。时间线只记录对案件有意义的"
            "日期和事件，不要把每个句子复制到时间线。"
        ),
        context=context,
        schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "case_summary": {"type": "string"},
                "parties": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "claimant": {"type": "string"},
                        "employer": {"type": "string"},
                        "other_parties": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["claimant", "employer", "other_parties"],
                },
                "key_facts": {
                    "type": "array",
                    "maxItems": 12,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "category": {"type": "string"},
                            "content": {"type": "string"},
                            "confidence": {"type": "string"},
                            "source": {"type": "string"},
                        },
                        "required": ["category", "content", "confidence", "source"],
                    },
                },
                "timeline": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {"date": {"type": "string"}, "event": {"type": "string"}},
                        "required": ["date", "event"],
                    },
                },
                "pending_facts": {"type": "array", "items": {"type": "string"}},
                "fact_confidence": {"type": "string"},
            },
            "required": [
                "case_summary",
                "parties",
                "key_facts",
                "timeline",
                "pending_facts",
                "fact_confidence",
            ],
        },
        fallback=lambda: _fallback_facts(case, material_text),
        output_model=FactExtractionOutput,
        prompt_version="fact-extraction.v1",
    )
    normalized = _normalize_fact_output(result)
    if not normalized.get("key_facts") and not normalized.get("pending_facts"):
        raise StructuredOutputError(
            "模型未形成可供审阅的完整事实，请补充材料或重新运行。",
            code="fact_quality_validation_failed",
            attempts=1,
        )
    return normalized


def issue_identification(
    case: models.Case,
    facts: list[models.CaseFact],
    *,
    claims: str = "",
    defenses: str = "",
    procedural_posture: str = "",
) -> dict[str, Any]:
    fact_lines = "\n".join(
        f"- [事实ID:{item.id}] {item.human_fact or item.ai_fact}"
        for item in facts
        if item.status == "已确认"
    )
    result = generate_structured(
        task="issue_identification",
        instructions=(
            f"请从已确认事实中识别 {case.case_type} 中需要律师作出判断的法律争点。"
            f"本案诉讼请求：{claims or '未填写'}；抗辩：{defenses or '未填写'}；程序阶段：{procedural_posture or '未填写'}。"
            "争点必须是可裁判的法律问题，而不是事实复述、证据清单、检索关键词或泛泛的工作任务。"
            "标题优先使用‘是否……、能否……、应否……、是否构成……、是否成立……’句式；"
            "描述必须分别说明待裁判问题、涉及的构成要件/法律关系、以及仍待核验的事实。"
            f"争点类型必须从 {list(policy_for_case_type(case.case_type).issue_types)} 中选择。"
            "每个争点只处理一个核心法律问题，最多输出 6 项；每项必须关联至少一个给定事实 ID。"
            "elements 必须列出核心构成要件，burden_of_proof 必须说明主要由哪一方证明哪些事实。"
            "related_fact_ids 只能填写给定的事实 ID，不能引入材料外事实。"
        ),
        context=(
            f"案件类型：{case.case_type}\n案件：已脱敏案件\n诉讼请求：{claims or '未填写'}\n"
            f"抗辩：{defenses or '未填写'}\n程序阶段：{procedural_posture or '未填写'}\n已确认事实：\n{fact_lines}"
        ),
        schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "issues": {
                    "type": "array",
                    "maxItems": 6,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "title": {"type": "string"},
                            "description": {"type": "string"},
                            "analysis_hint": {"type": "string"},
                            "importance": {"type": "string"},
                            "related_fact_ids": {"type": "array", "items": {"type": "string"}},
                            "issue_type": {"type": "string"},
                            "elements": {
                                "type": "array",
                                "items": {"type": "string"},
                                "maxItems": 8,
                            },
                            "burden_of_proof": {
                                "type": "array",
                                "items": {"type": "string"},
                                "maxItems": 8,
                            },
                        },
                        "required": [
                            "title",
                            "description",
                            "analysis_hint",
                            "importance",
                            "related_fact_ids",
                            "issue_type",
                            "elements",
                            "burden_of_proof",
                        ],
                    },
                },
            },
            "required": ["issues"],
        },
        fallback=lambda: _fallback_issues(facts),
        output_model=IssueIdentificationOutput,
        prompt_version="issue-identification.v1",
    )
    normalized = _normalize_issue_output(result, facts, case.case_type)
    return normalized


def legal_analysis(
    case: models.Case,
    issue: models.CaseIssue,
    facts: list[models.CaseFact],
    memory_context: list[dict[str, Any]],
    legal_citations: list[dict[str, Any]],
    supplementary_material: str = "",
    reasoning_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    fact_lines = "\n".join(
        f"- {item.human_fact or item.ai_fact}" for item in facts if item.status == "已确认"
    )
    legal_source_lines = "\n\n".join(
        "\n".join(
            [
                f"[来源标识 citation:{item['citation_id']} / source:{item['source_record_id']}]",
                f"法律名称：{item['title']}",
                f"条文编号：{item.get('article_number') or '未标注'}",
                f"版本标签：{item.get('version_label') or '未标注'}",
                f"数据库返回的法律原文：{item['article_text']}",
                f"来源效力状态：{item['source_status']}",
                f"系统效力校验：{item['validation_status']}；{'；'.join(item.get('validation_messages') or []) or '无警告'}",
            ]
        )
        for item in legal_citations
    )
    reasoning = reasoning_context or {}
    claim = reasoning.get("claim") or {}
    elements = reasoning.get("elements") or []
    fact_links = reasoning.get("fact_links") or []
    adopted_nodes = reasoning.get("adopted_issue_nodes") or []
    element_lines = "\n".join(
        f"- {item.get('name')}｜法律问题：{item.get('legal_question')}｜事实状态：{item.get('fact_status')}｜"
        f"判断：{item.get('assessment')}｜举证方：{item.get('burden_party') or '待确认'}｜律师意见：{item.get('reasoning') or '无'}"
        for item in elements
    )
    fact_match_lines = "\n".join(
        f"- 事实ID {item.get('fact_id')} → 要件 {item.get('element_key')}｜关系：{item.get('relation_type')}｜"
        f"说明：{item.get('rationale') or '无'}"
        for item in fact_links
    )
    human_revisions = [
        item.get("human_revision")
        for item in [claim, *elements, *adopted_nodes]
        if item.get("human_revision")
    ]
    reasoning_section = (
        f"请求权基础：{claim.get('claim_type') or '未提供'}；请求：{claim.get('requested_relief') or '未提供'}；"
        f"合同关系：{claim.get('contract_relationship') or '待确认'}\n"
        f"抗辩上下文：{reasoning.get('defenses') or '未提供'}\n"
        f"要件矩阵：\n{element_lines or '- 未提供'}\n"
        f"事实匹配：\n{fact_match_lines or '- 未提供'}\n"
        f"已采用争点：{[item.get('title') for item in adopted_nodes]}\n"
        f"律师修订意见：{human_revisions or '无单独修订'}"
    )
    context = (
        f"案件类型：{case.case_type}\n案件：已脱敏案件\n争点：{issue.title}\n争点描述：{issue.description}\n已确认事实：\n{fact_lines}\n"
        f"已采用法律推理上下文：\n{reasoning_section}\n"
        f"可复用法律记忆：{memory_context}\n补充材料：{supplementary_material}\n"
        f"已正式发布并由用户采用的数据库法律来源：\n{legal_source_lines}"
    )
    return generate_structured(
        task="legal_analysis",
        instructions="请针对单一争点完成基础法律分析。必须按照已采用的请求权基础、构成要件矩阵、事实匹配、抗辩和律师修订意见逐项分析，同时保留现有正式争点。必须区分数据库返回的法律原文、系统效力校验和你的模型分析；不得修改、补写或伪造条文原文，不得引用输入中不存在的来源。对 UNKNOWN 或警告状态必须在不确定事项中保留提示。不要把不确定事实当成既定事实。",
        context=context,
        schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "core_conclusion": {"type": "string"},
                "risk_level": {"type": "string"},
                "main_reasons": {"type": "array", "items": {"type": "string"}},
                "legal_directions": {"type": "array", "items": {"type": "string"}},
                "counter_arguments": {"type": "array", "items": {"type": "string"}},
                "uncertainties": {"type": "array", "items": {"type": "string"}},
                "evidence_needs": {"type": "array", "items": {"type": "string"}},
                "next_actions": {"type": "array", "items": {"type": "string"}},
                "confidence": {"type": "string"},
            },
            "required": [
                "core_conclusion",
                "risk_level",
                "main_reasons",
                "legal_directions",
                "counter_arguments",
                "uncertainties",
                "evidence_needs",
                "next_actions",
                "confidence",
            ],
        },
        fallback=lambda: _fallback_analysis(issue, facts, supplementary_material),
        output_model=LegalAnalysisOutput,
        prompt_version="legal-analysis.v1",
    )


def render_analysis(data: dict[str, Any]) -> str:
    return "\n".join(
        [
            f"核心结论：{data['core_conclusion']}",
            f"风险等级：{data['risk_level']}",
            "主要理由：" + "；".join(data["main_reasons"]),
            "法律分析方向：" + "；".join(data["legal_directions"]),
            "反方观点：" + "；".join(data["counter_arguments"]),
            "不确定事项：" + "；".join(data["uncertainties"]),
            "证据需求：" + "；".join(data["evidence_needs"]),
            "下一步行动：" + "；".join(data["next_actions"]),
            f"AI 置信度：{data['confidence']}",
        ]
    )


def _fallback_facts(case: models.Case, material_text: str) -> dict[str, Any]:
    sentences = _fact_units(material_text)
    selected = sentences[:8] or ["尚未提供足够事实，请补充案件主体、关键经过、时间节点和书面材料。"]
    return {
        "case_summary": material_text[:360]
        or f"{case.claimant} 与 {case.employer} 的{case.case_type}。",
        "parties": {"claimant": case.claimant, "employer": case.employer, "other_parties": []},
        "key_facts": [
            {
                "category": _category(sentence),
                "content": sentence,
                "confidence": "中",
                "source": "现场输入或上传材料",
            }
            for sentence in selected
        ],
        "timeline": [{"date": "待核验", "event": sentence[:80]} for sentence in selected[:4]],
        "pending_facts": ["请核验关键日期、主体身份、金额或责任承担的原始载体。"],
        "fact_confidence": "中",
    }


def _fallback_issues(facts: list[models.CaseFact]) -> dict[str, Any]:
    text = " ".join(item.human_fact or item.ai_fact for item in facts)
    rules = [
        (
            "案件主体之间的法律关系是否成立？",
            "待裁判的法律问题：案件主体之间的法律关系是否成立；构成要件：主体、权利义务和实际履行；待核验事实：主体身份及履行记录。",
            "高",
        ),
        (
            "关键行为是否构成相应的违约或责任承担事由？",
            "待裁判的法律问题：关键行为是否产生相应法律责任；构成要件：行为、义务来源、损害或后果及因果关系；待核验事实：行为经过、通知和时间节点。",
            "高",
        ),
        (
            "请求范围及金额计算是否具有事实和法律依据？",
            "待裁判的法律问题：请求范围及金额能否获得支持；构成要件：请求权基础、计算期间和计算方法；待核验事实：结算、支付和履行记录。",
            "中",
        ),
    ]
    choices = [
        {
            "title": title,
            "description": description,
            "analysis_hint": "围绕请求权基础、构成要件、举证责任和抗辩逐项核验。",
            "issue_type": "一般法律争点",
            "elements": ["主体或法律关系", "关键行为或义务", "损害或法律后果"],
            "burden_of_proof": [
                "主张权利的一方证明权利基础和关键事实",
                "提出抗辩的一方证明抗辩事实",
            ],
            "importance": importance,
            "related_fact_ids": [str(item.id) for item in facts[:2]],
        }
        for title, description, importance in rules
        if title.startswith("案件主体")
        or any(word in text for word in ["解除", "工资", "加班", "合同", "付款", "侵权"])
    ]
    return {
        "issues": choices
        or [
            {
                "title": "案件请求是否具备事实基础？",
                "description": "待裁判的法律问题：案件请求是否具备事实基础；构成要件：请求权基础、关键事实和证明程度；待核验事实：请求范围及其原始材料。",
                "analysis_hint": "围绕请求权基础、构成要件、举证责任和抗辩逐项核验。",
                "issue_type": "一般法律争点",
                "elements": ["请求权基础", "关键事实", "证明程度"],
                "burden_of_proof": ["提出请求的一方证明请求权基础和关键事实"],
                "importance": "中",
                "related_fact_ids": [str(item.id) for item in facts[:2]],
            }
        ]
    }


def _fact_units(material_text: str) -> list[str]:
    """Keep a clause's actor, action and result together in local fallback mode."""
    paragraphs = [item.strip() for item in re.split(r"\n{2,}", material_text) if item.strip()]
    units: list[str] = []
    for paragraph in paragraphs or [material_text.strip()]:
        clauses = [
            item.strip() for item in re.split(r"[。；;\n]", paragraph) if len(item.strip()) >= 8
        ]
        current = ""
        for clause in clauses:
            candidate = f"{current}；{clause}" if current else clause
            if current and len(candidate) > 90:
                units.append(current)
                current = clause
            else:
                current = candidate
        if current:
            units.append(current)
    return units


def _normalize_fact_output(result: dict[str, Any]) -> dict[str, Any]:
    seen: list[str] = []
    facts: list[dict[str, Any]] = []
    for item in result.get("key_facts", []):
        content = str(item.get("content") or "").strip()
        if len(content) < 4:
            continue
        key = re.sub(r"\s+", "", content).rstrip("。；;，,")
        overlap_index = next(
            (
                index
                for index, previous in enumerate(seen)
                if key == previous or (len(key) >= 10 and (key in previous or previous in key))
            ),
            None,
        )
        fact_value = {
            "category": str(item.get("category") or "一般事实").strip(),
            "content": content,
            "confidence": str(
                item.get("confidence") or result.get("fact_confidence") or "中"
            ).strip(),
            "source": str(item.get("source") or "现场输入或上传材料").strip(),
        }
        if overlap_index is not None:
            if len(key) > len(seen[overlap_index]):
                seen[overlap_index] = key
                facts[overlap_index] = fact_value
            continue
        seen.append(key)
        facts.append(fact_value)
        if len(facts) >= 12:
            break
    pending: list[str] = []
    for item in result.get("pending_facts", []):
        value = str(item or "").strip()
        if value and value not in pending:
            pending.append(value)
    result["key_facts"] = facts
    result["pending_facts"] = pending[:8]
    return result


def _normalize_issue_output(
    result: dict[str, Any], facts: list[models.CaseFact], case_type: str
) -> dict[str, Any]:
    try:
        result["issues"] = normalize_issue_candidates(
            result.get("issues", []),
            fact_ids={str(item.id) for item in facts if item.id is not None},
            case_type=case_type,
        )
    except IssueQualityError as error:
        raise StructuredOutputError(str(error), code=error.code, attempts=1) from error
    return result


def _fallback_analysis(
    issue: models.CaseIssue, facts: list[models.CaseFact], supplementary_material: str
) -> dict[str, Any]:
    evidence = [item.human_fact or item.ai_fact for item in facts[:2]]
    return {
        "core_conclusion": f"围绕“{issue.title}”，现有已确认事实可支持形成初步主张，但仍应以原始材料核验关键节点。",
        "risk_level": "中",
        "main_reasons": [f"已确认事实与该争点存在直接关联：{item}" for item in evidence]
        or ["已确认事实数量不足，需要先补充材料。"],
        "legal_directions": ["围绕构成要件、举证责任和程序要求核验现有材料。"],
        "counter_arguments": ["对方可能否认关键事实、责任基础或主张已有结算、履行安排。"],
        "uncertainties": ["关键事实的原始载体、完整上下文和时间节点仍需核验。"],
        "evidence_needs": ["补充原始聊天记录、书面协议、支付凭证和履行记录。"]
        + ([f"已补充材料待核验：{supplementary_material}"] if supplementary_material else []),
        "next_actions": [
            "核验关键事实的原始载体和完整上下文。",
            "根据核验结果调整主张和证据清单。",
        ],
        "confidence": "0.66",
    }


def _category(sentence: str) -> str:
    for word, category in [
        ("工资", "工资支付"),
        ("解除", "解除行为"),
        ("合同", "合同关系"),
        ("入职", "关系建立"),
        ("考勤", "工作管理"),
        ("付款", "履行情况"),
    ]:
        if word in sentence:
            return category
    return "一般事实"
