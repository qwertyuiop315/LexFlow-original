import { createHash } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

const backendBase = process.env.PLAYWRIGHT_BASE_URL
  ? new URL("/api/", process.env.PLAYWRIGHT_BASE_URL).href
  : "http://127.0.0.1:8000/";

function silentWav(seconds: number) {
  const rate = 8000, data = Buffer.alloc(rate * seconds * 2), header = Buffer.alloc(44);
  header.write("RIFF", 0); header.writeUInt32LE(36 + data.length, 4); header.write("WAVEfmt ", 8);
  header.writeUInt32LE(16, 16); header.writeUInt16LE(1, 20); header.writeUInt16LE(1, 22);
  header.writeUInt32LE(rate, 24); header.writeUInt32LE(rate * 2, 28); header.writeUInt16LE(2, 32); header.writeUInt16LE(16, 34);
  header.write("data", 36); header.writeUInt32LE(data.length, 40);
  return Buffer.concat([header, data]);
}

const VERIFICATION_AUDIO = { name: "voice.wav", mimeType: "audio/wav", buffer: silentWav(2) };
const VERIFICATION_IMAGE = { name: "portrait.png", mimeType: "image/png",
  buffer: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64") };

function assertNoHorizontalOverflow(page: Page) {
  return expect.poll(
    () => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1),
    { message: "page should not overflow horizontally" },
  ).toBe(true);
}

function collectPageErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error" && !message.text().includes("@vite/client")) errors.push(message.text());
  });
  return errors;
}

