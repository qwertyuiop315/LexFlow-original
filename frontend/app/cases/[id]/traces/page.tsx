"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { DecisionTracePanel } from "@/components/case-workspace/DecisionTracePanel";
import { PageHeading } from "@/components/ui/ReasoningUI";

export default function TracesPage() {
  const params = useParams<{ id: string }>();
  const caseId = Number(params.id);
  return <>
    <PageHeading title="分析与决策记录" action={<Link href={`/cases/${caseId}`} className="btn"><ArrowLeft />返回案件</Link>} />
    <DecisionTracePanel caseId={caseId} />
  </>;
}
