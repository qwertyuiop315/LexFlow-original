"use client";

import "./intake.css";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Check, FilePlus2, FileText, Files, LoaderCircle, Scale, Upload, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { api, apiErrorMessage, type CaseItem } from "@/lib/api";
import { MAX_UPLOAD_SIZE_LABEL, uploadValidationError } from "@/lib/upload-policy";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { useIntakeDraft } from "@/components/CaseIntakeDraft";
import { Title, Trio } from "@/components/ui/Display";
import { Seg } from "@/components/ui/Slide";

const inputModes = [
  { code: "paste", title: "案情与材料", icon: FileText },
  { code: "upload", title: "上传材料", icon: Upload },
  { code: "blank", title: "创建空白案件", icon: FilePlus2 },
] as const;
type InputMode = typeof inputModes[number]["code"];

const caseTypes = ["AI 著作权纠纷", "AI 肖像权纠纷", "AI 声音权益纠纷", "AI 服务责任纠纷", "知识产权", "合同纠纷", "公司纠纷", "劳动争议", "其他"];
const initialForm = {
  title: "", claimant: "", employer: "", case_type: caseTypes[0],
  fact_text: "", claims: "", defenses: "", procedural_posture: "",
};
const extensions = [".pdf", ".docx", ".txt", ".jpg", ".jpeg", ".png", ".webp"];

async function duplicateAttachment(file: File, existing: File[]) {
  const candidates = existing.filter((entry) => entry.size === file.size);
  if (!candidates.length) return false;
  // The API rejects identical bytes, even when a copy has a different name.
  const bytes = new Uint8Array(await file.arrayBuffer());
  for (const candidate of candidates) {
    const other = new Uint8Array(await candidate.arrayBuffer());
    if (bytes.every((value, i) => value === other[i])) return true;
  }
  return false;
}

function fileSize(size: number) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