async function installPublishedComparisonFixture(page: Page) {
  const now = new Date().toISOString();
  const source = {
    id: 501,
    case_id: 1,
    provider: "PKULAW_CASE_MCP",
    provider_record_id: "case-501",
    case_name: "某科技公司违法解除劳动合同纠纷案",
    case_number: "（2024）沪01民终501号",
    court_name: "上海市第一中级人民法院",
    court_level: "中级人民法院",
    jurisdiction: "上海",
    document_type: "民事判决书",
    cause_of_action: "劳动合同纠纷",
    procedure: "二审",
    judgment_date: "2024-05-12",
    outcome: "支持劳动者赔偿请求",
    provider_summary: "用人单位仅通过即时通讯告知解除，未能证明解除事由。",
    source_excerpt: "解除决定缺少事实和制度依据。",
    content_kind: "judgment",
    source_url: "https://example.com/case-501",
    validation_status: "VALID",
    validation_messages: [],
    source_identity_hash: "source-501",
    content_hash: "content-501",
    created_at: now,
    updated_at: now,
    retrieved_at: now,
  };
  const citation = {
    id: 601,
    case_id: 1,
    query_id: 401,
    issue_id: 301,
    source_record_id: source.id,
    provider_rank: 1,
    ranking_model_version: "comparison-e2e.v1",
    ranking_features: {
      similar_facts: ["均由用人单位单方通知解除"],
      differences: ["本案解除通知通过微信发送"],
      deciding_reason: "用人单位未能证明解除事由",
      risks: ["仍需核验裁判原文及地域差异"],
      support_value: "supporting",
    },
    ranking_digest: "ranking-601",
    selection_status: "adopted",
    legal_treatment: "supporting",
    decision_reason: "律师确认具有参考价值",
    selected_excerpt: source.source_excerpt,
    similarity_notes: null,
    difference_notes: null,
    applicability_limits: "仅作为相似裁判思路参考",
    created_at: now,
    updated_at: now,
    source,
  };
  const query = {
    id: 401,
    run_id: 201,
    case_id: 1,
    issue_id: 301,
    revision: 1,
    parent_query_id: null,
    jurisdiction: "上海",
    case_type: "劳动争议",
    cause_of_action: "劳动合同纠纷",
    abstract_facts: ["即时通讯解除", "未说明理由"],
    legal_relationships: ["劳动合同关系"],
    procedural_posture: "仲裁前",
    court_levels: ["中级人民法院"],
    date_range: {},
    legal_anchor_citation_ids: [101],
    base_terms: ["违法解除"],
    ai_suggested_terms: ["微信通知解除"],
    confirmed_terms: ["违法解除", "微信通知解除"],
    query_hash: "query-401",
    status: "executed",
    result_status: "results_available",
    result_count: 1,
    no_results_confirmed_at: null,
    created_at: now,
    updated_at: now,
    citations: [citation],
  };
  const run = {
    id: 201,
    case_id: 1,
    work_unit_id: null,
    generation_version: 1,
    published_version: 1,
    status: "published",
    phase: "published",
    material_version: 1,
    fact_version: 1,
    issue_version: 1,
    redaction_digest: "redaction-1",
    redaction_references: [],
    legal_research_run_id: 101,
    legal_research_published_version: 1,
    legal_research_digest: "research-101",
    input_hash: "retrieval-input-201",
    query_set_digest: "query-set-201",
    retrieval_digest: "retrieval-201",
    stale_reason: null,
    error_code: null,
    error_message: null,
    created_at: now,
    updated_at: now,
    published_at: now,
    queries: [query],
  };
  const retrieval = {
    case_id: 1,
    active_run: run,
    current_published_run: run,
    runs: [run],
    queries: [query],
    candidates: [source],
    citation_decisions: [citation],
    published: true,
    stale: false,
    stale_reason: null,
  };
  const comparison = {
    case_id: 1,
    stale: false,
    stale_reason: null,
    current_output: {
      id: 701,
      case_id: 1,
      version: 1,
      title: "类案比较矩阵",
      content: {
        _llm: { provider: "LLM_GATEWAY", execution_mode: "llm" },
        disclaimer: "类案结论仅供律师复核，不替代对裁判原文的核验。",
        items: [{
          citation_id: citation.id,
          source_record_id: source.id,
          issue_id: 301,
          case_name: source.case_name,
          case_number: source.case_number,
          court: source.court_name,
          judgment_date: source.judgment_date,
          similarity: {
            similar_facts: ["均由用人单位单方通知解除"],
            similar_issues: ["解除是否合法"],
            similar_legal_relationships: ["劳动合同关系"],
          },
          difference: {
            key_fact_differences: ["本案通过微信通知"],
            procedural_differences: ["参考案例已经二审终结"],
            legal_application_differences: ["需结合本案规章制度证据"],
          },
          legal_value: "支持本案观点",
          risk: {
            usage_risks: ["不得脱离裁判原文引用"],
            applicability_limits: ["仅作为相似裁判思路参考"],
          },
        }],
      },
      input_snapshot: {
        retrieval_run_id: run.id,
        retrieval_version: 1,
        issue_ids: [301],
        citation_ids: [citation.id],
        source_record_ids: [source.id],
        content_hash: "comparison-701",
      },
      stale: false,
      stale_reason: null,
      created_at: now,
    },
    outputs: [],
  };

  const workspaceResponse = await page.request.get(new URL("cases/1/workspace", backendBase).href);
  const workspace = await workspaceResponse.json();
  workspace.case.workflow_mode = "ai_case";
  workspace.case.material_version = 1;
  workspace.case.fact_version = 1;
  workspace.case.issue_version = 1;
  workspace.facts_adopted = true;
  workspace.issues_adopted = true;
  workspace.issues = [{
    id: 301,
    case_id: 1,
    title: "用人单位单方解除是否合法",
    description: "审查解除事实、理由与程序",
    status: "已完成",
    fact_version: 1,
    issue_version: 1,
  }];
  workspace.legal_research = {
    case_id: 1,
    active_run: null,
    current_published_run: { id: 101, status: "published" },
    runs: [],
    source_count: 1,
    warning_count: 0,
    stale: false,
    stale_reason: null,
  };
  workspace.case_retrieval = null;
  workspace.case_comparison = null;

  await page.route("**/cases/1/workspace", (route) => route.fulfill({ json: workspace }));
  await page.route("**/cases/1/case-retrieval", (route) => route.fulfill({ json: retrieval }));
  await page.route("**/cases/1/case-comparison", (route) => route.fulfill({ json: comparison }));
  let prepareCalls = 0;
  await page.route("**/cases/1/case-retrieval/prepare-draft", (route) => {
    prepareCalls += 1;
    return route.fulfill({ json: run });
  });
  await page.route("**/cases/1/analyses/prepare", (route) => route.fulfill({ json: [] }));
  return { prepareCalls: () => prepareCalls };
}

