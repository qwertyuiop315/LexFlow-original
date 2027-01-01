"""Durable, bounded reading of the current confirmed copies only.

Each step owns one short database reservation. The provider runs outside a
transaction. A revision fence rejects late writes after cancellation or takeover.
"""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from ...clock import utc_now
from ...models import Document, ReadingPart, ReadingRun
from ...utils import to_json
from ..llm.config import get_active_provider
from ..llm.gateway import LLMGatewayError, reading_budget
from ..lookup import require_case, require_case_work_unit
from ..redaction_gateway import RedactionInputRequiredError, confirmed_redacted_material
from . import segments
from .extraction import save_fact_drafts

# The material is charged by UTF-8 bytes. Reserve extra space for instructions,
# schema, chat framing and completion, even if a provider returns no usage.
OUTPUT = 4096
OVERHEAD = 6144 + OUTPUT
LEASE_SECONDS = 120
MIN_SPLIT = 256
FINISHED = {"completed", "partial", "cancelled", "stale"}


def _scope(db, case_id, unit_id):
    case = require_case(db, case_id)
    unit = require_case_work_unit(db, case_id, unit_id)
    if unit.code != "fact_extraction" or case.workflow_mode != "ai_case":
        raise HTTPException(409, "分段阅卷仅用于 AI 案件事实整理。")
    return case, unit


def _snapshot(provider, case, unit, material, limit, *, unit_version=None):
    basis = [
        segments.PROMPT_VERSION,
        limit,
        case.id,
        case.case_type,
        case.material_version,
        case.fact_version,
        unit.id,
        unit.version if unit_version is None else unit_version,
        provider.name,
        provider.model,
        provider.base_url,
        bool(provider.api_key),
        material.references,
        [hashlib.sha256(text.encode()).hexdigest() for text in material.documents],
    ]
    return hashlib.sha256(to_json(basis).encode()).hexdigest()


def preview(db, case_id, unit_id, limit):
    case, unit = _scope(db, case_id, unit_id)
    if unit.status == "运行中":
        raise HTTPException(409, "已有单次整理正在运行。")
    try:
        material = confirmed_redacted_material(db, case)
    except RedactionInputRequiredError as exc:
        raise HTTPException(409, {"code": exc.code, "message": str(exc)}) from exc
    ranges = [
        (i, start, end)
        for i, text in enumerate(material.documents)
        for start, end in segments.plan(text, limit)
    ]
    count = len(ranges)
    return {
        "snapshot": _snapshot(get_active_provider(db=db), case, unit, material, limit),
        "documents": len(material.documents),
        "characters": sum(map(len, material.documents)),
        "segments": count,
        "estimated_tokens": sum(map(segments.estimate, material.documents)) + count * OVERHEAD,
        "estimated_calls": count,
        "limit": limit,
        "requires_reading": len(material.text) > 14000,
        "unit_version": unit.version,
    }, ranges


def view(run):
    result = json.loads(run.plan_json)
    result.update(
        {
            k: getattr(run, k)
            for k in (
                "id",
                "status",
                "done",
                "covered",
                "calls",
                "tokens",
                "max_calls",
                "max_tokens",
                "fallback",
                "facts",
                "message",
            )
        }
    )
    if run.status == "running" and run.lease_until and run.lease_until <= utc_now():
        result.update(status="failed", message="分段调用中断，已保留进度。可继续当前段。")
    return result


def _finish(run, status, message):
    run.status = status
    run.message = message
    run.lease_until = None
    if status in FINISHED:
        run.active_unit = None


def _save(db, run):
    db.flush()
    result = view(run)
    db.commit()
    return result


def _matches(db, case, unit, run):
    try:
        material = confirmed_redacted_material(db, case)
    except RedactionInputRequiredError:
        return None
    plan = json.loads(run.plan_json)
    expected = plan["unit_version"]
    completed = run.status in {"completed", "partial"}
    if unit.version != expected + int(completed):
        return None
    provider = get_active_provider(db=db)
    if (
        _snapshot(provider, case, unit, material, plan["limit"], unit_version=expected)
        == run.snapshot
    ):
        return material, provider
    return None


