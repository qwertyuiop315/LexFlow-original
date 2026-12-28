"use client";

import { useEffect, useMemo, useState } from "react";
import { ArrowUpRight, ChevronDown, Eye, EyeOff, LockKeyhole, RefreshCw } from "lucide-react";
import {
  api,
  apiErrorMessage,
  headerToken,
  type AIExecutionLog,
  type IntegrationStatus,
  type IntegrationTestResult,
  type LLMApiKeyStatus,
  type LLMSettings,
} from "@/lib/api";
import { useConfirmation } from "@/components/ConfirmationProvider";
import { Nil, Pip, Title } from "@/components/ui/Display";
import { LoadingState } from "@/components/ui/ReasoningUI";
import type { Tone } from "@/lib/tone";
import "./services.css";

const taskLabels: Record<string, string> = {
  fact_extraction: "事实整理",
  issue_identification: "争点梳理",
  legal_analysis: "分析意见",
  legal_reasoning: "请求权分析",
  redaction_semantic_detection: "敏感信息检测",
  case_comparison: "类案比较",
  connection_test: "连接检测",
};

const keySourceLabels = {
  database: "加密保险箱",
  environment: "部署环境",
  none: "尚未配置",
  unavailable: "保险箱不可用",
} as const;

function connection(item: IntegrationStatus, result?: IntegrationTestResult): { label: string; tone: Tone } {
  if (result) return result.success ? { label: "已连通", tone: "ok" } : { label: "连接失败", tone: "miss" };
  return item.configured ? { label: "待检测", tone: "near" } : { label: "未配置", tone: "none" };
}

