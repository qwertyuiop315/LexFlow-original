from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from ... import models
from ...database import SessionLocal
from .config import ProviderConfig, get_active_provider, get_runtime_provider

logger = logging.getLogger(__name__)

DEFAULT_LLM_TIMEOUT_SECONDS = 25.0
MAX_LLM_TIMEOUT_SECONDS = 45.0
_reading_provider: ContextVar[ProviderConfig | None] = ContextVar("reading_provider", default=None)
_reading_budget = ContextVar("reading_output_limit", default=0)


@contextmanager
def reading_budget(limit: int, provider: ProviderConfig | None = None):
    """Use exactly the provider checked when reserving this segment."""
    selected = _reading_provider.set(provider)
    token = _reading_budget.set(limit)
    try:
        yield
    finally:
        _reading_budget.reset(token)
        _reading_provider.reset(selected)


def llm_timeout_seconds(environment: Mapping[str, str] | None = None) -> float:
    """Return a bounded provider timeout suitable for a serverless request.

    The provider call must finish before the Vercel Function itself is
    terminated so LexFlow can persist a categorized timeout audit record and
    return a useful error to the reviewer.
    """

    values = environment if environment is not None else os.environ
    raw_value = values.get("LLM_REQUEST_TIMEOUT_SECONDS", "").strip()
    if not raw_value:
        return DEFAULT_LLM_TIMEOUT_SECONDS
    try:
        configured = float(raw_value)
    except ValueError:
        return DEFAULT_LLM_TIMEOUT_SECONDS
    return min(MAX_LLM_TIMEOUT_SECONDS, max(1.0, configured))


class LLMGatewayError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        code: str = "llm_execution_failed",
        attempts: int = 0,
        retryable: bool = True,
    ):
        super().__init__(message)
        self.code = code
        self.attempts = attempts
        self.retryable = retryable


def _provider_status_code(error: Exception) -> int | None:
    status_code = getattr(error, "status_code", None)
    if isinstance(status_code, int):
        return status_code
    response = getattr(error, "response", None)
    response_status = getattr(response, "status_code", None)
    return response_status if isinstance(response_status, int) else None


def classify_provider_error(error: Exception, provider_label: str) -> tuple[str, str, bool]:
    """Translate provider/transport failures into safe, actionable messages.

    Raw provider responses can contain request fragments, so only the category
    is exposed to the work unit and UI. The original exception remains in the
    server-side traceback chain.
    """
    status_code = _provider_status_code(error)
    error_name = type(error).__name__.lower()
    if status_code in {401, 403}:
        return (
            "llm_authentication_failed",
            f"{provider_label} 认证失败，请管理员检查服务端 API Key 和账户权限。",
            False,
        )
    if status_code == 402:
        return (
            "llm_quota_exhausted",
            f"{provider_label} 账户余额或调用额度不足，请管理员检查账户状态。",
            False,
        )
    if status_code == 429:
        return (
            "llm_rate_limited",
            f"{provider_label} 当前请求较多，请稍后重新整理。",
            True,
        )
    if status_code in {408, 504} or "timeout" in error_name:
        return (
            "llm_timeout",
            f"{provider_label} 响应超时，请稍后重新整理。",
            True,
        )
    if status_code in {400, 404, 405, 409, 415, 422}:
        return (
            "llm_request_rejected",
            f"{provider_label} 拒绝了当前请求，请管理员检查模型和接口配置。",
            False,
        )
    if status_code is not None and status_code >= 500:
        return (
            "llm_provider_unavailable",
            f"{provider_label} 服务暂时不可用，请稍后重新整理。",
            True,
        )
    if any(token in error_name for token in ("connection", "connect", "network")):
        return (
            "llm_connection_failed",
            f"暂时无法连接 {provider_label}，请稍后重新整理。",
            True,
        )
    return (
        "llm_execution_failed",
        f"{provider_label} 调用失败，请管理员查看服务端执行日志。",
        True,
    )


