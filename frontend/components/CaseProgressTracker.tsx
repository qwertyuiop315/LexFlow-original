"use client";

import Link from "next/link";
import { CheckCircle2, Circle, Loader2, ClipboardList, FileStack, ListChecks, Scale, FileText } from "lucide-react";

export type ProgressStep = {
  id: string;
  label: string;
  status: "completed" | "in-progress" | "pending";
  metric?: string;
  href: string;
};

const stepIcons: Record<string, React.ReactNode> = {
  intake: <ClipboardList size={18} />,
  facts: <FileStack size={18} />,
  issues: <ListChecks size={18} />,
  research: <Scale size={18} />,
  opinion: <FileText size={18} />,
};

function StatusIcon({ status }: { status: ProgressStep["status"] }) {
  if (status === "completed") return <CheckCircle2 size={16} className="progress-icon-done" />;
  if (status === "in-progress") return <Loader2 size={16} className="progress-icon-active forensic-spin" />;
  return <Circle size={16} className="progress-icon-pending" />;
}

export function CaseProgressTracker({ steps }: { steps: ProgressStep[] }) {
  return (
    <nav className="case-progress-tracker" aria-label="案件进度追踪">
      <header className="case-progress-header">
        <span className="case-progress-kicker">CASE PIPELINE</span>
        <h2>案件处理流程</h2>
      </header>
      {steps.length === 0 ? (
        <div className="case-progress-empty">
          <Circle size={16} className="progress-icon-pending" />
          <span>暂无案件数据，创建首个案件后展示各处理阶段的案件数量。</span>
        </div>
      ) : (
        <div className="case-progress-pipeline">
          {steps.map((step, index) => (
            <div key={step.id} className="case-progress-step-wrapper">
              <Link
                href={step.href}
                className={`case-progress-step case-progress-step--${step.status}`}
                aria-current={step.status === "in-progress" ? "step" : undefined}
              >
                <div className="case-progress-step-icon">
                  {stepIcons[step.id] || <Circle size={18} />}
                </div>
                <div className="case-progress-step-body">
                  <div className="case-progress-step-status">
                    <StatusIcon status={step.status} />
                    <strong>{step.label}</strong>
                  </div>
                  {step.metric && <span className="case-progress-step-metric">{step.metric}</span>}
                </div>
              </Link>
              {index < steps.length - 1 && (
                <div
                  className="case-progress-connector"
                  data-done={step.status === "completed" ? "true" : "false"}
                />
              )}
            </div>
          ))}
        </div>
      )}
    </nav>
  );
}
