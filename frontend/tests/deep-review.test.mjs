// 深度复核：三种检查的结果怎么写成证据卡，结论怎么定，和手机不一样时怎么说。
import assert from "node:assert/strict";
import test from "node:test";
import { originFinding, pictureFinding, voiceFinding } from "../lib/review-cards.ts";
import { compare, conclude } from "../lib/review-rules.ts";

test("文件写明是 AI 的，以文件为准，模型说什么都不改", () => {
  assert.equal(conclude(["declared", "low", "low"]), "declared");
  assert.equal(conclude(["unsure", "declared"]), "declared");
});

test("有一项偏高就是有线索，每一项都偏低才说没看出，其余没法判断", () => {
  assert.equal(conclude(["high"]), "clues");
  assert.equal(conclude(["low", "high"]), "clues");
  assert.equal(conclude(["low", "low"]), "nothing");
  assert.equal(conclude(["low", "unsure"]), "unclear");
  assert.equal(conclude(["unsure"]), "unclear");
  assert.equal(conclude([]), "unclear");
});

test("两边不一样要把两个结论都说出来", () => {
  assert.deepEqual(compare("clues", "clues").agree, true);
  const { agree, text } = compare("clues", "nothing");
  assert.equal(agree, false);
  assert.match(text, /手机说「有 AI 线索」，工作台说「没看出 AI 痕迹」/);
});

/** 双模型复核的一条记录，形状和 /vision/forensics/runs 返回的一样。 */
function pictureRun(band, kind, frames) {
  const median = (name) => frames.map(({ model_scores }) => model_scores[name]).sort()[Math.floor(frames.length / 2)];
  const opposed = frames.filter(({ model_scores: { general, community } }) => Math.max(general, community) >= 0.8 && Math.min(general, community) <= 0.2);
  return {
    id: "run-1", kind, state: "complete", result_sha256: "ff00", frames,
    model: { components: [{ id: "general", name: "甲", revision: "0123456789" }, { id: "community", name: "乙", revision: "abcdef0123" }] },
    cross_check: { band, samples: frames.length, agreement_samples: band === "uncertain" ? 0 : frames.length, opposed_samples: opposed.length, models: { general: { median: median("general") }, community: { median: median("community") } } },
  };
}
const frame = (time, general, community) => ({ time, model_scores: { general, community } });

test("画面：两个模型对得上才算高或低，对不上写明有几帧相反", () => {
  const high = pictureFinding(pictureRun("high", "video", [frame(0, 0.99, 0.95), frame(65.5, 0.98, 0.91)]));
  assert.equal(high.reading, "high");
  assert.deepEqual(high.engine, ["甲（01234567）", "乙（abcdef01）"]);
  assert.deepEqual(high.card.details.slice(1), ["1:05.5 这一帧，SigLIP 0.98 分，Community 0.91 分", "工作台检测记录 run-1", "结果指纹 ff00"]);
  const split = pictureFinding(pictureRun("uncertain", "video", [frame(0, 0.99, 0.01), frame(1, 0.9, 0.5)]));
  assert.equal(split.reading, "unsure");
  assert.match(split.card.observation, /有 1 帧说法相反/);
  assert.match(split.card.support, /支持不了任何一边/);
  const vague = pictureFinding(pictureRun("uncertain", "video", [frame(0, 0.1, 0.5)]));
  assert.match(vague.card.observation, /有 1 帧说不准/);
});

test("图片不提抽帧和时间", () => {
  const { reading, card } = pictureFinding(pictureRun("low", "image", [frame(0, 0.02, 0.01)]));
  assert.equal(reading, "low");
  assert.doesNotMatch(JSON.stringify(card), /帧|0:00/);
  assert.match(card.support, /不等于是真的/);
});

const voiceRun = (summary, segments) => ({ id: "run-2", state: "complete", result_sha256: "00ff", model: { name: "丙", revision: "9876543210" }, summary, segments });

test("声音：分数再高也不参与结论，跳过的写明原因", () => {
  const quiet = voiceFinding(voiceRun(
    { band: "insufficient", median: null, high: 0, low: 0, uncertain: 0, coverage: 0.25 },
    [{ start: 0, end: 4, score: null, excluded_reason: "可识别语音不足" }],
  ));
  assert.equal(quiet.reading, null);
  assert.match(quiet.card.observation, /只有 25% 的时间能打分/);
  assert.equal(quiet.card.details[0], "0:00 到 0:04，没有打分，可识别语音不足");
  const synthetic = voiceFinding(voiceRun(
    { band: "high", median: 0.93, high: 1, low: 0, uncertain: 0, coverage: 1 },
    [{ start: 0, end: 4, score: 0.93, excluded_reason: "" }],
  ));
  assert.equal(synthetic.reading, null);
  assert.match(synthetic.card.limit, /真人录音/);
});

const signal = (changes) => ({ source: "xmp", kind: "declaration", field: "XMP.DigitalSourceType", description: "trainedAlgorithmicMedia", validation: "unknown", ingredient: false, ...changes });
const origin = (...signals) => originFinding({ engine: "来源分析", signals });

test("文件标识：写明的才算数，签名坏了的、只是素材的、猜的都不算", () => {
  const written = origin(signal());
  assert.deepEqual([written.reading, written.card.basis], ["declared", "mark"]);
  assert.match(written.card.observation, /写在国际通用的 AI 来源标注里/);
  assert.match(written.card.details[0], /XMP\.DigitalSourceType/); // 字段名留在细节里，懂的人能去文件里找
  const label = ["Label", "ContentProducer"].map((name) => signal({ field: `XMP.TC260.AIGC.${name}` }));
  assert.match(origin(...label).card.observation, /^文件里写明是 AI 生成，写在国家标准规定的 AI 标识里。$/);
  const signed = origin(signal({ source: "c2pa", field: null, validation: "trusted" })).card;
  assert.deepEqual([signed.basis, signed.observation], ["credential", "文件里写明是 AI 生成，写在签名凭证里。"]);

  assert.equal(origin().reading, null);
  assert.match(origin().card.limit, /不等于不是 AI 做的/);
  const broken = origin(signal({ source: "c2pa", validation: "invalid" }));
  assert.equal(broken.reading, null);
  assert.match(broken.card.observation, /签名凭证验证不通过/);
  assert.equal(origin(signal({ ingredient: true })).reading, null);
  const guessed = origin(signal({ source: "watermark", kind: "heuristic", field: null }));
  assert.equal(guessed.reading, null);
  assert.match(guessed.card.observation, /1 处只是推测的痕迹/);
});
