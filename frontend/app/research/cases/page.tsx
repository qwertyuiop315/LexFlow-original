import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { CaseEntryDirectory } from "@/components/CaseEntryDirectory";
import { PageHeading } from "@/components/ui/ReasoningUI";

export default function CasesResearchPage() {
  return (
    <div className="entry-page">
      <Link href="/research" className="entry-page-back"><ArrowLeft size={16} />返回法律研究</Link>
      <PageHeading title="类案参考" />
      <CaseEntryDirectory step="case_retrieval" aiOnly />
    </div>
  );
}
