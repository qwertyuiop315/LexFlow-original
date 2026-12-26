"use client";

import { useState, type ReactNode } from "react";
import { ArrowRight, ArrowUpRight, Search, X } from "lucide-react";
import { ReadingDesk, type DeskItem } from "@/components/ReadingDesk";
import { Nil, Title } from "@/components/ui/Display";
import { Seg } from "@/components/ui/Slide";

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

const OPINION = JUDICIAL_DOCS[0];

/* ── 条目 ─────────────────────────────────────────────────────────── */

type Entry = DeskItem & { group: DocType | "审理要点" | "检测关联"; text: string };

const GROUPS = ["司法指导文件", "部门规章", "法律", "审理要点", "检测关联"] as const;

const ENTRIES: Entry[] = [
  ...JUDICIAL_DOCS.map((doc) => ({ id: doc.id, group: doc.type, title: doc.title, sub: doc.docNumber || doc.publishDate, mark: "文", text: `${doc.source} ${doc.highlights.join(" ")}` })),
  ...LEGAL_PROVISIONS.map((item) => ({ id: item.law, group: "法律" as const, title: item.law, mark: String(item.provisions.length), text: item.provisions.map((line) => `${line.article} ${line.summary}`).join(" ") })),
  ...COURT_GUIDELINES.map((item) => { const [title, article] = item.title.split(" · "); return { id: `g${item.id}`, group: "审理要点" as const, title, sub: article, mark: String(item.id), text: item.summary }; }),
  ...DETECTION_LINKS.map((item) => ({ id: item.detection, group: "检测关联" as const, title: item.detection, mark: String(item.provisions.length), text: item.provisions.join(" ") })),
];

/** 检测关联里写的依据，对应到库里的哪一条。 */
function resolve(provision: string) {
  if (provision.startsWith(OPINION.docNumber!)) {
    const article = provision.match(/第\d+项/)?.[0];
    return ENTRIES.find((item) => item.group === "审理要点" && item.sub === article)?.id || OPINION.id;
  }
  const name = provision.match(/《(.+?)》/)?.[1];
  return ENTRIES.find((item) => name && (item.title === name || item.title.startsWith(`《${name}》`)))?.id;
}

/** 依据对应的条文内容；库里没有收录这一条时返回空。 */
function excerpt(provision: string) {
  const id = resolve(provision), article = provision.match(/第[\d—]+条(之一)?/)?.[0];
  return COURT_GUIDELINES.find((item) => `g${item.id}` === id)?.summary
    || LEGAL_PROVISIONS.find((item) => item.law === id)?.provisions.find((item) => item.article === article)?.summary || "";
}

function Source({ href, children }: { href: string; children: ReactNode }) {
  return <a className="button-secondary" href={href} target="_blank" rel="noreferrer">{children}<ArrowUpRight /></a>;
}