def _current(db, case, unit, run):
    current = _matches(db, case, unit, run)
    if current:
        return current
    _finish(run, "stale", "案卷、脱敏确认、模型配置或事实版本已变化，请重新预估。")
    return None


def latest(db, case_id, unit_id):
    case, unit = _scope(db, case_id, unit_id)
    run = (
        db.query(ReadingRun)
        .filter_by(case_id=case_id, unit_id=unit_id)
        .order_by(ReadingRun.id.desc())
        .first()
    )
    if not run:
        return None
    info = view(run)
    if run.status not in {"cancelled", "stale"} and not _matches(db, case, unit, run):
        info.update(status="stale", message="上次进度属于旧版材料或配置，请重新预估。")
    return info


def guard_direct(db, case, unit):
    """Retire an obsolete checkpoint before the short-document workflow runs."""
    run = db.query(ReadingRun).filter_by(active_unit=unit.id, case_id=case.id).first()
    if not run:
        return
    _claim(db, run)
    if _matches(db, case, unit, run):
        db.rollback()
        raise HTTPException(
            409, detail={"code": "LONG_READ_REQUIRED", "message": "请继续或取消已有的分段任务。"}
        )
    _finish(run, "stale", "案卷已变化，请重新预估。")


def start(db, case_id, unit_id, body):
    plan, ranges = preview(db, case_id, unit_id, body.limit)
    if body.snapshot != plan["snapshot"]:
        raise HTTPException(409, "预估已失效，请重新预估。")
    old = db.query(ReadingRun).filter_by(active_unit=unit_id, case_id=case_id).first()
    if old:
        if old.snapshot == body.snapshot:
            return view(old)
        old_plan = json.loads(old.plan_json)
        current, _ = preview(db, case_id, unit_id, old_plan["limit"])
        if old.snapshot == current["snapshot"]:
            raise HTTPException(409, "请先取消已有任务再更改分段。")
        _claim(db, old)
        _finish(old, "stale", "新快照已取代原任务。")
        db.flush()
    run = ReadingRun(
        case_id=case_id,
        unit_id=unit_id,
        active_unit=unit_id,
        plan_json=to_json(plan),
        snapshot=body.snapshot,
        status="ready",
        max_calls=body.max_calls,
        max_tokens=body.max_tokens,
    )
    run.parts = [ReadingPart(ordinal=i, begin_at=a, end_at=b) for i, a, b in ranges]
    db.add(run)
    try:
        return _save(db, run)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "此整理任务已启动，请刷新进度。") from exc


def _claim(db, run):
    prior = run.revision
    changed = (
        db.query(ReadingRun)
        .filter_by(id=run.id, revision=prior)
        .update({"revision": prior + 1}, synchronize_session=False)
    )
    if changed != 1:
        db.rollback()
        raise HTTPException(409, "任务已由其他窗口更新，请刷新。")
    db.refresh(run)


def _load(db, case_id, unit_id, run_id):
    case, unit = _scope(db, case_id, unit_id)
    run = db.query(ReadingRun).filter_by(id=run_id, case_id=case_id, unit_id=unit_id).first()
    if not run:
        raise HTTPException(404, "未找到本案阅卷任务。")
    return case, unit, run


def control(db, case_id, unit_id, run_id, action, budget=None):
    case, unit, run = _load(db, case_id, unit_id, run_id)
    if run.status in FINISHED:
        return view(run)
    if action == "resume" and view(run)["status"] not in {"paused", "failed", "budget", "ready"}:
        raise HTTPException(409, "当前分段仍在执行。")
    _claim(db, run)
    if action == "cancel":
        _finish(run, "cancelled", "任务已取消，未完成结果不会写入事实草稿。")
        db.query(ReadingPart).filter_by(run_id=run.id).delete()
    elif not _current(db, case, unit, run):
        pass
    elif action == "pause":
        _finish(run, "paused", "已暂停。中断的请求仍计入预算，继续时会重读未保存段。")
    elif action == "resume":
        if budget.max_calls < run.calls or budget.max_tokens < run.tokens:
            raise HTTPException(422, "新预算不能低于已预留用量。")
        run.max_calls, run.max_tokens = budget.max_calls, budget.max_tokens
        _finish(run, "ready", "")
    return _save(db, run)


