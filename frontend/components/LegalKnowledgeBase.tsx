"use client";

import { useState } from "react";
import {
  BookOpen, ChevronDown, ChevronRight, ExternalLink, Filter,
  FileText, Gavel, Link2, Scale, Search, Shield, Tag,
} from "lucide-react";

/* ── Data ────────────────────────────────────────────────────────── */

type DocType = "司法指导文件" | "部门规章" | "法律";

interface JudicialDocument {
  id: string;
  title: string;
  publishDate: string;
  effectiveDate?: string;
  docNumber?: string;
  type: DocType;
  source: string;
  sourceUrl: string;
  highlights: string[];
}

const JUDICIAL_DOCS: JudicialDocument[] = [
  {
    id: "sfjs-2026-10",
    title: "最高人民法院关于依法审理涉人工智能纠纷案件的意见",
    publishDate: "2026年9月7日",
    docNumber: "法发〔2026〕10号",
    type: "司法指导文件",
    source: "最高人民法院",
    sourceUrl: "https://www.court.gov.cn/zixun/xiangqing/511101.html",
    highlights: [
      "24条规定，覆盖AI著作权、深度伪造、大数据杀熟、自动驾驶等",
      "依法区分一般过错责任与法律特别规定的责任",
      "对AI换脸、仿声行为的定性与救济",
    ],
  },
  {
    id: "gzai-2023",
    title: "生成式人工智能服务管理暂行办法",
    publishDate: "2023年7月13日",
    effectiveDate: "2023年8月15日",
    type: "部门规章",
    source: "国家互联网信息办公室等七部门",
    sourceUrl: "https://www.cac.gov.cn/2023-07/13/c_1690898327029107.htm",
    highlights: [
      "生成式AI服务的准入与合规要求",
      "训练数据合法性与标注质量规范",
      "用户权益保护与内容管理义务",
    ],
  },
  {
    id: "dshe-2022",
    title: "互联网信息服务深度合成管理规定",
    publishDate: "2022年11月25日",
    effectiveDate: "2023年1月10日",
    type: "部门规章",
    source: "国家互联网信息办公室等三部门",
    sourceUrl: "https://www.cac.gov.cn/2022-12/11/c_1672221949354811.htm",
    highlights: [
      "深度合成内容标识义务",
      "深度合成技术的定义与适用范围",
      "服务提供者与使用者的分级责任",
    ],
  },
];

interface LegalProvision {
  law: string;
  sourceUrl: string;
  provisions: { article: string; summary: string }[];
}

const LEGAL_PROVISIONS: LegalProvision[] = [
  {
    law: "《著作权法》",
    sourceUrl: "https://www.ncac.gov.cn/xxfb/flfg/flfg_532/202103/t20210309_50530.html",
    provisions: [
      { article: "第3条", summary: "作品的定义——文学、艺术和科学领域内具有独创性的智力成果" },
      { article: "第11条", summary: "著作权属于作者（自然人/法人/非法人组织创作的作品）" },
      { article: "第52条", summary: "侵权行为类型：未经许可复制、发行、改编等" },
    ],
  },
  {
    law: "《民法典》肖像权与声音权益",
    sourceUrl: "https://fjca.miit.gov.cn/zwgk/zcwj/wjfb/art/2020/art_9f0ef44677164c5eb3a5585bf82a07cb.html",
    provisions: [
      { article: "第1019条", summary: "未经肖像权人同意，不得制作、使用、公开肖像权人的肖像" },
      { article: "第1023条", summary: "对自然人声音的保护，参照适用肖像权保护的有关规定" },
    ],
  },
  {
    law: "《个人信息保护法》",
    sourceUrl: "https://www.cac.gov.cn/2021-08/20/c_1631050028355286.htm",
    provisions: [
      { article: "第4条", summary: "个人信息的定义与匿名化信息排除" },
      { article: "第13条", summary: "处理个人信息的合法性基础（同意、合同、法定义务等）" },
      { article: "第28条", summary: "敏感个人信息处理的特别规则（含生物识别信息）" },
    ],
  },
  {
    law: "《刑法》计算机犯罪相关条文",
    sourceUrl: "https://flk.npc.gov.cn/detail?fileId=&id=ff808181796a636a0179822a19640c92&title=&type=",
    provisions: [
      { article: "第285条", summary: "非法侵入计算机信息系统罪" },
      { article: "第286条", summary: "破坏计算机信息系统罪" },
      { article: "第287条之一", summary: "非法利用信息网络罪" },
    ],
  },
];

interface GuidelineItem {
  id: number;
  title: string;
  summary: string;
}

