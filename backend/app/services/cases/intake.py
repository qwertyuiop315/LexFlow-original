"""新建案件：保存录入的事实和上传的材料，生成待确认的脱敏版本，此时不调用模型。"""

from __future__ import annotations

import hashlib

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from ... import models, schemas
from ...clock import utc_now
from ...utils import log_event, to_json
from ..document_files import PreparedUpload, prepare_upload
from ..document_intake import persist_prepared_document
from ..redaction_records import create_redaction_record
from ..storage import StorageError, get_storage_service
from ..versioning import advance_material_version
from ..work_units.provisioning import ensure_ai_case_workflow, ensure_case_workflow


def create_case(db: Session, payload: schemas.CaseCreate) -> models.Case:
    case = models.Case(**payload.model_dump())
    if not case.raw_facts:
        case.raw_facts = case.summary
    db.add(case)
    db.commit()
    db.refresh(case)
    ensure_case_workflow(db, case)
    if (case.raw_facts or "").strip():
        source_text = case.raw_facts.strip()
        source_bytes = source_text.encode("utf-8")
        document = models.Document(
            case_id=case.id,
            filename="案件原始事实.txt",
            original_filename="案件原始事实.txt",
            file_type="txt",
            mime_type="text/plain",
            file_size=len(source_bytes),
            checksum=hashlib.sha256(source_bytes).hexdigest(),
            storage_provider="case_raw_facts",
            raw_text=source_text,
            processing_status="ready",
            parsed_json=to_json({"file_name": "案件原始事实.txt", "source": "case_raw_facts"}),
            updated_at=utc_now(),
        )
        db.add(document)
        db.flush()
        advance_material_version(
            db,
            case.id,
            reason="创建案件时录入原始事实",
            source="case_create_raw_facts",
        )
        create_redaction_record(db, case, document)
    log_event(db, case.id, "case_created", "案件已创建", {"title": case.title})
    db.commit()
    return case


def create_ai_case(
    db: Session,
    *,
    title: str,
    claimant: str,
    employer: str,
    case_type: str,
    fact_text: str,
    claims: str,
    defenses: str,
    procedural_posture: str,
    files: list[UploadFile],
) -> models.Case:
    """先校验全部文件再建案件；单份材料入库失败只记事件，不让整个案件建不成。"""
    if not fact_text.strip() and not files:
        raise HTTPException(status_code=400, detail="请粘贴案件事实或至少上传一份材料")
    prepared_files: list[PreparedUpload] = []
    try:
        for file in files:
            prepared_files.append(prepare_upload(file))
        checksums = [item.checksum for item in prepared_files]
        if len(checksums) != len(set(checksums)):
            raise HTTPException(status_code=409, detail="本次选择中包含内容相同的重复文件")
    except Exception:
        for prepared in prepared_files:
            prepared.close()
        raise
    try:
        storage = get_storage_service()
    except StorageError:
        for prepared in prepared_files:
            prepared.close()
        raise HTTPException(status_code=503, detail="文件存储服务配置不完整") from None

    case = models.Case(
        title=title.strip(),
        claimant=claimant.strip() or "待识别",
        employer=employer.strip() or "待识别",
        summary=fact_text.strip(),
        raw_facts=fact_text.strip(),
        claims=claims.strip(),
        defenses=defenses.strip(),
        procedural_posture=procedural_posture.strip(),
        case_type=case_type.strip() or "其他",
        status="fact_review",
        stage="事实确认",
        next_action="确认 AI 提取的案件事实后进入争点识别。",
        workflow_mode="ai_case",
    )
    db.add(case)
    try:
        db.commit()
        db.refresh(case)
    except Exception:
        db.rollback()
        for prepared in prepared_files:
            prepared.close()
        raise
    if fact_text.strip():
        inline_bytes = fact_text.strip().encode("utf-8")
        inline_document = models.Document(
            case_id=case.id,
            filename="现场输入案件事实.txt",
            original_filename="现场输入案件事实.txt",
            file_type="txt",
            mime_type="text/plain",
            file_size=len(inline_bytes),
            checksum=hashlib.sha256(inline_bytes).hexdigest(),
            storage_provider="inline_text",
            raw_text=fact_text.strip(),
            processing_status="ready",
            parsed_json=to_json({"file_name": "现场输入案件事实.txt", "source": "现场粘贴"}),
        )
        db.add(inline_document)
        try:
            db.flush()
            advance_material_version(
                db,
                case.id,
                reason="新建 AI 案件时录入现场事实",
                source="ai_case_inline_text",
            )
            create_redaction_record(db, case, inline_document)
            db.commit()
        except Exception:
            db.rollback()
            for prepared in prepared_files:
                prepared.close()
            raise
    for prepared in prepared_files:
        try:
            document = persist_prepared_document(db, case.id, prepared, storage)
            log_event(
                db,
                case.id,
                "document_uploaded",
                f"已持久保存材料：{document.original_filename}",
                {"document_id": document.id, "processing_status": document.processing_status},
            )
        except HTTPException as exc:
            log_event(
                db,
                case.id,
                "document_upload_failed",
                "一份案件材料未能完成持久化",
                {"status_code": exc.status_code},
            )
        # 下一份材料入库失败时会回滚，这一份的事件要先提交。
        db.commit()
    unit = ensure_ai_case_workflow(db, case)[0]
    # Fact extraction must never start until every current material has an
    # explicitly confirmed redacted version. The fact panel starts this unit
    # after redaction confirmation, where running state and retries are visible.
    unit.status = "待处理"
    unit.output_json = to_json(
        {
            "waiting_for": "redaction_confirmation",
            "input_snapshot": {
                "material_version": case.material_version,
                "fact_version": case.fact_version,
                "issue_version": case.issue_version,
            },
        }
    )
    log_event(
        db,
        case.id,
        "ai_case_created",
        "已保存原始材料，等待确认脱敏版本后开始事实整理",
        {"work_unit_id": unit.id, "redaction_required": True},
    )
    db.commit()
    db.refresh(case)
    return case