def _split(run, part):
    if part.end_at - part.begin_at <= MIN_SPLIT:
        _finish(run, "failed", "短段仍超出输出容量，请人工核对或调整模型后重新预估。")
        return
    split = (part.begin_at + part.end_at) // 2
    run.parts.append(ReadingPart(ordinal=part.ordinal, begin_at=split, end_at=part.end_at))
    part.end_at = split
    plan = json.loads(run.plan_json)
    plan["segments"] += 1
    run.plan_json = to_json(plan)
    _finish(run, "ready", "该段输出已达上限，将拆成两段补读。")


def _aggregate(db, case, unit, run, material):
    facts, pending, timeline, summaries, execution = {}, {}, [], [], {}
    heads = [0] * len(material.documents)
    raw_same = [
        db.get(Document, ref["document_id"]).raw_text == text
        for ref, text in zip(material.references, material.documents, strict=True)
    ]
    parts = (
        db.query(ReadingPart)
        .filter_by(run_id=run.id)
        .order_by(ReadingPart.ordinal, ReadingPart.begin_at)
        .all()
    )
    for part in parts:
        i = part.ordinal
        text = material.documents[i]
        if (
            part.begin_at != heads[i]
            or not part.result
            or not part.begin_at < part.end_at <= len(text)
        ):
            raise ValueError("invalid interval")
        heads[i] = part.end_at
        result = json.loads(part.result)
        info = result["_llm"]
        execution = {
            key: info.get(key) for key in ("provider", "model", "execution_mode", "provider_mode")
        }
        section = text[part.begin_at : part.end_at]
        ref = material.references[i]
        for item in result["key_facts"]:
            quote = item["quote"]
            offset = section.find(quote)
            if not quote.strip() or offset < 0:
                raise ValueError("invalid quote")
            repeated = section.find(quote, offset + 1) >= 0
            start = part.begin_at + offset
            end = start + len(quote)
            anchor = {
                "document_id": ref["document_id"],
                "redaction_id": ref["redaction_id"],
                "version": ref["redaction_version"],
                "quote": quote,
                "start": start if not repeated else None,
                "end": end if not repeated else None,
                "range": [part.begin_at, part.end_at],
            }
            if raw_same[i] and not repeated:
                anchor.update(raw_start=start, raw_end=end)
            locator = (
                f"片段 {part.begin_at + 1}–{part.end_at} 内多处匹配"
                if repeated
                else f"字符 {start + 1}–{end}"
            )
            source = f"材料 #{ref['document_id']} · 脱敏 V{ref['redaction_version']} · {locator}"
            # Identical propositions retain all sources. Never merge by substring.
            entry = facts.setdefault(
                item["content"].strip(), {**item, "anchors": [], "source": source}
            )
            entry["anchors"].append(anchor)
        for value in result.get("pending_facts", []):
            if value.strip():
                pending[value.strip()] = None
        timeline.extend(result.get("timeline", []))
        if result.get("case_summary"):
            summaries.append(result["case_summary"])
    if heads != list(map(len, material.documents)) or sum(heads) != run.covered:
        raise ValueError("incomplete coverage")
    if run.fallback:
        execution.update(
            execution_mode="fallback",
            provider_mode="LOCAL_FALLBACK",
            provider="mixed" if run.fallback < run.done else "local-fallback",
            model=None,
        )
    run.facts = len(facts)
    no_content = not facts and not pending
    if no_content:
        pending["未提取到可定位的事实，请人工核对原件。"] = None
    if run.fallback:
        _finish(
            run, "partial", f"{run.fallback} 段使用备用摘录，请逐项核对，不能视为完整 AI 分析。"
        )
    elif not facts:
        _finish(run, "partial", "未提取到可定位的事实，请人工核对。")
    else:
        _finish(run, "completed", "分段读取完成，事实草稿待人工复核。")
    result = {
        "case_summary": summaries[0] if len(parts) == 1 and summaries else "",
        "parties": {},
        "key_facts": list(facts.values()),
        "pending_facts": list(pending),
        "timeline": timeline,
        "fact_confidence": "待核验",
        "_llm": execution,
        "reading": view(run),
    }
    save_fact_drafts(db, case, unit, material, result)


