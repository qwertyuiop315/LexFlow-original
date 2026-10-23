"use client";

import { useEffect, useMemo, useState } from "react";
import {
  Activity,
  CheckCircle2,
  ChevronDown,
  Clock3,
  Database,
  ExternalLink,
  Eye,
  EyeOff,
  KeyRound,
  LockKeyhole,
  RefreshCw,
  Save,
  ShieldCheck,
  Trash2,
  Wifi,
  XCircle,
} from "lucide-react";
import {
  api,
  apiErrorMessage,
  type AIExecutionLog,
  type IntegrationStatus,
  type IntegrationTestResult,
  type LLMApiKeyStatus,
  type LLMSettings,
} from "@/lib/api";
import { useConfirmation } from "@/components/ConfirmationProvider";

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
    return token ? { "X-Admin-Token": token } : undefined;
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
  const readyCount = integrations.filter((item) => item.configured).length;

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

  return (
    <div className="service-console">
      <header className="service-hero reveal-up">
        <div className="service-hero-glow" aria-hidden="true" />
        <div className="relative z-10 flex flex-wrap items-end justify-between gap-5">
          <div>
            <h1>服务接入</h1>
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <label className="admin-token-field">
              <span>管理口令</span>
              <input
                type="password"
                value={adminToken}
                onChange={(event) => setAdminToken(event.target.value)}
                autoComplete="off"
                placeholder="仅本次会话"
                aria-label="管理口令"
              />
            </label>
            <button className="button-secondary" disabled={Boolean(busy)} onClick={() => void load()}>
              <RefreshCw size={15} className={busy === "load" ? "animate-spin" : ""} />
              刷新
            </button>
          </div>
        </div>
        <div className="service-metrics relative z-10">
          <span><Activity size={14} />{integrations.length || 3} 项服务</span>
          <span><ShieldCheck size={14} />{readyCount} 项已配置</span>
          <span><LockKeyhole size={14} />密钥不回显</span>
        </div>
      </header>

      <div aria-live="polite" className="min-h-0">
        {error && <div className="feedback-state reveal-up border-[var(--danger-border)] bg-[var(--danger-bg)] text-[var(--danger)]">{error}</div>}
        {notice && <div className="feedback-state reveal-up border-[var(--mint-border)] bg-[var(--mint-subtle)] text-[var(--mint)]"><CheckCircle2 size={17} />{notice}</div>}
      </div>

      <section className="service-config-grid">
        <div className="service-panel reveal-up" style={{ animationDelay: "40ms" }}>
          <div className="service-panel-heading">
            <div><span>01</span><h2>分析引擎</h2></div>
            <small>{settings?.source === "database" ? "在线设置" : "部署默认"}</small>
          </div>
          <div className="provider-list" role="radiogroup" aria-label="分析服务">
            {settings?.providers.map((item) => (
              <button
                type="button"
                role="radio"
                aria-checked={provider === item.code}
                key={item.code}
                className="provider-choice"
                data-selected={provider === item.code}
                onClick={() => {
                  setProvider(item.code);
                  setModel(item.default_model);
                  setApiKey("");
                }}
              >
                <span className="provider-monogram">{item.label.slice(0, 1)}</span>
                <span className="min-w-0 flex-1 text-left">
                  <strong>{item.label}</strong>
                  <small>{item.default_model}</small>
                </span>
                <span className="provider-dot" data-ready={item.configured} />
              </button>
            ))}
          </div>
        </div>

        <div className="service-panel secret-panel reveal-up" style={{ animationDelay: "80ms" }}>
          <div className="service-panel-heading">
            <div><span>02</span><h2>{selectedProvider?.label ?? "服务密钥"}</h2></div>
            <small>{selectedProvider ? keySourceLabels[selectedProvider.key_source] : "等待加载"}</small>
          </div>

          <label className="service-field">
            <span>模型</span>
            <input value={model} onChange={(event) => setModel(event.target.value)} placeholder={selectedProvider?.default_model} />
          </label>

          <label className="service-field">
            <span>API Key</span>
            <div className="secret-input-shell">
              <KeyRound size={17} />
              <input
                type={showApiKey ? "text" : "password"}
                value={apiKey}
                onChange={(event) => setApiKey(event.target.value)}
                autoComplete="new-password"
                spellCheck={false}
                maxLength={4096}
                placeholder={selectedProvider?.key_hint ? `已保存 ${selectedProvider.key_hint}` : "粘贴密钥"}
              />
              <button type="button" onClick={() => setShowApiKey((current) => !current)} aria-label={showApiKey ? "隐藏密钥" : "显示密钥"}>
                {showApiKey ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </label>

          <div className="secret-status-row">
            <span className="status-orb" data-ready={selectedProvider?.configured ?? false} />
            <span>{selectedProvider?.configured ? `${keySourceLabels[selectedProvider.key_source]} ${selectedProvider.key_hint ?? ""}` : "等待密钥"}</span>
            {selectedProvider?.key_source === "database" && (
              <button type="button" disabled={Boolean(busy)} onClick={() => void removeStoredKey()}>
                <Trash2 size={13} />移除
              </button>
            )}
          </div>

          <div className="service-actions">
            <button className="button-secondary" disabled={Boolean(busy) || !settings} onClick={() => void applySettings()}>
              <Save size={15} />应用设置
            </button>
            <button className="button-primary" disabled={Boolean(busy) || apiKey.trim().length < 8 || !settings} onClick={() => void saveKeyAndTest()}>
              <Wifi size={15} className={busy === "key-save" ? "animate-pulse" : ""} />
              {busy === "key-save" ? "正在连接" : "保存并检测"}
            </button>
          </div>
        </div>
      </section>

      <section className="connection-section reveal-up" style={{ animationDelay: "120ms" }}>
        <div className="section-title-row">
          <div><Database size={17} /><h2>连接状态</h2></div>
          <span>{readyCount}/{integrations.length || 3}</span>
        </div>
        <div className="connection-grid">
          {integrations.map((item, index) => {
            const result = integrationResults[item.code];
            const succeeded = Boolean(result?.success);
            const failed = result?.success === false;
            const state = succeeded ? "ready" : failed ? "failed" : item.configured ? "pending" : "offline";
            return (
              <article key={item.code} className="connection-card" data-state={state} style={{ animationDelay: `${160 + index * 45}ms` }}>
                <div className="connection-card-head">
                  <span className="connection-icon">{item.code === "llm" ? <Activity size={17} /> : <Database size={17} />}</span>
                  <span className="connection-state">{state === "ready" ? "已连通" : state === "failed" ? "失败" : item.configured ? "待检测" : "未配置"}</span>
                </div>
                <h3>{item.label}</h3>
                <p>{item.provider}</p>
                <div className="connection-actions">
                  <button className="button-secondary" disabled={Boolean(busy) || !item.configured} onClick={() => void testIntegration(item.code)}>
                    <Wifi size={14} className={busy === `test:${item.code}` ? "animate-pulse" : ""} />
                    {busy === `test:${item.code}` ? "检测中" : "检测"}
                  </button>
                  {item.documentation_url && (
                    <a href={item.documentation_url} target="_blank" rel="noreferrer" aria-label={`${item.label} 文档`}><ExternalLink size={15} /></a>
                  )}
                </div>
                <details className="connection-detail">
                  <summary>详情 <ChevronDown size={13} /></summary>
                  <div>{result?.message || item.message}</div>
                  {item.endpoint && <code>{item.endpoint}</code>}
                </details>
              </article>
            );
          })}
        </div>
      </section>

      <details className="execution-drawer reveal-up">
        <summary>
          <span><Clock3 size={16} />处理记录</span>
          <span>最近 {logs.length} 次 · 成功 {successCount}<ChevronDown size={14} /></span>
        </summary>
        {!logs.length ? (
          <div className="execution-empty">尚无记录</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="execution-table">
              <thead><tr><th>时间</th><th>任务</th><th>服务</th><th>耗时</th><th>结果</th></tr></thead>
              <tbody>
                {logs.map((item) => (
                  <tr key={item.id}>
                    <td>{new Date(item.created_at).toLocaleString("zh-CN")}</td>
                    <td>{item.skill_name || taskLabels[item.task_type] || item.task_type}</td>
                    <td>{item.provider} / {item.model}</td>
                    <td>{item.latency_ms} ms</td>
                    <td>{item.success ? <span className="result-ok"><CheckCircle2 size={13} />成功</span> : <span className="result-failed"><XCircle size={13} />失败</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </details>
    </div>
  );
}