/** 模型权重不在测试环境里：只模拟推理接口的返回，页面的上传、轮询、结果和导出都走真实代码。 */
async function installContentVerificationFixture(page: Page) {
  const now = new Date().toISOString();
  const digest = "a".repeat(64);
  const pixel = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==";
  const uploads: string[] = [];

  const comparisonRun = {
    id: "cmp-e2e", state: "complete", created_at: now, result_sha256: digest,
    source: { filename: "original.mp4", sha256: digest, bytes: 8, duration: 10 },
    suspects: [
      { filename: "mirrored.mp4", sha256: "b".repeat(64), bytes: 8, duration: 8 },
      { filename: "unrelated.mp4", sha256: "c".repeat(64), bytes: 8, duration: 8 },
    ],
    progress: { stage: "complete", label: "比对完成", completed: 2, total: 2 },
    comparisons: [
      { suspect_index: 0, band: "high", matched_samples: 60, compared_samples: 96, suspect_coverage_estimate: .625, matched_seconds_estimate: 5, mean_similarity: .942,
        segments: [{ source_start: 2, source_end: 7, suspect_start: 1, suspect_end: 6, samples: 60, transforms: ["镜像"] }],
        pairs: [{ source_time: 3, suspect_time: 2, similarity: .951, transform: "镜像", source_thumbnail: pixel, suspect_thumbnail: pixel }] },
      { suspect_index: 1, band: "low", matched_samples: 0, compared_samples: 96, suspect_coverage_estimate: 0, matched_seconds_estimate: 0, mean_similarity: null, segments: [], pairs: [] },
    ],
  };
  let comparisonPolls = 0;
  let finishComparison = () => {};
  const comparisonFinished = new Promise<void>((resolve) => { finishComparison = resolve; });
  await page.route("**/vision/comparisons/runs", (route) => {
    if (route.request().method() !== "POST") return route.fulfill({ json: [] });
    uploads.push("comparison");
    return route.fulfill({ json: { ...comparisonRun, state: "running", comparisons: [], progress: { stage: "inference", label: "比对画面", completed: 1, total: 2 } } });
  });
  // 等测试看过进度再给结果，不然机器快的时候进度一闪就没了。
  await page.route("**/vision/comparisons/runs/cmp-e2e", async (route) => {
    comparisonPolls += 1;
    await comparisonFinished;
    return route.fulfill({ json: comparisonRun });
  });
  await page.route("**/vision/comparisons/runs/cmp-e2e/download*", (route) => route.fulfill({ json: comparisonRun }));
  await page.route("**/legal-workbench/documents", (route) => route.fulfill({ json: { report: {
    id: "doc-e2e", title: "视频二创风险研判", matter_title: "视频二创研判", created_at: now, sha256: digest, reference_case_id: "cn-shanghai-ai-face-copyright", template_id: "risk-analysis",
    sections: [{ title: "技术比对", items: ["镜像片段对应 5.0 秒"] }], sources: [],
  } } }));
  await page.route("**/legal-workbench/documents/doc-e2e/download*", (route) => route.fulfill({ body: "%PDF-1.4", contentType: "application/pdf" }));

  const model = { id: "verify", name: "双模型交叉复核", license: "MIT", scope: "visual", sha256: digest, revision: "e2e", source: "" };
  await page.route("**/vision/aigc/status", (route) => route.fulfill({ json: { engines: [model, { ...model, id: "general", name: "SigLIP" }] } }));
  await page.route("**/vision/aigc/external/status*", (route) => route.fulfill({ json: { provider: "illuminarty", configured: false, mode: "unavailable", endpoint: "", message: "" } }));
  await page.route("**/vision/forensics/audio/status", (route) => route.fulfill({ json: { models: [{ name: "audio", installed: true }], max_seconds: 300 } }));

  const runs = new Map<string, Record<string, unknown>>();
  await page.route(/\/vision\/forensics\/runs(\?.*)?$/, async (route) => {
    if (route.request().method() !== "POST") return route.fulfill({ json: [] });
    const body = route.request().postDataBuffer()!.toString("latin1");
    const audio = /name="kind"\r\n\r\naudio/.test(body);
    const file = audio ? VERIFICATION_AUDIO : VERIFICATION_IMAGE;
    const id = audio ? "audio-e2e" : "image-e2e";
    uploads.push(audio ? "audio" : "image");
    const base = { id, filename: file.name, created: now, state: "complete", source_sha256: createHash("sha256").update(file.buffer).digest("hex"), result_sha256: digest, processing_ms: 12, model, reviews: [] };
    runs.set(id, audio ? { ...base, kind: "audio", duration: 2,
      summary: { title: "分数偏高，不能当作线索", band: "high", median: .912, high: 1, low: 1, uncertain: 0, excluded: 0, coverage: 1 },
      segments: [[0, 1, .912, "high"], [1, 2, .104, "low"]].map(([start, end, score, band]) => ({ start, end, score, band, speech_fraction: 1, rms_dbfs: -20, clipping_fraction: 0, excluded_reason: "", repeated_padding: false, pcm_sha256: digest })),
    } : { ...base, kind: "image", engine: "general", complete: true, duration: 0,
      sampling: { requested: 1, strategy: "single_image", preview_sha256: digest, preview_is_derived: false },
      frames: [{ synthetic_score: .934, processing_ms: 12, frame_sha256: digest, model_sha256: digest, interpretation: "", band: "high", engine: "general", time: 0, thumbnail: pixel, width: 1, height: 1 }],
    });
    return route.fulfill({ json: { id, state: "running", progress: { stage: "inference", label: "模型推理", completed: 0, total: 1 } } });
  });
  await page.route(/\/vision\/forensics\/runs\/(audio|image)-e2e$/, (route) => route.fulfill({ json: runs.get(route.request().url().split("/").pop()!) }));
  await page.route(/\/vision\/forensics\/runs\/(audio|image)-e2e\/report/, (route) => route.fulfill({ body: "%PDF-1.4", contentType: "application/pdf" }));
  // 样本视频不随仓库分发
  await page.route(/\/aigc-[^?]*\.(mp4|webm)$/, (route) => route.fulfill({ body: "", contentType: "video/mp4" }));
  return { uploads, comparisonPolls: () => comparisonPolls, finishComparison };
}

