"use client";

import Link from "next/link";
import { type ChangeEvent, type FormEvent, useState } from "react";
import { ArrowLeft, ArrowRight, Check, FilePlus2, FileText, Files, Scale, Upload } from "lucide-react";
import { useRouter } from "next/navigation";
import { api, apiErrorMessage, type CaseItem } from "@/lib/api";
import { MAX_UPLOAD_SIZE_LABEL, uploadValidationError } from "@/lib/upload-policy";
import { PageHeading } from "@/components/ui/ReasoningUI";

type InputMode = "paste" | "upload" | "blank";

const inputModes = [
  { code: "paste" as const, title: "案情与材料", icon: FileText },
  { code: "upload" as const, title: "上传材料", icon: Upload },
  { code: "blank" as const, title: "创建空白案件", icon: FilePlus2 },
];

export default function NewCasePage() {
  const router = useRouter();
  const [step, setStep] = useState<1 | 2>(1);
  const [mode, setMode] = useState<InputMode>("paste");
  const [form, setForm] = useState({ title: "", claimant: "", employer: "", case_type: "AI 著作权纠纷", fact_text: "", claims: "", defenses: "", procedural_posture: "" });
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function pickFiles(event: ChangeEvent<HTMLInputElement>) {
    const selected = Array.from(event.target.files || []);
    const validationError = uploadValidationError(selected);
    if (validationError) {
      setFiles([]);
      setError(validationError);
      event.target.value = "";
      return;
    }
    setError("");
    setFiles(selected);
  }
  function continueToInfo() {
    if (mode === "paste" && !form.fact_text.trim() && !files.length) return setError("请粘贴案件事实或选择至少一份材料。");
    if (mode === "upload" && !files.length) return setError("请先选择至少一份 PDF、DOCX 或 TXT 材料。");
    setError(""); setStep(2);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!form.title.trim()) return setError("请填写案件名称。");
    setBusy(true); setError("");
    try {
      let created: CaseItem;
      if (mode === "blank") {
        created = await api<CaseItem>("/cases", { method: "POST", body: JSON.stringify({ title: form.title.trim(), claimant: form.claimant.trim() || "待识别", employer: form.employer.trim() || "待识别", case_type: form.case_type, workflow_mode: form.case_type === "劳动争议" ? "standard" : "ai_case", claims: form.claims.trim(), defenses: form.defenses.trim(), procedural_posture: form.procedural_posture.trim(), summary: "", raw_facts: "" }) });
      } else {
        const body = new FormData();
        body.append("title", form.title.trim()); body.append("claimant", form.claimant.trim() || "待识别"); body.append("employer", form.employer.trim() || "待识别"); body.append("case_type", form.case_type);
        body.append("fact_text", form.fact_text.trim());
        body.append("claims", form.claims.trim()); body.append("defenses", form.defenses.trim()); body.append("procedural_posture", form.procedural_posture.trim());
        files.forEach((file) => body.append("files", file));
        created = await api<CaseItem>("/ai-cases", { method: "POST", body });
      }
      router.push(`/cases/${created.id}`);
    } catch (requestError) {
      setError(apiErrorMessage(requestError, "案件创建未完成，请检查材料格式或后端服务状态后重试。"));
    } finally { setBusy(false); }
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <Link href="/cases" className="inline-flex items-center gap-2 text-sm text-slate-600 hover:text-court"><ArrowLeft size={16} />返回案件工作区</Link>
      <PageHeading title={step === 1 ? "提供案件材料" : "补充案件信息"} />
      <div className="grid gap-2 sm:grid-cols-2"><StepIndicator active={step === 1} done={step > 1} label="01 提供材料" /><StepIndicator active={step === 2} done={false} label="02 补充信息" /></div>

      {step === 1 ? (
        <section className="space-y-5">
          <div className="grid gap-3 md:grid-cols-3">
            {inputModes.map((item) => {
              const Icon = item.icon;
              const active = mode === item.code;
              return (
                <button type="button" key={item.code} onClick={() => { setMode(item.code); setError(""); }} className={`reasoning-card min-h-36 text-left transition ${active ? "border-court bg-[var(--court-subtle)]" : "hover:border-court"}`}>
                  <Icon size={20} className={active ? "text-court" : "text-slate-400"} />
                  <h2 className="mt-4 font-semibold text-ink">{item.title}</h2>
                </button>
              );
            })}
          </div>
          {mode === "paste" && (
            <div className="intake-composer">
              <div className="intake-field-heading"><div><strong>案件事实</strong></div><span>{form.fact_text.length} 字</span></div>
              <textarea className="min-h-64 w-full rounded-md border border-line bg-white px-4 py-3 text-sm leading-7 focus:border-court" value={form.fact_text} onChange={(event) => setForm({ ...form, fact_text: event.target.value })} placeholder="填写或粘贴案情" />
              <label className="intake-attachment">
                <Files size={17} />
                <span><strong>附加案件材料</strong><small>支持 PDF、DOCX、TXT、图片与扫描件 · 单次不超过 {MAX_UPLOAD_SIZE_LABEL}</small></span>
                <span className="button-secondary">选择文件</span>
                <input className="hidden" type="file" accept=".pdf,.docx,.txt,.jpg,.jpeg,.png,.webp" multiple onChange={pickFiles} />
              </label>
              {files.length > 0 && <div className="intake-file-list">{files.map((file) => <span key={`${file.name}-${file.lastModified}`}><FileText size={13} />{file.name}</span>)}</div>}
            </div>
          )}
          {mode === "upload" && (
            <label className="flex min-h-64 cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed border-line bg-white p-6 text-center hover:border-court">
              <Files size={24} className="text-court" />
              <span className="mt-3 font-medium text-ink">选择案件材料</span>
              <span className="mt-2 text-sm text-slate-500">支持 PDF、DOCX、TXT、图片与扫描件 · 单次不超过 {MAX_UPLOAD_SIZE_LABEL}</span>
              <input className="hidden" type="file" accept=".pdf,.docx,.txt,.jpg,.jpeg,.png,.webp" multiple onChange={pickFiles} />
              {files.length > 0 && (
                <div className="mt-5 flex flex-wrap justify-center gap-2">
                  {files.map((file) => <span className="badge bg-[var(--court-subtle)] text-court" key={`${file.name}-${file.lastModified}`}>{file.name}</span>)}
                </div>
              )}
            </label>
          )}
          {mode === "blank" && (
            <div className="empty-state min-h-64">
              <FilePlus2 size={24} />
              <div>
                <div className="font-medium text-ink">空白案件</div>
              </div>
            </div>
          )}
          {error && <div className="rounded-md border-l-2 border-[var(--warning)] bg-[var(--warning-bg)] px-4 py-3 text-sm text-[var(--warning)]">{error}</div>}
          <div className="flex justify-end"><button className="button-primary" type="button" onClick={continueToInfo}>继续补充信息<ArrowRight size={16} /></button></div>
        </section>
      ) : (
        <form className="space-y-5" onSubmit={submit}>
          <section className="card p-5 sm:p-6">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="案件名称" value={form.title} required onChange={(value) => setForm({ ...form, title: value })} placeholder="例如：视频二创著作权争议" />
              <label className="block">
                <span className="text-xs font-medium text-slate-600">案件类型</span>
                <select className="mt-1 w-full rounded-md border border-line bg-white px-3 py-2 text-sm focus:border-court" value={form.case_type} onChange={(event) => setForm({ ...form, case_type: event.target.value })}>
                  {["AI 著作权纠纷", "AI 肖像权纠纷", "AI 声音权益纠纷", "AI 服务责任纠纷", "知识产权", "合同纠纷", "公司纠纷", "劳动争议", "其他"].map((item) => <option key={item}>{item}</option>)}
                </select>
              </label>
              <Field label="申请人" value={form.claimant} onChange={(value) => setForm({ ...form, claimant: value })} placeholder="可留空，由材料识别" />
              <Field label="被申请人" value={form.employer} onChange={(value) => setForm({ ...form, employer: value })} placeholder="可留空，由材料识别" />
              <label className="block sm:col-span-2"><span className="text-xs font-medium text-slate-600">诉讼请求</span><textarea className="mt-1 min-h-20 w-full rounded-md border border-line px-3 py-2 text-sm focus:border-court" value={form.claims} onChange={(event) => setForm({ ...form, claims: event.target.value })} placeholder="例如：停止传播、删除相关内容、赔偿损失及合理开支" /></label>
              <label className="block sm:col-span-2"><span className="text-xs font-medium text-slate-600">抗辩与反请求</span><textarea className="mt-1 min-h-20 w-full rounded-md border border-line px-3 py-2 text-sm focus:border-court" value={form.defenses} onChange={(event) => setForm({ ...form, defenses: event.target.value })} placeholder="例如：已履行、逾期由对方原因造成、金额尚未结算" /></label>
              <label className="block sm:col-span-2"><span className="text-xs font-medium text-slate-600">程序阶段</span><input className="mt-1 w-full rounded-md border border-line px-3 py-2 text-sm focus:border-court" value={form.procedural_posture} onChange={(event) => setForm({ ...form, procedural_posture: event.target.value })} placeholder="例如：起诉前协商、仲裁一审、诉讼二审" /></label>
            </div>
            <div className="mt-5 rounded-md bg-[var(--surface-subtle)] px-4 py-3 text-sm text-slate-600">
              材料来源：{inputModes.find((item) => item.code === mode)?.title}{files.length ? ` · ${files.length} 份附件` : ""}
            </div>
          </section>
          {error && <div className="rounded-md border-l-2 border-[var(--warning)] bg-[var(--warning-bg)] px-4 py-3 text-sm text-[var(--warning)]">{error}</div>}
          <div className="flex flex-wrap justify-between gap-3">
            <button className="button-secondary" type="button" onClick={() => setStep(1)}><ArrowLeft size={16} />返回材料</button>
            <button className="button-primary" disabled={busy} type="submit"><Scale size={16} />{busy ? "正在建立工作区" : mode === "blank" ? "创建空白案件" : "创建案件并整理事实"}</button>
          </div>
        </form>
      )}
    </div>
  );
}

function StepIndicator({ active, done, label }: { active: boolean; done: boolean; label: string }) {
  return (
    <div className={`flex items-center gap-2 rounded-md border px-3 py-2 text-sm ${active ? "border-court bg-[var(--court-subtle)] text-court" : "border-line bg-white text-slate-500"}`}>
      {done ? <Check size={15} /> : <span className="h-2 w-2 rounded-full bg-current" />}
      {label}
    </div>
  );
}

function Field({ label, value, onChange, placeholder, required = false }: { label: string; value: string; onChange: (value: string) => void; placeholder: string; required?: boolean }) {
  return (
    <label className="block">
      <span className="text-xs font-medium text-slate-600">{label}</span>
      <input required={required} className="mt-1 w-full rounded-md border border-line px-3 py-2 text-sm focus:border-court" value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder} />
    </label>
  );
}
