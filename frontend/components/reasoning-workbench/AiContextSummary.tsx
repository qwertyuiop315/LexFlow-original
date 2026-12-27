import type { AIOutput, CaseWorkspace } from "@/lib/api";
import { Facts } from "@/components/case-workspace/StepBoard";
import { EntityCode } from "@/components/ui/ReasoningUI";

function numberList(value: unknown) {
  if (!Array.isArray(value)) return [];
  return value.map(Number).filter((item) => Number.isFinite(item));
}

function snapshotFacts(value: unknown) {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) => {
    if (!item || typeof item !== "object") return [];
    const record = item as Record<string, unknown>;
    const id = Number(record.id);
    const content = String(record.human_fact || record.ai_fact || record.content || "");
    return content ? [{ id: Number.isFinite(id) ? id : 0, content }] : [];
  });
}

/** 当前步骤最近一次系统输出用了哪些输入。 */
export function AiContextSummary({ output, workspace }: { output: AIOutput; workspace: CaseWorkspace }) {
  const snapshot = output.input_snapshot_json || {};
  const factIds = numberList(snapshot.fact_ids);
  const embeddedFacts = snapshotFacts(snapshot.facts);
  const facts = factIds.length
    ? workspace.facts.filter((fact) => factIds.includes(fact.id)).map((fact) => ({ id: fact.id, content: fact.human_fact || fact.ai_fact }))
    : embeddedFacts;
  const documentIds = numberList(snapshot.document_ids);
  const documents = workspace.documents.filter((document) => documentIds.includes(document.id));
  const issueId = Number(snapshot.issue_id || 0);
  const issue = workspace.issues.find((item) => item.id === issueId) || workspace.issues.find((item) => item.work_unit_id === output.work_unit_id);

  return <>
    <p><EntityCode kind="analysis" id={output.id} /> {output.title}</p>
    <Facts columns={2} items={[
      ["事实版本", String(snapshot.fact_version || output.fact_version || workspace.case.fact_version)],
      ["争点版本", String(snapshot.issue_version || output.issue_version || workspace.case.issue_version)],
      ["输出版本", `V${output.version}`],
      ["执行方式", output.execution_mode === "llm" ? "大模型" : output.execution_mode === "fallback" ? "备用模式" : "未标注"],
    ]} />
    {issue && <section><h4>关联争点</h4><ul className="context-list"><li>{issue.title}</li></ul></section>}
    <section><h4>使用事实</h4>{facts.length
      ? <ul className="context-list">{facts.map((fact, index) => <li key={`${fact.id}:${index}`}>{fact.content}<small>{fact.id ? `F-${String(fact.id).padStart(2, "0")}` : "输入快照"}</small></li>)}</ul>
      : <p>输入快照未记录具体事实编号。</p>}</section>
    <section><h4>依据材料</h4>{documents.length
      ? <ul className="context-list">{documents.map((document) => <li key={document.id}>{document.original_filename || document.filename}</li>)}</ul>
      : <p>输入快照未记录材料编号。</p>}</section>
  </>;
}
