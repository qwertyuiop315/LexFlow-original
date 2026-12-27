"""把数据库对象整理成接口响应用的字典；事实与争点的字典也用作模型输入快照。"""

from __future__ import annotations

import os

from sqlalchemy.orm import Session

from . import models, schemas
from .services.llm.config import LLM_PROVIDERS, get_active_provider
from .services.redaction import entity_policy
from .services.redaction_gateway import document_text_checksum
from .services.secret_store import SecretResolution, resolve_provider_secret
from .utils import from_json, split_tags


def serialize_document(document: models.Document) -> dict:
    return {
        "id": document.id,
        "case_id": document.case_id,
        "filename": document.filename,
        "file_type": document.file_type,
        "raw_text": document.raw_text,
        "parsed_json": from_json(document.parsed_json, {}),
        "uploaded_at": document.uploaded_at,
        "original_filename": document.original_filename,
        "mime_type": document.mime_type,
        "file_size": document.file_size,
        "checksum": document.checksum,
        "storage_provider": document.storage_provider,
        "storage_key": document.storage_key,
        "processing_status": document.processing_status,
        "extraction_error": document.extraction_error,
        "updated_at": document.updated_at or document.uploaded_at,
    }


def serialize_work_unit(unit: models.WorkUnit) -> dict:
    return {
        "id": unit.id,
        "case_id": unit.case_id,
        "code": unit.code,
        "title": unit.title,
        "sequence": unit.sequence,
        "status": unit.status,
        "description": unit.description,
        "input_json": from_json(unit.input_json, {}),
        "output_json": from_json(unit.output_json, {}),
        "ai_output_id": unit.ai_output_id,
        "parent_issue_id": unit.parent_issue_id,
        "version": unit.version,
        "reviewer": unit.reviewer,
        "reviewed_at": unit.reviewed_at,
        "created_at": unit.created_at,
        "updated_at": unit.updated_at,
    }


