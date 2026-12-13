"use client";

import { createContext, useContext, useRef, type MutableRefObject, type ReactNode } from "react";

export type CaseIntakeDraft = {
  step: 1 | 2;
  mode: "paste" | "upload" | "blank";
  form: {
    title: string;
    claimant: string;
    employer: string;
    case_type: string;
    fact_text: string;
    claims: string;
    defenses: string;
    procedural_posture: string;
  };
  files: File[];
};

// Mounted inside AccessGate, above the keyed route. Locking or closing the
// workspace drops the draft and file references without writing to storage.
const DraftContext = createContext<MutableRefObject<CaseIntakeDraft | null> | null>(null);

export function CaseIntakeDraftProvider({ children }: { children: ReactNode }) {
  const draft = useRef<CaseIntakeDraft | null>(null);
  return <DraftContext.Provider value={draft}>{children}</DraftContext.Provider>;
}

export function useIntakeDraft() {
  const draft = useContext(DraftContext);
  if (!draft) throw new Error("Missing case intake provider");
  return draft;
}
