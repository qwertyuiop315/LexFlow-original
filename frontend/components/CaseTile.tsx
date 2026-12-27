import "./tiles.css";
import Link from "next/link";
import type { ReactNode } from "react";
import type { CaseOverview } from "@/lib/api";
import { CASE_STAGES, caseTone, hasDocuments, splitTitle, stageIndex } from "@/lib/case-stages";
import { caseActivityTime } from "@/lib/case-overviews";

/** 案件色块：整块颜色就是状态，底下八小格是办理进度。外层已按阶段分组时传 staged，不再重复阶段名。 */
export function CaseTile({ row, action, staged, href, label }: { row: CaseOverview; action?: ReactNode; staged?: boolean; href?: string; label?: string }) {
  const tone = caseTone(row);
  const [lead, rest] = splitTitle(row.case.title);
  const done = hasDocuments(row) ? CASE_STAGES.length : Math.min(stageIndex(row.stage_code), CASE_STAGES.length - 1);
  const time = caseActivityTime(row);
  const status = tone === "miss" ? (row.status === "failed" ? "处理失败" : "需要更新")
    : row.pending_count > 0 ? `${row.pending_count} 项待确认` : tone === "near" ? "待确认" : hasDocuments(row) ? "已有文书" : "办理中";
  return <div className={`tile s-${tone}`}>
    <Link href={href || `/cases/${row.case.id}`} title={row.case.title} aria-label={label || row.case.title} />
    <p className="nm">{lead && <small>{lead}</small>}<b>{rest}</b></p>
    {action}
    <p className="v"><b>{staged ? status : row.stage_label}</b>{(!staged || row.case.handler) && <small>{staged ? row.case.handler : status}</small>}{time > 0 && <time>{new Date(time).toLocaleDateString("zh-CN", { month: "2-digit", day: "2-digit" }).replace("/", "-")}</time>}</p>
    <span className="strip" role="img" aria-label={`已完成 ${done} / ${CASE_STAGES.length} 步`}>{CASE_STAGES.map((stage, index) => <i key={stage.code} className={index < done ? "ok" : index === done ? (tone === "miss" ? "miss" : "near") : ""} />)}</span>
  </div>;
}
