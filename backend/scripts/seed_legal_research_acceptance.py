from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TextIO

from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import models
from app.database import SessionLocal
from app.services.legal_research import FakeLegalResearchProvider, LegalResearchService

ALLOWED_ENVIRONMENTS = {"development", "test", "testing"}
REVIEWED_ISSUE_STATUSES = {"人工确认", "分析中", "已完成"}


class AcceptanceSeedError(RuntimeError):
    pass


@dataclass(frozen=True)
class AcceptanceSeedResult:
    case_id: int
    run_id: int
    queries: list[dict[str, int | str]]
    adopted_citation_ids: list[int]
    published_version: int
    research_digest: str
    dry_run: bool


def require_safe_environment(app_env: str | None = None) -> str:
    normalized = (app_env if app_env is not None else os.getenv("APP_ENV", "")).strip().lower()
    if normalized not in ALLOWED_ENVIRONMENTS:
        raise AcceptanceSeedError(
            "验收初始化仅允许 APP_ENV=development/test；production 或未显式配置的环境已拒绝。"
        )
    return normalized


def _operation_prefix(case: models.Case) -> str:
    return (
        f"legal-research-acceptance:case-{case.id}:"
        f"m{case.material_version}:f{case.fact_version}:i{case.issue_version}"
    )


def _validate_case(db: Session, case_id: int) -> tuple[models.Case, set[int]]:
    case = db.get(models.Case, case_id)
    if case is None:
        raise AcceptanceSeedError(f"未找到 case_id={case_id}。")
    if case.workflow_mode != "ai_case":
        raise AcceptanceSeedError(f"case_id={case_id} 不是 AI 案件。")
    if case.fact_version <= 0 or case.issue_version <= 0:
        raise AcceptanceSeedError("案件必须先有正式事实版本和正式争点版本。")

    confirmed_fact_count = (
        db.query(models.CaseFact)
        .filter(
            models.CaseFact.case_id == case.id,
            models.CaseFact.material_version == case.material_version,
            models.CaseFact.fact_version == case.fact_version,
            models.CaseFact.status == "已确认",
        )
        .count()
    )
    if confirmed_fact_count == 0:
        raise AcceptanceSeedError("当前正式事实不属于最新材料版本，请先重跑并发布事实。")

    issues = (
        db.query(models.CaseIssue)
        .filter(
            models.CaseIssue.case_id == case.id,
            models.CaseIssue.fact_version == case.fact_version,
            models.CaseIssue.issue_version == case.issue_version,
            models.CaseIssue.status.in_(REVIEWED_ISSUE_STATUSES),
        )
        .order_by(models.CaseIssue.id)
        .all()
    )
    if not issues:
        raise AcceptanceSeedError("当前正式争点不属于最新事实版本，请先重跑并发布争点。")
    return case, {item.id for item in issues}


