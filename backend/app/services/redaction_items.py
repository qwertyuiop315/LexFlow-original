"""逐项调整脱敏结果：新增、修改、删除或批量接受敏感项，改动后版本回到草稿待重新确认。"""

from __future__ import annotations

from dataclasses import replace

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from .redaction import RedactionService, entity_policy
from .redaction_records import (
    add_redaction_trace,
    case_subject_aliases,
    fork_confirmed_redaction,
    invalidate_confirmed_redaction,
    redaction_candidates,
    refresh_redaction_preview,
)


def add_redaction_item(
    db: Session, record: models.RedactionRecord, payload: schemas.RedactionItemCreate
) -> models.RedactionRecord:
    record, _ = fork_confirmed_redaction(
        db,
        record,
        reason="从已确认版本新增敏感项",
        source="redaction_item_added",
    )
    service = RedactionService()
    try:
        candidate = service.manual_item(
            record.document.raw_text or "",
            start_offset=payload.start_offset,
            end_offset=payload.end_offset,
            entity_type=payload.entity_type,
            replacement=payload.replacement,
            action=payload.action,
            confidence=payload.confidence,
            rule_code=payload.rule_code,
            canonical_entity_id=payload.canonical_entity_id,
        )
        if candidate.action == "consistent_alias":
            aliases = case_subject_aliases(db, record.case_id)
            existing_alias = aliases.get(candidate.canonical_entity_id or "") or aliases.get(
                candidate.original_fingerprint
            )
            if existing_alias and payload.replacement and payload.replacement != existing_alias:
                raise ValueError("同一案件内相同实体必须使用既有占位符")
            if existing_alias:
                candidate = replace(candidate, replacement=existing_alias)
            elif not payload.replacement:
                replacement = service.create_alias(candidate.entity_type, aliases.values())
                candidate = replace(candidate, replacement=replacement)
        service.validate(
            record.document.raw_text or "", [*redaction_candidates(record.items), candidate]
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    item = models.RedactionItem(
        redaction_id=record.id,
        entity_type=candidate.entity_type,
        canonical_entity_id=candidate.canonical_entity_id,
        risk_level=candidate.risk_level,
        detection_method=candidate.detection_method,
        requires_confirmation=candidate.requires_confirmation,
        start_offset=candidate.start_offset,
        end_offset=candidate.end_offset,
        replacement=candidate.replacement,
        action=candidate.action,
        confidence=candidate.confidence,
        rule_code=candidate.rule_code,
        review_status=payload.review_status,
        original_fingerprint=candidate.original_fingerprint,
    )
    db.add(item)
    db.flush()
    refresh_redaction_preview(record)
    invalidate_confirmed_redaction(
        db,
        record,
        reason="已确认脱敏版本新增敏感项",
        source="redaction_item_added",
    )
    if record.status != "draft":
        record.status = "draft"
    add_redaction_trace(
        db, record, action="新增脱敏项", reason="人工新增或补充敏感项", item_id=item.id
    )
    db.commit()
    db.refresh(record)
    return record


def update_redaction_item(
    db: Session,
    record: models.RedactionRecord,
    item_id: int,
    payload: schemas.RedactionItemUpdate,
) -> models.RedactionRecord:
    """改动案件内统一代称时，其他材料里的同一主体要一起改，否则同一个人会出现两个代称。"""
    record, item_ids = fork_confirmed_redaction(
        db,
        record,
        reason="从已确认版本修改敏感项",
        source="redaction_item_updated",
    )
    current_item_id = item_ids.get(item_id, item_id)
    item = (
        db.query(models.RedactionItem)
        .filter(
            models.RedactionItem.id == current_item_id,
            models.RedactionItem.redaction_id == record.id,
        )
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="未找到脱敏项")
    changes = payload.model_dump(exclude_unset=True)
    target_type = changes.get("entity_type", item.entity_type)
    policy = entity_policy(target_type)
    if "entity_type" in changes:
        changes.update(
            risk_level=policy.risk_level,
            detection_method="USER",
            requires_confirmation=policy.requires_confirmation,
        )
    target_canonical = changes.get("canonical_entity_id", item.canonical_entity_id)
    aliases = case_subject_aliases(db, record.case_id)
    if target_canonical and "replacement" not in changes and aliases.get(target_canonical):
        changes["replacement"] = aliases[target_canonical]
    replacement = changes.get("replacement", item.replacement)
    if not replacement:
        replacement = RedactionService().create_alias(target_type, aliases.values())
        changes["replacement"] = replacement
    if replacement == (record.document.raw_text or "")[item.start_offset : item.end_offset]:
        raise HTTPException(status_code=422, detail="替换占位符不得与原文相同")
    for field, value in changes.items():
        setattr(item, field, value)
    revised_peer_records: list[models.RedactionRecord] = []
    if target_canonical and item.action == "consistent_alias":
        peer_items = (
            db.query(models.RedactionItem)
            .join(models.RedactionRecord)
            .filter(
                models.RedactionRecord.case_id == record.case_id,
                models.RedactionRecord.status.notin_(["superseded", "cancelled"]),
                models.RedactionRecord.source_material_version == record.case.material_version,
                models.RedactionItem.canonical_entity_id == target_canonical,
                models.RedactionItem.id != item.id,
            )
            .all()
        )
        peer_records = {peer.redaction for peer in peer_items if peer.redaction_id != record.id}
        for peer_record in peer_records:
            editable_peer, peer_item_ids = fork_confirmed_redaction(
                db,
                peer_record,
                reason="同一 canonical entity 的占位符被人工修改",
                source="redaction_canonical_alias_updated",
            )
            for peer in peer_items:
                if peer.redaction_id != peer_record.id:
                    continue
                editable_item_id = peer_item_ids.get(peer.id, peer.id)
                editable_item = db.get(models.RedactionItem, editable_item_id)
                if editable_item:
                    editable_item.replacement = replacement
            refresh_redaction_preview(editable_peer)
            revised_peer_records.append(editable_peer)
    try:
        RedactionService().validate(
            record.document.raw_text or "", redaction_candidates(record.items)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    refresh_redaction_preview(record)
    if revised_peer_records:
        current_material_version = record.case.material_version
        record.source_material_version = current_material_version
        for peer_record in revised_peer_records:
            peer_record.source_material_version = current_material_version
    invalidate_confirmed_redaction(
        db,
        record,
        reason="已确认脱敏版本修改敏感项",
        source="redaction_item_updated",
    )
    if record.status != "draft":
        record.status = "draft"
    add_redaction_trace(
        db, record, action="修改脱敏项", reason="人工复核后调整脱敏规则或保留状态", item_id=item.id
    )
    db.commit()
    db.refresh(record)
    return record


def delete_redaction_item(
    db: Session, record: models.RedactionRecord, item_id: int
) -> models.RedactionRecord:
    record, item_ids = fork_confirmed_redaction(
        db,
        record,
        reason="从已确认版本删除敏感项",
        source="redaction_item_deleted",
    )
    current_item_id = item_ids.get(item_id, item_id)
    item = (
        db.query(models.RedactionItem)
        .filter(
            models.RedactionItem.id == current_item_id,
            models.RedactionItem.redaction_id == record.id,
        )
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="未找到脱敏项")
    record.items.remove(item)
    db.delete(item)
    db.flush()
    refresh_redaction_preview(record)
    invalidate_confirmed_redaction(
        db,
        record,
        reason="已确认脱敏版本删除敏感项",
        source="redaction_item_deleted",
    )
    if record.status != "draft":
        record.status = "draft"
    add_redaction_trace(
        db, record, action="删除脱敏项", reason="人工确认该识别项不需要脱敏", item_id=item_id
    )
    db.commit()
    db.refresh(record)
    return record


def batch_accept_redaction_items(
    db: Session, record: models.RedactionRecord, review_status: str
) -> models.RedactionRecord:
    record, _ = fork_confirmed_redaction(
        db,
        record,
        reason="从已确认版本批量调整敏感项",
        source="redaction_items_batch_updated",
    )
    accepted = 0
    for item in record.items:
        if item.rule_code != "manual" and item.confidence >= 0.85 and item.action != "keep":
            item.review_status = review_status
            accepted += 1
    refresh_redaction_preview(record)
    invalidate_confirmed_redaction(
        db,
        record,
        reason="已确认脱敏版本批量调整敏感项",
        source="redaction_items_batch_updated",
    )
    if record.status != "draft":
        record.status = "draft"
    add_redaction_trace(
        db, record, action="批量接受脱敏项", reason=f"人工批量接受 {accepted} 条高置信度规则"
    )
    db.commit()
    db.refresh(record)
    return record
