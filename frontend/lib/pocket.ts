import { API_BASE, ApiError, api } from "./api";
import type { Sealed } from "./handoff";

/** LexFlow 手机端用的后端接口里，电脑这一侧要调的几个。 */

export type OpenedHandoff = { session: string; expires_at: string; desktop_token: string; addresses: string[] };
export type HandoffStatus =
  | { status: "waiting"; expires_at: string }
  | { status: "received"; expires_at: string; advice_sent: number; phone_key: string; sealed: Sealed; files: { id: string; bytes: number }[] };
export type Law = { id: string; title: string };
export type Article = { id: string; law: string; label: string; text: string; plain: string; asked?: string[] };
export type LawBook = { laws: Law[]; articles: Article[] };

type Ticket = { session: string; token: string };

function handoff<T>({ session, token }: Ticket, path = "", options: RequestInit = {}) {
  return api<T>(`/pocket/handoffs/${session}${path}`, { ...options, headers: { Authorization: `Bearer ${token}` } });
}

export function openHandoff() {
  return api<OpenedHandoff>("/pocket/handoffs", { method: "POST" });
}

/** 现在到哪一步。已经结束、过期或者找不到了，返回空。 */
export async function handoffStatus(ticket: Ticket) {
  const status = await gone(handoff<HandoffStatus | { status: "expired" }>(ticket));
  return status && status.status !== "expired" ? status : null;
}

/** 取回一份原文件的密文。 */
export async function takeFile({ session, token }: Ticket, material: string) {
  const response = await fetch(`${API_BASE}/pocket/handoffs/${session}/files/${material}`, { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" });
  if (!response.ok) throw new ApiError(await response.text(), response.status);
  return response.arrayBuffer();
}

/** 送一条意见。这次移交已经结束的话，返回空。 */
export function sendAdvice(ticket: Ticket, sealed: Sealed) {
  return gone(handoff<{ advice_sent: number }>(ticket, "/advice", { method: "POST", body: JSON.stringify(sealed) }));
}

/** 删掉服务器上的材料和意见。本来就没有了也算办成。 */
export async function closeHandoff(ticket: Ticket) {
  await gone(handoff<void>(ticket, "", { method: "DELETE" }));
}

export function readLawBook() {
  return api<LawBook>("/pocket/knowledge/files/laws.json");
}

async function gone<T>(request: Promise<T>) {
  try {
    return await request;
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}