def seed_legal_research_acceptance(
    db: Session,
    case_id: int,
    *,
    dry_run: bool = False,
    force_new_run: bool = False,
    app_env: str | None = None,
) -> AcceptanceSeedResult:
    require_safe_environment(app_env)
    case, issue_ids = _validate_case(db, case_id)
    service = LegalResearchService(db, client=FakeLegalResearchProvider())

    current = service.get_current_published_run(case)
    if current is not None and not force_new_run:
        raise AcceptanceSeedError(
            f"case_id={case.id} 已有当前有效 published run_id={current.id}；"
            "如确需新版本，请显式传入 --force-new-run。"
        )

    prefix = _operation_prefix(case)
    if force_new_run:
        generation = (
            db.query(models.LegalResearchRun)
            .filter(models.LegalResearchRun.case_id == case.id)
            .count()
            + 1
        )
        prefix = f"{prefix}:forced-{generation}"

    try:
        run = service.generate_queries(
            case,
            effective_at=None,
            reason="开发环境虚构案件验收：生成检索条件。",
            operation_id=f"{prefix}:generate",
        )
        db.flush()
        queries_by_issue = service._latest_queries_by_issue(run.id)
        if set(queries_by_issue) != issue_ids:
            missing = sorted(issue_ids - set(queries_by_issue))
            extra = sorted(set(queries_by_issue) - issue_ids)
            raise AcceptanceSeedError(
                f"检索请求未完整覆盖正式争点；missing={missing}, extra={extra}。"
            )
        for plan in run.support_plans:
            service.review_support_plan(
                case,
                plan.id,
                support_requirement=None,
                reason=None,
                slots=None,
                review_reason="开发环境虚构案件验收：确认法律支撑计划。",
                reviewer="验收脚本",
                operation_id=f"{prefix}:plan-{plan.id}:confirm",
            )

        adopted_ids: list[int] = []
        query_summary: list[dict[str, int | str]] = []
        for issue_id in sorted(issue_ids):
            for query in queries_by_issue[issue_id]:
                if query.status == "draft":
                    query = service.confirm_query(
                        case,
                        query.id,
                        reason="开发环境虚构案件验收：确认检索条件。",
                        operation_id=f"{prefix}:query-{query.id}:confirm",
                    )
                if query.status == "confirmed":
                    query = service.run_query(
                        case,
                        query.id,
                        operation_id=f"{prefix}:query-{query.id}:run",
                    )
                if query.status != "executed":
                    raise AcceptanceSeedError(
                        f"query_id={query.id} 当前状态为 {query.status}，无法建立验收来源。"
                    )
                db.flush()

                citations = sorted(query.citations, key=lambda item: item.id)
                valid = [item for item in citations if item.source.validation_status == "VALID"]
                if not valid:
                    raise AcceptanceSeedError(
                        f"query_id={query.id} 的 FAKE_MCP 结果没有 VALID 来源。"
                    )
                adopted = next(
                    (item for item in valid if item.selection_status == "adopted"),
                    valid[0],
                )
                if adopted.selection_status != "adopted":
                    adopted = service.select_citation(
                        case,
                        adopted.id,
                        selection_status="adopted",
                        reason="开发环境虚构案件验收：采用 VALID 来源。",
                        selected_excerpt=None,
                        acknowledge_warning=False,
                        operation_id=f"{prefix}:citation-{adopted.id}:adopt",
                    )
                adopted_ids.append(adopted.id)

                for citation in citations:
                    if (
                        citation.source.validation_status == "INVALID"
                        and citation.selection_status != "rejected"
                    ):
                        service.select_citation(
                            case,
                            citation.id,
                            selection_status="rejected",
                            reason="开发环境虚构案件验收：拒绝 INVALID 来源。",
                            selected_excerpt=None,
                            acknowledge_warning=False,
                            operation_id=f"{prefix}:citation-{citation.id}:reject",
                        )

                query_summary.append(
                    {
                        "issue_id": issue_id,
                        "query_id": query.id,
                        "revision": query.revision,
                        "status": query.status,
                    }
                )

        published, _ = service.publish_run(
            case,
            run.id,
            reason="开发环境虚构案件验收：发布法律研究版本。",
            operation_id=f"{prefix}:publish",
        )
        db.flush()
        result = AcceptanceSeedResult(
            case_id=case.id,
            run_id=published.id,
            queries=query_summary,
            adopted_citation_ids=sorted(adopted_ids),
            published_version=published.published_version or 0,
            research_digest=published.query_set_digest or "",
            dry_run=dry_run,
        )
        if dry_run:
            db.rollback()
        else:
            db.commit()
        return result
    except Exception:
        db.rollback()
        raise


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="使用 FAKE_MCP 为虚构 AI 案件建立可发布的法律研究验收数据。"
    )
    parser.add_argument("--case-id", type=int, required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force-new-run", action="store_true")
    return parser


def main(argv: list[str] | None = None, *, output: TextIO = sys.stdout) -> int:
    args = build_parser().parse_args(argv)
    try:
        require_safe_environment()
        with SessionLocal() as db:
            result = seed_legal_research_acceptance(
                db,
                args.case_id,
                dry_run=args.dry_run,
                force_new_run=args.force_new_run,
            )
        print(json.dumps(asdict(result), ensure_ascii=False, sort_keys=True), file=output)
        return 0
    except AcceptanceSeedError as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=output)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
