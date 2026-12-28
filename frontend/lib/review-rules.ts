import { VERDICT, type Verdict } from "./inspection.ts";

/** 工作台一项检查的读数：文件写明是 AI、模型都给高分、都给低分、说不准。 */
export type Reading = "declared" | "high" | "low" | "unsure";

/**
 * 按固定的规则定复核结论，不算总分，也不取平均。
 *
 * 文件写明是 AI 的，以文件为准；有一项偏高，就是有线索；每一项都偏低，才说没看出；其余都没法判断。
 * 「有拍摄凭证」工作台给不出来，要复核人看过凭证自己选。
 */
export function conclude(readings: Reading[]): Verdict {
  if (readings.includes("declared")) return "declared";
  if (readings.includes("high")) return "clues";
  return readings.length > 0 && readings.every((reading) => reading === "low") ? "nothing" : "unclear";
}

/** 手机初查和工作台复核放在一起看。不一样就明说，两边都留着。 */
export function compare(phone: Verdict, desk: Verdict) {
  const agree = phone === desk;
  return {
    agree,
    text: agree
      ? `两边一样，都是「${VERDICT[desk].label}」。`
      : `两边不一样：手机说「${VERDICT[phone].label}」，工作台说「${VERDICT[desk].label}」。两边的依据都留着，没有折中。请逐张看证据卡再定。`,
  };
}
