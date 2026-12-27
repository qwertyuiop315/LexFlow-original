"use client";

import { useCallback, useEffect, useState } from "react";
import { apiErrorMessage } from "@/lib/api";
import { fingerprint } from "@/lib/handoff";
import type { Material } from "@/lib/handoff-packet";
import { takeFile } from "@/lib/pocket";
import type { Working } from "./useHandoff";

/** 一份原文件现在到哪一步：没带过来、在路上、正在打开、没打开、和手机记的不是同一个、可以看了。 */
export type Original =
  | { step: "none" | "coming" | "opening" | "changed" }
  | { step: "failed"; message: string; retry: () => void }
  | { step: "ready"; file: File; url: string };

/** 起文件名用。和类型的后半截写得不一样的才列在这里。 */
const EXTENSION: Record<string, string> = {
  "image/jpeg": "jpg", "video/quicktime": "mov", "video/x-msvideo": "avi", "audio/mpeg": "mp3", "audio/mp4": "m4a", "text/plain": "txt",
};

/** 原文件一到就取回来解密，核对指纹。只留在这一页的内存里，关掉就没了。 */
export function useOriginal({ handoff: { session, token }, channel, arrived }: Working, { id, title, sha256, attachment }: Material): Original {
  const [original, setOriginal] = useState<Original>({ step: "opening" });
  const [tries, setTries] = useState(0);
  const retry = useCallback(() => setTries((count) => count + 1), []);
  const type = attachment?.type;
  const here = arrived.includes(id);

  useEffect(() => {
    if (!type || !here) return;
    let left = false, url = "";
    setOriginal({ step: "opening" });
    (async () => {
      const content = await channel.openFile(id, await takeFile({ session, token }, id));
      const same = await fingerprint(content) === sha256;
      if (left) return;
      if (!same) return setOriginal({ step: "changed" });
      const file = new File([content], `${title}.${EXTENSION[type] ?? type.split("/")[1]}`, { type });
      url = URL.createObjectURL(file);
      setOriginal({ step: "ready", file, url });
    })().catch((error) => {
      if (!left) setOriginal({ step: "failed", message: apiErrorMessage(error, "原文件打不开，可能在路上被改动过。"), retry });
    });
    return () => { left = true; URL.revokeObjectURL(url); };
  }, [session, token, channel, id, title, sha256, type, here, tries, retry]);

  if (!type) return { step: "none" };
  return here ? original : { step: "coming" };
}
