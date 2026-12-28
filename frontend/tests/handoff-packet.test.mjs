// 材料怎么显示、意见怎么改、怎么转成案件。
import assert from "node:assert/strict";
import test from "node:test";
import { LIKENESS_CASE } from "../e2e/likeness-case.ts";
import { caseForm, casePath, caseType } from "../lib/handoff-case.ts";
import { aliasChanges, aliases, readPacket, splitAliases } from "../lib/handoff-packet.ts";
import { textDiff } from "../lib/text-diff.ts";

test("代号能从文字里挑出来，拼回去一个字不差", () => {
  const text = "【自然人_001】和【公司_012】，不是【提醒】";
  assert.deepEqual(splitAliases(text), ["", "【自然人_001】", "和", "【公司_012】", "，不是【提醒】"]);
  assert.equal(splitAliases(text).join(""), text);
});

test("改稿时少了代号、写错了代号都要提醒", () => {
  const known = aliases("【自然人_001】【公司_001】");
  const before = "【自然人_001】您好，【公司_001】说";
  assert.deepEqual(aliasChanges(before, before, known), { lost: [], unknown: [] });
  assert.deepEqual(aliasChanges(before, "【自然人_010】您好，【公司_001】说", known), { lost: ["【自然人_001】"], unknown: ["【自然人_010】"] });
});

/** 把差别写成一行：[-删掉-][+新写+]。 */
function marked(before, after) {
  return textDiff(before, after).map(({ kind, text }) => ({ same: text, gone: `[-${text}-]`, new: `[+${text}+]` })[kind]).join("");
}

test("改了哪里标哪里，金额和代号不拆开", () => {
  assert.equal(marked("赔 2800 元，12月4日下架", "赔 3000 元，12月4日前下架"), "赔 [-2800-][+3000+] 元，12月4日[+前+]下架");
  assert.equal(marked("【自然人_001】您好", "【自然人_002】您好"), "[-【自然人_001】-][+【自然人_002】+]您好");
  assert.equal(marked("一样", "一样"), "一样");
});

test("差别拼起来还是原来的两份稿子", () => {
  const before = "您看哪天方便下架？弄好了跟我说一声就行，谢谢！😀";
  const after = "请在 12 月 10 日前下架，弄好了跟我说一声。😀";
  const pieces = textDiff(before, after);
  const without = (kind) => pieces.filter((piece) => piece.kind !== kind).map(({ text }) => text).join("");
  assert.equal(without("new"), before);
  assert.equal(without("gone"), after);
});

test("手机没带的字段当成空的，版本对不上、不认识的结论不硬拆", () => {
  const least = { schema_version: 2, title: "看看真假", playbook_title: "只想弄清真假", materials: [{ id: "m-1", title: "截图", arrival: "screenshot" }], ask: "是真的吗？" };
  const packet = readPacket(JSON.stringify(least));
  assert.deepEqual([packet.facts, packet.timeline, packet.elements, packet.drafts, packet.questions], [[], [], [], [], []]);
  assert.throws(() => readPacket(JSON.stringify({ ...least, schema_version: 1 })));
  assert.throws(() => readPacket(JSON.stringify({ ...least, schema_version: 3 })));
  const inspection = { ...LIKENESS_CASE.materials[0].inspection, verdict: "certainly-real" };
  assert.throws(() => readPacket(JSON.stringify({ ...least, materials: [{ ...least.materials[0], inspection }] })));
});

test("转成案件：两边的结论都写进去，材料和稿子各存一份，内容相同的只存一份", () => {
  const [video, comments] = LIKENESS_CASE.materials;
  const twin = { ...comments, id: "m-9", title: "评论/备份" };
  const review = { material: video.id, sha256: "ab", verdict: "unclear", cards: [], engine: [], note: "两个模型说法相反" };
  const form = caseForm({ ...LIKENESS_CASE, materials: [video, comments, twin] }, [review]);
  assert.equal(form.get("title"), "有人用我的脸带货");
  const facts = form.get("fact_text");
  assert.match(facts, /- 你同意过吗：没有同意过/);
  assert.match(facts, /- 带货视频（视频，从别的应用分享来的）；手机初查：有 AI 线索；工作台复核：没法判断，两个模型说法相反\n/);
  assert.match(facts, /- 2026-12-26 求助人：在评论区说明不是本人/);
  assert.match(facts, /- 你没有同意过：没有材料，可以补和对方的聊天记录\n/);
  assert.deepEqual(form.getAll("files").map(({ name }) => name), ["材料-评论 备份.txt", "稿子-给平台的通知.txt"]);
});

test("脸和声音被用了，直接落到内容核验任务；别的是普通案件", () => {
  const type = (playbook, ...media) => caseType({ ...LIKENESS_CASE, playbook, materials: media.map((one) => ({ media: one })) });
  assert.equal(type("likeness", "audio", "video"), "AI换脸肖像核验");
  assert.equal(type("impostor", "audio"), "AI声音权益核验");
  assert.equal(type("work", "video"), "视频二创版权核验");
  assert.equal(type("work", "text"), "其他");
  assert.equal(type(undefined, "image"), "其他");
  assert.equal(casePath(7, "AI声音权益核验"), "/content-matters/7");
  assert.equal(casePath(7, "其他"), "/cases/7");
});
