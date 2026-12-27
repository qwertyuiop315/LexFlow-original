"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, apiErrorMessage, isNetworkError } from "@/lib/api";
import { deleteRun } from "@/lib/forensics";
import { encodePublicKey, newKeys, openChannel, type Channel, type Sealed } from "@/lib/handoff";
import { readPacket, type Advice, type CasePacket } from "@/lib/handoff-packet";
import { forgetHandoff, savedHandoffs, saveHandoff, updateHandoff, type SavedHandoff } from "@/lib/handoff-store";
import type { Verdict } from "@/lib/inspection";
import { closeHandoff, handoffStatus, openHandoff, sendAdvice } from "@/lib/pocket";
import type { Checkup } from "@/lib/deep-review";

/** 一份材料的复核：工作台跑出来的结果，复核人定的结论，勾了哪几张证据卡。 */
export type ReviewDraft = Checkup & { sha256: string; suggested: Verdict; verdict: Verdict; note: string; chosen: string[] };
/** 写到一半的意见。requests 一行一样，edits 按稿子的编号存，reviews 按材料的编号存。 */
export type AdviceDraft = {
  comment: string;
  laws: string[];
  requests: string[];
  edits: Record<string, { text: string; reason: string }>;
  reviews: Record<string, ReviewDraft>;
};
export type EndReason = "done" | "mismatch" | "gone" | "broken";

/** arrived 是手机已经传完的原文件，按材料的编号。 */
type Received = { handoff: SavedHandoff; channel: Channel; phoneKey: string; sealed: Sealed; expiresAt: string; arrived: string[] };
export type Checking = Received & { step: "checking" };
export type Working = Received & { step: "working"; packet: CasePacket; sent: Advice[]; draft: AdviceDraft | null };
export type HandoffState =
  | { step: "opening" }
  | { step: "insecure" }
  | { step: "failed"; message: string }
  | { step: "waiting"; handoff: SavedHandoff }
  | Checking
  | Working
  | { step: "ended"; because: EndReason; casePath?: string };

/** 上次没办完的接着办，没有就开一次新的。 */
async function resume(): Promise<HandoffState> {
  for (const handoff of await savedHandoffs()) {
    const step = await currentStep(handoff);
    if (step) return step;
  }
  const keys = await newKeys();
  const opened = await openHandoff();
  const handoff: SavedHandoff = {
    session: opened.session, token: opened.desktop_token, keys, desktopKey: await encodePublicKey(keys),
    addresses: opened.addresses, expiresAt: opened.expires_at,
  };
  await saveHandoff(handoff);
  return { step: "waiting", handoff };
}

/** 问服务器现在到哪一步。已经结束或过期的，把本机的钥匙也删掉，返回空。 */
async function currentStep(handoff: SavedHandoff): Promise<HandoffState | null> {
  const status = await handoffStatus(handoff);
  if (!status) {
    await clear(handoff.session);
    return null;
  }
  if (status.status === "waiting") return { step: "waiting", handoff };
  const channel = await openChannel(handoff.session, handoff.keys, status.phone_key);
  const received = {
    handoff, channel, phoneKey: status.phone_key, sealed: status.sealed, expiresAt: status.expires_at, arrived: status.files.map(({ id }) => id),
  };
  return handoff.checkedKey === status.phone_key ? unpack(received) : { step: "checking", ...received };
}

/** 打开材料。打不开的留着也没用，直接结束。 */
async function unpack(received: Received): Promise<HandoffState> {
  const { handoff, channel, sealed } = received;
  const ours = async (one: Sealed) => JSON.parse(await channel.open("desktop-to-phone", one));
  try {
    return {
      ...received, step: "working",
      packet: readPacket(await channel.open("phone-to-desktop", sealed)),
      sent: await Promise.all((handoff.sent ?? []).map(ours)),
      draft: handoff.draft ? await ours(handoff.draft) : null,
    };
  } catch {
    return finish(handoff, "broken");
  }
}

/** 复核时存进工作台的原文件和检测记录先删，最后才删本机的钥匙：中间断了，下次打开接着删。 */
async function clear(session: string) {
  const saved = (await savedHandoffs()).find((one) => one.session === session);
  for (const run of saved?.runs ?? []) await deleteRun(run);
  await forgetHandoff(session);
}

