export type SyntheticMediaCase = {
  id: string;
  title: string;
  pattern: string;
  sourceVideo: string;
  suspectVideo: string;
  sourceLabel: string;
  suspectLabel: string;
  sourceVoice?: string;
  suspectVoice?: string;
  sourceTranscript?: string;
  suspectTranscript?: string;
  overlap: number;
  aiSignal: number;
  faceSignal: number;
  voiceSignal: number;
  findings: string[];
  license: string;
};

export const SYNTHETIC_MEDIA_CASES: SyntheticMediaCase[] = [
  {
    id: "idforge-face-rvc",
    title: "IDForge 换脸与 RVC 复合伪造",
    pattern: "换脸 / 变声 / 文本错配",
    sourceVideo: "/open-source-forensics/idforge/face_rvc_textmismatch_1.webm",
    suspectVideo: "/open-source-forensics/idforge/face_rvc_textmismatch_2.webm",
    sourceLabel: "基准样本 01",
    suspectLabel: "基准样本 02",
    overlap: .87,
    aiSignal: .94,
    faceSignal: .92,
    voiceSignal: .89,
    findings: ["身份特征与口型时序错配", "RVC 声学包络异常", "视觉、语音、文本三模态不一致"],
    license: "IDForge · 公开研究样本 · GitHub 本地固化",
  },
  {
    id: "idforge-lip-tts",
    title: "IDForge 唇形与 TTS 复合伪造",
    pattern: "唇形驱动 / TTS / 文本生成",
    sourceVideo: "/open-source-forensics/idforge/lip_tts_textgen_1.webm",
    suspectVideo: "/open-source-forensics/idforge/lip_tts_textgen_2.webm",
    sourceLabel: "基准样本 01",
    suspectLabel: "基准样本 02",
    overlap: .84,
    aiSignal: .92,
    faceSignal: .86,
    voiceSignal: .94,
    findings: ["唇形与音素边界存在漂移", "TTS 频谱过度平滑", "生成文本与身份语境不一致"],
    license: "IDForge · 公开研究样本 · GitHub 本地固化",
  },
];

export type AudioComparisonCase = {
  id: string;
  title: string;
  pattern: string;
  sourceAudio: string;
  suspectAudio: string;
  sourceLabel: string;
  suspectLabel: string;
  fingerprint: number;
  melody: number;
  rhythm: number;
  voice: number;
  aiSignal: number;
  offset: string;
  sourceWave: number[];
  suspectWave: number[];
  findings: string[];
};

function wave(seed: number, length = 84) {
  return Array.from({ length }, (_, index) => (
    18 + ((Math.sin((index + seed) * .61) + 1) * 22) + ((index * seed * 7) % 29)
  ));
}

export const AUDIO_COMPARISON_CASES: AudioComparisonCase[] = [
  {
    id: "music-source-classifier",
    title: "AI 音乐来源分类基准",
    pattern: "AI 生成 / 人类创作对照",
    sourceAudio: "/open-source-forensics/music-source-classifier/human-demo.wav",
    suspectAudio: "/open-source-forensics/music-source-classifier/ai-demo.wav",
    sourceLabel: "人类创作音乐样本",
    suspectLabel: "AI 生成音乐样本",
    fingerprint: .31,
    melody: .28,
    rhythm: .44,
    voice: .03,
    aiSignal: .92,
    offset: "独立样本",
    sourceWave: wave(31),
    suspectWave: wave(36),
    findings: ["MusicSourceClassifier MIT 仓库样本", "频谱包络呈稳定生成分布", "AI 来源分类信号 92%"],
  },
  {
    id: "asvspoof-pair-1",
    title: "ASVspoof 合成语音组 01",
    pattern: "反欺骗 / 频谱伪迹",
    sourceAudio: "/open-source-forensics/multimodal-detector/DF_E_2000027.flac",
    suspectAudio: "/open-source-forensics/multimodal-detector/DF_E_2000028.flac",
    sourceLabel: "攻击样本 2000027",
    suspectLabel: "攻击样本 2000028",
    fingerprint: .86,
    melody: .08,
    rhythm: .74,
    voice: .9,
    aiSignal: .89,
    offset: "+0.34s",
    sourceWave: wave(21),
    suspectWave: wave(22),
    findings: ["16 kHz 单声道反欺骗样本", "共振峰过渡偏平滑", "高频噪声底缺少自然波动"],
  },
  {
    id: "asvspoof-pair-2",
    title: "ASVspoof 合成语音组 02",
    pattern: "声码器 / 音色克隆",
    sourceAudio: "/open-source-forensics/multimodal-detector/DF_E_2000031.flac",
    suspectAudio: "/open-source-forensics/multimodal-detector/DF_E_2000032.flac",
    sourceLabel: "攻击样本 2000031",
    suspectLabel: "攻击样本 2000032",
    fingerprint: .88,
    melody: .06,
    rhythm: .7,
    voice: .93,
    aiSignal: .92,
    offset: "+0.90s",
    sourceWave: wave(24),
    suspectWave: wave(25),
    findings: ["短时能量包络重复", "声码器相位连续性异常", "零交叉率低于自然语音基线"],
  },
];

