"use client";

import "./handoff.css";
import Link from "next/link";
import { useEffect, useRef } from "react";
import { ArrowRight, Check, QrCode } from "lucide-react";
import { ErrorState, LoadingState } from "@/components/ui/ReasoningUI";
import { Title } from "@/components/ui/Display";
import { HandoffWorkspace } from "./HandoffWorkspace";
import { PairingCard } from "./PairingCard";
import { useAction } from "./useAction";
import { useHandoff, type Checking, type EndReason, type HandoffState } from "./useHandoff";

const STEPS = ["手机扫码", "对一下数字", "看材料，给意见", "结束，删干净"];

const ENDINGS: Record<EndReason, { title: string; text: string; again: string }> = {
  done: { title: "都删掉了", text: "服务器上的材料和意见、这台电脑上的钥匙，都已经删掉。", again: "接下一件" },
  gone: { title: "这次移交已经结束", text: "手机那边结束了，或者已经过了 72 小时。材料和钥匙也一起删掉了。", again: "接下一件" },
  mismatch: { title: "已经断开", text: "两边数字不一样，中间可能有人插手。材料没有打开，已经删掉。请换个网络再扫一次；还是不一样，就先别用。", again: "重新扫码" },
  broken: { title: "材料打不开", text: "可能在路上被改动过，也可能是手机上的 LexFlow 和工作台版本对不上。材料已经删掉，请把两边都更新到最新，再扫一次。", again: "重新扫码" },
};

/** 走到第几步。四步都办完是 4。 */
function progress(state: HandoffState) {
  if (state.step === "checking") return 1;
  if (state.step === "ended") return state.because === "done" || state.because === "gone" ? 4 : 1;
  return 0;
}

/** 接手一件事：扫码、核对、看材料给意见、结束，一屏走完。 */
export function HandoffDesk() {
  const { state, offline, start, accept, end, send, linkCase } = useHandoff();
  const stage = useRef<HTMLElement>(null);
  const first = useRef(true);
  // 点过的按钮会跟着上一步一起消失，把焦点接到新的一步，键盘和读屏才不会迷路。
  useEffect(() => {
    if (state.step === "opening") return;
    if (!first.current) {
      stage.current?.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
    first.current = false;
  }, [state.step]);

  if (state.step === "working") return <HandoffWorkspace ref={stage} working={state} offline={offline} onSend={send} onEnd={end} onCase={linkCase} />;
  const at = progress(state);
  return <div className="hf-desk">
    <aside className={`hf-side ${state.step === "checking" ? "block-near" : "block-ok"}`}>
      <Title>接手一件事</Title>
      <p>别人把 LexFlow 里的一件事交给你看。真名和号码已经换成代号，服务器看不到内容。</p>
      <ol aria-label="进度">{STEPS.map((label, index) => <li key={label} aria-current={index === at ? "step" : undefined}>
        <span>{index < at ? <Check aria-label="已完成" /> : index + 1}</span><b className={index === at ? "" : "max-[760px]:sr-only"}>{label}</b>
      </li>)}</ol>
    </aside>
    <section ref={stage} tabIndex={-1} className="hf-stage card" aria-labelledby="hf-now">
      {state.step === "opening" && <LoadingState label="正在准备二维码" />}
      {state.step === "insecure" && <Insecure />}
      {state.step === "failed" && <ErrorState message={state.message} onRetry={start} />}
      {state.step === "waiting" && <PairingCard key={state.handoff.session} handoff={state.handoff} offline={offline} />}
      {state.step === "checking" && <CheckCard checking={state} onAccept={accept} onReject={() => end(state.handoff, "mismatch")} />}
      {state.step === "ended" && <div className="hf-end">
        <h2 id="hf-now">{ENDINGS[state.because].title}</h2>
        <p>{ENDINGS[state.because].text}</p>
        <div className="acts">
          <button type="button" className="button-primary" onClick={start}><QrCode />{ENDINGS[state.because].again}</button>
          {state.casePath && <Link className="button-secondary" href={state.casePath}>去看转成的案件<ArrowRight /></Link>}
        </div>
      </div>}
    </section>
  </div>;
}

/** 第二步：两边屏幕上的数字要一样，才打开材料。 */
function CheckCard({ checking, onAccept, onReject }: { checking: Checking; onAccept: (checking: Checking) => Promise<void>; onReject: () => Promise<void> }) {
  const { busy, error, run } = useAction();
  const code = Array.from(checking.channel.checkCode);
  return <div className="hf-check">
    <h2 id="hf-now">收到了。和手机上的数字一样吗？</h2>
    <p className="hf-code"><span className="sr-only">{code.join(" ")}</span>{code.map((digit, at) => <b key={at} aria-hidden="true">{digit}</b>)}</p>
    <p>一样，说明材料就是从那部手机来的，中间没有人插手。</p>
    {error && <p className="ban bad" role="alert">{error}</p>}
    <div className="acts">
      <button type="button" className="button-primary" disabled={busy} onClick={() => run(() => onAccept(checking))}>一样，打开材料<ArrowRight /></button>
      <button type="button" className="button-secondary" disabled={busy} onClick={() => run(onReject)}>不一样</button>
    </div>
  </div>;
}

function Insecure() {
  const local = new URL("/handoff", window.location.href);
  local.hostname = "localhost";
  return <div className="hf-end">
    <h2 id="hf-now">请换个地址打开这一页</h2>
    <p>用现在这个地址打开，浏览器不让网页加密，材料没法安全地交过来。请在运行工作台的电脑上打开 {local.href}，或者用 https 地址打开。</p>
  </div>;
}
