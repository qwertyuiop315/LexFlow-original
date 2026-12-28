#!/usr/bin/env node
/**
 * 合成聊天截图，并写出标准答案，用来测文字识别和版面还原。
 *
 * 用法：node evaluation/screens/render.mjs --out 输出目录 [--count 120] [--seed 2027] [--private 1] [--script 剧本.json] [--fonts node_modules 所在目录]
 * 不给剧本就按种子随机生成；给了剧本就照着画，流程测试和演示用的截图都是这样来的。
 * 加上 --private 1，会在消息里混入编造的号码和地址，并在标准答案里标出来，用来测打码。
 * 依赖：playwright、@fontsource/noto-sans-sc（缺少时退回系统字体）。
 * 界面样式只模仿常见布局和配色，不含任何应用的图标或素材。
 */
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const options = Object.fromEntries(
  process.argv.slice(2).reduce((pairs, value, index, all) => {
    if (value.startsWith("--")) pairs.push([value.slice(2), all[index + 1]]);
    return pairs;
  }, []),
);
const out = resolve(options.out ?? "screens-out");
const count = Number(options.count ?? 120);
const fontRoot = resolve(options.fonts ?? ".");
const { chromium } = createRequire(join(fontRoot, "package.json"))("playwright");

// 固定种子，保证每次生成的截图一样。
let state = Number(options.seed ?? 2027) >>> 0;
const random = () => {
  state = (state + 0x6d2b79f5) >>> 0;
  let t = state;
  t = Math.imul(t ^ (t >>> 15), t | 1);
  t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};
const pick = (list) => list[Math.floor(random() * list.length)];
const between = (low, high) => low + Math.floor(random() * (high - low + 1));
const chance = (probability) => random() < probability;

const corpus = readFileSync(join(here, "corpus.txt"), "utf8").trim().split("\n");
const SKINS = {
  green: { page: "#ededed", other: "#ffffff", me: "#95ec69", meText: "#111", header: "#ededed", footer: "#f7f7f7", radius: 5, avatar: "square" },
  "green-dark": { page: "#111111", other: "#2c2c2c", otherText: "#d5d5d5", me: "#3eb575", meText: "#06120b", header: "#1f1f1f", footer: "#1f1f1f", muted: "#7a7a7a", headerText: "#ddd", radius: 5, avatar: "square" },
  blue: { page: "#f1f2f6", other: "#ffffff", me: "#0099ff", meText: "#ffffff", header: "#f1f2f6", footer: "#ffffff", radius: 12, avatar: "round" },
  office: { page: "#f4f6f9", other: "#ffffff", me: "#cce3ff", meText: "#171a1d", header: "#ffffff", footer: "#ffffff", radius: 8, avatar: "round" },
  message: { page: "#ffffff", other: "#ececef", me: "#2f7cf6", meText: "#ffffff", header: "#ffffff", footer: "#ffffff", radius: 18, avatar: "none" },
  shop: { page: "#f2f2f2", other: "#ffffff", me: "#ffe14d", meText: "#1a1a1a", header: "#ffffff", footer: "#ffffff", radius: 10, avatar: "round" },
};
const NAMES = ["房东李姐", "周老师", "小林", "阿哲", "店铺客服", "王经理", "健身顾问", "陈先生", "二手卖家", "人事小赵"];
const GROUPS = ["家教对接群", "合租三人组", "项目结算群", "社团活动群"];

const amount = () => {
  const value = pick([between(20, 999), between(1000, 9999), between(10000, 60000)]);
  return pick([`${value}元`, `¥${value}.00`, `${value.toLocaleString("en-US")}元`, `${value}块`, `${value}.50元`]);
};
const clock = () => `${between(0, 23)}:${String(between(0, 59)).padStart(2, "0")}`;
const sentence = () => {
  let text = pick(corpus);
  const roll = random();
  if (roll < 0.18) text = `${text.slice(0, between(4, 18))}${amount()}`;
  else if (roll < 0.3) text = `${between(1, 12)}月${between(1, 28)}日${pick(["前", "之前", ""])}${text.slice(0, between(4, 24))}`;
  else if (roll < 0.36) text = `${text.slice(0, between(4, 12))}编号${between(100000, 999999)}${between(100000, 999999)}`;
  else if (roll < 0.52) text = text.slice(0, between(2, 6));
  return text.replace(/[，、；]$/, "");
};

