"""演示数据：按需写入一个内置案件、示例法律知识和管理记录，重复启动不会重复写。"""

from __future__ import annotations

import json
from pathlib import Path

from .. import models
from ..database import SessionLocal
from ..utils import join_tags, log_event, to_json
from .work_units.provisioning import ensure_standard_work_units

MOCK_DIR = Path(__file__).resolve().parents[1] / "mock"


def seed_demo_data() -> None:
    db = SessionLocal()
    try:
        case_title = "李某诉刘某AI生成图片著作权侵权案"
        sample_text = (MOCK_DIR / "ai_generated_image_case.txt").read_text(encoding="utf-8")
        case = db.query(models.Case).filter(models.Case.title == case_title).first()
        legacy_case = (
            db.query(models.Case)
            .filter(models.Case.title == "王某诉上海某科技公司劳动仲裁案")
            .first()
        )
        migrated = False
        if case is None and legacy_case is not None:
            case = legacy_case
            migrated = True
            for item in [*case.todos, *case.work_records, *case.follow_ups]:
                db.delete(item)
            case.title = case_title
            case.claimant = "李某"
            case.employer = "刘某"
            case.status = "created"
            case.summary = sample_text
            case.raw_facts = sample_text
            case.claims = "停止网络传播、赔礼道歉，并赔偿经济损失及合理开支。"
            case.defenses = "被告主张涉案图片由生成式人工智能完成，不构成受著作权法保护的作品。"
            case.procedural_posture = "一审判决已生效，作为真实案例研究工作区"
            case.claim_amount = "500 元及合理开支"
            case.case_no = "（2023）京0491民初11279号"
            case.case_type = "AI生成图片著作权"
            case.stage = "事实核验"
            case.workflow_mode = "ai_case"

        if case is None:
            case = models.Case(
                title=case_title,
                claimant="李某",
                employer="刘某",
                status="created",
                summary=sample_text,
                raw_facts=sample_text,
                claims="停止网络传播、赔礼道歉，并赔偿经济损失及合理开支。",
                defenses="被告主张涉案图片由生成式人工智能完成，不构成受著作权法保护的作品。",
                procedural_posture="一审判决已生效，作为真实案例研究工作区",
                claim_amount="500 元及合理开支",
                case_no="（2023）京0491民初11279号",
                case_type="AI生成图片著作权",
                stage="事实核验",
                workflow_mode="ai_case",
            )
            db.add(case)
            db.flush()

        document = (
            db.query(models.Document)
            .filter(models.Document.case_id == case.id)
            .order_by(models.Document.id.asc())
            .first()
        )
        if document is None:
            document = models.Document(
                case_id=case.id,
                filename="ai_generated_image_case.txt",
                original_filename="ai_generated_image_case.txt",
                file_type="txt",
                mime_type="text/plain",
                raw_text=sample_text,
                processing_status="ready",
                parsed_json=to_json(
                    {
                        "file_name": "ai_generated_image_case.txt",
                        "file_type": "txt",
                        "keywords": [
                            "生成式人工智能",
                            "著作权",
                            "独创性",
                            "署名权",
                            "信息网络传播权",
                        ],
                        "preview": sample_text[:500],
                    }
                ),
            )
            db.add(document)
        elif migrated:
            document.filename = "ai_generated_image_case.txt"
            document.original_filename = "ai_generated_image_case.txt"
            document.file_type = "txt"
            document.mime_type = "text/plain"
            document.raw_text = sample_text
            document.processing_status = "ready"
            document.parsed_json = to_json(
                {
                    "file_name": "ai_generated_image_case.txt",
                    "file_type": "txt",
                    "keywords": ["生成式人工智能", "著作权", "独创性", "署名权", "信息网络传播权"],
                    "preview": sample_text[:500],
                }
            )
        if (
            migrated
            or not db.query(models.WorkflowEvent)
            .filter(
                models.WorkflowEvent.case_id == case.id,
                models.WorkflowEvent.event_type == "demo_seeded",
            )
            .first()
        ):
            log_event(db, case.id, "demo_seeded", "已内置AI生成图片著作权案件材料")
        db.commit()

        if not db.query(models.LegalMemory).first():
            memories = json.loads((MOCK_DIR / "sample_memory.json").read_text(encoding="utf-8"))
            for item in memories:
                db.add(
                    models.LegalMemory(
                        title=item["title"],
                        scenario=item["scenario"],
                        legal_issue=item["legal_issue"],
                        rule_summary=item["rule_summary"],
                        decision_pattern=item["decision_pattern"],
                        tags=join_tags(item.get("tags", [])),
                    )
                )
            db.commit()

        case = db.query(models.Case).filter(models.Case.title == case_title).first()
        if case:
            case.case_no = "（2023）京0491民初11279号"
            case.case_type = "AI生成图片著作权"
            case.stage = case.stage or "事实核验"
            case.handler = case.handler or "张律师"
            case.next_follow_up_at = case.next_follow_up_at or "2026-07-15"
            case.next_action = "核验提示词、参数、生成过程及首次发布页面的完整证据链。"

            if not case.todos:
                db.add_all(
                    [
                        models.CaseTodo(
                            case_id=case.id,
                            title="核验提示词与生成过程记录",
                            due_date="2026-07-15",
                            priority="高",
                        ),
                        models.CaseTodo(
                            case_id=case.id,
                            title="整理首次发布与被诉传播页面",
                            due_date="2026-07-18",
                            priority="普通",
                        ),
                    ]
                )
            if not case.work_records:
                db.add(
                    models.CaseWorkRecord(
                        case_id=case.id,
                        content="已完成判决、生成记录、首次发布页面和被诉传播页面的基础材料梳理。",
                    )
                )
            if not case.follow_ups:
                db.add(
                    models.CaseFollowUp(
                        case_id=case.id,
                        progress="已核对案号与裁判要点，等待补充完整提示词和参数迭代记录。",
                        next_action=case.next_action,
                        follow_up_at=case.next_follow_up_at,
                        stage=case.stage,
                    )
                )
            ensure_standard_work_units(db, case)
            db.commit()
    finally:
        db.close()