test("matter desk loads actionable case data", async ({ page }) => {
  const errors = collectPageErrors(page);
  const response = page.waitForResponse(res => res.url().endsWith("/cases/overview") && res.ok());
  await page.goto("/");
  const rows = await (await response).json();
  await expect(page.getByRole("heading", { name: "工作台", exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "近期案件" })).toBeVisible();
  await expect(page.locator(".desk-tools .desk-row")).toHaveCount(7);
  if (rows.length < 100) await expect(page.locator(".desk-stats [data-stat=all] strong")).toHaveText(String(rows.length));
  await page.getByRole("button", { name: "切换为企业法务模式" }).click();
  await expect(page).toHaveURL(/\/corporate$/);
  await expect(page.locator(".desk-actions a").first()).toHaveAttribute("href", "/content-matters");
  await page.getByRole("button", { name: "切换为执业律师模式" }).click();
  await expect(page).toHaveURL(/\/lawyer$/);
  await page.reload();
  await expect(page.getByRole("heading", { name: "执业律师工作台" })).toBeVisible();
  await page.getByRole("link", { name: "审阅案件" }).click();
  await expect(page).toHaveURL(/view=pending/);
  await expect(page.locator(".register-views button[aria-pressed=true]")).toContainText("待确认");
  await assertNoHorizontalOverflow(page);
  expect(errors).toEqual([]);
});

test("AI legal case map connects filters, graph views, analysis and updates", async ({ page }) => {
  const errors = collectPageErrors(page);
  await page.goto("/ai-case-map");

  await expect(page.getByRole("heading", { name: "AI 法律案例地图" })).toBeVisible();
  await expect(page.locator(".atlas-regions a")).toHaveCount(3);
  await expect(page.locator(".atlas-regions a").first()).toContainText("15 个案例");
  await page.locator(".atlas-regions a").first().click();

  await expect(page.getByRole("heading", { name: "中国 AI 法律案例地图", exact: true })).toBeVisible();
  await expect(page.locator(".regional-admin-boundaries path")).toHaveCount(35);
  await expect(page.locator(".case-map-filters > strong")).toHaveText("15 个案例");
  await expect(page.locator(".regional-case-hit")).toHaveCount(15);
  await page.getByRole("button", { name: "争点关系" }).click();
  await expect(page.locator(".case-map-canvas")).toHaveAttribute("data-view", "relations");
  await page.locator(".regional-case-hit").nth(1).click();
  await expect(page.locator(".case-map-detail h2")).toBeVisible();
  await expect(page.getByRole("heading", { name: "实务解析" })).toBeVisible();
  await expect(page.getByRole("button", { name: "查看区域全部更新" })).toBeVisible();
  await assertNoHorizontalOverflow(page);

  await page.goto("/ai-case-map/united-states");
  await expect(page.getByRole("heading", { name: "美国 AI 法律案例地图", exact: true })).toBeVisible();
  await expect(page.locator(".regional-admin-boundaries path")).toHaveCount(52);
  await expect(page.locator(".case-map-filters > strong")).toHaveText("33 个案例");
  await assertNoHorizontalOverflow(page);

  await page.goto("/ai-case-map/europe");
  await expect(page.getByRole("heading", { name: "欧洲 AI 法律案例地图", exact: true })).toBeVisible();
  await expect(page.locator(".regional-admin-boundaries path")).toHaveCount(39);
  const england = page.locator('.regional-admin-boundaries path[aria-label^="England"]');
  await england.focus();
  await england.press("Enter");
  await expect(page.locator(".active-admin-filter")).toHaveText("England×");
  await expect(page.locator(".case-map-filters > strong")).toHaveText("2 个案例");
  await assertNoHorizontalOverflow(page);

  expect(errors).toEqual([]);
});