// 号码都是编的：手机号和座机中段固定为 0，身份证用不存在的地区码，卡号中段补零，邮箱用保留域名。
const digits = (length) => Array.from({ length }, () => between(0, 9)).join("");
const idCard = () => {
  const body = `990101${between(1960, 2006)}${String(between(1, 12)).padStart(2, "0")}${String(between(1, 28)).padStart(2, "0")}${digits(3)}`;
  const sum = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2].reduce((total, weight, i) => total + weight * Number(body[i]), 0);
  return body + "10X98765432"[sum % 11];
};
const bankCard = () => {
  const body = `6222020000${digits(8)}`;
  const sum = [...body].reverse().reduce((total, digit, i) => total + (i % 2 ? Number(digit) : [0, 2, 4, 6, 8, 1, 3, 5, 7, 9][digit]), 0);
  return body + ((10 - (sum % 10)) % 10);
};
const SECRETS = {
  手机号: () => {
    const [head, tail] = [pick(["130", "135", "138", "150", "159", "177", "186", "199"]), digits(4)];
    return pick([`${head}0000${tail}`, `${head} 0000 ${tail}`, `${head}-0000-${tail}`]);
  },
  固定电话: () => `${pick(["010", "0755", "0571"])}-6000${digits(4)}`,
  身份证号: idCard,
  银行卡: () => (chance(0.5) ? bankCard() : bankCard().replace(/(\d{4})(?=\d)/g, "$1 ")),
  邮箱: () => `${pick(["lin", "zhou", "demo", "home"])}${pick([".", "_", ""])}${digits(3)}@example.com`,
  微信号: () => `${pick(["lin", "zhou", "demo", "home"])}_${digits(5)}`,
  地址: () =>
    `${pick(["东湖区", "南山区", "江北区", ""])}${pick(["和平路", "新华街", "学府路", "建设大道"])}${between(1, 300)}号${pick(["", "幸福小区"])}${between(1, 20)}栋${between(1, 4)}单元${between(1, 9)}0${between(1, 6)}室`,
};
const LEADS = {
  手机号: ["打我电话", "联系", "换号了，新号码"], 固定电话: ["前台电话", "打座机"], 身份证号: ["身份证", "证件号填"], 银行卡: ["打到卡上，卡号", "收款卡号"],
  邮箱: ["发到", "发票寄邮箱"], 微信号: ["微信号：", "加微信"], 地址: ["寄到", "我住"],
};
/** 在一条消息里混入一处不该给别人看的内容。 */
const withSecret = () => {
  const kind = pick(Object.keys(SECRETS));
  const value = SECRETS[kind]();
  return { text: `${pick(LEADS[kind])}${value}${pick(["", "，谢谢", "，别弄错了", "，晚上都在"])}`, secrets: [{ kind, value }] };
};

const separator = (day) =>
  pick([
    { text: clock(), kind: "today" },
    { text: `昨天 ${clock()}`, kind: "yesterday" },
    { text: `星期${pick([..."一二三四五六日"])} ${clock()}`, kind: "weekday" },
    { text: `${day.month}月${day.date}日 ${pick(["上午", "下午", "晚上"])}${between(1, 11)}:${String(between(0, 59)).padStart(2, "0")}`, kind: "date" },
    { text: `2026年${day.month}月${day.date}日 ${clock()}`, kind: "full" },
  ]);