const COURT_GUIDELINES: GuidelineItem[] = [
  { id: 1, title: "归责原则 · 第3项", summary: "法律未明确规定无过错责任或者过错推定责任的，适用一般过错责任；结合应用场景、技术透明度和必要措施判断过错。" },
  { id: 2, title: "AI换脸/仿声 · 第4项", summary: "除法律另有规定外，未经同意生成并使用、公开可识别自然人的形象或合成人声，依法审查肖像权、声音权益等人格权益。" },
  { id: 3, title: "大数据杀熟 · 第10项", summary: "结合消费者知情权、选择权、公平交易权及差别待遇理由，认定算法不合理差别待遇的责任。" },
  { id: 4, title: "AI生成与著作权 · 第12项", summary: "结合训练数据来源、各方参与、必要措施与获利情况分别判断开发者、提供者、使用者责任；审查实质相似及抗辩理由。" },
  { id: 5, title: "AI产品责任 · 第9项", summary: "依法认定以实物为载体的人工智能产品，审查缺陷、用途、升级情况和风险警示，再适用相应产品责任规则。" },
  { id: 6, title: "自动驾驶 · 第11项", summary: "依民法典和道路交通安全法审查责任；车辆缺陷与驾驶人过错共同致损时，分别核实生产销售者和驾驶人的责任。" },
  { id: 7, title: "刑事政策 · 第20项", summary: "利用AI实施诈骗、诽谤、侵犯个人信息等行为构成犯罪的，依法追究刑事责任。" },
  { id: 8, title: "个人信息 · 第6项", summary: "训练使用合法公开的个人信息须处于合理范围，并考虑明确拒绝、重大权益影响、必要性、敏感程度及合理预期。" },
];

interface DetectionLink {
  detection: string;
  provisions: string[];
}

const DETECTION_LINKS: DetectionLink[] = [
  {
    detection: "AI合成视觉信号",
    provisions: [
      "《民法典》第1019条（肖像权保护）",
      "法发〔2026〕10号 第4项（AI换脸/仿声）",
      "《个人信息保护法》第28条（生物识别信息）",
    ],
  },
  {
    detection: "深度伪造人脸",
    provisions: [
      "《互联网信息服务深度合成管理规定》第16—17条（标识义务）",
      "法发〔2026〕10号 第4项（AI换脸/仿声）",
      "《刑法》第287条之一（非法利用信息网络罪）",
    ],
  },
  {
    detection: "AI生成文本/语音",
    provisions: [
      "《生成式人工智能服务管理暂行办法》第4条（内容合规）",
      "《民法典》第1023条（声音权益保护）",
      "法发〔2026〕10号 第12项（知识产权责任）",
    ],
  },
  {
    detection: "算法推荐差异化定价",
    provisions: [
      "法发〔2026〕10号 第10项（消费者权益）",
      "《个人信息保护法》第24条（自动化决策公平性）",
    ],
  },
];

const DOC_TYPE_COLORS: Record<DocType, { bg: string; fg: string }> = {
  "司法指导文件": { bg: "#dbeafe", fg: "#1e40af" },
  "部门规章": { bg: "#fef3c7", fg: "#92400e" },
  "法律": { bg: "#dcfce7", fg: "#166534" },
};

/* ── Component ───────────────────────────────────────────────────── */

