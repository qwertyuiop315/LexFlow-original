"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { api, apiErrorMessage, type CaseOverview } from "@/lib/api";
import { loadCaseOverviews } from "@/lib/case-overviews";
import { downloadBlob } from "@/lib/local-vision";
import FirmGate, { type Access } from "../FirmGate";
import StudioRetrieval, {
  type RetrievalMode,
  type Coverage,
} from "../StudioRetrieval";
import StudioTemplates from "../StudioTemplates";
import StudioLearning from "../StudioLearning";
import css from "./studio.module.css";

type FileCopy = {
  space: string;
  title: string;
  text: string;
  purpose: string;
  reviewed: boolean;
};
type Sources = { items: Record<string, FileCopy>; warning: string };
type Vault = {
  revision: number;
  created?: string;
  spaces: Record<string, { name: string; case_id: number | null }>;
  templates: React.ComponentProps<typeof StudioTemplates>["data"];
  learning: React.ComponentProps<typeof StudioLearning>["data"];
};
type Preview = {
  coverage?: Coverage;
  ticket: string;
  messages: { content: string }[];
  destination: string;
};
const blank = {
  space: "",
  title: "",
  text: "",
  purpose: "研究参考",
  reviewed: false,
  id: "",
};
const library = "library";
async function call<T>(path: string, body?: unknown) {
  if (sessionStorage.getItem("lexflow.firm.session")) {
    return api<T>("/studio" + path, {
      headers: {
        "X-Firm-Room": sessionStorage.getItem("lexflow.firm.room") || "",
      },
      method: body ? "POST" : "GET",
      body: body instanceof FormData ? body : JSON.stringify(body),
    });
  }
  const keyName = "lexflow.studio.v1";
  let key = localStorage.getItem(keyName);
  if (!key) {
    key = Array.from(crypto.getRandomValues(new Uint8Array(32)), (v) =>
      v.toString(16).padStart(2, "0"),
    ).join("");
    localStorage.setItem(keyName, key);
  }
  return api<T>("/studio" + path, {
    headers: { "X-Studio-Key": key },
    method: body ? "POST" : "GET",
    body: body instanceof FormData ? body : JSON.stringify(body),
  });
}
export default function Studio() {
  return (
    <FirmGate>
      {(access) => (
        <Workspace key={`${access.room}:${access.role}`} access={access} />
      )}
    </FirmGate>
  );
}
function Workspace({ access }: { access: Access }) {
  const [retrieval, setRetrieval] = useState<RetrievalMode>("hybrid");
  const [budget, setBudget] = useState(18000);
  const shared = !!access.room,
    viewer = access.role === "viewer",
    manager = !shared || access.admin;

  const [data, setData] = useState<Vault>(),
    [cases, setCases] = useState<CaseOverview[]>([]),
    [space, setSpace] = useState(shared ? "team" : library),
    [name, setName] = useState(""),
    [bind, setBind] = useState(0);
  const [sources, setSources] = useState<Sources>(),
    [history, setHistory] = useState(false),
    [other, setOther] = useState(0),
    [authorized, setAuthorized] = useState(false),
    [checked, check] = useState<string[]>([]);
  const [file, setFile] = useState(blank),
    [opened, open] = useState(""),
    [tab, setTab] = useState(0),
    [busy, setBusy] = useState(false),
    [error, fail] = useState("");
  const [template, pick] = useState("plain"),
    [fields, fill] = useState<Record<string, string>>({}),
    [query, ask] = useState(""),
    [online, connect] = useState(false),
    [remember, keep] = useState(false),
    [plan, preview] = useState<Preview>(),
    [approved, approve] = useState(false);
  const [before, original] = useState(""),
    [text, write] = useState("");
  const cid = data?.spaces[space]?.case_id ?? null,
    revision = data?.revision;
  const chosen = data?.templates.items.find((t) => t.id === template);
  function issue(e: unknown) {
    fail(apiErrorMessage(e, "操作失败，请刷新后重试。"));
  }
  function reset() {
    preview(undefined);
    approve(false);
  }
  function clearResult() {
    original("");
    write("");
    fill({});
    reset();
  }
  function clearSelection() {
    check([]);
    open("");
    setSources(undefined);
    reset();
  }
  function changeSpace(id: string) {
    clearSelection();
    clearResult();
    setSpace(id);
    setFile(blank);
    setHistory(false);
    setOther(0);
    setAuthorized(false);
    ask("");
    connect(false);
    keep(false);
    setTab(0);
  }
  useEffect(() => {
    call<Vault>("")
      .then((v) => {
        setData(v);
        pick(v.templates.default);
      })
      .catch(issue);
    if (access.admin && !shared)
      loadCaseOverviews().then(setCases).catch(issue);
    function changed(event: StorageEvent) {
      if (access.enabled) return;
      if (
        event.key !== "lexflow.studio.revision" &&
        event.key !== "lexflow.studio.v1" &&
        event.key !== null
      )
        return;
      clearSelection();
      if (event.key !== "lexflow.studio.revision") setData(undefined);
      fail("其他窗口已更改资料库，请先复制未保存的修改，再重新加载。");
    }
    window.addEventListener("storage", changed);
    return () => window.removeEventListener("storage", changed);
  }, []);
  useEffect(() => {
    if (revision === undefined) return;
    let live = true;
    call<Sources>("/sources", {
      revision,
      space,
      history,
      other: (authorized && other) || null,
      authorized,
    })
      .then((v) => {
        if (live) {
          setSources(v);
          check((old) =>
            old.filter(
              (k) => v.items[k]?.reviewed && v.items[k].purpose !== "仅本地",
            ),
          );
        }
      })
      .catch((e) => {
        if (live) {
          clearSelection();
          issue(e);
        }
      });
    return () => {
      live = false;
    };
  }, [revision, space, history, other, authorized]);
  async function run(fn: () => Promise<void>) {
    fail("");
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      issue(e);
      reset();
      throw e;
    } finally {
      setBusy(false);
    }
  }
  function act(fn: () => Promise<void>) {
    void run(fn).catch(() => {});
  }
  async function edit(action: string, payload: Record<string, unknown>) {
    const v = await call<Vault>("/edit", { action, payload, revision });
    reset();
    setData(v);
    localStorage.setItem("lexflow.studio.revision", String(v.revision));
    if (v.created) {
      changeSpace(v.created);
      setName("");
      setBind(0);
    }
    if (action === "delete") changeSpace(library);
    if (["file", "remove", "clear"].includes(action)) {
      clearSelection();
      setFile(blank);
    }
    if (!v.templates.items.some((t) => t.id === template)) {
      pick(v.templates.default);
      fill({});
    }
  }
  function remove(action: string, id: string) {
    if (window.confirm("确定删除？相关工作空间历史也将清除，操作无法撤销。"))
      act(() => edit(action, { id }));
  }
  function choose(id: string) {
    pick(id);
    fill({});
    reset();
  }
  const task = {
    retrieval,
    budget,
    revision,
    space,
    history,
    other: (authorized && other) || null,
    authorized,
    query,
    selected: checked,
    template,
    online,
    remember,
  };
  const viewed = sources?.items[opened];
  return (
    <div className={css.root}>
      <Link href="/counsel">← 律师建议与初稿</Link>
      <h1>我的工作空间</h1>
      {!access.enabled && (
        <p>
          当前浏览器持有资料库钥匙。清除站点数据后将失去访问权，共用浏览器请使用独立用户配置。
        </p>
      )}
      {error && (
        <div role="alert" className={css.alert}>
          {error} <button onClick={() => location.reload()}>重新加载</button>
        </div>
      )}
      {data && (
        <fieldset disabled={busy}>
          {!shared && (
            <div className={css.bar}>
              <select
                aria-label="切换空间"
                value={space}
                onChange={(e) => changeSpace(e.target.value)}
              >
                <option value={library}>个人资料库</option>
                {Object.entries(data.spaces).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v.name}
                    {v.case_id ? ` · 案件 #${v.case_id}` : ""}
                  </option>
                ))}
              </select>
              <input
                placeholder="新工作空间名称"
                maxLength={80}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
              <select
                aria-label="关联案件"
                value={bind}
                onChange={(e) => setBind(+e.target.value)}
              >
                <option value={0}>不关联案件</option>
                {cases.map(({ case: c }) => (
                  <option key={c.id} value={c.id}>
                    #{c.id} {c.title}
                  </option>
                ))}
              </select>
              <button
                disabled={!name.trim()}
                onClick={() =>
                  act(() => edit("create", { name, case_id: bind || null }))
                }
              >
                新建空间
              </button>
              {space !== library && (
                <button onClick={() => remove("delete", space)}>
                  删除空间
                </button>
              )}
            </div>
          )}
          <nav className={css.bar}>
            {["资料与历史", "模板与提示词", "起草与导出", "个人偏好学习"].map(
              (n, i) =>
                shared && i === 3 ? null : (
                  <button
                    key={n}
                    aria-pressed={tab === i}
                    onClick={() => setTab(i)}
                  >
                    {n}
                  </button>
                ),
            )}
            <small>已选 {checked.length} / 48</small>
          </nav>
          <div hidden={tab !== 0}>
            <div className={css.grid}>
              <section>
                <h2>可用资料</h2>
                <p>
                  勾选后才纳入起草。
                  {shared ? "本空间资料在团队内共享。" : "个人库在各空间共享。"}
                  写作风格只提取结构。
                </p>
                <label>
                  <input
                    type="checkbox"
                    checked={history}
                    onChange={(e) => {
                      clearSelection();
                      setHistory(e.target.checked);
                      setOther(0);
                      setAuthorized(false);
                    }}
                  />{" "}
                  查看历史数据
                </label>
                {history && (
                  <div className={css.bar}>
                    <select
                      aria-label="借鉴其他案件"
                      value={other}
                      onChange={(e) => {
                        clearSelection();
                        setOther(+e.target.value);
                        setAuthorized(false);
                      }}
                    >
                      <option value={0}>仅当前范围</option>
                      {cases
                        .filter((x) => x.case.id !== cid)
                        .map(({ case: c }) => (
                          <option key={c.id} value={c.id}>
                            借鉴 #{c.id} {c.title}
                          </option>
                        ))}
                    </select>
                    {!!other && (
                      <label>
                        <input
                          type="checkbox"
                          checked={authorized}
                          onChange={(e) => {
                            clearSelection();
                            setAuthorized(e.target.checked);
                          }}
                        />{" "}
                        已获授权，仅查看他案写作结构
                      </label>
                    )}
                    <button
                      disabled={!manager}
                      onClick={() => remove("clear", space)}
                    >
                      清空空间生成历史
                    </button>
                  </div>
                )}
                {sources?.warning && <p>{sources.warning}</p>}
                {sources && !Object.keys(sources.items).length && (
                  <p>这里还没有资料。可以导入文件或粘贴一份笔记。</p>
                )}
                {Object.entries(sources?.items ?? {}).map(([k, v]) => (
                  <div key={k} className={css.row}>
                    <label>
                      <input
                        type="checkbox"
                        disabled={
                          !v.reviewed ||
                          v.purpose === "仅本地" ||
                          (checked.length >= 48 && !checked.includes(k))
                        }
                        checked={checked.includes(k)}
                        onChange={(e) => {
                          check(
                            e.target.checked
                              ? [...checked, k]
                              : checked.filter((x) => x !== k),
                          );
                          reset();
                        }}
                      />{" "}
                      {v.title}
                      <small>
                        {" "}
                        {v.space === library ? "个人库 · " : ""}
                        {v.purpose} · {v.text.length} 字{" "}
                        {!v.reviewed && "待复核"}
                      </small>
                    </label>
                    <button onClick={() => open(k)}>查看</button>
                  </div>
                ))}
                {viewed && (
                  <>
                    <pre>{viewed.text}</pre>
                    {viewed.space === space && !viewer && (
                      <div className={css.bar}>
                        <button
                          onClick={() =>
                            setFile({ ...viewed, id: opened, reviewed: false })
                          }
                        >
                          编辑与复核
                        </button>
                        <button
                          disabled={!manager}
                          onClick={() => remove("remove", opened)}
                        >
                          删除资料
                        </button>
                      </div>
                    )}
                  </>
                )}
                <button className={css.primary} onClick={() => setTab(2)}>
                  进入起草 →
                </button>
              </section>
              {!viewer && (
                <section>
                  <h2>{file.id ? "复核资料" : "添加资料"}</h2>
                  <p>
                    保存提取后的文字副本。支持 UTF-8 TXT、DOCX、PDF
                    和图片，图片需本地 OCR。单份 8 MiB、100 万字以内。
                  </p>
                  <input
                    aria-label="导入资料"
                    type="file"
                    accept=".pdf,.docx,.txt,.jpg,.jpeg,.png,.webp"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      e.target.value = "";
                      if (f)
                        act(async () => {
                          const form = new FormData();
                          form.append("file", f);
                          setFile({
                            ...blank,
                            ...(await call<{ title: string; text: string }>(
                              "/extract",
                              form,
                            )),
                          });
                        });
                    }}
                  />
                  <div className={css.bar}>
                    <input
                      placeholder="资料标题"
                      maxLength={120}
                      value={file.title}
                      onChange={(e) =>
                        setFile({ ...file, title: e.target.value })
                      }
                    />
                    <select
                      aria-label="资料用途"
                      value={file.purpose}
                      onChange={(e) =>
                        setFile({
                          ...file,
                          purpose: e.target.value,
                          reviewed: false,
                        })
                      }
                    >
                      {[
                        ...(space === library ? [] : ["本案材料"]),
                        "研究参考",
                        "写作风格",
                        "仅本地",
                      ].map((x) => (
                        <option key={x}>{x}</option>
                      ))}
                    </select>
                  </div>
                  <textarea
                    rows={9}
                    maxLength={1000000}
                    placeholder="粘贴正文或检查提取结果，移除敏感信息"
                    value={file.text}
                    onChange={(e) =>
                      setFile({
                        ...file,
                        text: e.target.value,
                        reviewed: false,
                      })
                    }
                  />
                  <label>
                    <input
                      type="checkbox"
                      checked={file.reviewed}
                      onChange={(e) =>
                        setFile({ ...file, reviewed: e.target.checked })
                      }
                    />{" "}
                    已获授权并复核脱敏，允许按用途使用
                  </label>
                  <div className={css.bar}>
                    <button
                      disabled={!file.title.trim() || !file.text.trim()}
                      onClick={() =>
                        act(() => edit("file", { ...file, space }))
                      }
                    >
                      保存资料
                    </button>
                    <button onClick={() => setFile(blank)}>清空输入</button>
                  </div>
                </section>
              )}
            </div>
          </div>
          <div hidden={tab !== 1}>
            <section>
              <StudioTemplates
                key={space}
                data={data.templates}
                caseId={cid}
                spaceId={space}
                busy={busy || !manager}
                selected={template}
                onPick={choose}
                source={
                  viewed?.reviewed && viewed.purpose === "写作风格"
                    ? viewed.text
                    : text
                }
                save={(payload) => run(() => edit("templates", payload))}
              />
            </section>
          </div>
          <div hidden={tab !== 2}>
            <div className={css.grid}>
              <section>
                <h2>本次任务</h2>
                <select
                  aria-label="使用模板"
                  value={template}
                  onChange={(e) => choose(e.target.value)}
                >
                  {data.templates.items.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.title}
                    </option>
                  ))}
                </select>
                <p>
                  {checked
                    .map((k, i) => `[${i + 1}] ${sources?.items[k]?.title}`)
                    .join(" · ") || "未选择资料，只使用本次任务与起草要求。"}
                </p>
                <textarea
                  rows={5}
                  maxLength={2000}
                  placeholder="本次任务与提示词"
                  value={query}
                  onChange={(e) => {
                    ask(e.target.value);
                    reset();
                  }}
                />
                <label>
                  <input
                    type="checkbox"
                    disabled={viewer}
                    checked={online}
                    onChange={(e) => {
                      connect(e.target.checked);
                      reset();
                    }}
                  />{" "}
                  使用已配置的 AI 模型
                </label>
                <label>
                  <input
                    type="checkbox"
                    disabled={viewer}
                    checked={remember}
                    onChange={(e) => {
                      keep(e.target.checked);
                      reset();
                    }}
                  />{" "}
                  保存本次任务与结果到历史（全库最近 50 条）
                </label>
                <StudioRetrieval
                  mode={retrieval}
                  budget={budget}
                  onChange={(m, b) => {
                    setRetrieval(m);
                    setBudget(b);
                    reset();
                  }}
                  coverage={plan?.coverage}
                  selected={checked.map((k) => sources?.items[k])}
                />
                <button
                  onClick={() =>
                    act(async () => {
                      approve(false);
                      preview(await call<Preview>("/preview", task));
                    })
                  }
                  disabled={!query.trim() || !sources}
                >
                  预览上下文
                </button>
                {plan && (
                  <>
                    <h3>{plan.destination}</h3>
                    <pre>
                      {plan.messages.map((m) => m.content).join("\n\n")}
                    </pre>
                    <label>
                      <input
                        type="checkbox"
                        checked={approved}
                        onChange={(e) => approve(e.target.checked)}
                      />{" "}
                      已核对用途和范围{online ? "，同意发送至上述模型" : ""}
                    </label>
                    <button
                      className={css.primary}
                      disabled={!approved}
                      onClick={() =>
                        act(async () => {
                          const result = await call<{
                            text: string;
                            revision: number;
                          }>("/generate", {
                            ...task,
                            approved,
                            ticket: plan.ticket,
                          });
                          if (remember)
                            localStorage.setItem(
                              "lexflow.studio.revision",
                              String(result.revision),
                            );
                          original(result.text);
                          write(result.text);
                          setData({ ...data, revision: result.revision });
                          reset();
                        })
                      }
                    >
                      {online ? "生成初稿" : "本地整理"}
                    </button>
                  </>
                )}
              </section>
              <section>
                <h2>律师复核</h2>
                <p>
                  本地整理只汇总所选材料和要求。正文可编辑，模板变量只在导出时填入，不发送给模型。
                </p>
                <textarea
                  aria-label="正文编辑"
                  rows={11}
                  value={text}
                  maxLength={32000}
                  onChange={(e) => write(e.target.value)}
                />
                {chosen?.fields.map((f) => (
                  <label key={f}>
                    {f}{" "}
                    <input
                      value={fields[f] ?? ""}
                      onChange={(e) => fill({ ...fields, [f]: e.target.value })}
                    />
                  </label>
                ))}
                <details>
                  <summary>查看套用效果</summary>
                  <pre>
                    {chosen?.body.replace(/\{\{([^{}]+)\}\}/g, (raw, k) =>
                      k === "正文" ? text : fields[k] || raw,
                    )}
                  </pre>
                </details>
                <div className={css.bar}>
                  <button
                    disabled={
                      viewer ||
                      (Boolean(chosen?.body.includes("{{正文}}")) &&
                        !text.trim())
                    }
                    onClick={() =>
                      act(async () => {
                        const r = await call<{ content: string }>("/export", {
                          revision,
                          template,
                          fields,
                          text,
                        });
                        downloadBlob(
                          new Blob(
                            [
                              Uint8Array.from(atob(r.content), (c) =>
                                c.charCodeAt(0),
                              ),
                            ],
                            {
                              type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                            },
                          ),
                          `${chosen?.title}.docx`,
                        );
                      })
                    }
                  >
                    导出 Word
                  </button>
                  <button hidden={shared} onClick={() => setTab(3)}>
                    学习我的修改
                  </button>
                </div>
              </section>
            </div>
          </div>
          <div hidden={tab !== 3}>
            <section>
              <StudioLearning
                key={space}
                data={data.learning}
                before={before}
                after={text}
                busy={busy}
                save={(payload) => run(() => edit("learning", payload))}
              />
            </section>
          </div>
        </fieldset>
      )}
    </div>
  );
}