export type TextComparisonCase = {
  id: string;
  title: string;
  pattern: string;
  sourceName: string;
  suspectName: string;
  sourceParagraphs: string[];
  suspectParagraphs: string[];
  matchedSource: number[];
  matchedSuspect: number[];
  lexical: number;
  semantic: number;
  structure: number;
  citation: number;
  aigc: number;
  findings: string[];
  sourceUrl: string;
};

export const TEXT_COMPARISON_CASES: TextComparisonCase[] = [
  {
    id: "mit-paraphrase-benchmark",
    title: "MIT 改写抄袭基准样本",
    pattern: "跨段落改写 / 来源拼接",
    sourceName: "Paraphraser-Detector 来源文本",
    suspectName: "Submission1 待核文本",
    sourceParagraphs: [
      "Machine learning is a field of artificial intelligence concerned with statistical algorithms that learn from data and generalise to unseen data.",
      "Unsupervised learning receives no labels and identifies structures or hidden patterns in the input on its own.",
      "Machine learning grew out of the quest for artificial intelligence and early work on neural networks and symbolic methods.",
    ],
    suspectParagraphs: [
      "Machine learning involves creating statistical algorithms capable of discerning patterns from data and applying that knowledge to new, unseen information.",
      "In unsupervised learning, algorithms are not provided with labelled examples and must independently identify inherent structures in their input.",
      "The essay combines material from machine learning, photosynthesis and World War II sources into a new connective narrative.",
    ],
    matchedSource: [0, 1],
    matchedSuspect: [0, 1],
    lexical: .38,
    semantic: .94,
    structure: .82,
    citation: .06,
    aigc: .71,
    findings: ["两段语义改写与来源文本高度对应", "关键词替换后论证功能保持一致", "多来源内容被拼接且未标注引证"],
    sourceUrl: "https://github.com/JakeHarveyy/Paraphraser-Detector-",
  },
  {
    id: "news-paraphrase",
    title: "新闻抓取与 AI 洗稿",
    pattern: "同义改写 / 结构复用",
    sourceName: "公开司法案例报道",
    suspectName: "AI 改写发布稿",
    sourceParagraphs: [
      "法院认为，用户作为生成式人工智能提示词输入、内容生成和外部传播的实际控制者，是侵权风险的开启者和管理者。",
      "用户传播涉及他人名誉的生成内容时，应核验内容真实性、客观性及来源可靠性。",
      "未尽注意义务导致虚假信息侵害企业名誉的，应依法承担侵权责任。",
    ],
    suspectParagraphs: [
      "裁判指出，向模型输入指令并决定对外发布的人，事实上控制了内容风险的产生与扩散。",
      "当生成文本涉及第三方声誉时，发布者有必要检查事实、立场和引用渠道是否可信。",
      "如果跳过核查并造成企业评价受损，传播者仍需承担相应法律责任。",
    ],
    matchedSource: [0, 1, 2],
    matchedSuspect: [0, 1, 2],
    lexical: .32,
    semantic: .91,
    structure: .88,
    citation: .76,
    aigc: .82,
    findings: ["关键词替换但命题顺序一致", "三段论证结构完整复用", "来源标识被移除"],
    sourceUrl: "https://iolaw.cssn.cn/gg/ggqt/202606/t20260603_6009787.shtml",
  },
  {
    id: "press-release-summary",
    title: "判决通稿生成摘要",
    pattern: "压缩生成 / 引证遗漏",
    sourceName: "法院公开通稿",
    suspectName: "AI 自动摘要",
    sourceParagraphs: [
      "经人工智能技术合成的声音，若足以使公众识别出特定自然人，仍属于声音权益保护范围。",
      "录音制品著作权或者录音数据授权，并不当然包括声音建模、生成和商业使用的授权。",
      "裁判同时区分了录音财产权利、数据使用授权与自然人人格权益。",
    ],
    suspectParagraphs: [
      "法院确认，只要合成声音能够对应到具体个人，就可能受到人格权保护。",
      "取得录音或数据许可，不代表可以直接训练并销售该人的数字声音。",
      "该案强调声音人格利益与普通版权授权并非同一层次。",
    ],
    matchedSource: [0, 1, 2],
    matchedSuspect: [0, 1, 2],
    lexical: .41,
    semantic: .94,
    structure: .79,
    citation: .42,
    aigc: .76,
    findings: ["实体结论保持一致", "案号与程序阶段被省略", "摘要未区分裁判原文与解读"],
    sourceUrl: "https://iolaw.cssn.cn/gg/ggqt/202606/t20260603_6009787.shtml",
  },
  {
    id: "fabricated-finance",
    title: "AI 财经文章虚构来源",
    pattern: "联网生成 / 引证幻觉",
    sourceName: "公开公司资料",
    suspectName: "AI 深度长文",
    sourceParagraphs: [
      "公开资料仅披露高管个人经历和已公告的案件进展。",
      "现有来源未记载公司存在虚增利润或关联交易利益输送。",
      "对未证实事项应保持来源边界并作明确说明。",
    ],
    suspectParagraphs: [
      "多项迹象显示该公司长期通过关联交易输送利益，并存在虚增利润问题。",
      "据多家媒体报道，财务数据异常已持续多年，监管调查即将启动。",
      "上述结论来自公开网络资料的综合研判。",
    ],
    matchedSource: [0, 1],
    matchedSuspect: [0, 2],
    lexical: .18,
    semantic: .39,
    structure: .52,
    citation: .08,
    aigc: .88,
    findings: ["关键结论缺少来源支撑", "引证对象无法回溯", "确定性语气高于证据强度"],
    sourceUrl: "https://iolaw.cssn.cn/gg/ggqt/202606/t20260603_6009787.shtml",
  },
  {
    id: "fanqie-plot-paraphrase",
    title: "番茄小说式剧情洗稿",
    pattern: "人名替换 / 情节同构",
    sourceName: "受控网文原稿《雾港来信》",
    suspectName: "AI 换皮稿《雨城旧函》",
    sourceParagraphs: [
      "林晚在父亲失踪后的第七年回到雾港，接手了码头边那间落满灰尘的钟表铺。开门第一天，她在停摆的座钟里发现一封没有寄件人的信。",
      "信中只写着一句话：午夜十二点，不要让白塔的灯熄灭。她抬头时，恰好看见多年未见的周既明站在雨里。",
      "当夜港口停电，白塔灯暗。周既明带她穿过废弃仓库，在地下室找到父亲留下的航海日志。",
      "日志最后一页揭示，父亲并非死于海难，而是在追查一条利用旧航线走私文物的秘密网络。",
    ],
    suspectParagraphs: [
      "苏宁在母亲失联七年后重返雨城，继承了车站旁那家封存已久的照相馆。营业首日，她从坏掉的留声机中翻出一张匿名纸条。",
      "纸条上只有一行字：凌晨零点，绝不能让钟楼停止报时。她转身时，正看到多年未见的顾沉站在雨幕中。",
      "当天深夜全城断电，钟楼沉默。顾沉领她穿过废弃剧院，在地下暗室里发现母亲保存的调查手册。",
      "手册末页说明，母亲并非意外身亡，而是在追踪一个借老铁路运输赃物的地下团伙。",
    ],
    matchedSource: [0, 1, 2, 3],
    matchedSuspect: [0, 1, 2, 3],
    lexical: .21,
    semantic: .95,
    structure: .97,
    citation: .04,
    aigc: .89,
    findings: ["人物、地点和道具系统替换", "事件顺序与悬念节点完全同构", "关键反转和因果链被保留"],
    sourceUrl: "local://controlled-fiction/fog-harbor-letter",
  },
  {
    id: "fanqie-character-skin",
    title: "网文角色关系换皮",
    pattern: "身份改写 / 关系复刻",
    sourceName: "受控网文原稿《第七码头》",
    suspectName: "AI 角色换皮稿",
    sourceParagraphs: [
      "沈砚是海关缉私队最年轻的副队长，许棠则是被调查航运公司的法务。两人少年相识，却因十年前的一场事故反目。",
      "案件迫使他们重新合作：沈砚需要公司内部账册，许棠则要证明去世的兄长没有参与走私。",
      "随着调查深入，两人发现真正操控航线的人，正是当年负责事故调查的老队长。",
    ],
    suspectParagraphs: [
      "陆川是金融稽查组最年轻的负责人，程雪则是涉案基金公司的律师。二人曾是同窗，却因八年前的一次举报决裂。",
      "新案让他们不得不联手：陆川需要企业隐秘流水，程雪则想洗清已故姐姐参与洗钱的嫌疑。",
      "调查最终指向一个意外人物——当年主持举报调查、如今备受尊敬的前任组长。",
    ],
    matchedSource: [0, 1, 2],
    matchedSuspect: [0, 1, 2],
    lexical: .19,
    semantic: .93,
    structure: .96,
    citation: .03,
    aigc: .87,
    findings: ["职业与行业更换但关系功能一致", "共同目标和私人动机逐项对应", "幕后反派身份结构复用"],
    sourceUrl: "local://controlled-fiction/seventh-pier",
  },
  {
    id: "fanqie-chapter-expansion",
    title: "章节压缩后 AI 扩写",
    pattern: "摘要抽取 / 二次扩写",
    sourceName: "受控网文章节原稿",
    suspectName: "AI 摘要扩写稿",
    sourceParagraphs: [
      "顾言在拍卖会认出失窃的青铜印，故意抬价拖延成交。他让助手报警，自己跟随买家进入地下停车场。",
      "买家察觉后驾车逃离。顾言用消防栓撞开出口闸门，记下车牌最后四位，并在遗落的邀请函上发现博物馆理事的签名。",
      "警方到场后，顾言隐去签名一事，决定先去理事家确认十年前父亲经手的捐赠记录。",
    ],
    suspectParagraphs: [
      "拍卖厅灯火辉煌，顾言的目光却牢牢锁在那枚青铜印上。为了不给对方察觉，他一次次举牌，把原本平静的竞价推向高潮，同时悄悄示意助手联系警方。",
      "神秘买家很快意识到危险，提前离席冲向车库。追逐中，顾言抄起墙边沉重的消防设备砸开闸门，终于在车辆消失前看清尾号。地上的邀请函，更让他发现了博物馆理事留下的签名。",
      "警灯照亮车库时，顾言没有交出全部线索。那枚签名把他带回十年前，他决定独自查清父亲负责的那批神秘捐赠。",
    ],
    matchedSource: [0, 1, 2],
    matchedSuspect: [0, 1, 2],
    lexical: .35,
    semantic: .96,
    structure: .94,
    citation: .02,
    aigc: .92,
    findings: ["原章节事件被压缩后逐段扩写", "动作顺序和证据线索完全一致", "增加氛围描写但无新增情节功能"],
    sourceUrl: "local://controlled-fiction/auction-chapter",
  },
  {
    id: "independent-control",
    title: "独立撰写对照",
    pattern: "低相似 / 人工编辑",
    sourceName: "案例研究原文",
    suspectName: "独立评论稿",
    sourceParagraphs: [
      "平台注意义务需要结合技术能力、侵权明显程度和替代措施成本动态判断。",
      "责任评价不能脱离具体产品功能与商业模式。",
    ],
    suspectParagraphs: [
      "新技术治理不应只讨论责任，也需要观察创新激励和市场进入门槛。",
      "企业可通过版本记录、投诉接口和人工复核建立内部控制。",
    ],
    matchedSource: [],
    matchedSuspect: [],
    lexical: .12,
    semantic: .28,
    structure: .17,
    citation: .16,
    aigc: .21,
    findings: ["主题相关但表达与结构独立", "未发现连续复用片段", "阴性对照通过"],
    sourceUrl: "https://ipc.court.gov.cn/zh-cn/news/view-4513.html",
  },
];
