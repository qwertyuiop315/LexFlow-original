import type { CasePacket } from "../lib/handoff-packet";

/** 手机交来的一件事：有人用 AI 换脸做带货视频。内容都是编的，真名已经换成代号。 */
export const LIKENESS_CASE: CasePacket = {
  schema_version: 2,
  title: "有人用我的脸带货",
  playbook: "likeness",
  playbook_title: "我的脸或声音被 AI 用了",
  facts: [
    { label: "在哪里看到的", value: "短视频平台上的账号【自然人_001】" },
    { label: "你同意过吗", value: "没有同意过，也没有拍过这条视频" },
  ],
  materials: [
    {
      id: "9b1f7c52-3a5e-4c0d-8f21-6f0a2f6f7d10", title: "带货视频", media: "video", arrival: "shared",
      inspection: {
        media: "video", arrival: "shared", verdict: "clues", at: "2026-12-27T09:30:00Z", engine: ["端侧画面模型"],
        cards: [
          {
            id: "model-picture", basis: "model",
            observation: "从视频里等间隔取了 6 帧，看画面的模型给的分数，中位数是 0.91 分，5 帧在 0.8 分以上。",
            support: "画面里有和训练样本中 AI 图相似的痕迹，可以作为进一步核实的理由。",
            limit: "这是模型给的分数，不是概率。不能单独说明是 AI 做的，更不能说明是谁做的。",
            details: ["0:00 这一帧 0.95 分", "0:02 这一帧 0.91 分"],
          },
          {
            id: "file-marks", basis: "mark", observation: "没有找到 AI 生成的标识。",
            support: "支持不了任何一边。", limit: "转发过的视频常常会丢掉标识，没找到不等于不是 AI 做的。",
          },
        ],
        signs: [{ ploy: "hurry", quote: "只剩最后二十单，手慢无" }],
      },
    },
    {
      id: "5d0c2a86-7e43-4b7a-9d55-0c9a4a1b2c3d", title: "评论区", media: "image", arrival: "screenshot",
      text: "顾客：这是本人推荐的吗？\n【自然人_001】：是本人，放心买",
    },
  ],
  timeline: [
    { day: "2026-12-20", who: "对方", text: "发布了第一条带货视频" },
    { day: "2026-12-26", who: "我", text: "在评论区说明不是本人，评论被删" },
  ],
  elements: [
    { title: "视频里的人认得出是你", proven: true, materials: ["带货视频"], missing: ["你平时的照片"] },
    { title: "是谁发的", proven: false, materials: ["评论区"], missing: ["账号主页截图", "店铺的营业执照"] },
    { title: "你没有同意过", proven: false, materials: [], missing: ["和对方的聊天记录"] },
  ],
  drafts: [
    {
      id: "d-1", title: "给平台的通知", laws: ["civil-1019"],
      text: "账号【自然人_001】发布的带货视频用 AI 换上了我的脸，我从来没有同意过。请尽快下架这条视频，并保留账号信息和发布记录。",
    },
  ],
  questions: ["视频发布以后卖了多少单，知道吗？"],
  ask: "这条视频能不能说明是 AI 换脸？给平台的通知这样写行不行？",
};
