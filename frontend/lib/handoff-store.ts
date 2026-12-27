import type { Sealed } from "./handoff";

/**
 * 没办完的移交，存在浏览器的 IndexedDB 里，刷新页面还能接着办。
 *
 * 只存三样：不可导出的密钥、服务器给的令牌、密文。写了一半的意见也先加密再存，不留明文。
 */
export type SavedHandoff = {
  session: string;
  token: string;
  keys: CryptoKeyPair;
  desktopKey: string;
  addresses: string[];
  expiresAt: string;
  /** 核对过的手机公钥。刷新后服务器给的不是这一把，就要重新核对。 */
  checkedKey?: string;
  draft?: Sealed;
  sent?: Sealed[];
  /** 复核时存进工作台的检测记录，结束时连原文件一起删。 */
  runs?: string[];
  /** 转成的案件或核验任务，在工作台里的地址。 */
  casePath?: string;
};

function done<T>(request: IDBRequest<T>) {
  return new Promise<T>((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function table(mode: IDBTransactionMode) {
  const request = indexedDB.open("lexflow-handoff", 1);
  request.onupgradeneeded = () => request.result.createObjectStore("handoffs", { keyPath: "session" });
  const database = await done(request);
  const transaction = database.transaction("handoffs", mode);
  transaction.oncomplete = () => database.close();
  return transaction.objectStore("handoffs");
}

/** 核对过的排在前面：那是正在办的，不能让一张没人扫的二维码挡住。 */
export async function savedHandoffs() {
  const saved: SavedHandoff[] = await done((await table("readonly")).getAll());
  return saved.sort((a, b) => Number(!!b.checkedKey) - Number(!!a.checkedKey));
}

export async function saveHandoff(handoff: SavedHandoff) {
  await done((await table("readwrite")).put(handoff));
}

/** 只改几项。已经结束的不会被重新存回来。 */
export async function updateHandoff(session: string, changes: Partial<SavedHandoff>) {
  const handoffs = await table("readwrite");
  const saved: SavedHandoff | undefined = await done(handoffs.get(session));
  if (saved) await done(handoffs.put({ ...saved, ...changes }));
}

/** 复核一开始就记下，页面中途关掉也不会漏。 */
export async function addRun(session: string, run: string) {
  const handoffs = await table("readwrite");
  const saved: SavedHandoff | undefined = await done(handoffs.get(session));
  if (saved) await done(handoffs.put({ ...saved, runs: [...(saved.runs ?? []), run] }));
}

export async function forgetHandoff(session: string) {
  await done((await table("readwrite")).delete(session));
}
