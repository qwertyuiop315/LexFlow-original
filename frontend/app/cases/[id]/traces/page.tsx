"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { DecisionTracePanel } from "@/components/case-workspace/DecisionTracePanel";
import { PageHeading } from "@/components/ui/ReasoningUI";

export default function TracesPage() {
  const params = useParams<{ id: string }>();
  const caseId = Number(params.id);
  return (
    <div className="space-y-5">
      <Link href={`/cases/${caseId}`} className="button-secondary">
        <ArrowLeft size={16} />
        返回案件
      </Link>
      <PageHeading  title="分析与决策记录"  />
      <DecisionTracePanel caseId={caseId} />
    </div>
  );
}