test("AI content verification exposes video, identity and audio workbenches", async ({ page }) => {
  test.setTimeout(120_000);
  const errors = collectPageErrors(page);
  const fixture = await installContentVerificationFixture(page);

  await page.goto("/copyright/video-verification");
  await expect(page.getByRole("heading", { name: "视频二创比对" })).toBeVisible();
  await expect(page.getByRole("region", { name: "视频比对案例" }).locator(".ev-sample")).toHaveCount(4);
  await page.getByLabel("原始视频", { exact: true }).setInputFiles({ name: "original.mp4", mimeType: "video/mp4", buffer: Buffer.from("original") });
  await expect(page.getByRole("heading", { name: "还差待比对视频" })).toBeVisible();
  await expect(page.getByRole("button", { name: "开始比对" })).toBeDisabled();
  await page.getByLabel("待比对视频", { exact: true }).setInputFiles(["mirrored.mp4", "unrelated.mp4"].map((name) => ({ name, mimeType: "video/mp4", buffer: Buffer.from(name) })));
  await expect(page.locator(".rights-pair-view video")).toHaveCount(2);
  await page.getByRole("button", { name: "开始比对" }).click();
  await expect(page.getByRole("region", { name: "检测进度" })).toBeVisible();
  fixture.finishComparison();

  const verdict = page.getByRole("complementary", { name: "比对结果" });
  await expect(verdict.getByRole("status")).toHaveText("发现对应画面");
  expect(fixture.comparisonPolls()).toBeGreaterThan(0);
  await expect(verdict.locator(".ev-score")).toContainText("62.5%");
  await expect(page.locator(".rights-segments button")).toHaveCount(1);
  await expect(page.locator(".rights-segments button")).toContainText("镜像");
  await expect(page.getByRole("region", { name: "对应帧图像" }).locator("img")).toHaveCount(2);
  await verdict.getByRole("button", { name: /unrelated\.mp4/ }).click();
  await expect(verdict.getByRole("status")).toHaveText("未发现对应画面");
  await expect(page.locator(".rights-segments button")).toHaveCount(0);
  const comparisonDownload = page.waitForEvent("download");
  await verdict.getByRole("button", { name: "JSON" }).click();
  expect((await comparisonDownload).suggestedFilename()).toBe("LexFlow-Comparison-cmp-e2e.json");
  await page.getByRole("button", { name: "形成研判文书" }).click();
  const report = page.getByRole("article", { name: "视频二创法律研判文书" });
  await expect(report).toContainText("镜像片段对应 5.0 秒");
  const reportDownload = page.waitForEvent("download");
  await report.getByRole("button", { name: "PDF" }).click();
  expect((await reportDownload).suggestedFilename()).toMatch(/\.pdf$/);
  await assertNoHorizontalOverflow(page);

  await page.goto("/aigc");
  await expect(page.getByRole("heading", { name: "AI / 深伪检测" })).toBeVisible();
  await expect(page.locator(".forensic-studio")).toHaveAttribute("data-engine-ready", "true");
  await page.getByLabel("上传AI分析文件").setInputFiles(VERIFICATION_IMAGE);
  await expect(page.getByRole("heading", { name: VERIFICATION_IMAGE.name })).toBeVisible();
  await page.getByRole("button", { name: "分析 AI 线索", exact: true }).click();
  const conclusion = page.getByRole("complementary", { name: "检验结论报告" });
  await expect(conclusion).toHaveAttribute("data-result-ready", "true");
  await expect(conclusion.locator(".ev-score")).toContainText("0.934");
  const inspectionDownload = page.waitForEvent("download");
  await page.getByRole("button", { name: "下载检验报告", exact: true }).click();
  expect((await inspectionDownload).suggestedFilename()).toBe("LexFlow-image-e2e.pdf");
  await assertNoHorizontalOverflow(page);

  await page.goto("/audio");
  await expect(page.getByRole("heading", { name: "音频仿声检测" })).toBeVisible();
  await page.getByLabel("上传音频检测原件").setInputFiles(VERIFICATION_AUDIO);
  await page.getByRole("button", { name: "开始本地检测" }).click();
  const audioReport = page.getByRole("complementary", { name: "音频检测报告" });
  await expect(audioReport).toHaveAttribute("data-result-ready", "true");
  await expect(audioReport.getByRole("heading", { name: "分数偏高，不能当作线索" })).toBeVisible();
  await expect(audioReport.locator(".ev-score")).toContainText("0.912");
  await expect(page.getByRole("group", { name: "分段检测线索" }).getByRole("button")).toHaveCount(2);
  const audioDownload = page.waitForEvent("download");
  await page.getByRole("button", { name: "PDF 报告" }).click();
  expect((await audioDownload).suggestedFilename()).toBe("LexFlow-audio-e2e.pdf");
  await assertNoHorizontalOverflow(page);

  expect(fixture.uploads).toEqual(["comparison", "image", "audio"]);
  expect(errors).toEqual([]);
});