function Sheet({ entry, open }: { entry: Entry; open: (id: string) => void }) {
  const doc = JUDICIAL_DOCS.find((item) => item.id === entry.id);
  const law = LEGAL_PROVISIONS.find((item) => item.law === entry.id);
  const guideline = COURT_GUIDELINES.find((item) => `g${item.id}` === entry.id);
  const link = DETECTION_LINKS.find((item) => item.detection === entry.id);
  const signals = DETECTION_LINKS.filter((item) => item.provisions.some((line) => resolve(line) === entry.id || (doc === OPINION && line.startsWith(OPINION.docNumber!))));
  return <>
    <header className="desk-head"><h2 className="desk-title">{entry.title}</h2><span className="chip ok">{entry.group}</span></header>
    <p className="desk-meta">
      {doc && <><span>{doc.source}</span>{doc.docNumber && <span>{doc.docNumber}</span>}<span>{doc.publishDate}发布</span>{doc.effectiveDate && <span>{doc.effectiveDate}施行</span>}</>}
      {law && <span>{law.provisions.length} 条常用条文</span>}
      {guideline && <span>{OPINION.docNumber} {entry.sub}</span>}
      {link && <span>{link.provisions.length} 项依据</span>}
    </p>
    <div className={`desk-body ${signals.length ? "" : "wide"}`}>
      <div className="desk-text">
        {doc && <ol className="kb-points">{doc.highlights.map((item, index) => <li key={item}><b>{index + 1}</b><p>{item}</p></li>)}</ol>}
        {doc === OPINION && <section><h3>审理要点</h3><div className="kb-links">{ENTRIES.filter((item) => item.group === "审理要点").map((item) => <button key={item.id} type="button" onClick={() => open(item.id)}><strong>{item.title}</strong><small>{item.sub}</small><ArrowRight /></button>)}</div></section>}
        {law && <dl className="kb-articles">{law.provisions.map((item) => <div key={item.article}><dt>{item.article}</dt><dd>{item.summary}</dd></div>)}</dl>}
        {guideline && <p className="desk-lead">{guideline.summary}</p>}
        {link && <div className="kb-basis">{link.provisions.map((line, index) => {
          const target = resolve(line), [, name, detail] = line.match(/^(.+?)（(.+)）$/) || ["", line, ""];
          return <button key={line} type="button" disabled={!target} onClick={() => target && open(target)}><b>{index + 1}</b><span><strong>{name}</strong><em>{detail}</em>{excerpt(line) && <span>{excerpt(line)}</span>}</span><ArrowRight /></button>;
        })}</div>}
        {!link && <p><Source href={doc?.sourceUrl || law?.sourceUrl || OPINION.sourceUrl}>{law ? "法律原文" : "官方原文"}</Source></p>}
      </div>
      {signals.length > 0 && <aside className="note"><h3>检测结果会用到它</h3><div className="kb-signals">{signals.map((item) => <button key={item.detection} type="button" onClick={() => open(item.detection)}>{item.detection}<ArrowRight /></button>)}</div></aside>}
    </div>
  </>;
}

/* ── 页面 ─────────────────────────────────────────────────────────── */

export function LegalKnowledgeBase() {
  const [query, setQuery] = useState("");
  const [group, setGroup] = useState<Entry["group"] | "全部">("全部");
  const [selected, setSelected] = useState(ENTRIES[0].id);

  const words = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
  const found = ENTRIES.filter((item) => (group === "全部" || item.group === group)
    && words.every((word) => `${item.title} ${item.sub || ""} ${item.group} ${item.text}`.toLowerCase().includes(word)));
  const current = found.find((item) => item.id === selected) || found[0];

  function open(id: string) {
    // 从正文里跳到别的条目时，清单要能看见它
    if (!found.some((item) => item.id === id)) { setQuery(""); setGroup("全部"); }
    setSelected(id);
  }

  return <div>
    <header className="page-heading">
      <Title>法律知识库</Title>
      <div className="acts">
        <label className="find kb-search"><Search /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="文件、条文、关键词" aria-label="搜索法律知识库" />
          {query && <button type="button" className="icon-button" aria-label="清空搜索" onClick={() => setQuery("")}><X /></button>}</label>
        <Seg label="资料类型" value={group} onChange={setGroup} options={(["全部", ...GROUPS] as const).map((value) => ({ value, label: value }))} />
      </div>
    </header>
    <ReadingDesk block="block-ok" count={found.length} unit="条资料" label="资料清单" selected={current?.id || ""} onSelect={setSelected}
      groups={GROUPS.map((label) => ({ label: group === "全部" ? label : undefined, items: found.filter((item) => item.group === label) }))}>
      {current ? <Sheet entry={current} open={open} /> : <Nil title="没有匹配的资料"><button type="button" className="button-secondary" onClick={() => { setQuery(""); setGroup("全部"); }}>清除筛选</button></Nil>}
    </ReadingDesk>
  </div>;
}