def serialize_fact(item: models.CaseFact) -> dict:
    return {
        "id": item.id,
        "case_id": item.case_id,
        "work_unit_id": item.work_unit_id,
        "category": item.category,
        "ai_fact": item.ai_fact,
        "human_fact": item.human_fact,
        "source_document": item.source_document,
        "status": item.status,
        "confidence": item.confidence,
        "material_version": item.material_version,
        "fact_version": item.fact_version,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def serialize_issue(item: models.CaseIssue) -> dict:
    return {
        "id": item.id,
        "case_id": item.case_id,
        "work_unit_id": item.work_unit_id,
        "title": item.title,
        "description": item.description,
        "analysis_hint": item.analysis_hint,
        "issue_type": item.issue_type or "一般法律争点",
        "elements": from_json(item.elements_json, []),
        "burden_of_proof": from_json(item.burden_of_proof_json, []),
        "source": item.source,
        "status": item.status,
        "importance": item.importance,
        "related_facts": from_json(item.related_facts, []),
        "related_fact_ids": [str(value) for value in from_json(item.related_fact_ids, [])],
        "fact_version": item.fact_version,
        "issue_version": item.issue_version,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def serialize_output(output: models.AIOutput, db: Session | None = None) -> dict:
    meta = from_json(output.meta_json, {})
    llm = meta.get("llm") or (meta.get("structured") or {}).get("_llm", {})
    reviewed_content = output.content
    if db is not None:
        trace = (
            db.query(models.DecisionTrace)
            .filter(
                models.DecisionTrace.ai_output_id == output.id,
                models.DecisionTrace.action == "修改",
            )
            .order_by(
                models.DecisionTrace.created_at.desc(),
                models.DecisionTrace.id.desc(),
            )
            .first()
        )
        if trace and trace.human_revision:
            reviewed_content = trace.human_revision
    return {
        "id": output.id,
        "case_id": output.case_id,
        "output_type": output.output_type,
        "title": output.title,
        "content": output.content,
        "reviewed_content": reviewed_content,
        "meta_json": meta,
        "execution_mode": llm.get(
            "execution_mode", "fallback" if llm.get("provider") == "local-fallback" else "llm"
        ),
        "work_unit_id": output.work_unit_id,
        "review_status": output.review_status,
        "version": output.version,
        "material_version": output.material_version,
        "fact_version": output.fact_version,
        "issue_version": output.issue_version,
        "analysis_version": output.analysis_version,
        "report_version": output.report_version,
        "input_snapshot_json": from_json(output.input_snapshot_json, {}),
        "created_at": output.created_at,
    }


def serialize_trace(trace: models.DecisionTrace) -> dict:
    return {
        "id": trace.id,
        "case_id": trace.case_id,
        "ai_output_id": trace.ai_output_id,
        "ai_suggestion": trace.ai_suggestion,
        "human_revision": trace.human_revision,
        "revision_reason": trace.revision_reason,
        "tags": split_tags(trace.tags),
        "work_unit_id": trace.work_unit_id,
        "action": trace.action,
        "object_type": trace.object_type,
        "object_id": trace.object_id,
        "created_at": trace.created_at,
    }


def serialize_memory(memory: models.LegalMemory) -> dict:
    return {
        "id": memory.id,
        "title": memory.title,
        "scenario": memory.scenario,
        "legal_issue": memory.legal_issue,
        "rule_summary": memory.rule_summary,
        "decision_pattern": memory.decision_pattern,
        "tags": split_tags(memory.tags),
        "source_trace_id": memory.source_trace_id,
        "source_work_unit_id": memory.source_work_unit_id,
        "category": memory.category,
        "status": memory.status,
        "review_reason": memory.review_reason,
        "created_at": memory.created_at,
    }


def serialize_workflow_event(event: models.WorkflowEvent) -> dict:
    return {
        "id": event.id,
        "event_type": event.event_type,
        "message": event.message,
        "payload_json": from_json(event.payload_json, {}),
        "created_at": event.created_at,
    }


def serialize_redaction_item(item: models.RedactionItem) -> dict:
    return {
        "id": item.id,
        "redaction_id": item.redaction_id,
        "entity_type": item.entity_type,
        "canonical_entity_id": item.canonical_entity_id,
        "risk_level": item.risk_level,
        "default_action": entity_policy(item.entity_type).default_action,
        "detection_method": item.detection_method,
        "requires_confirmation": bool(item.requires_confirmation),
        "start_offset": item.start_offset,
        "end_offset": item.end_offset,
        "replacement": item.replacement,
        "action": item.action,
        "confidence": float(item.confidence or 0),
        "rule_code": item.rule_code,
        "review_status": item.review_status,
        "original_fingerprint": item.original_fingerprint,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def serialize_redaction(record: models.RedactionRecord) -> dict:
    source_current = (
        document_text_checksum(record.document) == record.source_checksum
        and record.source_material_version == record.case.material_version
        and record.status not in {"stale", "superseded", "cancelled"}
    )
    return {
        "id": record.id,
        "case_id": record.case_id,
        "document_id": record.document_id,
        "source_checksum": record.source_checksum,
        "version": record.version,
        "status": record.status,
        "redacted_text": record.redacted_text,
        "analysis_mode": record.analysis_mode,
        "detection_mode": record.detection_mode,
        "policy": record.policy,
        "error_code": record.error_code,
        "error_message": record.error_message,
        "source_material_version": record.source_material_version,
        "confirmed_at": record.confirmed_at,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
        "source_current": source_current,
        "items": [
            serialize_redaction_item(item)
            for item in sorted(record.items, key=lambda value: (value.start_offset, value.id))
        ],
    }


def serialize_llm_settings(db: Session) -> schemas.LLMSettingsOut:
    active = get_active_provider(db=db)
    providers = []
    for definition in LLM_PROVIDERS.values():
        secret = resolve_provider_secret(
            db,
            provider=definition.code,
            environment=os.environ,
            environment_key=definition.key_env,
        )
        providers.append(
            schemas.LLMProviderOption(
                code=definition.code,
                label=definition.label,
                default_model=definition.default_model,
                configured=secret.configured,
                key_source=secret.source,
                key_hint=secret.hint,
            )
        )
    return schemas.LLMSettingsOut(
        provider=active.name,
        model=active.model,
        source="database" if active.source == "database" else "environment",
        providers=providers,
    )


def serialize_llm_api_key(provider: str, secret: SecretResolution) -> schemas.LLMApiKeyStatus:
    """只给来源和尾号提示，密钥本身永远不返回。"""
    return schemas.LLMApiKeyStatus(
        provider=provider,
        configured=secret.configured,
        key_source=secret.source,
        key_hint=secret.hint,
    )
