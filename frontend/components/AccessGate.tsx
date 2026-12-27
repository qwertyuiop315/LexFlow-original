"use client";

import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { ArrowRight, LoaderCircle, RefreshCw } from "lucide-react";
import { Logo } from "@/components/shell/Logo";
import { Trio } from "@/components/ui/Display";
import { api, apiErrorMessage, getApiAccessToken, headerToken, setApiAccessToken } from "@/lib/api";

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
          headers: { "X-LexFlow-Access": headerToken(stored) },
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
        headers: { "X-LexFlow-Access": headerToken(candidate) },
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

  return <main className="gate">
    <Logo href={null} />
    <Trio quiet={state !== "checking"} />
    <h1>{state === "checking" ? "正在连接工作区" : state === "error" ? "服务暂时不可用" : "进入案件工作区"}</h1>
    {state === "error" && <p>服务可能正在启动，请稍后重试。</p>}
    {state === "locked" && <form onSubmit={unlock}>
      <input className="in" type="password" aria-label="访问口令" value={token} onChange={(event) => setToken(event.target.value)} autoComplete="current-password" autoFocus placeholder="访问口令" />
      <button type="submit" className="button-primary" disabled={busy}>进入 LexFlow{busy ? <LoaderCircle className="animate-spin" /> : <ArrowRight />}</button>
    </form>}
    {state === "error" && <button type="button" className="button-primary" onClick={() => void checkAccess()}><RefreshCw />重新连接</button>}
    {message && <div role="alert" className="ban bad">{message}</div>}
    {state === "locked" && <small>口令只保存在当前浏览器会话</small>}
  </main>;
}