def step(db, case_id, unit_id, run_id):
    case, unit, run = _load(db, case_id, unit_id, run_id)
    expired = run.status == "running" and run.lease_until and run.lease_until <= utc_now()
    if run.status != "ready" and not expired:
        if run.status == "running":
            raise HTTPException(409, "该段已有执行者，请稍后刷新进度。")
        return view(run)
    _claim(db, run)
    current = _current(db, case, unit, run)
    if not current:
        return _save(db, run)
    material, provider = current
    part = (
        db.query(ReadingPart)
        .filter_by(run_id=run.id, result=None)
        .order_by(ReadingPart.ordinal, ReadingPart.begin_at)
        .first()
    )
    if not part:
        _finish(run, "failed", "分段清单不完整，请取消并重新预估。")
        return _save(db, run)
    text = material.documents[part.ordinal][part.begin_at : part.end_at]
    charge = segments.estimate(text) + OVERHEAD
    if run.calls >= run.max_calls or run.tokens + charge > run.max_tokens:
        _finish(run, "budget", f"下一段需 1 次调用、预留 {charge} Token，请调整累计预算后继续。")
        return _save(db, run)
    run.calls += 1
    run.tokens += charge
    run.status = "running"
    run.message = "正在读取下一段。"
    run.lease_until = utc_now() + timedelta(seconds=LEASE_SECONDS)
    revision, part_id, case_type = run.revision, part.id, case.case_type
    db.commit()

    failure = None
    try:
        with reading_budget(OUTPUT, provider):
            result = segments.extract(case_type, text)
    except LLMGatewayError as exc:
        failure = exc.code or "provider_error"
    except Exception:
        failure = "provider_error"

    db.expire_all()
    case, unit, run = _load(db, case_id, unit_id, run_id)
    if run.revision != revision or run.status != "running":
        return view(run)
    _claim(db, run)
    current = _current(db, case, unit, run)
    if not current:
        return _save(db, run)
    material, _ = current
    part = db.query(ReadingPart).filter_by(id=part_id, run_id=run.id, result=None).one()
    if failure in {"schema_validation_failed", "segment_output_limit"} or (
        not failure and result["saturated"]
    ):
        _split(run, part)
    elif failure:
        _finish(
            run,
            "failed",
            "引文未通过校验，请重新读取该段。"
            if failure == "segment_quote_mismatch"
            else "本段未成功，已保留之前的进度。请检查模型连接和额度后继续。",
        )
    else:
        result["_llm"].pop("error", None)
        part.result = to_json(result)
        run.done += 1
        run.covered += len(text)
        run.fallback += int(result["_llm"].get("execution_mode") == "fallback")
        run.facts += len(result["key_facts"])
        _finish(run, "ready", "")
        if run.done == json.loads(run.plan_json)["segments"]:
            db.flush()
            try:
                _aggregate(db, case, unit, run, material)
            except (ValueError, KeyError, TypeError, IndexError):
                db.rollback()
                _, _, run = _load(db, case_id, unit_id, run_id)
                if run.revision != revision:
                    return view(run)
                _claim(db, run)
                _finish(run, "failed", "分段覆盖或引文校验失败，请取消并重新预估。")
    return _save(db, run)
