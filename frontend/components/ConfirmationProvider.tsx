"use client";

import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { AlertTriangle, ShieldAlert, X } from "lucide-react";

type ConfirmationOptions = {
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: "default" | "destructive";
  requiredText?: string;
  requiredTextLabel?: string;
};

type PendingConfirmation = ConfirmationOptions & {
  resolve: (confirmed: boolean) => void;
};

const ConfirmationContext = createContext<
  ((options: ConfirmationOptions) => Promise<boolean>) | null
>(null);

export function ConfirmationProvider({ children }: { children: ReactNode }) {
  const [pending, setPending] = useState<PendingConfirmation | null>(null);
  const [verification, setVerification] = useState("");
  const cancelRef = useRef<HTMLButtonElement>(null);
  const verificationRef = useRef<HTMLInputElement>(null);

  const requestConfirmation = useCallback((options: ConfirmationOptions) => (
    new Promise<boolean>((resolve) => {
      setVerification("");
      setPending({ ...options, resolve });
    })
  ), []);

  const close = useCallback((confirmed: boolean) => {
    setPending((current) => {
      current?.resolve(confirmed);
      return null;
    });
    setVerification("");
  }, []);

  useEffect(() => {
    if (!pending) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const focusTimer = window.setTimeout(() => {
      if (pending.requiredText) verificationRef.current?.focus();
      else cancelRef.current?.focus();
    }, 0);
    function handleEscape(event: KeyboardEvent) {
      if (event.key === "Escape") close(false);
    }
    window.addEventListener("keydown", handleEscape);
    return () => {
      window.clearTimeout(focusTimer);
      window.removeEventListener("keydown", handleEscape);
      document.body.style.overflow = previousOverflow;
    };
  }, [close, pending]);

  const verified = !pending?.requiredText || verification === pending.requiredText;
  const destructive = pending?.tone === "destructive";

  return (
    <ConfirmationContext.Provider value={requestConfirmation}>
      {children}
      {pending && (
        <div className="confirmation-layer" role="presentation">
          <button
            type="button"
            className="confirmation-backdrop"
            aria-label="取消并关闭确认窗口"
            onClick={() => close(false)}
          />
          <section
            className="confirmation-dialog"
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="confirmation-title"
            aria-describedby="confirmation-description"
          >
            <div className={`confirmation-mark ${destructive ? "confirmation-mark-danger" : ""}`}>
              {destructive ? <ShieldAlert size={20} /> : <AlertTriangle size={20} />}
            </div>
            <button
              type="button"
              className="confirmation-close"
              aria-label="关闭确认窗口"
              onClick={() => close(false)}
            >
              <X size={17} />
            </button>
            <div className="confirmation-copy">
              <h2 id="confirmation-title">{pending.title}</h2>
              <p id="confirmation-description">{pending.description}</p>
            </div>

            {pending.requiredText && (
              <label className="confirmation-verification">
                <span>{pending.requiredTextLabel || `请输入“${pending.requiredText}”继续`}</span>
                <input
                  ref={verificationRef}
                  value={verification}
                  onChange={(event) => setVerification(event.target.value)}
                  autoComplete="off"
                  spellCheck={false}
                />
              </label>
            )}

            <div className="confirmation-actions">
              <button ref={cancelRef} type="button" className="button-secondary" onClick={() => close(false)}>
                {pending.cancelLabel || "取消"}
              </button>
              <button
                type="button"
                className={destructive ? "button-danger" : "button-primary"}
                disabled={!verified}
                onClick={() => close(true)}
              >
                {pending.confirmLabel || "确认"}
              </button>
            </div>
          </section>
        </div>
      )}
    </ConfirmationContext.Provider>
  );
}

export function useConfirmation() {
  const context = useContext(ConfirmationContext);
  if (!context) throw new Error("useConfirmation must be used within ConfirmationProvider");
  return context;
}
