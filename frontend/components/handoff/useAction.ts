"use client";

import { useState } from "react";
import { apiErrorMessage } from "@/lib/api";

/** 点一下要等结果的操作：办的时候不让再点，没办成就把原因写出来。 */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (cause) {
      setError(apiErrorMessage(cause, "没有办成，请再试一次。"));
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, run };
}
