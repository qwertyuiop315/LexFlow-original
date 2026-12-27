// 材料怎么显示、意见怎么改、怎么转成案件。
import assert from "node:assert/strict";
import test from "node:test";
import { DEPOSIT_CASE } from "../e2e/deposit-case.ts";
import { aliasChanges, aliases, caseForm, readPacket, splitAliases } from "../lib/handoff-packet.ts";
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
  assert.equal(marked("押金 2800 元，12月4日退", "押金 3000 元，12月4日前退"), "押金 [-2800-][+3000+] 元，12月4日[+前+]退");
  assert.equal(marked("【自然人_001】您好", "【自然人_002】您好"), "[-【自然人_001】-][+【自然人_002】+]您好");
  assert.equal(marked("一样", "一样"), "一样");
});

test("差别拼起来还是原来的两份稿子", () => {
  const before = "您看哪天方便转给我？转好了跟我说一声就行，谢谢！😀";
  const after = "请在 12 月 10 日前转给我，转好了跟我说一声。😀";
  const pieces = textDiff(before, after);
  const without = (kind) => pieces.filter((piece) => piece.kind !== kind).map(({ text }) => text).join("");
  assert.equal(without("new"), before);
  assert.equal(without("gone"), after);
});

test("比工作台新的材料格式不硬拆", () => {
  assert.throws(() => readPacket('{"schema_version":2}'));
});

test("转成案件：经过写成一篇，材料和稿子各存一份，内容相同的只存一份", () => {
  const twin = { ...DEPOSIT_CASE.evidence[0], id: "e-9", title: "合同/备份" };
  const form = caseForm({ ...DEPOSIT_CASE, evidence: [...DEPOSIT_CASE.evidence, twin] });
  assert.equal(form.get("title"), "退租押金");
  assert.equal(form.get("case_type"), "合同纠纷");
  assert.equal(form.get("claims"), "要回 2800 元");
  assert.match(form.get("fact_text"), /- 2026-12-06 求助人：通过微信 发出《提醒消息》\n/);
  assert.match(form.get("fact_text"), /- 你催过，对方怎么回的：没有材料，可以补催押金的聊天\n/);
  assert.deepEqual(form.getAll("files").map(({ name }) => name), ["材料-合同 备份.txt", "材料-转给【自然人_001】的押金.txt", "稿子-提醒消息.txt"]);
});
