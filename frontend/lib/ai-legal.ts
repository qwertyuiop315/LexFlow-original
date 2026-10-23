import { API_BASE, apiAccessHeaders } from "./api";
import { downloadBlob } from "./local-vision";

export type LegalSource = { id: string; url: string; sha256: string; retrieved_at: string };
export type AILegalCase = { id: string; title: string; case_number: string; court: string; topic: string; source_kind: string;
  facts: string[]; holding: string; issues: string[]; evidence: string[]; law_ids: string[]; applicability: string; sources: LegalSource[] };
export type AILegalCatalog = { version: string; reviewed_at: string; cases: AILegalCase[];
  laws: { id: string; title: string; articles: string; version: string; summary: string; source: LegalSource }[];
  templates: { id: string; title: string; kind: string; sections: string[] }[] };
export type AILegalDocument = { id: string; title: string; matter_title: string; created_at: string; sha256: string;
  reference_case_id: string; template_id: string;
  technical_records?: { kind: "video_comparison" | "content_detection"; id: string; sha256: string }[];
  rights_status?: "unknown" | "owned" | "authorized" | "none";
  sections: { title: string; items: string[] }[]; sources: LegalSource[]; inputs?: { matter_title: string; client: string; opponent: string; facts: string } };

export async function downloadLegalDocument(id: string, format: "md" | "json" | "txt" | "pdf" | "docx") {
  const response = await fetch(`${API_BASE}/legal-workbench/documents/${id}/download?format=${format}`, { headers: apiAccessHeaders() });
  if (!response.ok) throw new Error("文书导出失败");
  downloadBlob(await response.blob(), `LexFlow-Legal-${id}.${format}`);
}
