import { api, type CaseOverview } from "./api";

// The server defaults to 100 rows. Keep the first request compatible with offline fixtures.
export async function loadCaseOverviews(signal?: AbortSignal): Promise<CaseOverview[]> {
  const rows = new Map<number, CaseOverview>();
  let offset = 0;
  let limit = 100;
  while (true) {
    const path = offset ? `/cases/overview?limit=${limit}&offset=${offset}` : "/cases/overview";
    const page = await api<CaseOverview[]>(path, { signal });
    const before = rows.size;
    for (const row of page) rows.set(row.case.id, row);
    if (page.length < limit || rows.size === before) break;
    offset += page.length;
    limit = 200;
  }
  return Array.from(rows.values()).filter(row => !row.case.deleted_at);
}

export function caseActivityTime(row: CaseOverview) {
  const value = row.latest_action_at || row.case.created_at;
  return Date.parse(/[Zz]|[+-]\d{2}:\d{2}$/.test(value) ? value : value + "Z") || 0;
}

export function recentFirst(a: CaseOverview, b: CaseOverview) {
  return caseActivityTime(b) - caseActivityTime(a) || b.case.id - a.case.id;
}

export function hasPendingReview(row: CaseOverview) {
  // Material and report review are stage gates without individual fact/issue counts.
  return row.pending_count > 0 || row.status === "pending_review";
}
