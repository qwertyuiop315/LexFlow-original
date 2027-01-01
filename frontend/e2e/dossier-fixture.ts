import { randomUUID } from "node:crypto";
import { expect, type APIRequestContext, type APIResponse } from "@playwright/test";

export async function checked(response: APIResponse) {
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json();
}

export async function fixture(request: APIRequestContext, materials?: [string, string]) {
  const title = "案件记忆验收-" + randomUUID();
  const { id } = await checked(await request.post("/api/ai-cases", { multipart: {
    title,
    fact_text: materials?.[0] ?? "主合同约定，甲方与乙方约定交付日期为2026年3月10日。",
    files: { name: "supplement.txt", mimeType: "text/plain", buffer: Buffer.from(materials?.[1] ?? "补充协议约定交付日期顺延至2026年4月15日。") },
  } }));
  const root = "/api/cases/" + id;
  const cleanup = async () => {
    await checked(await request.delete(root));
    await checked(await request.delete(root + "/permanent", { data: { confirmation_title: title, operation_id: randomUUID() } }));
  };
  try {
    const records = await checked(await request.get(root + "/redactions"));
    expect(records).toHaveLength(2);
    for (const record of records) await checked(await request.post(`/api/redactions/${record.id}/quick-apply`));
    return { path: `/cases/${id}?step=case_input`, root, cleanup, redaction: records[0].id };
  } catch (e) {
    await cleanup();
    throw e;
  }
}