class LLMGateway:
    """The only transport entry point for general-purpose LLM tasks."""

    def __init__(self, *, db: Session | None = None):
        self.db = db

    def generate(
        self,
        *,
        messages: list[dict[str, str]],
        task_type: str,
        json_schema: dict[str, Any] | None = None,
        prompt_version: str | None = None,
        skill_name: str | None = None,
    ) -> tuple[str, dict[str, Any]]:
        config = _reading_provider.get() or (
            get_active_provider(db=self.db) if self.db is not None else get_runtime_provider()
        )
        if not config.api_key:
            self._audit(
                config,
                task_type,
                0,
                False,
                None,
                None,
                prompt_version,
                "missing_api_key",
                skill_name=skill_name,
            )
            raise LLMGatewayError(
                f"未配置 {config.label} API Key，请管理员完成服务端配置。",
                code="llm_not_configured",
                retryable=False,
            )
        started = time.monotonic()
        try:
            if config.protocol == "anthropic":
                content, usage = self._anthropic(config, messages, json_schema)
            else:
                content, usage = self._openai_compatible(config, messages, json_schema)
            latency = int((time.monotonic() - started) * 1000)
            limit = _reading_budget.get()
            truncated = bool(
                limit
                and (
                    usage.pop("output_truncated", False)
                    or (usage.get("completion_tokens") or 0) >= limit
                )
            )
            self._audit(
                config,
                task_type,
                latency,
                not truncated,
                usage.get("prompt_tokens"),
                usage.get("completion_tokens"),
                prompt_version,
                "segment_output_limit" if truncated else None,
                skill_name=skill_name,
            )
            if truncated:
                raise LLMGatewayError("分段输出已达上限。", code="segment_output_limit", attempts=1)
            return content, {
                "provider": config.name,
                "model": config.model,
                "latency_ms": latency,
                "usage": usage,
            }
        except LLMGatewayError:
            raise
        except Exception as exc:
            latency = int((time.monotonic() - started) * 1000)
            code, message, retryable = classify_provider_error(exc, config.label)
            self._audit(
                config,
                task_type,
                latency,
                False,
                None,
                None,
                prompt_version,
                code,
                skill_name=skill_name,
            )
            logger.warning(
                "LLM gateway failure provider=%s model=%s task=%s category=%s error=%s",
                config.name,
                config.model,
                task_type,
                code,
                type(exc).__name__,
            )
            raise LLMGatewayError(
                message,
                code=code,
                attempts=1,
                retryable=retryable,
            ) from exc

    @staticmethod
    def _openai_compatible(
        config: ProviderConfig, messages: list[dict[str, str]], schema: dict[str, Any] | None
    ) -> tuple[str, dict[str, int | None]]:
        from openai import OpenAI

        client = OpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
            timeout=llm_timeout_seconds(),
            # SDK retries can multiply the wall-clock timeout past the
            # serverless function budget. Workflow-level retries remain
            # explicit and auditable instead.
            max_retries=0,
        )
        request_messages = [dict(message) for message in messages]
        response_format: dict[str, Any] | None = None
        if schema:
            response_format = (
                {
                    "type": "json_schema",
                    "json_schema": {"name": "lexflow_output", "strict": True, "schema": schema},
                }
                if config.supports_json_schema
                else {"type": "json_object"}
            )
            if not config.supports_json_schema:
                # Providers such as DeepSeek implement JSON mode but not the
                # OpenAI strict json_schema response format. JSON mode alone
                # does not communicate the expected fields, and DeepSeek also
                # rejects the request unless the prompt explicitly mentions
                # JSON. Keep that compatibility rule inside the Gateway so all
                # structured legal tasks receive the same auditable contract.
                schema_instruction = (
                    "\n只返回一个符合以下 JSON Schema 的 JSON 对象，不要输出 Markdown、解释或额外字段：\n"
                    + json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
                )
                system_message = next(
                    (message for message in request_messages if message.get("role") == "system"),
                    None,
                )
                if system_message is None:
                    request_messages.insert(
                        0, {"role": "system", "content": schema_instruction.strip()}
                    )
                else:
                    system_message["content"] = (
                        system_message.get("content", "") + schema_instruction
                    )
        response = client.chat.completions.create(
            model=config.model,
            messages=request_messages,
            response_format=response_format,
            temperature=0,
            **({"max_tokens": _reading_budget.get()} if _reading_budget.get() else {}),
        )
        usage = getattr(response, "usage", None)
        return response.choices[0].message.content or "", {
            "prompt_tokens": getattr(usage, "prompt_tokens", None),
            "completion_tokens": getattr(usage, "completion_tokens", None),
            **(
                {"output_truncated": True}
                if _reading_budget.get()
                and getattr(response.choices[0], "finish_reason", None) == "length"
                else {}
            ),
        }

    @staticmethod
    def _anthropic(
        config: ProviderConfig, messages: list[dict[str, str]], schema: dict[str, Any] | None
    ) -> tuple[str, dict[str, int | None]]:
        import httpx

        system = "\n".join(
            message["content"] for message in messages if message["role"] == "system"
        )
        conversation = [message for message in messages if message["role"] != "system"]
        if schema:
            system += "\n只返回符合以下 JSON Schema 的 JSON 对象：" + json.dumps(
                schema, ensure_ascii=False
            )
        response = httpx.post(
            f"{config.base_url}/messages",
            headers={
                "x-api-key": config.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": config.model,
                "max_tokens": _reading_budget.get() or 8192,
                "temperature": 0,
                "system": system,
                "messages": conversation,
            },
            timeout=llm_timeout_seconds(),
        )
        response.raise_for_status()
        payload = response.json()
        blocks = payload.get("content") or []
        content = "".join(block.get("text", "") for block in blocks if block.get("type") == "text")
        usage = payload.get("usage") or {}
        return content, {
            "prompt_tokens": usage.get("input_tokens"),
            "completion_tokens": usage.get("output_tokens"),
            **(
                {"output_truncated": True}
                if _reading_budget.get()
                and payload.get("stop_reason") in {"max_tokens", "model_context_window_exceeded"}
                else {}
            ),
        }

    def _audit(
        self,
        config: ProviderConfig,
        task: str,
        latency: int,
        success: bool,
        prompt_tokens: int | None,
        completion_tokens: int | None,
        prompt_version: str | None,
        error_code: str | None,
        *,
        skill_name: str | None = None,
    ) -> None:
        owns_session = self.db is None
        db = self.db or SessionLocal()
        try:
            db.add(
                models.AIExecutionLog(
                    task_type=task,
                    provider=config.name,
                    model=config.model,
                    latency_ms=latency,
                    success=success,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    prompt_version=prompt_version,
                    error_code=error_code,
                    skill_name=skill_name,
                    execution_mode="llm",
                )
            )
            if owns_session:
                # Owned session: we may commit the audit record alone.
                db.commit()
            else:
                # Shared caller session: only flush so the audit is persisted
                # with the caller's transaction, never pre-commit the caller's
                # incomplete business changes.
                db.flush()
        except Exception:
            db.rollback()
            logger.exception("Unable to persist AI execution audit metadata")
        finally:
            if owns_session:
                db.close()