export default function AISettingsPage() {
  const [settings, setSettings] = useState<LLMSettings | null>(null);
  const [logs, setLogs] = useState<AIExecutionLog[]>([]);
  const [integrations, setIntegrations] = useState<IntegrationStatus[]>([]);
  const [integrationResults, setIntegrationResults] = useState<Partial<Record<IntegrationStatus["code"], IntegrationTestResult>>>({});
  const [provider, setProvider] = useState<LLMSettings["provider"]>("deepseek");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [showApiKey, setShowApiKey] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [adminToken, setAdminToken] = useState("");
  const confirmAction = useConfirmation();

  function authHeaders(token = adminToken) {
    return token ? { "X-Admin-Token": headerToken(token) } : undefined;
  }

  async function load(token = adminToken) {
    setBusy("load");
    setError("");
    try {
      const [nextSettings, nextLogs, nextIntegrations] = await Promise.all([
        api<LLMSettings>("/admin/llm-settings", { headers: authHeaders(token) }),
        api<AIExecutionLog[]>("/admin/ai-executions?limit=30", { headers: authHeaders(token) }),
        api<IntegrationStatus[]>("/admin/integrations", { headers: authHeaders(token) }),
      ]);
      setSettings(nextSettings);
      setProvider(nextSettings.provider);
      setModel(nextSettings.model);
      setLogs(nextLogs);
      setIntegrations(nextIntegrations);
    } catch (requestError) {
      setError(apiErrorMessage(requestError, "服务设置暂时无法读取。"));
    } finally {
      setBusy("");
    }
  }

  useEffect(() => {
    void load("");
  }, []);

  const selectedProvider = useMemo(
    () => settings?.providers.find((item) => item.code === provider) ?? null,
    [provider, settings],
  );
  const successCount = useMemo(() => logs.filter((item) => item.success).length, [logs]);

  async function applySettings() {
    if (!settings) return;
    setBusy("save");
    setError("");
    setNotice("");
    try {
      const next = await api<LLMSettings>("/admin/llm-settings", {
        method: "PUT",
        headers: authHeaders(),
        body: JSON.stringify({ provider, model: model.trim() || selectedProvider?.default_model }),
      });
      setSettings(next);
      setModel(next.model);
      setNotice(`${selectedProvider?.label ?? provider} 已启用。`);
      setIntegrations(await api<IntegrationStatus[]>("/admin/integrations", { headers: authHeaders() }));
    } catch (requestError) {
      setError(apiErrorMessage(requestError, "设置保存失败。"));
    } finally {
      setBusy("");
    }
  }

  async function saveKeyAndTest() {
    const secret = apiKey.trim();
    if (secret.length < 8 || !settings) {
      setError("请填写有效的 API Key。");
      return;
    }
    setApiKey("");
    setBusy("key-save");
    setError("");
    setNotice("");
    try {
      await api<LLMApiKeyStatus>(`/admin/llm-api-keys/${provider}`, {
        method: "PUT",
        headers: authHeaders(),
        body: JSON.stringify({ api_key: secret }),
      });
      const next = await api<LLMSettings>("/admin/llm-settings", {
        method: "PUT",
        headers: authHeaders(),
        body: JSON.stringify({ provider, model: model.trim() || selectedProvider?.default_model }),
      });
      const result = await api<IntegrationTestResult>("/admin/integrations/llm/test", {
        method: "POST",
        headers: authHeaders(),
      });
      setSettings(next);
      setModel(next.model);
      setIntegrationResults((current) => ({ ...current, llm: result }));
      const [nextLogs, nextIntegrations] = await Promise.all([
        api<AIExecutionLog[]>("/admin/ai-executions?limit=30", { headers: authHeaders() }),
        api<IntegrationStatus[]>("/admin/integrations", { headers: authHeaders() }),
      ]);
      setLogs(nextLogs);
      setIntegrations(nextIntegrations);
      if (result.success) setNotice(`${result.provider} 连接成功 · ${result.latency_ms} ms`);
      else setError(result.message);
    } catch (requestError) {
      setError(apiErrorMessage(requestError, "密钥保存或连接检测失败。"));
    } finally {
      setBusy("");
    }
  }

  async function removeStoredKey() {
    if (!selectedProvider || selectedProvider.key_source !== "database") return;
    const confirmed = await confirmAction({
      title: `移除 ${selectedProvider.label} 密钥？`,
      description: "加密保险箱中的密钥将被删除。若部署环境没有备用密钥，该分析服务会立即变为未配置状态。",
      confirmLabel: "移除密钥",
      tone: "destructive",
    });
    if (!confirmed) return;
    setBusy("key-remove");
    setError("");
    setNotice("");
    try {
      await api<LLMApiKeyStatus>(`/admin/llm-api-keys/${provider}`, {
        method: "DELETE",
        headers: authHeaders(),
      });
      const [nextSettings, nextIntegrations] = await Promise.all([
        api<LLMSettings>("/admin/llm-settings", { headers: authHeaders() }),
        api<IntegrationStatus[]>("/admin/integrations", { headers: authHeaders() }),
      ]);
      setSettings(nextSettings);
      setIntegrations(nextIntegrations);
      setNotice("已移除保险箱密钥。");
    } catch (requestError) {
      setError(apiErrorMessage(requestError, "密钥移除失败。"));
    } finally {
      setBusy("");
    }
  }

  async function testIntegration(code: IntegrationStatus["code"]) {
    setBusy(`test:${code}`);
    setError("");
    setNotice("");
    try {
      const result = await api<IntegrationTestResult>(`/admin/integrations/${code}/test`, {
        method: "POST",
        headers: authHeaders(),
      });
      setIntegrationResults((current) => ({ ...current, [code]: result }));
      if (result.success) setNotice(`${result.provider} 连接成功 · ${result.latency_ms} ms`);
      else setError(result.message);
    } catch (requestError) {
      setError(apiErrorMessage(requestError, "连接检测失败。"));
    } finally {
      setBusy("");
    }
  }

  return <div className="services">
    <header className="page-heading">
      <Title>服务接入</Title>
      <div className="acts">
        <label className="find services-token"><LockKeyhole /><input type="password" value={adminToken} onChange={(event) => setAdminToken(event.target.value)} autoComplete="off" placeholder="管理口令" aria-label="管理口令" /></label>
        <button type="button" className="btn" disabled={Boolean(busy)} onClick={() => void load()}><RefreshCw className={busy === "load" ? "animate-spin" : ""} />刷新</button>
      </div>
    </header>

    <div aria-live="polite">
      {error && <p className="ban bad">{error}</p>}
      {notice && <p className="ban ok">{notice}</p>}
    </div>

    {!settings && busy === "load" && <LoadingState label="正在读取服务设置" />}

    {integrations.length > 0 && <section className="services-status" aria-label="连接状态">
      {integrations.map((item) => {
        const result = integrationResults[item.code], state = connection(item, result);
        return <article key={item.code} className="card" data-tone={state.tone}>
          <header><Pip tone={state.tone} /><h2>{item.label}</h2></header>
          <p className="services-state">{state.label}{result?.success && <small>{result.latency_ms} ms</small>}</p>
          <p>{result?.message || item.message}</p>
          <footer>
            <button type="button" className="btn sm" disabled={Boolean(busy) || !item.configured} onClick={() => void testIntegration(item.code)}>{busy === `test:${item.code}` ? "检测中" : "检测连接"}</button>
            <span title={item.endpoint}>{item.provider}</span>
            {item.documentation_url && <a href={item.documentation_url} target="_blank" rel="noreferrer" aria-label={`${item.label} 文档`}>文档<ArrowUpRight /></a>}
          </footer>
        </article>;
      })}
    </section>}

    {settings && <section className="card services-engine" aria-label="分析引擎">
      <div className="services-providers">
        <h2>分析引擎</h2>
        <div role="radiogroup" aria-label="分析服务">
          {settings.providers.map((item) => <button key={item.code} type="button" role="radio" aria-checked={provider === item.code} onClick={() => {
            setProvider(item.code);
            setModel(item.default_model);
            setApiKey("");
          }}>
            <Pip tone={item.configured ? "ok" : "none"} label={item.configured ? "已配置" : "未配置"} />
            <strong>{item.label}</strong>
            {settings.provider === item.code && <small>使用中</small>}
          </button>)}
        </div>
      </div>

      <form className="services-key" onSubmit={(event) => { event.preventDefault(); void saveKeyAndTest(); }}>
        <header><h2>{selectedProvider?.label ?? "服务密钥"}</h2>
          {selectedProvider && <span className={`chip ${selectedProvider.configured ? "ok" : ""}`}>{selectedProvider.configured ? `${keySourceLabels[selectedProvider.key_source]} ${selectedProvider.key_hint ?? ""}` : keySourceLabels[selectedProvider.key_source]}</span>}</header>
        <label className="field"><span>模型</span><input value={model} onChange={(event) => setModel(event.target.value)} placeholder={selectedProvider?.default_model} /></label>
        <label className="field"><span>API Key</span>
          <span className="services-secret">
            <input type={showApiKey ? "text" : "password"} value={apiKey} onChange={(event) => setApiKey(event.target.value)} autoComplete="new-password" spellCheck={false} maxLength={4096}
              placeholder={selectedProvider?.key_hint ? `已保存 ${selectedProvider.key_hint}` : "粘贴密钥"} />
            <button type="button" className="icon-button" onClick={() => setShowApiKey((current) => !current)} aria-label={showApiKey ? "隐藏密钥" : "显示密钥"}>{showApiKey ? <EyeOff /> : <Eye />}</button>
          </span>
        </label>
        <footer>
          {selectedProvider?.key_source === "database" && <button type="button" className="btn quiet" disabled={Boolean(busy)} onClick={() => void removeStoredKey()}>移除密钥</button>}
          <button type="button" className="button-secondary" disabled={Boolean(busy)} onClick={() => void applySettings()}>{busy === "save" ? "正在应用" : "应用设置"}</button>
          <button type="submit" className="button-primary" disabled={Boolean(busy) || apiKey.trim().length < 8}>{busy === "key-save" ? "正在连接" : "保存并检测"}</button>
        </footer>
      </form>
    </section>}

    {settings && <details className="card services-log">
      <summary><h2>处理记录</h2><span>{logs.length ? `最近 ${logs.length} 次，成功 ${successCount} 次` : "还没有记录"}</span><ChevronDown /></summary>
      {logs.length ? <div className="sheetbox"><table>
        <thead><tr><th>时间</th><th>任务</th><th>服务</th><th>耗时</th><th>结果</th></tr></thead>
        <tbody>{logs.map((item) => <tr key={item.id}>
          <td>{new Date(item.created_at).toLocaleString("zh-CN")}</td>
          <td>{item.skill_name || taskLabels[item.task_type] || item.task_type}</td>
          <td>{item.provider} / {item.model}</td>
          <td>{item.latency_ms} ms</td>
          <td><span className="services-result"><Pip tone={item.success ? "ok" : "miss"} />{item.success ? "成功" : "失败"}</span></td>
        </tr>)}</tbody>
      </table></div> : <Nil title="还没有处理记录" />}
    </details>}
  </div>;
}
