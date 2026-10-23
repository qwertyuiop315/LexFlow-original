import examples from "./ocr-examples.json";

export type OCRExample = {
  id: string; document_id: string; title: string; category: string; publisher: string; document_kind: string;
  source: string; original: string; original_sha256: string; pages: number; page: number;
  path: string; poster: string; sha256: string; file_name: string; input_kind: string;
};
export const OCR_EXAMPLES: OCRExample[] = examples;