export function LegalKnowledgeBase() {
  const [query, setQuery] = useState("");
  const [docTypeFilter, setDocTypeFilter] = useState<DocType | "全部">("全部");
  const [expandedProvision, setExpandedProvision] = useState<string | null>(null);
  const [expandedGuideline, setExpandedGuideline] = useState<number | null>(null);

  const filteredDocs = JUDICIAL_DOCS.filter((doc) => {
    const matchesType = docTypeFilter === "全部" || doc.type === docTypeFilter;
    const matchesQuery = !query || `${doc.title} ${doc.source} ${doc.docNumber || ""} ${doc.highlights.join(" ")}`.toLowerCase().includes(query.toLowerCase());
    return matchesType && matchesQuery;
  });

  return (
    <div className="kb-container">
      <header className="kb-header">
        <div>
          <h1><Scale size={26} />法律知识库</h1>

        </div>
      </header>

      <div className="kb-filterbar">
        <label className="kb-search">
          <Search size={16} />
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="搜索文件名称、来源、关键内容..." aria-label="搜索法律知识库" />
        </label>
        <div className="kb-filter-tags">
          <Filter size={14} />
          {(["全部", "司法指导文件", "部门规章", "法律"] as const).map((type) => (
            <button key={type} className="kb-tag" aria-pressed={docTypeFilter === type} onClick={() => setDocTypeFilter(type)}>{type}</button>
          ))}
        </div>
      </div>

      {/* A. Latest Judicial Documents */}
      <section className="kb-section">
        <header>
          <h2><Gavel size={18} />最新司法文件</h2>
          <span>{filteredDocs.length} / {JUDICIAL_DOCS.length}</span>
        </header>
        <div className="kb-doc-grid">
          {filteredDocs.map((doc) => (
            <article key={doc.id} className="kb-doc-card">
              <div className="kb-doc-card-head">
                <span className="kb-type-badge" style={{ background: DOC_TYPE_COLORS[doc.type].bg, color: DOC_TYPE_COLORS[doc.type].fg }}><Tag size={10} />{doc.type}</span>
                {doc.docNumber && <span className="kb-doc-number">{doc.docNumber}</span>}
              </div>
              <h3><a href={doc.sourceUrl} target="_blank" rel="noreferrer">{doc.title}<ExternalLink size={12} className="ml-1 inline" /></a></h3>
              <dl className="kb-doc-meta">
                <div><dt>发布日期</dt><dd>{doc.publishDate}</dd></div>
                {doc.effectiveDate && <div><dt>施行日期</dt><dd>{doc.effectiveDate}</dd></div>}
                <div><dt>来源</dt><dd>{doc.source}</dd></div>
              </dl>
              <div className="kb-doc-highlights">
                <span className="kb-label">核心要点</span>
                <ul>
                  {doc.highlights.map((h, i) => <li key={i}>{h}</li>)}
                </ul>
              </div>
            </article>
          ))}
          {!filteredDocs.length && <div className="kb-empty">没有匹配的司法文件</div>}
        </div>
      </section>

      {/* B. AI Legal Provisions Quick Reference */}
      <section className="kb-section">
        <header>
          <h2><BookOpen size={18} />AI法律条文速查</h2>
          <span>{LEGAL_PROVISIONS.length} 部法律</span>
        </header>
        <div className="kb-provisions">
          {LEGAL_PROVISIONS.map((group) => (
            <div key={group.law} className="kb-provision-group">
              <button className="kb-provision-header" aria-expanded={expandedProvision === group.law} onClick={() => setExpandedProvision(expandedProvision === group.law ? null : group.law)}>
                <FileText size={16} />
                <span>{group.law}</span>
                <small>{group.provisions.length} 条</small>
                {expandedProvision === group.law ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
              </button>
              {expandedProvision === group.law && (
                <div className="kb-provision-list">
                  <a href={group.sourceUrl} target="_blank" rel="noreferrer" className="text-xs text-court">法律原文<ExternalLink size={12} className="ml-1 inline" /></a>
                  {group.provisions.map((p) => (
                    <div key={p.article} className="kb-provision-item">
                      <span className="kb-article-tag">{p.article}</span>
                      <span>{p.summary}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      </section>

      {/* C. Supreme Court AI Guidelines Highlights */}
      <section className="kb-section">
        <header>
          <h2><Shield size={18} />最高法AI审理意见要点</h2>
          <a href="https://www.court.gov.cn/zixun/xiangqing/511101.html" target="_blank" rel="noreferrer" className="text-xs text-court">法发〔2026〕10号 · 原文<ExternalLink size={12} className="ml-1 inline" /></a>
        </header>
        <div className="kb-guidelines-grid">
          {COURT_GUIDELINES.map((item) => (
            <button key={item.id} className="kb-guideline-card" aria-expanded={expandedGuideline === item.id} onClick={() => setExpandedGuideline(expandedGuideline === item.id ? null : item.id)}>
              <span className="kb-guideline-num">{String(item.id).padStart(2, "0")}</span>
              <div>
                <h4>{item.title}</h4>
                {expandedGuideline === item.id && <p>{item.summary}</p>}
              </div>
              {expandedGuideline === item.id ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            </button>
          ))}
        </div>
      </section>

      {/* D. Detection Result Linking */}
      <section className="kb-section">
        <header>
          <h2><Link2 size={18} />检测结果关联</h2>
          <span>检测信号 → 法律条文对应</span>
        </header>

        <div className="kb-links-grid">
          {DETECTION_LINKS.filter((link) => !query || `${link.detection} ${link.provisions.join(" ")}`.toLowerCase().includes(query.toLowerCase())).map((link) => (
            <div key={link.detection} className="kb-link-card">
              <div className="kb-link-signal">
                <ExternalLink size={14} />
                <strong>{link.detection}</strong>
              </div>
              <div className="kb-link-provisions">
                {link.provisions.map((prov, i) => (
                  <div key={i} className="kb-link-provision-item">
                    <ChevronRight size={10} />
                    <span>{prov}</span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </section>


    </div>
  );
}
