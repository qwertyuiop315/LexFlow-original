import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { CaseEntryDirectory } from "@/components/CaseEntryDirectory";
import { PageHeading } from "@/components/ui/ReasoningUI";

export default function RedactionPage() {
  return (
    <div className="entry-page">
      <Link href="/research" className="entry-page-back"><ArrowLeft size={16} />返回法律研究</Link>
      <PageHeading title="材料脱敏" />
      <CaseEntryDirectory step="materials" />
    </div>
  );
}
