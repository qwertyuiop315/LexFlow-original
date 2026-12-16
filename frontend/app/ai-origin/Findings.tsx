import styles from "./origin.module.css";

type Signal = {
  source: string;
  kind: string;
  tool?: string;
  model?: string;
  field?: string;
  description: string;
  ingredient: boolean;
  validation: string;
};
type Position = { start: number; end?: number; reason?: string };
type Point = Position & {
  index?: number;
  scores: Record<string, number>;
  band: string;
  padded?: boolean;
  box?: number[];
};
export type Report = {
  run_id: string;
  analyzed_at: string;
  kind: "audio" | "video" | "image" | "code" | "text";
  document?: import("./DocumentFindings").Details;
  engine: string;
  elapsed_ms: number;
  source_sha256: string;
  raw_sha256: string | null;
  result_sha256: string;
  credentials: Signal[];
  metadata: Signal[];
  software?: string[][];
  card: {
    observation: string;
    support: string;
    limit: string;
    alternative: string;
    next: string;
  };
  coverage?: {
    valid: number;
    total: number;
    seconds: number | null;
    time_coverage: number | null;
    conflicts: Position[];
    gap: string;
  };
  record?: {
    id: string;
    created: string;
    duration: number;
    points: Point[];
    model: { name: string; revision: string };
    summary: { title: string };
    result_sha256: string;
    limitations: string[];
  };
};
const validation: Record<string, string> = {
  invalid: "凭证验证异常 · 签名者信任未确认",
  trusted: "凭证验证通过 · 签名者受信任",
  valid_untrusted: "凭证验证通过 · 签名者未获信任",
  valid: "凭证验证通过 · 签名者信任未知",
  unknown: "无验证结论 · 签名者信任未知",
};
const bands: Record<string, string> = {
  high: "高分",
  low: "低分",
  uncertain: "待复核",
  excluded: "排除",
};
function position(p: Position) {
  return `${p.start.toFixed(4)} s${p.end !== undefined ? ` – ${p.end.toFixed(4)} s` : ""}`;
}
function fields(items: Signal[]) {
  return items.map((s, i) => (
    <article key={i}>
      <strong>
        {[s.source, s.field, s.tool, s.model].filter(Boolean).join(" · ")}
      </strong>
      <p>
        {s.ingredient ? "历史素材" : "当前文件"} ·{" "}
        {s.kind === "declaration" ? "来源声明" : "启发式线索"}
        {s.source.toLowerCase() === "c2pa"
          ? " · " + validation[s.validation]
          : ""}
      </p>
      <small>{s.description}</small>
    </article>
  ));
}
export default function Findings({
  report,
  seek,
}: {
  report: Report;
  seek: (p: Position) => void;
}) {
  const { card, record, coverage } = report;
  return (
    <>
      <div className={styles.summary}>
        <strong>{card.observation}</strong>
        <p>{card.support}</p>
        <small>{card.limit}</small>
      </div>
      <div className={styles.columns}>
        <section>
          <h3>01　来源凭证</h3>
          {fields(report.credentials)}
          {!report.credentials.length && (
            <small>没有可报告的 C2PA 信号，签名状态未知。</small>
          )}
        </section>
        <section>
          <h3>02　元数据与其他线索</h3>
          {fields(report.metadata)}
          {report.software?.map((pair, i) => <p key={i}>{pair.join(" · ")}</p>)}
          {!report.metadata.length && !report.software?.length && (
            <small>未返回工具标记或其他字段。</small>
          )}
        </section>
      </div>
      <h3>03　本地模型记录</h3>
      {record && coverage ? (
        <>
          <strong>{record.summary.title}</strong>
          <p>
            {record.model.name} · {record.model.revision}
          </p>
          <div className={styles.stats}>
            <span>
              有效采样
              <b>
                {coverage.valid} / {coverage.total}
              </b>
            </span>
            {coverage.time_coverage !== null && (
              <span>
                有效时长占比<b>{(coverage.time_coverage * 100).toFixed(2)}%</b>
                {coverage.seconds} / {record.duration} 秒
              </span>
            )}
            <span>
              生成覆盖率<b>不可评估</b>
            </span>
          </div>
          <p>
            <small>{coverage.gap}</small>
          </p>
          {coverage.conflicts.map((c, i) => (
            <button key={i} className={styles.conflict} onClick={() => seek(c)}>
              优先复核 · {position(c)}　{c.reason}
            </button>
          ))}
          <div className={styles.points}>
            {record.points.map((p, i) => (
              <div key={i}>
                {report.kind === "image" ? (
                  <b>原图</b>
                ) : (
                  <button className="button-secondary" onClick={() => seek(p)}>
                    {p.index != null ? `帧 ${p.index} · ` : ""}
                    {position(p)}
                  </button>
                )}
                <span>
                  {Object.entries(p.scores)
                    .map(([k, v]) => `${k} ${v}`)
                    .join(" / ") || p.reason}
                  {p.padded ? " · 重复填充" : ""}
                  {p.box ? ` · 人脸区域 ${p.box.join(", ")}` : ""}
                </span>
                <small>{bands[p.band]}</small>
              </div>
            ))}
          </div>
          <details>
            <summary>检测边界与原记录</summary>
            {record.limitations.map((item) => (
              <p key={item}>{item}</p>
            ))}
            <code>
              {record.id} · {record.created}
            </code>
            <small>模型结果 SHA-256</small>
            <code>{record.result_sha256}</code>
          </details>
        </>
      ) : (
        <p>
          未引用模型记录。可从左侧选择已完成的媒体检测，核对原始分数与采样位置。
        </p>
      )}
      <h3>04　补证建议</h3>
      <p>{card.alternative}</p>
      <p>{card.next}</p>
      <details>
        <summary>
          {report.engine} · {report.elapsed_ms} ms · 查看摘要
        </summary>
        <p>核验时间 · {new Date(report.analyzed_at).toLocaleString()}</p>
        {[
          ["原件", report.source_sha256],
          ["引擎输出", report.raw_sha256],
          ["核验结果", report.result_sha256],
        ].map(([name, hash]) => (
          <div key={name}>
            <small>{name} SHA-256</small>
            <code>{hash || "未取得"}</code>
          </div>
        ))}
      </details>
    </>
  );
}
