"use client";

import { useEffect, useState } from "react";
import { api, apiErrorMessage } from "@/lib/api";
import styles from "./repository-index.module.css";

const reasons: Record<string, string> = {
  all: "全部记录", identical: "A、B 整文件相同", block: "函数外相同段落", duplicate: "同侧重复文件",
  upstream: "U 也有相同内容", suppressed: "U 指纹未参与排名", no_function: "未提取到函数",
  short: "短函数无指纹", failed: "解析失败", limited: "仅部分索引", hot: "高频指纹未展开",
  empty: "空文件", indexed: "已提取函数指纹", ignored: "全部未入库", directory: "排除目录",
  extension: "不支持的文件类型", client_directory: "浏览器跳过目录",
  client_extension: "浏览器跳过文件类型", client_size: "浏览器跳过超限文件",
};
const kinds = { file: "文件", block: "段落", ignored: "未入库" };
type Location = {
  side: "A" | "B" | "U"; batch: string; path: string; start?: number; end?: number; source_digest?: string;
};
type Item = {
  kind: keyof typeof kinds; digest: string | null; locations: Location[]; reason: string;
  skipped?: number; size?: number; issues?: string[];
};
type Page = { total: number; counts: Record<string, number>; items: Item[] };
const pageSize = 10;

function Group({ item, keyword }: { item: Item; keyword: string }) {
  const [shown, setShown] = useState(50);
  const needle = keyword.toLowerCase();
  const at = item.locations.findIndex(loc =>
    loc.path.toLowerCase().includes(needle) || loc.batch.toLowerCase().includes(needle));
  const first = item.locations[Math.max(0, at)];
  const locations = at > 0 ? [first, ...item.locations.filter((_, i) => i !== at)] : item.locations;
  return <details className="ev-more">
    <summary>
      <b>{kinds[item.kind]} · {first.path || first.batch}</b>
      {item.skipped ? " · " + item.skipped + " 份" : " · " + item.locations.length + " 处"}
      <small>{item.reason}</small>
    </summary>
    {item.digest && <code>{kinds[item.kind]} SHA-256　{item.digest}</code>}
    {item.issues?.map(issue => <small key={issue}>{issue}</small>)}
    <div className={styles.batches}>
      {locations.slice(0, shown).map((loc, i) => <div key={i} className={styles.candidate}>
        <div>
          <b>{loc.side} · {loc.batch}</b>
          <small>{loc.path || "仅有数量，未记录路径"}{loc.start && " · 第 " + loc.start + "–" + loc.end + " 行"}</small>
          {loc.source_digest && <code>文件 SHA-256　{loc.source_digest}</code>}
        </div>
      </div>)}
      {shown < item.locations.length && <button type="button" className="btn sm"
        onClick={() => setShown(n => n + 50)}>再显示 50 处</button>}
    </div>
  </details>;
}

export function IndexCoverage({ url }: { url: string }) {
  const [keyword, setKeyword] = useState("");
  const [filter, setFilter] = useState({ q: "", reason: "all", offset: 0 });
  const [page, setPage] = useState<Page>();
  const [error, setError] = useState("");
  const { q, reason, offset } = filter;
  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({ q, reason, offset: String(offset), limit: String(pageSize) });
    const { signal } = controller;
    api<Page>(url + "/coverage?" + params, { signal, cache: "no-store" })
      .then(data => { if (!signal.aborted) setPage(data); })
      .catch(err => { if (!signal.aborted) setError(apiErrorMessage(err, "未能读取覆盖清单，请重试。")); });
    return () => controller.abort();
  }, [url, filter, q, reason, offset]);

  function load(nextReason = reason, nextOffset = 0, nextQuery = keyword.trim()) {
    setPage(undefined);
    setError("");
    setFilter({ q: nextQuery, reason: nextReason, offset: nextOffset });
  }

  return <section className={styles.box} aria-label="检索覆盖清单">
    <h3>检索覆盖清单</h3>
    <small>整文件按原始 SHA-256 归组。函数外段落只比较文本，统一换行并去掉文件头 BOM。二者都不计入函数核验。</small>
    <small>U 代表提供的上游材料。与 U 共有的函数指纹不参与排名，来源、许可和实际使用情况仍需核对。</small>
    {page && <div className={styles.actions} aria-label="按内容筛选">
      {["identical", "block", "duplicate", "upstream"].map(key =>
        <button type="button" className="btn sm" key={key} aria-pressed={reason === key}
          onClick={() => load(reason === key ? "all" : key, 0, q)}>
          {reasons[key]} · {page.counts[key] || 0} 组
        </button>)}
    </div>}
    <div className={styles.actions}>
      <label className={"field " + styles.fill}><span>筛选原因</span>
        <select value={reason} onChange={e => load(e.target.value)}>
          {Object.entries(reasons).map(([key, title]) =>
            <option value={key} key={key}>{title}{page && "（" + (page.counts[key] || 0) + " 组）"}</option>)}
        </select>
      </label>
      <label className={"field " + styles.fill}><span>路径、批次、摘要或原因</span>
        <input type="search" value={keyword} maxLength={120} placeholder="输入关键词后按回车"
          onChange={e => setKeyword(e.target.value)}
          onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); load(); } }} />
      </label>
      <button type="button" className="btn sm" onClick={() => load()}>查询清单</button>
    </div>
    {error ? <p role="alert">{error}</p> : !page ? <small role="status">正在读取清单…</small> : <>
      <div className={styles.actions}>
        <small className={styles.fill} role="status">
          {page.total ? "第 " + (offset + 1) + "–" + (offset + page.items.length) + " 组，共 " + page.total + " 组" : "没有符合条件的记录"}
          {" · 一组可以包含多个原因，未入库文件按批次和原因归组。"}
        </small>
        <button className="btn sm" type="button" disabled={!offset}
          onClick={() => load(reason, offset - pageSize, q)}>清单上一页</button>
        <button className="btn sm" type="button" disabled={offset + pageSize >= page.total}
          onClick={() => load(reason, offset + pageSize, q)}>清单下一页</button>
      </div>
      {page.items.map((item, i) => <Group key={i} item={item} keyword={q} />)}
    </>}
  </section>;
}

export default IndexCoverage;
