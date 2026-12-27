from __future__ import annotations

import logging
import os
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass

from sqlalchemy.orm import Session

from .case_retrieval.errors import CaseRetrievalError
from .case_retrieval.providers.factory import create_case_retrieval_provider
from .case_retrieval.providers.pkulaw_schemas import resolve_case_search_tool
from .legal_research.errors import LegalResearchError
from .legal_research.providers.factory import create_legal_research_provider
from .llm.config import get_active_provider
from .llm.gateway import LLMGateway, LLMGatewayError

logger = logging.getLogger(__name__)


PKULAW_LAW_MCP_URL = "https://apim-gateway.pkulaw.com/mcp-law-search-service/mcp"
PKULAW_CASE_MCP_URL = "https://apim-gateway.pkulaw.com/mcp-case-search-service"
PKULAW_DOCS_URL = "https://mcp.pkulaw.com/docs"


@dataclass(frozen=True)
class IntegrationStatus:
    code: str
    label: str
    category: str
    provider: str
    configured: bool
    mode: str
    endpoint: str
    documentation_url: str
    required_fields: list[str]
    missing_fields: list[str]
    message: str


@dataclass(frozen=True)
class IntegrationTestResult:
    code: str
    success: bool
    provider: str
    latency_ms: int
    message: str
    error_code: str | None = None
    advertised_tools: list[str] | None = None


def integration_statuses(
    db: Session,
    *,
    environment: Mapping[str, str] | None = None,
) -> list[dict]:
    values = environment if environment is not None else os.environ
    llm = get_active_provider(db=db, environment=values)
    llm_required = [_llm_key_name(llm.name)]
    llm_missing = [] if llm.api_key else llm_required

    legal_provider = values.get("LEGAL_RESEARCH_PROVIDER", "fake").strip().lower() or "fake"
    configured_legal_url = values.get("PKULAW_MCP_URL", "").strip()
    legal_url = configured_legal_url or PKULAW_LAW_MCP_URL
    legal_required = ["PKULAW_MCP_URL", "PKULAW_MCP_TOKEN"]
    legal_missing = [
        name
        for name, value in (
            ("PKULAW_MCP_URL", configured_legal_url),
            ("PKULAW_MCP_TOKEN", values.get("PKULAW_MCP_TOKEN", "").strip()),
        )
        if not value
    ]
    legal_live = legal_provider == "pkulaw" and not legal_missing

    case_provider = values.get("CASE_RETRIEVAL_PROVIDER", "fake").strip().lower() or "fake"
    configured_case_url = (
        values.get("PKULAW_CASE_MCP_URL", "").strip() or values.get("PKULAW_MCP_URL", "").strip()
    )
    case_url = configured_case_url or PKULAW_CASE_MCP_URL
    case_token = (
        values.get("PKULAW_CASE_MCP_TOKEN", "").strip()
        or values.get("PKULAW_MCP_TOKEN", "").strip()
    )
    case_required = ["PKULAW_CASE_MCP_URL", "PKULAW_CASE_MCP_TOKEN（或共用 PKULAW_MCP_TOKEN）"]
    case_missing = []
    if not configured_case_url:
        case_missing.append("PKULAW_CASE_MCP_URL")
    if not case_token:
        case_missing.append("PKULAW_CASE_MCP_TOKEN（或共用 PKULAW_MCP_TOKEN）")
    case_live = case_provider == "pkulaw" and not case_missing

    statuses = [
        IntegrationStatus(
            code="llm",
            label="AI 分析模型",
            category="AI",
            provider=llm.label,
            configured=not llm_missing,
            mode="live" if not llm_missing else "unconfigured",
            endpoint=llm.base_url,
            documentation_url="",
            required_fields=llm_required,
            missing_fields=llm_missing,
            message=(
                f"已配置 {llm.label} / {llm.model}；运行连接测试后才能确认实际可调用。"
                if not llm_missing
                else f"当前选择 {llm.label} / {llm.model}，但缺少服务端 API Key，尚未接入真实 AI。"
            ),
        ),
        IntegrationStatus(
            code="legal_research",
            label="北大法宝法规检索",
            category="法律数据",
            provider="北大法宝 MCP" if legal_provider == "pkulaw" else "内置法规资料",
            configured=legal_live,
            mode="live" if legal_live else ("demo" if legal_provider == "fake" else "unconfigured"),
            endpoint=legal_url,
            documentation_url=PKULAW_DOCS_URL,
            required_fields=legal_required,
            missing_fields=legal_missing,
            message=(
                "已选择北大法宝法规 MCP；运行连接测试后才能确认 Token 权限与工具契约。"
                if legal_live
                else "当前未配置可用的北大法宝法规 Token，法律依据不能标记为真实数据库检索结果。"
            ),
        ),
        IntegrationStatus(
            code="case_retrieval",
            label="北大法宝案例检索",
            category="法律数据",
            provider="北大法宝案例 MCP" if case_provider == "pkulaw" else "内置案例资料",
            configured=case_live,
            mode="live" if case_live else ("demo" if case_provider == "fake" else "unconfigured"),
            endpoint=case_url,
            documentation_url=PKULAW_DOCS_URL,
            required_fields=case_required,
            missing_fields=case_missing,
            message=(
                "已选择北大法宝案例语义检索；运行连接测试后才能确认 search_case 权限。"
                if case_live
                else "当前未配置可用的北大法宝案例 Token，系统将只展示内置案例资料，并保留来源类型。"
            ),
        ),
    ]
    for index, provider, category in [(1, legal_provider, "法条"), (2, case_provider, "案例")]:
        if provider == "verified_catalog":
            statuses[index] = IntegrationStatus(
                code=statuses[index].code,
                label="官方" + category + "资料检索",
                category="法律数据",
                provider="已核验官方来源目录",
                configured=True,
                mode="local",
                endpoint="/legal-workbench/catalog",
                documentation_url="https://www.court.gov.cn/",
                required_fields=[],
                missing_fields=[],
                message="检索本机留存的官方来源，保留原文链接及快照校验记录。",
            )
    return [asdict(item) for item in statuses]