/** 服务器和本机都删掉。没删成会抛错，本机的钥匙先留着，好再试一次。 */
async function finish(handoff: SavedHandoff, because: EndReason): Promise<HandoffState> {
  await closeHandoff(handoff);
  await clear(handoff.session);
  return { step: "ended", because, casePath: handoff.casePath };
}

/** 打开以后只看两件事：手机那边有没有结束，原文件又到了几份。没变化就还是原来那份。 */
async function refresh(working: Working | Checking): Promise<HandoffState> {
  const status = await handoffStatus(working.handoff);
  if (status?.status !== "received") return finish(working.handoff, "gone");
  const arrived = status.files.map(({ id }) => id);
  return arrived.length === working.arrived.length ? working : { ...working, arrived };
}

/** 还有原文件在路上。 */
export function awaitingFiles({ packet, arrived }: Working) {
  return packet.materials.some(({ id, attachment }) => attachment && !arrived.includes(id));
}

/** 一次移交从扫码到结束。联网、加解密和存取都在这里，界面只管显示。 */
export function useHandoff() {
  const [state, setState] = useState<HandoffState>({ step: "opening" });
  const [offline, setOffline] = useState(false);
  const started = useRef(false);

  const start = useCallback(async () => {
    setState({ step: "opening" });
    if (!window.isSecureContext) return setState({ step: "insecure" });
    try {
      setState(await resume());
      setOffline(false);
    } catch (error) {
      const answered = error instanceof ApiError || isNetworkError(error);
      setState({ step: "failed", message: answered ? apiErrorMessage(error, "没有打开，请再试一次。") : "浏览器不让这一页保存钥匙。请换成普通窗口打开，不要用无痕模式。" });
    }
  }, []);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    void start();
  }, [start]);

  // 等手机、等原文件、断网的时候勤问；都到齐了只留意手机那边有没有结束。页面不在眼前就不问。
  const often = state.step === "waiting" || offline || state.step === "working" && awaitingFiles(state);
  useEffect(() => {
    if (!("handoff" in state)) return;
    let left = false, asking = false;
    const ask = async () => {
      if (asking || document.hidden) return;
      asking = true;
      try {
        const waiting = state.step === "waiting";
        const next = waiting ? await currentStep(state.handoff) : await refresh(state);
        if (left) return;
        setOffline(false);
        if (!next) void start(); // 二维码过期了，换一张新的
        else if (!waiting || next.step !== "waiting") setState(next);
      } catch {
        if (!left) setOffline(true);
      } finally {
        asking = false;
      }
    };
    const timer = window.setInterval(ask, often ? 2000 : 60_000);
    document.addEventListener("visibilitychange", ask);
    return () => {
      left = true;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", ask);
    };
  }, [state, often, start]);

  /** 两边数字一样：记住这把公钥，刷新后不用再核对，然后打开材料。 */
  async function accept(received: Checking) {
    await updateHandoff(received.handoff.session, { checkedKey: received.phoneKey });
    setState(await unpack(received));
  }

  async function end(handoff: SavedHandoff, because: EndReason) {
    setState(await finish(handoff, because));
  }

  async function send(working: Working, advice: Advice) {
    const { handoff, channel } = working;
    const sealed = await channel.seal("desktop-to-phone", JSON.stringify(advice));
    if (!await sendAdvice(handoff, sealed)) return end(handoff, "gone");
    const sent = [...(handoff.sent ?? []), sealed];
    await updateHandoff(handoff.session, { sent, draft: undefined });
    setState((now) => now.step === "working" ? { ...now, handoff: { ...now.handoff, sent }, sent: [...now.sent, advice] } : now);
  }

  async function linkCase({ handoff }: Working, casePath: string) {
    await updateHandoff(handoff.session, { casePath });
    setState((now) => now.step === "working" ? { ...now, handoff: { ...now.handoff, casePath } } : now);
  }

  return { state, offline, start, accept, end, send, linkCase };
}

/** 写到一半的意见也加密存着，刷新页面不会丢。 */
export async function keepDraft({ handoff, channel }: Working, draft: AdviceDraft) {
  await updateHandoff(handoff.session, { draft: await channel.seal("desktop-to-phone", JSON.stringify(draft)) });
}