export default function NewCasePage() {
  const router = useRouter();
  const confirmAction = useConfirmation();
  const draft = useIntakeDraft();
  const [resumed, setResumed] = useState(() => !!draft.current);
  const [step, setStep] = useState<1 | 2>(() => draft.current?.step ?? 1);
  const [mode, setMode] = useState<InputMode>(() => draft.current?.mode ?? "paste");
  const [form, setForm] = useState(() => draft.current?.form ?? initialForm);
  const [files, setFiles] = useState<File[]>(() => draft.current?.files ?? []);
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState("");
  const picker = useRef<HTMLInputElement>(null);
  const titleInput = useRef<HTMLInputElement>(null);
  const factsInput = useRef<HTMLTextAreaElement>(null);
  const uploadButton = useRef<HTMLButtonElement>(null);
  const submitting = useRef(false);
  const completed = useRef(false);

  const dirty = !!files.length || (Object.keys(initialForm) as Array<keyof typeof initialForm>)
    .some((key) => form[key] !== initialForm[key]);
  // Input modes share in-memory drafts. Only the visible fields belong to this submission.
  const facts = mode === "paste" ? form.fact_text.trim() : "";
  const attachments = mode === "blank" ? [] : files;
  const source = [
    inputModes.find((item) => item.code === mode)?.title,
    facts && `${facts.length} 字`,
    attachments.length > 0 && `${attachments.length} 份附件`,
  ].filter(Boolean).join(" · ");

  useEffect(() => {
    if (!completed.current) draft.current = dirty ? { step, mode, form, files } : null;
  }, [draft, dirty, step, mode, form, files]);

  useEffect(() => {
    if (!dirty) return;
    function warn(event: BeforeUnloadEvent) {
      if (completed.current) return;
      event.preventDefault();
      event.returnValue = true;
    }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  async function leave(reset = false) {
    if (submitting.current) return;
    if (dirty && !await confirmAction({
      title: "放弃新建案件？",
      description: "已填写的信息和所选材料将被清空。",
      confirmLabel: reset ? "清空草稿" : "放弃并返回",
      cancelLabel: "继续填写",
      tone: "destructive",
    })) return;
    draft.current = null;
    if (reset) {
      setResumed(false); setStep(1); setMode("paste"); setForm(initialForm); setFiles([]); setError("");
    } else {
      completed.current = true;
      router.push("/cases");
    }
  }

  async function addFiles(selected: FileList | null) {
    if (checking || !selected?.length) return;
    setChecking(true);
    setError("");
    const next = [...files];
    let skipped = 0;
    try {
      for (const file of Array.from(selected)) {
        if (!extensions.some((extension) => file.name.toLowerCase().endsWith(extension))) {
          return setError(`未添加本批材料。“${file.name}”格式不支持。`);
        }
        if (!file.size) return setError(`未添加本批材料。“${file.name}”是空文件。`);
        if (await duplicateAttachment(file, next)) { skipped++; continue; }
        next.push(file);
        const validationError = uploadValidationError(next);
        if (validationError) return setError(`未添加本批材料。${validationError}`);
      }
      setFiles(next);
      if (skipped) setError(`已跳过 ${skipped} 份重复选择的材料。`);
    } catch {
      setError("无法读取所选文件，请重新选择。");
    } finally {
      setChecking(false);
    }
  }

  function continueToInfo() {
    if (mode !== "blank" && !facts && !attachments.length) {
      if (mode === "paste") factsInput.current?.focus();
      else uploadButton.current?.focus();
      return setError(mode === "paste" ? "请粘贴案件事实或选择至少一份材料。" : "请先选择至少一份材料。");
    }
    setError("");
    setStep(2);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (submitting.current) return;
    if (!form.title.trim()) {
      titleInput.current?.focus();
      return setError("请填写案件名称。");
    }
    submitting.current = true;
    setBusy(true);
    setError("");
    const fields = {
      title: form.title.trim(),
      claimant: form.claimant.trim() || "待识别",
      employer: form.employer.trim() || "待识别",
      case_type: form.case_type,
      claims: form.claims.trim(),
      defenses: form.defenses.trim(),
      procedural_posture: form.procedural_posture.trim(),
    };
    try {
      let created: CaseItem;
      if (mode === "blank") {
        created = await api<CaseItem>("/cases", {
          method: "POST",
          body: JSON.stringify({
            ...fields, workflow_mode: fields.case_type === "劳动争议" ? "standard" : "ai_case",
            summary: "", raw_facts: "",
          }),
        });
      } else {
        const body = new FormData();
        Object.entries(fields).forEach(([key, value]) => body.append(key, value));
        body.append("fact_text", facts);
        attachments.forEach((file) => body.append("files", file));
        created = await api<CaseItem>("/ai-cases", { method: "POST", body });
      }
      completed.current = true;
      draft.current = null;
      router.replace(`/cases/${created.id}`);
    } catch (cause) {
      submitting.current = false;
      setBusy(false);
      setError(apiErrorMessage(cause, "案件创建未完成，请检查材料格式或稍后重试。"));
    }
  }

  const info = [form.title, form.claimant, form.employer, form.claims, form.defenses, form.procedural_posture];
  const cells = [step === 2, ...info.map((value) => !!value.trim())];
  const filled = cells.filter(Boolean).length;
  const locked = busy || checking;

  return (
    <div className="case-intake">
      <aside className="intake-side block-ok">
        <button type="button" className="btn glass sm" disabled={busy} onClick={() => void leave()}><ArrowLeft />返回案件</button>
        <Title>{step === 1 ? "提供案件材料" : "补充案件信息"}</Title>
        <p className="intake-count"><b>{filled}</b>/ {cells.length} 项已填</p>
        <span className="intake-cells" aria-hidden="true">{cells.map((on, index) => <i key={index} data-on={on} />)}</span>
        <ol className="intake-steps" aria-label="新建案件进度">
          <li aria-current={step === 1 ? "step" : undefined}><span>{step === 2 ? <Check /> : "1"}</span>提供材料</li>
          <li aria-current={step === 2 ? "step" : undefined}><span>2</span>补充信息</li>
        </ol>
        {resumed && dirty && <div className="intake-resume" role="status">已恢复未提交的案件
          <button type="button" className="btn glass sm" disabled={locked} onClick={() => void leave(true)}>清空草稿</button>
        </div>}
      </aside>
      {step === 1 ? (
        <section className="intake-form card rv" aria-label="案件材料">
          <Seg label="材料来源" value={mode} onChange={(code) => { setMode(code); setError(""); setDragging(false); }}
            options={inputModes.map(({ code, icon: Icon, title }) => ({ value: code, disabled: checking, label: <><Icon aria-hidden="true" />{title}</> }))} />
          {mode === "paste" && <label className="field">
            <span>案件事实<small>{facts.length} 字</small></span>
            <textarea aria-label="案件事实" ref={factsInput} rows={9} value={form.fact_text} placeholder="填写或粘贴案件事实"
              onChange={(event) => setForm({ ...form, fact_text: event.target.value })} />
          </label>}
          {mode === "blank" ? (
            <div className="nil"><Trio quiet /><strong>先建案件，材料以后再补</strong></div>
          ) : (
            <div className="grid gap-3">
              <input ref={picker} type="file" hidden multiple accept={extensions.join(",")} onChange={(event) => {
                void addFiles(event.currentTarget.files);
                event.currentTarget.value = "";
              }} />
              <button type="button" ref={uploadButton} disabled={checking} className="drop" data-tall={mode === "upload"} data-dragging={dragging}
                onClick={() => picker.current?.click()}
                onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
                onDragLeave={() => setDragging(false)}
                onDrop={(event) => {
                  event.preventDefault(); setDragging(false); void addFiles(event.dataTransfer.files);
                }}>
                <Files />
                <span>
                  <strong>{mode === "paste" ? "附加案件材料" : "选择案件材料"}</strong>
                  <small>可拖入 PDF、DOCX、TXT、JPG、PNG、WEBP，总计 {MAX_UPLOAD_SIZE_LABEL} 以内</small>
                </span>
                <span className="btn sm">{files.length ? "继续添加" : "选择文件"}</span>
              </button>
              {files.length > 0 && <ul className="case-intake-files" aria-label="待上传材料">
                {files.map((file, index) => (
                  <li key={`${file.name}-${index}`}>
                    <FileText /><span title={file.name}>{file.name}</span><small>{fileSize(file.size)}</small>
                    <button type="button" className="x" disabled={checking} aria-label={`移除 ${file.name}`} onClick={() => {
                      setFiles(files.filter((current) => current !== file)); setError("");
                    }}><X /></button>
                  </li>
                ))}
              </ul>}
            </div>
          )}
          {error && <div className="ban bad" role="alert">{error}</div>}
          <footer>
            <span role="status">{attachments.length > 0 && `${attachments.length} 份材料 · ${fileSize(attachments.reduce((sum, file) => sum + file.size, 0))}`}</span>
            <button className="button-primary" type="button" disabled={checking} onClick={continueToInfo}>
              {checking ? <><LoaderCircle className="animate-spin" />核对材料</> : <>继续补充信息<ArrowRight /></>}
            </button>
          </footer>
        </section>
      ) : (
        <form className="intake-form card rv" onSubmit={submit} aria-busy={busy}>
          <p className="chip"><Files size={15} />{source}</p>
          <fieldset disabled={busy}>
            <label className="field wide"><span>案件名称</span>
              <input aria-label="案件名称" autoFocus required ref={titleInput} value={form.title} maxLength={255}
                onChange={(event) => setForm({ ...form, title: event.target.value })} placeholder="例如：视频二创著作权争议" />
            </label>
            <label className="field"><span>案件类型</span>
              <select value={form.case_type} onChange={(event) => setForm({ ...form, case_type: event.target.value })}>
                {caseTypes.map((type) => <option key={type}>{type}</option>)}
              </select>
            </label>
            <label className="field"><span>程序阶段</span>
              <input value={form.procedural_posture} maxLength={255} onChange={(event) => setForm({ ...form, procedural_posture: event.target.value })} placeholder="例如：起诉前协商、仲裁、一审" />
            </label>
            <label className="field"><span>申请人</span>
              <input value={form.claimant} maxLength={120} onChange={(event) => setForm({ ...form, claimant: event.target.value })} placeholder="可留空" />
            </label>
            <label className="field"><span>被申请人</span>
              <input value={form.employer} maxLength={120} onChange={(event) => setForm({ ...form, employer: event.target.value })} placeholder="可留空" />
            </label>
            <label className="field"><span>诉讼请求</span>
              <textarea rows={4} value={form.claims} onChange={(event) => setForm({ ...form, claims: event.target.value })} placeholder="例如：停止传播、删除内容、赔偿损失" />
            </label>
            <label className="field"><span>抗辩与反请求</span>
              <textarea rows={4} value={form.defenses} onChange={(event) => setForm({ ...form, defenses: event.target.value })} placeholder="例如：已取得授权、使用范围符合合同约定" />
            </label>
          </fieldset>
          {error && <div className="ban bad" role="alert">{error}</div>}
          <footer>
            <button className="button-secondary" type="button" disabled={busy} onClick={() => { setError(""); setStep(1); }}>
              <ArrowLeft />返回材料
            </button>
            <button className="button-primary" disabled={busy} type="submit">
              {busy ? <><LoaderCircle className="animate-spin" />正在建立工作区</>
                : <><Scale />{mode === "blank" ? "创建空白案件" : "创建案件并整理事实"}</>}
            </button>
          </footer>
        </form>
      )}
    </div>
  );
}
