import { bandTone } from "@/components/EvidenceWorkspaceUI";
import { Pip } from "@/components/ui/Display";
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
  level?: string;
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
  invalid: "凭证验证异常，签名者信任未确认",
  trusted: "凭证验证通过，签名者受信任",
  valid_untrusted: "凭证验证通过，签名者未获信任",
  valid: "凭证验证通过，签名者信任未知",
  unknown: "无验证结论，签名者信任未知",
};
const bands: Record<string, string> = { high: "高分", low: "低分", uncertain: "待复核", excluded: "排除" };

function position(p: Position) {
  return `${p.start.toFixed(4)} s${p.end !== undefined ? ` – ${p.end.toFixed(4)} s` : ""}`;
}

function Signals({ items }: { items: Signal[] }) {
  return items.map((s, i) => <article key={i}>
    <strong>{[s.source, s.field, s.tool, s.model].filter(Boolean).join(" · ")}</strong>
    <span>{s.ingredient ? "历史素材" : "当前文件"} · {s.kind === "declaration" ? "来源声明" : "启发式线索"}</span>
    {s.source.toLowerCase() === "c2pa" && <span>{validation[s.validation]}</span>}
    <small>{s.description}</small>
  </article>);
}

export default function Findings({ report, seek }: { report: Report; seek: (p: Position) => void }) {
  const { card, record, coverage } = report;
  return <section className={`ev-stage ${styles.findings}`} aria-label="媒体来源核验">
    <div className={styles.pairs}>
      <section>
        <h3>来源凭证</h3>
        <Signals items={report.credentials} />
        {!report.credentials.length && <p>没有可报告的 C2PA 信号，签名状态未知。</p>}
      </section>
      <section>
        <h3>元数据与其他线索</h3>
        <Signals items={report.metadata} />
        {report.software?.map((pair, i) => <p key={i}>{pair.join(" · ")}</p>)}
        {!report.metadata.length && !report.software?.length && <p>未返回工具标记或其他字段。</p>}
      </section>
    </div>

    <section>
      <h3>本地模型记录</h3>
      {record && coverage ? <>
        <p><strong>{record.summary.title}</strong><br />{record.model.name} · {record.model.revision}</p>
        <dl className="ev-facts">
          <div><dt>有效采样</dt><dd>{coverage.valid}<small> / {coverage.total}</small></dd></div>
          {coverage.time_coverage !== null && <div><dt>有效时长占比</dt><dd>{(coverage.time_coverage * 100).toFixed(2)}<small>%　{coverage.seconds} / {record.duration} 秒</small></dd></div>}
          <div><dt>生成覆盖率</dt><dd><small>不可评估</small></dd></div>
        </dl>
        <p className={styles.quiet}>{coverage.gap}</p>
        {coverage.conflicts.length > 0 && <div className={styles.conflicts}>{coverage.conflicts.map((c, i) => <button type="button" key={i} onClick={() => seek(c)}>
          <strong>优先复核　{position(c)}</strong><span>{c.reason}</span>
        </button>)}</div>}
        <ul className={styles.points}>{record.points.map((p, i) => <li key={i}>
          <Pip tone={bandTone(p.band)} />
          {report.kind === "image" ? <b>原图</b> : <button type="button" className="btn sm" onClick={() => seek(p)}>{p.index != null ? `帧 ${p.index} · ` : ""}{position(p)}</button>}
          <span>
            {Object.entries(p.scores).map(([k, v]) => `${k} ${v}`).join(" / ") || p.reason}
            {p.padded ? " · 重复填充" : ""}{p.box ? ` · 人脸区域 ${p.box.join(", ")}` : ""}
          </span>
          <small>{bands[p.band]}</small>
        </li>)}</ul>
        <details className="ev-more"><summary>检测边界与原记录</summary>
          {record.limitations.map((item) => <p key={item}>{item}</p>)}
          <dl className="ev-dl"><div><dt>记录编号</dt><dd><code>{record.id}</code></dd></div><div><dt>检测时间</dt><dd>{new Date(record.created).toLocaleString("zh-CN")}</dd></div><div><dt>模型结果 SHA-256</dt><dd><code>{record.result_sha256}</code></dd></div></dl>
        </details>
      </> : <p>没有引用模型记录。在「检测记录」里选一条已完成的检测，可以核对原始分数与采样位置。</p>}
    </section>

    <section>
      <h3>补证建议</h3>
      <p>{card.next}</p>
      <p>{card.alternative}</p>
      <details className="ev-more"><summary>{report.engine}，用时 {report.elapsed_ms} 毫秒</summary>
        <dl className="ev-dl">
          <div><dt>核验时间</dt><dd>{new Date(report.analyzed_at).toLocaleString("zh-CN")}</dd></div>
          {[["原件", report.source_sha256], ["引擎输出", report.raw_sha256], ["核验结果", report.result_sha256]].map(([name, hash]) => <div key={name}><dt>{name} SHA-256</dt><dd><code>{hash || "未取得"}</code></dd></div>)}
        </dl>
      </details>
    </section>
  </section>;
}
