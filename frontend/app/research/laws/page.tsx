import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { CaseEntryDirectory } from "@/components/CaseEntryDirectory";
import { PageHeading } from "@/components/ui/ReasoningUI";

export default function LawsPage() {
  return (
    <div className="entry-page">
      <Link href="/research" className="entry-page-back"><ArrowLeft size={16} />返回法律研究</Link>
      <PageHeading title="法律依据" />
      <CaseEntryDirectory step="legal_research" aiOnly />
    </div>
  );
}