def test_integration_connection(
    code: str,
    db: Session,
    *,
    environment: Mapping[str, str] | None = None,
) -> dict:
    values = environment if environment is not None else os.environ
    started = time.monotonic()
    try:
        if code == "llm":
            result = _test_llm(db)
        elif code == "legal_research":
            result = _test_legal_research(values)
        elif code == "case_retrieval":
            result = _test_case_retrieval(values)
        else:
            result = IntegrationTestResult(
                code=code,
                success=False,
                provider="unknown",
                latency_ms=0,
                message="不支持的服务连接类型。",
                error_code="integration_not_supported",
            )
    except (LLMGatewayError, LegalResearchError, CaseRetrievalError) as error:
        result = IntegrationTestResult(
            code=code,
            success=False,
            provider=_provider_label(code, db, values),
            latency_ms=0,
            message=str(error),
            error_code=getattr(error, "code", "integration_test_failed"),
        )
    except Exception:
        logger.exception("integration_connection_test_failed code=%s", code)
        result = IntegrationTestResult(
            code=code,
            success=False,
            provider=_provider_label(code, db, values),
            latency_ms=0,
            message="连接测试失败，请管理员检查服务端日志和供应商账户状态。",
            error_code="integration_test_failed",
        )
    elapsed = int((time.monotonic() - started) * 1000)
    return asdict(IntegrationTestResult(**{**asdict(result), "latency_ms": elapsed}))


def _test_llm(db: Session) -> IntegrationTestResult:
    config = get_active_provider(db=db)
    if not config.api_key:
        raise LLMGatewayError(
            f"未配置 {config.label} API Key，无法执行真实连接测试。",
            code="llm_not_configured",
            retryable=False,
        )
    LLMGateway(db=db).generate(
        messages=[
            {"role": "system", "content": "这是不包含案件信息的服务连接测试。"},
            {"role": "user", "content": "请仅回复 LEXFLOW_OK。"},
        ],
        task_type="connection_test",
        prompt_version="integration-health.v1",
        skill_name="Integration Health Check",
    )
    return IntegrationTestResult(
        code="llm",
        success=True,
        provider=f"{config.label} / {config.model}",
        latency_ms=0,
        message="真实模型连接成功，并已写入一次不含案件正文的调用审计记录。",
    )