function scenario(index) {
  const skinName = Object.keys(SKINS)[index % Object.keys(SKINS).length];
  const group = skinName !== "message" && chance(0.2);
  const long = chance(0.12);
  const members = [pick(NAMES), pick(NAMES), pick(NAMES)].filter((name, i, all) => all.indexOf(name) === i);
  const title = group ? pick(GROUPS) : members[0];
  const items = [];
  const total = long ? between(22, 34) : between(6, 13);
  const day = { month: between(9, 12), date: between(1, 28) };
  for (let i = 0; i < total; i += 1) {
    if (i === 0 || chance(0.16)) items.push({ type: "time", ...separator(day) });
    if (chance(0.03)) items.push({ type: "notice", text: pick(["对方撤回了一条消息", "你撤回了一条消息", "以上是打招呼的内容"]) });
    const speaker = chance(0.5) ? "me" : "other";
    const name = group && speaker === "other" ? pick(members) : null;
    const content = options.private && chance(0.4) ? withSecret() : { text: sentence() };
    items.push({ type: "message", speaker, name, ...content });
  }
  return {
    index, skinName, skin: SKINS[skinName], group, long, title, items,
    width: pick([360, 375, 384, 393, 412]),
    height: pick([780, 800, 840, 873]),
    scale: pick([2.625, 2.75, 3]),
    fontSize: pick([15, 16, 17, 17, 19]),
    weight: pick([400, 400, 500]),
    jpeg: chance(0.45) ? between(55, 92) : null,
    header: chance(0.85),
    footer: chance(0.85),
    scrolled: !long && chance(0.4),
  };
}

/** 剧本里没写的，用一部常见手机的样子补齐。 */
const staged = (scene) => ({
  skinName: "green", group: false, long: false, width: 393, height: 851, scale: 2.75, fontSize: 17, weight: 400,
  jpeg: null, header: true, footer: true, scrolled: false, ...scene, skin: SKINS[scene.skinName ?? "green"],
});

const escape = (text) => text.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]);

/** 合同、收据这类纸面材料。 */
const paper = (s) => `<!doctype html><meta charset="utf-8"><style>
    @import url("http://fonts.local/400.css"); @import url("http://fonts.local/500.css");
    *{box-sizing:border-box;margin:0}
    body{width:${s.width}px;min-height:${s.height}px;background:#d9d4ca;padding:34px 26px;font:400 14px/2 "Noto Sans SC","WenQuanYi Zen Hei",sans-serif;color:#1c1c1c}
    main{background:#fdfcf8;padding:34px 26px 60px;min-height:${s.height - 68}px;box-shadow:0 2px 14px #0003}
    h1{font-size:20px;font-weight:500;text-align:center;margin-bottom:18px} p{text-align:justify}
  </style><body><main><h1 data-i="0">${escape(s.title)}</h1>${s.items.map((item, i) => `<p data-i="${i}">${escape(item.text)}</p>`).join("")}</main>`;