def generate_structured(
    *,
    task: str,
    instructions: str,
    context: str,
    schema: dict[str, Any],
    fallback: Callable[[], dict[str, Any]],
    output_model: type[BaseModel],
    prompt_version: str | None = None,
) -> dict[str, Any]:
    validation_error = ""
    # Reading retries must first acquire another persisted budget reservation.
    max_attempts = 1 if _reading_budget.get() else 2
    for attempt in range(1, max_attempts + 1):
        messages = [
            {
                "role": "system",
                "content": "你是法律案件分析助理。只根据给出的案件材料工作，不编造事实；不确定时应明确标注。"
                + instructions
                + (f"\n上一次输出未通过校验：{validation_error}" if validation_error else ""),
            },
            {"role": "user", "content": context},
        ]
        try:
            skill_arg = {"skill_name": _skill_name_from_task(task)}
            content, meta = LLMGateway().generate(
                messages=messages,
                task_type=task,
                json_schema=schema,
                prompt_version=prompt_version,
                **skill_arg,
            )
            payload = output_model.model_validate(json.loads(content)).model_dump()
            payload["_llm"] = {
                **meta,
                "execution_mode": "llm",
                "provider_mode": "REAL_LLM",
                "mode": "AI 实时生成",
                "attempts": attempt,
                "prompt_version": prompt_version,
            }
            return payload
        except (json.JSONDecodeError, ValidationError, KeyError, TypeError, ValueError) as exc:
            validation_error = str(exc)[:360]
            if attempt == max_attempts:
                raise LLMGatewayError(
                    "模型输出未通过结构化校验。", code="schema_validation_failed", attempts=attempt
                ) from exc
        except LLMGatewayError as exc:
            if exc.code == "segment_output_limit":
                raise
            if _fallback_allowed():
                payload = output_model.model_validate(fallback()).model_dump()
                payload["_llm"] = {
                    "provider": "local-fallback",
                    "model": None,
                    "execution_mode": "fallback",
                    "provider_mode": "LOCAL_FALLBACK",
                    "mode": "本地备用解析",
                    "error": str(exc),
                    "attempts": attempt,
                }
                # Explicitly audit the fallback so it is never silent: execution_mode=fallback.
                try:
                    from ...database import SessionLocal

                    # Non-empty model identifier (AIExecutionLog.model is NOT NULL).
                    fb_model = "deterministic-local"
                    fdb = SessionLocal()
                    try:
                        fdb.add(
                            models.AIExecutionLog(
                                task_type=task,
                                provider="local-fallback",
                                model=fb_model,
                                latency_ms=0,
                                success=False,
                                prompt_version=prompt_version,
                                error_code="local_fallback",
                                skill_name=_skill_name_from_task(task),
                                execution_mode="fallback",
                            )
                        )
                        fdb.commit()
                    finally:
                        fdb.close()
                except Exception:
                    logger.exception("Unable to audit fallback execution")
                return payload
            raise
    raise LLMGatewayError("模型输出执行失败。", attempts=2)


def _fallback_allowed() -> bool:
    import os

    return os.getenv("ALLOW_LOCAL_AI_FALLBACK", "true").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _skill_name_from_task(task: str) -> str:
    """Map a task_type to a human-readable Skill name for audit display."""
    mapping = {
        "fact_extraction": "Fact Extraction Skill",
        "issue_identification": "Issue Identification Skill",
        "legal_analysis": "Legal Analysis Skill",
        "legal_report": "Report Generation Skill",
        "redaction_llm_detection": "Redaction Skill",
        "evidence_analysis_skill": "Evidence Analysis Skill",
        "claim_analysis": "Claim Decision Skill",
        "legal_source_recommendation": "Legal Research Recommendation Skill",
        "legal_support_planning": "Legal Support Planning Skill",
        "case_retrieval_recommendation": "Case Comparison Skill",
    }
    return mapping.get(task, task)
