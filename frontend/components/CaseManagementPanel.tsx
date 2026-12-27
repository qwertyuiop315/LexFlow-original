"use client";

import "./case-management.css";
import { type CSSProperties, FormEvent, useEffect, useState } from "react";
import { Check, Plus, Save } from "lucide-react";
import { api, apiErrorMessage, CaseItem, FollowUp, TodoItem, WorkRecord } from "@/lib/api";
import { Nil } from "@/components/ui/Display";
import { Seg } from "@/components/ui/Slide";

const CASE_TYPES = ["劳动仲裁", "劳动诉讼", "咨询事项"];
const STAGES = ["材料收集", "法律分析", "文书准备", "已立案", "庭审准备", "结案归档"];
type Tab = "todos" | "follow" | "records" | "info";

type Props = {
  caseItem: CaseItem;
  onUpdated: () => Promise<void>;
};

export function CaseManagementPanel({ caseItem, onUpdated }: Props) {
  const [todos, setTodos] = useState<TodoItem[]>([]);
  const [records, setRecords] = useState<WorkRecord[]>([]);
  const [followUps, setFollowUps] = useState<FollowUp[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [tab, setTab] = useState<Tab>("todos");
  const [management, setManagement] = useState(managementValues(caseItem));
  const [todo, setTodo] = useState({ title: "", due_date: "", priority: "普通" });
  const [record, setRecord] = useState("");
  const [followUp, setFollowUp] = useState({ progress: "", next_action: caseItem.next_action, follow_up_at: caseItem.next_follow_up_at, stage: caseItem.stage });

  const load = async () => {
    try {
      const [todoData, recordData, followUpData] = await Promise.all([
        api<TodoItem[]>(`/cases/${caseItem.id}/todos`),
        api<WorkRecord[]>(`/cases/${caseItem.id}/work-records`),
        api<FollowUp[]>(`/cases/${caseItem.id}/follow-ups`)
      ]);
      setTodos(todoData);
      setRecords(recordData);
      setFollowUps(followUpData);
      setError("");
    } catch {
      setError("案件管理数据暂时无法读取，请稍后重试。");
    }
  };

  useEffect(() => {
    setManagement(managementValues(caseItem));
    setFollowUp((current) => ({ ...current, next_action: caseItem.next_action, follow_up_at: caseItem.next_follow_up_at, stage: caseItem.stage }));
    void load();
  }, [caseItem.id, caseItem.case_no, caseItem.case_type, caseItem.stage, caseItem.handler, caseItem.next_action, caseItem.next_follow_up_at, caseItem.claims, caseItem.defenses, caseItem.procedural_posture]);

  async function mutate(label: string, successMessage: string, action: () => Promise<void>) {
    if (busy) return;
    setBusy(label);
    setError("");
    setNotice("");
    try {
      await action();
      setNotice(successMessage);
    } catch (requestError) {
      setError(apiErrorMessage(requestError, "操作未完成，请检查服务状态后重试。"));
    } finally {
      setBusy("");
    }
  }

  async function saveManagement(event: FormEvent) {
    event.preventDefault();
    await mutate("management", "案件管理信息已保存。", async () => {
      await api(`/cases/${caseItem.id}/management`, { method: "PATCH", body: JSON.stringify(management) });
      await onUpdated();
    });
  }

  async function addTodo(event: FormEvent) {
    event.preventDefault();
    if (!todo.title.trim()) return;
    await mutate("todo", "待办事项已添加。", async () => {
      await api(`/cases/${caseItem.id}/todos`, { method: "POST", body: JSON.stringify(todo) });
      setTodo({ title: "", due_date: "", priority: "普通" });
      await load();
    });
  }

  async function toggleTodo(item: TodoItem) {
    await mutate(`todo:${item.id}`, "待办状态已更新。", async () => {
      await api(`/todos/${item.id}`, { method: "PATCH", body: JSON.stringify({ completed: !item.completed }) });
      await load();
    });
  }

  async function addRecord(event: FormEvent) {
    event.preventDefault();
    if (!record.trim()) return;
    await mutate("record", "工作记录已保存。", async () => {
      await api(`/cases/${caseItem.id}/work-records`, { method: "POST", body: JSON.stringify({ content: record }) });
      setRecord("");
      await load();
    });
  }

  async function addFollowUp(event: FormEvent) {
    event.preventDefault();
    if (!followUp.progress.trim()) return;
    await mutate("follow-up", "案件跟进已保存。", async () => {
      await api(`/cases/${caseItem.id}/follow-ups`, { method: "POST", body: JSON.stringify(followUp) });
      setFollowUp((current) => ({ ...current, progress: "" }));
      await onUpdated();
      await load();
    });
  }

  const locked = Boolean(busy);
  const open = todos.filter((item) => !item.completed).length;
  const closed = todos.length - open;
  const most = Math.max(open, closed, 1);

  return (
    <section className="case-manage" aria-labelledby="case-manage-title">
      <header>
        <h2 id="case-manage-title">案件管理</h2>
        <Seg small label="案件管理内容" value={tab} onChange={setTab} options={[
          { value: "todos", label: <>待办<small>{open}</small></> },
          { value: "follow", label: "跟进" },
          { value: "records", label: "工作记录" },
          { value: "info", label: "登记信息" },
        ]} />
      </header>

      <div className="manage-top">
        <div className="note">
          <h3>下一步</h3>
          <p>{caseItem.next_action || "还没有写"}</p>
          <span className="chip ink">下次跟进 {caseItem.next_follow_up_at || "未设置"}</span>
        </div>
        <div className="card manage-bars" role="img" aria-label={`待办 ${open} 项，已完成 ${closed} 项`}>
          <span style={{ "--h": open / most } as CSSProperties}><b>{open}</b><i className="s-near" />待办</span>
          <span style={{ "--h": closed / most } as CSSProperties}><b>{closed}</b><i className="s-ok" />已完成</span>
        </div>
      </div>

      {error && <div role="alert" className="ban bad">{error}</div>}
      {notice && <div role="status" className="ban ok">{notice}</div>}

      <div className="card manage-panel" hidden={tab !== "todos"}>
        {todos.length ? <ul className="manage-todos">
          {todos.map((item) => <li key={item.id}><label data-done={item.completed}>
            <input type="checkbox" checked={item.completed} disabled={locked} onChange={() => void toggleTodo(item)} />
            <span>{item.title}</span>
            <small>{item.due_date || "未设日期"}</small>
            <em className={`chip ${PRIORITY[item.priority] || ""}`}>{item.priority}</em>
          </label></li>)}
        </ul> : <Nil title="没有待办" />}
        <form onSubmit={addTodo} className="manage-add">
          <input className="in" aria-label="待办事项" placeholder="新增待办事项" value={todo.title} onChange={(event) => setTodo({ ...todo, title: event.target.value })} />
          <input className="in" type="date" aria-label="截止日期" value={todo.due_date} onChange={(event) => setTodo({ ...todo, due_date: event.target.value })} />
          <select className="in" aria-label="优先级" value={todo.priority} onChange={(event) => setTodo({ ...todo, priority: event.target.value })}><option>高</option><option>普通</option><option>低</option></select>
          <button className="button-primary" type="submit" title="新增待办" disabled={locked}><Plus />新增</button>
        </form>
      </div>

      <div className="card manage-panel" hidden={tab !== "follow"}>
        <form onSubmit={addFollowUp} className="manage-form">
          <Area wide label="这次的进展" placeholder="沟通、进展或风险变化" value={followUp.progress} onChange={(value) => setFollowUp({ ...followUp, progress: value })} />
          <Select label="更新阶段" value={followUp.stage} onChange={(value) => setFollowUp({ ...followUp, stage: value })} options={STAGES} />
          <Field label="下次跟进日期" type="date" value={followUp.follow_up_at} onChange={(value) => setFollowUp({ ...followUp, follow_up_at: value })} />
          <Field wide label="下一步行动" value={followUp.next_action} onChange={(value) => setFollowUp({ ...followUp, next_action: value })} />
          <button className="button-primary" type="submit" disabled={locked}><Check />{busy === "follow-up" ? "保存中" : "保存跟进"}</button>
        </form>
        <Timeline items={followUps.slice(0, 4).map((item) => ({ id: item.id, text: item.progress, note: `${item.stage || "未更新阶段"} · 下次跟进 ${item.follow_up_at || "未设置"}` }))} />
      </div>

      <div className="card manage-panel" hidden={tab !== "records"}>
        <form onSubmit={addRecord} className="manage-form">
          <Area wide label="工作记录" placeholder="已完成的沟通、材料核验或法律研究" value={record} onChange={setRecord} />
          <button className="button-primary" type="submit" disabled={locked}><Plus />{busy === "record" ? "保存中" : "新增记录"}</button>
        </form>
        <Timeline items={records.slice(0, 4).map((item) => ({ id: item.id, text: item.content, note: formatDate(item.created_at) }))} />
      </div>

      <div className="card manage-panel" hidden={tab !== "info"}>
        <form onSubmit={saveManagement} className="manage-form">
          <Field label="案件编号" value={management.case_no} onChange={(value) => setManagement({ ...management, case_no: value })} />
          <Field label="承办人" value={management.handler} onChange={(value) => setManagement({ ...management, handler: value })} />
          <Select label="案件类型" value={management.case_type} onChange={(value) => setManagement({ ...management, case_type: value })} options={CASE_TYPES} />
          <Select label="当前阶段" value={management.stage} onChange={(value) => setManagement({ ...management, stage: value })} options={STAGES} />
          <Field label="下次跟进日期" type="date" value={management.next_follow_up_at} onChange={(value) => setManagement({ ...management, next_follow_up_at: value })} />
          <Field label="程序阶段" value={management.procedural_posture} onChange={(value) => setManagement({ ...management, procedural_posture: value })} />
          <Field wide label="下一步行动" value={management.next_action} onChange={(value) => setManagement({ ...management, next_action: value })} />
          <Area label="诉讼请求" value={management.claims} onChange={(value) => setManagement({ ...management, claims: value })} />
          <Area label="抗辩与反请求" value={management.defenses} onChange={(value) => setManagement({ ...management, defenses: value })} />
          <button className="button-primary" type="submit" disabled={locked}><Save />{busy === "management" ? "保存中" : "保存管理信息"}</button>
        </form>
      </div>
    </section>
  );
}

const PRIORITY: Record<string, string> = { 高: "miss", 普通: "near" };

function managementValues(caseItem: CaseItem) {
  return {
    case_no: caseItem.case_no,
    case_type: caseItem.case_type,
    stage: caseItem.stage,
    handler: caseItem.handler,
    next_follow_up_at: caseItem.next_follow_up_at,
    next_action: caseItem.next_action,
    claims: caseItem.claims,
    defenses: caseItem.defenses,
    procedural_posture: caseItem.procedural_posture,
  };
}

type InputProps = { label: string; value: string; onChange: (value: string) => void; wide?: boolean };

function Field({ label, value, onChange, wide, type = "text" }: InputProps & { type?: string }) {
  return <label className={`field ${wide ? "wide" : ""}`}><span>{label}</span><input type={type} value={value} onChange={(event) => onChange(event.target.value)} /></label>;
}

function Area({ label, value, onChange, wide, placeholder }: InputProps & { placeholder?: string }) {
  return <label className={`field ${wide ? "wide" : ""}`}><span>{label}</span><textarea placeholder={placeholder} value={value} onChange={(event) => onChange(event.target.value)} /></label>;
}

function Select({ label, value, onChange, options }: InputProps & { options: string[] }) {
  // 案件里已有的值不在预设里时也列出来，避免显示成别的选项
  const all = value && !options.includes(value) ? [value, ...options] : options;
  return <label className="field"><span>{label}</span><select value={value} onChange={(event) => onChange(event.target.value)}>{all.map((item) => <option key={item}>{item}</option>)}</select></label>;
}

function Timeline({ items }: { items: { id: number; text: string; note: string }[] }) {
  if (!items.length) return null;
  return <ol className="manage-line">{items.map((item) => <li key={item.id}><p>{item.text}</p><small>{item.note}</small></li>)}</ol>;
}

function formatDate(value: string) {
  return new Date(value).toLocaleString("zh-CN", { dateStyle: "short", timeStyle: "short" });
}