def _test_legal_research(values: Mapping[str, str]) -> IntegrationTestResult:
    provider = create_legal_research_provider(environment=values)
    if provider.provider_name == "VERIFIED_CATALOG":
        records = provider._records()
        return IntegrationTestResult(
            code="legal_research",
            success=True,
            provider=provider.provider_name,
            latency_ms=0,
            message=f"{len(records)} 条官方法条正文及来源快照校验通过。",
            advertised_tools=list(provider.tool_names.values()),
        )
    if provider.provider_name != "PKULAW_MCP":
        raise LegalResearchError(
            "LEGAL_RESEARCH_PROVIDER_NOT_LIVE",
            "当前使用内置法规资料；如需在线法规检索，请配置北大法宝 Provider 与 Token。",
            status_code=503,
        )
    tools = provider.transport.list_tools()
    names = _tool_names(tools)
    contract = provider._contract()
    missing = [name for name in (contract.search_tool, contract.article_tool) if name not in names]
    if missing:
        raise LegalResearchError(
            "LEGAL_RESEARCH_MCP_TOOL_MISSING",
            f"北大法宝连接成功，但当前 Token 未公开所需工具：{'、'.join(missing)}。",
            status_code=502,
        )
    return IntegrationTestResult(
        code="legal_research",
        success=True,
        provider=provider.provider_name,
        latency_ms=0,
        message="北大法宝法规 MCP 鉴权成功，法规检索与法条正文工具均可用。",
        advertised_tools=names,
    )


def _test_case_retrieval(values: Mapping[str, str]) -> IntegrationTestResult:
    provider = create_case_retrieval_provider(environment=values)
    if provider.provider_name == "VERIFIED_CASE_CATALOG":
        from .ai_legal_workbench import catalog

        records = catalog()["cases"]
        return IntegrationTestResult(
            code="case_retrieval",
            success=True,
            provider=provider.provider_name,
            latency_ms=0,
            message=f"{len(records)} 个公开案例来源快照校验通过。",
            advertised_tools=["search_published_case_summaries"],
        )
    if provider.provider_name != "PKULAW_CASE_MCP":
        raise CaseRetrievalError(
            "CASE_RETRIEVAL_PROVIDER_NOT_LIVE",
            "当前使用内置案例资料；如需在线案例检索，请配置北大法宝案例 Provider 与 Token。",
            status_code=503,
        )
    tools = provider.transport.list_tools()
    tool_name, _ = resolve_case_search_tool(tools)
    return IntegrationTestResult(
        code="case_retrieval",
        success=True,
        provider=provider.provider_name,
        latency_ms=0,
        message=f"北大法宝案例 MCP 鉴权成功，已发现真实案例检索工具 {tool_name}。",
        advertised_tools=_tool_names(tools),
    )


def _tool_names(tools: list[dict]) -> list[str]:
    return sorted(
        {str(item.get("name", "")).strip() for item in tools if str(item.get("name", "")).strip()}
    )


def _provider_label(code: str, db: Session, values: Mapping[str, str]) -> str:
    if code == "llm":
        config = get_active_provider(db=db, environment=values)
        return f"{config.label} / {config.model}"
    if code == "legal_research":
        if values.get("LEGAL_RESEARCH_PROVIDER") == "verified_catalog":
            return "VERIFIED_CATALOG"
        return "PKULAW_MCP"
    if code == "case_retrieval":
        if values.get("CASE_RETRIEVAL_PROVIDER") == "verified_catalog":
            return "VERIFIED_CASE_CATALOG"
        return "PKULAW_CASE_MCP"
    return "unknown"


def _llm_key_name(provider: str) -> str:
    return {
        "openai": "OPENAI_API_KEY",
        "claude": "ANTHROPIC_API_KEY",
        "glm": "ZHIPU_API_KEY",
        "deepseek": "DEEPSEEK_API_KEY",
        "kimi": "MOONSHOT_API_KEY",
        "qwen": "DASHSCOPE_API_KEY",
        "doubao": "ARK_API_KEY",
        "gemini": "GEMINI_API_KEY",
    }[provider]