test("research desk exposes only applicable workflow actions", async ({ page }) => {
  const errors = collectPageErrors(page);
  const overviewResponse = page.waitForResponse((response) => response.url().endsWith("/cases/overview") && response.status() === 200);
  await page.goto("/research");

  await expect(page.getByRole("heading", { name: "法律研究" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "选择案件开始研究" })).toBeVisible();
  const overviews = await (await overviewResponse).json();
  expect(overviews.length).toBeGreaterThan(0);
  await expect(page.locator(".research-case-row")).toHaveCount(overviews.length);
  await expect(page.getByText("网络小说 AI 换皮及章节扩写著作权争议").first()).toBeVisible();
  await expect(page.getByText("生成音乐训练及旋律变奏著作权争议").first()).toBeVisible();
  for (const item of overviews) {
    const row = page.locator(".research-case-row").filter({ has: page.getByRole("heading", { name: item.case.title, exact: true }) });
    await expect(row.getByRole("link", { name: "法律依据", exact: true })).toHaveCount(item.case.workflow_mode === "ai_case" ? 1 : 0);
    await expect(row.getByRole("link", { name: "类案参考", exact: true })).toHaveCount(item.case.workflow_mode === "ai_case" ? 1 : 0);
    if (item.case.workflow_mode !== "ai_case") await expect(row.getByText("未启用")).toBeVisible();
  }
  await assertNoHorizontalOverflow(page);
  expect(errors).toEqual([]);
});

test("legal memory includes approved AI practice patterns", async ({ page }) => {
  const errors = collectPageErrors(page);
  const memoryResponse = page.waitForResponse((response) => response.url().endsWith("/memory") && response.request().resourceType() === "fetch" && response.status() === 200);
  await page.goto("/memory");

  await expect(page.getByRole("heading", { name: "法律记忆" })).toBeVisible();
  const memories = await (await memoryResponse).json();
  expect(memories.length).toBeGreaterThan(0);
  await expect(page.locator(".reasoning-card")).toHaveCount(memories.length);
  await expect(page.getByRole("heading", { name: "AI肖像人格权案件审查方法" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "AI声音人格权案件审查方法" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "网络文学著作权案件审查方法" })).toBeVisible();
  await expect(page.getByText("番茄式洗稿")).toBeVisible();
  await assertNoHorizontalOverflow(page);
  expect(errors).toEqual([]);
});

test("按案号搜案件只出一条，法律记忆搜不到时能清除筛选", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".desk-stats [data-stat=all] strong")).toHaveText(/^[1-9]\d*$/);
  await assertNoHorizontalOverflow(page);
  await page.getByRole("button", { name: "搜索功能与案件", exact: true }).click();
  await page.getByRole("combobox", { name: "搜索操作" }).fill("京0491");
  await expect(page.getByRole("option")).toHaveCount(1);
  await expect(page.getByRole("option")).toContainText("李某诉刘某");

  await page.goto("/cases?layout=table");
  await page.getByLabel("搜索案件", { exact: true }).fill("京0491");
  await expect(page.locator("tbody tr")).toHaveCount(1);

  await page.goto("/memory");
  await page.getByLabel("检索法律记忆").fill("不存在的知识条目");
  await expect(page.getByText("没有匹配的法律记忆。")).toBeVisible();
  await page.getByRole("button", { name: "清除筛选", exact: true }).click();
  await expect(page.locator(".reasoning-card")).not.toHaveCount(0);
});

