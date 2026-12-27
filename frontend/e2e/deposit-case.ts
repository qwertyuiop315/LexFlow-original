import type { CasePacket } from "../lib/handoff-packet";

/** 手机交来的一件事：退租后要押金。内容都是编的，真名已经换成代号。 */
export const DEPOSIT_CASE: CasePacket = {
  title: "退租押金",
  playbook: "rent-deposit",
  playbook_title: "租房押金",
  summary: "2026-11-27，【自然人_001】答应退押金 2800 元，约定 2026-12-04 之前。原话：「押金这周退给你」",
  amount: "2800 元",
  due_date: "2026-12-04",
  timeline: [
    { day: "2026-11-27", who: "对方", text: "押金这周退给你" },
    { day: "2026-12-06", who: "我", text: "通过微信 发出《提醒消息》" },
    { day: "2026-12-08", who: "对方", text: "要扣钱：墙面脏了，得扣 800 元重新刷" },
  ],
  elements: [
    { title: "你确实租了这套房", proven: true, materials: ["租赁合同"], missing: ["交房租的记录"] },
    { title: "押金交了，交了多少", proven: true, materials: ["转给【自然人_001】的押金"], missing: ["押金收据"] },
    { title: "房子没有被你弄坏", proven: false, materials: ["入住那天的客厅"], missing: ["退房当天的视频", "住的时候报修过的聊天"] },
    { title: "你催过，对方怎么回的", proven: false, materials: [], missing: ["催押金的聊天"] },
  ],
  evidence: [
    { id: "e-1", title: "租赁合同", kind: "照片", text: "押金 2800 元，租期届满、房屋交接后七日内无息退还。\n出租方：【自然人_001】" },
    { id: "e-2", title: "转给【自然人_001】的押金", kind: "截图", text: "转账成功 ¥2800.00\n备注：押金" },
    { id: "e-3", title: "入住那天的客厅", kind: "照片" },
  ],
  drafts: [
    {
      id: "d-1", title: "提醒消息", laws: ["civil-733", "rental-10"],
      text: "【自然人_001】您好，11 月 27 日您说这周把押金 2800 元退给我，现在已经过了说好的日子。墙面是正常住旧的，不该从押金里扣。麻烦您看看哪天方便转给我，谢谢！",
    },
  ],
  questions: ["退租时一起验过房吗？"],
  ask: "【自然人_001】说墙面脏了要扣 800 元，这话站得住吗？提醒消息这样发行不行？",
};
