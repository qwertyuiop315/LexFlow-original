"use client";

import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { ArrowRight, KeyRound, Loader2, RefreshCw, Scale, ShieldCheck } from "lucide-react";
import { api, apiErrorMessage, getApiAccessToken, setApiAccessToken } from "@/lib/api";

type GateState = "checking" | "locked" | "unlocked" | "error";

export function AccessGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<GateState>("checking");
  const [token, setToken] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function checkAccess() {
    setState("checking");
    setMessage("");
    try {
      const status = await api<{ required: boolean }>("/access/status");
      document.documentElement.dataset.lexflowAccessRequired = String(status.required);
      if (!status.required) {
        setState("unlocked");
        return;
      }
      const stored = getApiAccessToken();
      if (!stored) {
        setState("locked");
        return;
      }
      try {
        await api<{ verified: boolean }>("/access/verify", {
          method: "POST",
          headers: { "X-LexFlow-Access": stored },
        });
        setState("unlocked");
      } catch {
        setApiAccessToken("");
        setState("locked");
      }
    } catch {
      setState("error");
      setMessage("暂时无法连接 LexFlow 服务。");
    }
  }

  useEffect(() => { void checkAccess(); }, []);
  useEffect(() => {
    function lockWorkspace() {
      setApiAccessToken("");
      setMessage("访问会话已锁定，请重新输入口令。");
      setState("locked");
    }
    window.addEventListener("lexflow:access-denied", lockWorkspace);
    window.addEventListener("lexflow:lock-workspace", lockWorkspace);
    return () => {
      window.removeEventListener("lexflow:access-denied", lockWorkspace);
      window.removeEventListener("lexflow:lock-workspace", lockWorkspace);
    };
  }, []);

  async function unlock(event: FormEvent) {
    event.preventDefault();
    const candidate = token.trim();
    if (!candidate) {
      setMessage("请输入访问口令。");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      await api<{ verified: boolean }>("/access/verify", {
        method: "POST",
        headers: { "X-LexFlow-Access": candidate },
      });
      setApiAccessToken(candidate);
      setToken("");
      setState("unlocked");
    } catch (error) {
      setMessage(apiErrorMessage(error, "访问口令无效。"));
    } finally {
      setBusy(false);
    }
  }

  if (state === "unlocked") return children;

  return (
    <main className="access-gate">
      <div className="access-gate-brand">
        <span><Scale size={18} /></span>
        <strong>LexFlow</strong>
      </div>

      <section className="access-panel">
        <div className="access-panel-mark">
          {state === "checking" ? <Loader2 size={21} className="animate-spin" /> : state === "error" ? <RefreshCw size={21} /> : <KeyRound size={21} />}
        </div>
        <h1>{state === "checking" ? "正在连接工作区" : state === "error" ? "服务暂时不可用" : "进入案件工作区"}</h1>
        <p>{state === "locked" ? "请输入访问口令。" : state === "error" ? "服务可能正在启动，请稍后重试。" : "正在核验访问权限。"}</p>

        {state === "locked" && (
          <form className="access-form" onSubmit={unlock}>
            <label>
              <span>访问口令</span>
              <div><KeyRound size={16} /><input type="password" value={token} onChange={(event) => setToken(event.target.value)} autoComplete="current-password" autoFocus placeholder="输入本次会话口令" /></div>
            </label>
            <button type="submit" disabled={busy}>{busy ? <Loader2 size={16} className="animate-spin" /> : <ArrowRight size={16} />}进入 LexFlow</button>
          </form>
        )}

        {state === "error" && <button type="button" className="access-retry" onClick={() => void checkAccess()}><RefreshCw size={16} />重新连接</button>}
        {message && <div role="alert" className="access-error">{message}</div>}

        <div className="access-assurance"><ShieldCheck size={14} /><span>访问口令仅保存在当前浏览器会话</span></div>
      </section>

    </main>
  );
}