test("research entry pages provide operational case directories", async ({ page }) => {
  const errors = collectPageErrors(page);
  const entries = [
    ["/redaction", "材料脱敏"],
    ["/research/laws", "法律依据"],
    ["/research/cases", "类案参考"],
  ] as const;

  for (const [route, heading] of entries) {
    await page.goto(route);
    await expect(page.getByRole("heading", { name: heading })).toBeVisible();
    await expect(page.getByRole("region", { name: /进入|打开/ })).toBeVisible();
    await expect(page.getByRole("textbox", { name: "搜索案件目录" })).toBeVisible();
    await expect(page.getByText("请从案件工作区开始")).toHaveCount(0);
    await expect(page.locator(".entry-directory")).toHaveCSS("animation-name", "surface-enter");
    await assertNoHorizontalOverflow(page);
  }

  expect(errors).toEqual([]);
});

test("combined intake accepts narrative and attachments", async ({ page }) => {
  const errors = collectPageErrors(page);
  await page.goto("/cases/new");

  await expect(page.getByRole("heading", { name: "提供案件材料" })).toBeVisible();
  await expect(page.getByRole("button", { name: /案情与材料/ })).toBeVisible();
  await expect(page.getByText("附加案件材料")).toBeVisible();
  await expect(page.getByPlaceholder(/粘贴案件事实/)).toBeVisible();
  await assertNoHorizontalOverflow(page);
  expect(errors).toEqual([]);
});

test("case workspace keeps one primary next action", async ({ page }) => {
  const errors = collectPageErrors(page);
  const response = await page.request.get(new URL("cases/1/workspace", backendBase).href);
  expect(response.ok()).toBe(true);
  const workspace = await response.json();
  await page.goto("/cases/1?step=fact_review");

  await expect(page.getByRole("heading", { name: workspace.case.title, exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /建议操作/ })).toHaveCount(1);
  if (workspace.facts_adopted) await expect(page.getByRole("button", { name: /已确认事实/ })).toBeDisabled();
  else await expect(page.getByRole("button", { name: /确认事实并进入争点梳理/ })).toHaveCount(1);
  await assertNoHorizontalOverflow(page);
  expect(errors).toEqual([]);
});

test("destructive case action requires an in-app confirmation", async ({ page }) => {
  const errors = collectPageErrors(page);
  await page.goto("/cases");

  const caseTitle = "李某诉刘某AI生成图片著作权侵权案";
  await page.getByRole("button", { name: `${caseTitle} 的更多操作` }).click();
  await page.getByRole("menuitem", { name: "移入回收站" }).click();

  const dialog = page.getByRole("alertdialog", { name: "将案件移入回收站？" });
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("版本、材料和审计记录仍会保留");
  await dialog.getByRole("button", { name: "取消" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText(caseTitle).first()).toBeVisible();
  await assertNoHorizontalOverflow(page);
  expect(errors).toEqual([]);
});

test("published case research renders comparison and advances to analysis", async ({ page }) => {
  const errors = collectPageErrors(page);
  const fixture = await installPublishedComparisonFixture(page);
  await page.goto("/cases/1?step=case_retrieval");

  await expect(page.getByRole("heading", { name: "类案比较" })).toBeVisible();
  await expect(page.getByText("比较结论由模型在已采用、已验证的候选案例范围内生成")).toBeVisible();
  await expect(page.locator("h3").filter({ hasText: "某科技公司违法解除劳动合同纠纷案" })).toBeVisible();
  await expect(page.getByText("使用风险与适用限制")).toBeVisible();
  await page.getByRole("button", { name: /进入分析意见/ }).click();
  await expect(page).toHaveURL(/step=legal_analysis/);
  expect(fixture.prepareCalls()).toBe(0);
  await assertNoHorizontalOverflow(page);
  expect(errors).toEqual([]);
});

test("private material proxy download carries the workspace access header", async ({ page }) => {
  const errors = collectPageErrors(page);
  const workspaceResponse = await page.request.get(new URL("cases/1/workspace", backendBase).href);
  const workspace = await workspaceResponse.json();
  const documentItem = workspace.documents[0];
  documentItem.storage_provider = "vercel_blob";
  documentItem.storage_key = `cases/1/documents/${documentItem.id}/fixture.txt`;

  await page.addInitScript(() => {
    window.sessionStorage.setItem("lexflow:access-token", "download-session-token");
  });
  await page.route("**/cases/1/workspace", (route) => route.fulfill({ json: workspace }));
  await page.route(`**/documents/${documentItem.id}/download-url`, (route) => route.fulfill({
    json: { url: new URL(`documents/${documentItem.id}/download`, backendBase).href, expires_in: 300 },
  }));
  let accessHeader = "";
  await page.route(`**/documents/${documentItem.id}/download`, async (route) => {
    accessHeader = route.request().headers()["x-lexflow-access"] || "";
    await route.fulfill({
      body: "private material fixture",
      contentType: "text/plain",
      headers: { "Content-Disposition": `attachment; filename="${documentItem.original_filename}"` },
    });
  });

  await page.goto("/cases/1?step=materials");
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: `下载 ${documentItem.original_filename}` }).click();
  const download = await downloadPromise;

  expect(accessHeader).toBe("download-session-token");
  expect(download.suggestedFilename()).toBe(documentItem.original_filename);
  await assertNoHorizontalOverflow(page);
  expect(errors).toEqual([]);
});