function html(s) {
  if (s.paper) return paper(s);
  const { skin } = s;
  const muted = skin.muted ?? "#9a9a9a";
  const row = (item, i) => {
    if (item.type !== "message") return `<div class="centre" data-i="${i}">${escape(item.text)}</div>`;
    const avatar = skin.avatar === "none" ? "" : `<i class="avatar" style="background:hsl(${s.name ? (item.speaker === "me" ? 205 : 24) : (i * 67) % 360} 45% 62%)"></i>`;
    const name = item.name ? `<em>${escape(item.name)}</em>` : "";
    return `<div class="row ${item.speaker}">${avatar}<div class="column">${name}<p data-i="${i}">${escape(item.text)}</p></div></div>`;
  };
  return `<!doctype html><meta charset="utf-8"><style>
    ${["400", "500"].map((w) => (existsSync(join(fontRoot, "node_modules/@fontsource/noto-sans-sc", `${w}.css`)) ? `@import url("http://fonts.local/${w}.css");` : "")).join("")}
    *{box-sizing:border-box;margin:0}
    body{width:${s.width}px;${s.long ? "" : `height:${s.height}px;overflow:hidden;`}background:${skin.page};font:${s.weight} ${s.fontSize}px/1.42 "Noto Sans SC","WenQuanYi Zen Hei",sans-serif;color:#111;display:flex;flex-direction:column}
    .status{height:30px;flex:none;display:flex;justify-content:space-between;align-items:center;padding:0 18px;font-size:13px;background:${skin.header};color:${skin.headerText ?? "#111"}}
    header{height:46px;flex:none;display:flex;align-items:center;justify-content:center;font-weight:500;font-size:17px;background:${skin.header};color:${skin.headerText ?? "#111"}}
    main{flex:1;min-height:0;overflow:hidden;padding:10px 0;${s.scrolled ? "display:flex;flex-direction:column;justify-content:flex-end;" : ""}}
    .centre{flex:none;text-align:center;color:${muted};font-size:12px;margin:12px 0}
    .row{flex:none;display:flex;gap:10px;padding:0 12px;margin:12px 0;align-items:flex-start}
    .row.me{flex-direction:row-reverse}
    .avatar{width:40px;height:40px;flex:none;border-radius:${skin.avatar === "round" ? "50%" : "4px"}}
    .column{max-width:${skin.avatar === "none" ? 78 : 70}%}
    .me .column{display:flex;justify-content:flex-end}
    em{display:block;font-style:normal;font-size:12px;color:${muted};margin:0 0 3px 2px}
    p{display:inline-block;padding:9px 12px;border-radius:${skin.radius}px;background:${skin.other};color:${skin.otherText ?? "#111"};word-break:break-all;overflow-wrap:anywhere}
    .me p{background:${skin.me};color:${skin.meText}}
    footer{height:56px;flex:none;background:${skin.footer};display:flex;align-items:center;gap:10px;padding:0 12px}
    footer i{width:26px;height:26px;border-radius:50%;border:1.5px solid ${muted};flex:none}
    footer b{flex:1;height:38px;border-radius:6px;background:${s.skinName.endsWith("dark") ? "#2c2c2c" : s.skinName === "green" ? "#fff" : "#f2f3f5"};font-weight:400;font-size:14px;color:${muted};line-height:38px;padding-left:10px}
  </style><body>
  ${s.header ? `<div class="status"><span>${s.time ?? clock()}</span><span>5G  ${s.battery ?? between(12, 99)}%</span></div><header>${escape(s.title)}${s.group ? `(${between(3, 40)})` : ""}</header>` : ""}
  <main>${s.items.map(row).join("")}</main>
  ${s.footer ? `<footer><i></i><b>${chance(0.4) ? "发消息…" : ""}</b><i></i><i></i></footer>` : ""}`;
}

mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
const index = [];
const scenes = options.script ? JSON.parse(readFileSync(resolve(options.script), "utf8")).scenes.map(staged) : Array.from({ length: count }, (_, i) => scenario(i));
for (const [i, s] of scenes.entries()) {
  const page = await browser.newPage({ viewport: { width: s.width, height: s.height }, deviceScaleFactor: s.scale });
  await page.route("http://fonts.local/**", (route) => {
    const file = join(fontRoot, "node_modules/@fontsource/noto-sans-sc", new URL(route.request().url()).pathname);
    return existsSync(file) ? route.fulfill({ path: file }) : route.abort();
  });
  await page.setContent(html(s), { waitUntil: "networkidle" });
  await page.evaluate(() => document.fonts.ready);
  const boxes = await page.evaluate(() => {
    const area = document.querySelector("main").getBoundingClientRect();
    return [...document.querySelectorAll("[data-i]")].map((node) => {
      const box = node.getBoundingClientRect();
      const visible = Math.min(box.bottom, area.bottom) - Math.max(box.top, area.top);
      return { i: Number(node.dataset.i), box: [box.left, box.top, box.right, box.bottom], share: Math.max(0, visible) / box.height };
    });
  });
  const name = s.name ?? `screen-${String(i).padStart(3, "0")}`;
  const file = `${name}.${s.jpeg ? "jpg" : "png"}`;
  await page.screenshot({ path: join(out, file), fullPage: s.long, ...(s.jpeg ? { type: "jpeg", quality: s.jpeg } : {}) });
  await page.close();
  const items = boxes
    .filter((entry) => entry.share > 0)
    .map(({ i: at, box, share }) => ({ ...s.items[at], box: box.map((value) => Math.round(value * s.scale)), complete: share > 0.999 }));
  const truth = { image: file, skin: s.skinName, group: s.group, long: s.long, title: s.header ? s.title : null, jpeg: s.jpeg, items };
  writeFileSync(join(out, `${name}.json`), `${JSON.stringify(truth, null, 1)}\n`);
  index.push(name);
}
await browser.close();
console.log(`${index.length} 张，写入 ${out}`);
