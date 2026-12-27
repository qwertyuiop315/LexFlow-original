from __future__ import annotations

import logging
from typing import Any

from .. import models

logger = logging.getLogger(__name__)

EVIDENCE_SKILL_VERSION = "evidence-matrix.v1"
EVIDENCE_AGENT_VERSION = "evidence-agent.v1"


def generate_evidences(case: models.Case, documents: list[models.Document]) -> list[dict]:
    """Deterministic keyword-based evidence generation (fallback / no LLM)."""
    text = "\n".join(doc.raw_text for doc in documents) + "\n" + (case.summary or "")
    evidences: list[dict] = []

    def add(name: str, category: str, fact: str, strength: str, notes: str):
        evidences.append(
            {
                "name": name,
                "category": category,
                "fact_to_prove": fact,
                "source_document": documents[0].filename if documents else "案件摘要",
                "strength": strength,
                "notes": notes,
            }
        )

    if "工资" in text or "银行" in text:
        add(
            "工资流水",
            "劳动关系",
            "证明双方存在持续用工和工资支付关系",
            "high",
            "建议补充银行流水原件或电子回单。",
        )
    if "微信" in text or "聊天" in text:
        add(
            "微信/工作群聊天记录",
            "用工管理",
            "证明工作安排、解除通知或公司管理事实",
            "medium",
            "需保留原始载体并导出完整上下文。",
        )
    if "未" in text and "合同" in text:
        add(
            "未签书面劳动合同事实说明",
            "合同订立",
            "证明超过法定期限未签书面劳动合同",
            "medium",
            "可与入职通知、工资流水共同使用。",
        )
    if "解除" in text or "不用来上班" in text:
        add(
            "解除通知截图",
            "解除争议",
            "证明用人单位作出解除劳动关系的意思表示",
            "high",
            "需要标明发送人身份和发送日期。",
        )
    if "入职" in text:
        add(
            "入职通知或邮件",
            "入职时间",
            "证明入职日期、岗位与薪资约定",
            "high",
            "用于计算二倍工资和赔偿金期间。",
        )

    if not evidences:
        add(
            "案件材料摘要",
            "基础事实",
            "初步证明案件事实，需要继续补强原始材料",
            "low",
            "当前材料较少，建议上传工资、考勤、聊天记录。",
        )

    return evidences


def generate_evidences_with_llm(
    db: Any,
    case: models.Case,
    documents: list[models.Document],
) -> list[dict]:
    """Generate evidence list via the LLM Gateway, versioned + audited.

    Falls back to the deterministic keyword generator if the LLM is
    unavailable. Writes a best-effort AI execution log entry tagged with the
    Evidence Skill version.
    """
    text = "\n".join(doc.raw_text for doc in documents) + "\n" + (case.summary or "")
    if not text.strip():
        return generate_evidences(case, documents)

    prompt_version = EVIDENCE_SKILL_VERSION
    try:
        from ..services.llm.gateway import LLMGateway

        gateway = LLMGateway(db=db)
        content_text, meta = gateway.generate(
            messages=[
                {
                    "role": "system",
                    "content": "你是证据整理助手。根据案件材料和已确认事实，生成结构化证据清单：每条包含名称、分类、证明目的、证明强度、备注。只列出材料或事实明确支持的证据，不要编造。",
                },
                {
                    "role": "user",
                    "content": f'材料：\n{text[:4000]}\n\n请输出证据清单JSON：格式为 "evidences": [{{"name":"","category":"","fact_to_prove":"","strength":"high|medium|low","notes":""}}]}}',
                },
            ],
            task_type="evidence_analysis_skill",
            json_schema={
                "type": "object",
                "properties": {
                    "evidences": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "category": {"type": "string"},
                                "fact_to_prove": {"type": "string"},
                                "strength": {"type": "string"},
                                "notes": {"type": "string"},
                            },
                            "required": ["name", "category", "fact_to_prove"],
                        },
                    },
                },
                "required": ["evidences"],
            },
            prompt_version=prompt_version,
        )
        import json as _json

        parsed = _json.loads(content_text)
        evidences = []
        for item in parsed.get("evidences", [])[:20]:
            strength = str(item.get("strength", "medium"))
            if strength not in ("high", "medium", "low"):
                strength = "medium"
            evidences.append(
                {
                    "name": str(item.get("name", "")).strip(),
                    "category": str(item.get("category", "基础事实")).strip(),
                    "fact_to_prove": str(item.get("fact_to_prove", "")).strip(),
                    "source_document": documents[0].filename if documents else "案件摘要",
                    "strength": strength,
                    "notes": str(item.get("notes", "")).strip(),
                }
            )
        # Validate: reject empty names (fail-safe)
        evidences = [e for e in evidences if e["name"]]
        if evidences:
            # Success is already audited once by the LLM Gateway (task_type=
            # evidence_analysis_skill → skill_name="Evidence Analysis Skill").
            # Do NOT write a second duplicate log here.
            return evidences
        # Empty/invalid result → explicit fallback audit (Gateway did not log it).
        _audit(db, "evidence_analysis_skill", None, success=False, error_code="empty_result")
        return generate_evidences(case, documents)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Evidence LLM generation failed, using fallback: %s", exc)
        _audit(db, "evidence_analysis_skill", None, success=False, error_code=type(exc).__name__)
        return generate_evidences(case, documents)


def _audit(
    db: Any, task: str, meta: dict[str, Any] | None, *, success: bool, error_code: str | None = None
) -> None:
    try:
        is_llm = bool(meta and meta.get("provider") not in (None, "local-fallback"))
        db.add(
            models.AIExecutionLog(
                task_type=task,
                provider=(meta or {}).get("provider", "local-fallback"),
                model=(meta or {}).get("model", "evidence_agent_v1"),
                latency_ms=(meta or {}).get("latency_ms", 0),
                success=success,
                prompt_version=EVIDENCE_SKILL_VERSION,
                error_code=error_code,
                skill_name="Evidence Analysis Skill",
                execution_mode="llm" if is_llm else "fallback",
                skill_version=EVIDENCE_AGENT_VERSION,
                review_status="completed" if success and is_llm else "pending_review",
            )
        )
        db.flush()
    except Exception:
        logger.exception("Failed to persist evidence skill audit")