test("workspace continuity across tools and form tabs", async ({ page }) => {
  await page.goto("/cases/new");
  await page.getByLabel("案件事实").fill("待办材料");
  await page.locator('input[type="file"]').setInputFiles([
    { name: "a.txt", mimeType: "text/plain", buffer: Buffer.from("test") },
    { name: "b.txt", mimeType: "text/plain", buffer: Buffer.from("test") },
  ]);
  await expect(page.locator(".case-intake-files li")).toHaveCount(1);
  await page.keyboard.press("Control+k");
  await page.getByRole("combobox", { name: "搜索操作" }).fill("法律文书");
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("本案事实")).toBeVisible();
  await page.getByLabel("本案事实").fill("保留输入");
  await page.getByRole("button", { name: "案件文书", exact: true }).click();
  await page.getByRole("button", { name: "文书起草" }).click();
  await expect(page.getByLabel("本案事实")).toHaveValue("保留输入");
  await page.goBack();
  await expect(page.getByLabel("案件事实")).toHaveValue("待办材料");
  await expect(page.locator(".case-intake-files li")).toHaveCount(1);
  await page.getByRole("button", { name: "清空草稿" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "清空草稿" }).click();
  await expect(page.getByLabel("案件事实")).toHaveValue("");
  await expect(page.locator(".case-intake-files li")).toHaveCount(0);
  await assertNoHorizontalOverflow(page);
});

test("workspace map resolves a matching case without the live feed", async ({ page }) => {
  await page.route("**/flagship/ai-case-map/updates*", route => route.fulfill({ status: 500, body: "offline" }));
  await page.goto("/ai-case-map");
  await page.getByLabel("检索全部司法区域").fill("北京 殷某");
  const hit = page.locator(".atlas-results a").first();
  await expect(hit).toContainText("殷某");
  await hit.click();
  await expect(page.locator("#dossier h2")).toContainText("殷某");
  await page.reload();
  await expect(page.locator("#dossier h2")).toContainText("殷某");
  await assertNoHorizontalOverflow(page);
});

test("workspace counts older cases and keeps search available if memory fails", async ({ page }) => {
  const rows = Array.from({length: 101}, (_, i) => ({
    case: { id: i + 1, title: `检索样例 ${i + 1}`, created_at: "2026-01-02T10:00:00", report_version: 0 },
    pending_count: 0, legal_document_count: 0, stage_label: "材料处理", status: "pending_review",
  }));
  await page.route("**/cases/overview*", route => {
    const offset = Number(new URL(route.request().url()).searchParams.get("offset"));
    return route.fulfill({ json: rows.slice(offset, offset + 100) });
  });
  await page.route("**/cases", route => route.fulfill({ json: rows.map(row => row.case) }));
  await page.route("**/memory", route => route.fulfill({ status: 500, body: "offline" }));
  await page.goto("/");
  await expect(page.locator(".desk-stats [data-stat=all] strong")).toHaveText("101");
  await expect(page.locator(".desk-stats [data-stat=pending] strong")).toHaveText("101");
  await page.keyboard.press("Control+k");
  await page.getByRole("combobox", { name: "搜索操作" }).fill("ＬＦ－１０１");
  await expect(page.getByRole("option")).toContainText("检索样例 101");
  await expect(page.getByRole("dialog")).toContainText("法律记忆暂不可用");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog")).not.toBeVisible();
  await expect(page).toHaveURL(/\/$/);
});
