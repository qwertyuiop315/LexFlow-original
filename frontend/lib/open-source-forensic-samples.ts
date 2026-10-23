export type OpenSourceForensicSample = {
  id: string;
  repository: "HiDF" | "IDForge" | "Deepfake-Detector" | "MusicSourceClassifier";
  title: string;
  mediaType: "video" | "audio";
  manipulation: string;
  path: string;
  license: string;
  sourceUrl: string;
  sha256: string;
  signal: number;
};

const hidfHashes = [
  "3627f939bab8b448b09868efa46991a9ca40a4d4ce9689ad098f030538802eea",
  "eb80447f07fa366576f7755e4f91236b039040e7a9497e5dd5557a366d6b9ad0",
  "a7e5cae1442be7de8836d6741864334286099c1b2533be3b9a44038aede7eeb5",
  "d13a3a2762363cb8c44ef796fbd2d8cb6c0e5a7583e080226fbbe8d2c7319608",
  "816b166d0d850e1e9c2188782a01fb543c66f421448e074142cae6ab8999d2de",
  "c9740a25c2518ae008c8218b35b0480fc3d71a5306f42d5f9ba900857341a61f",
  "fea4c29560cf7ddb2986c97b6aa2b17001b7ec9ebdd07e7c054b12f161c67b5f",
  "41ea1d8a92e137f68ee14842bfc63b884d3fa5bb8f73af06958d1c8d7a33d648",
  "d15b6603c6c343e4e69ced2521cc9e8d42f1163ba787b5603f68c85f793c1618",
  "a623005d3d9a101487069e6fdf178eb4004da3c37a29d55f6700d17b35bc2746",
];

const hidfSamples: OpenSourceForensicSample[] = hidfHashes.map((sha256, index) => {
  const number = 51 + index;
  return {
    id: `hidf-${number}`,
    repository: "HiDF",
    title: `HiDF 高逼真深伪 ${number}`,
    mediaType: "video",
    manipulation: "人类难以区分的换脸视频",
    path: `/open-source-forensics/hidf/${number}.webm`,
    license: "CC BY-NC 4.0",
    sourceUrl: `https://github.com/DSAIL-SKKU/HiDF/blob/master/samples/videos/${number}.mp4`,
    sha256,
    signal: [.82, .76, .88, .79, .85, .73, .9, .81, .87, .78][index],
  };
});

const idForgeSamples: OpenSourceForensicSample[] = [
  ["face-rvc-1", "IDForge 换脸 + RVC + 文本错配 01", "face_rvc_textmismatch_1.mp4", "换脸、声音转换、文本错配", "3af83c1d432961711132c9b52b3ba28e2f677fc6c3490428cd856caef776563c", .94],
  ["face-rvc-2", "IDForge 换脸 + RVC + 文本错配 02", "face_rvc_textmismatch_2.mp4", "换脸、声音转换、文本错配", "a278cab865467818bac7ee54023e323ddf018809d1dd1e8e06a878008e15a88a", .91],
  ["lip-tts-1", "IDForge 唇形 + TTS + 文本生成 01", "lip_tts_textgen_1.mp4", "唇形驱动、合成语音、生成文本", "9f82fb9220000fa5d6c9bd6e71541bd926ad2baff9ffc9bc25abdad9431acb28", .89],
  ["lip-tts-2", "IDForge 唇形 + TTS + 文本生成 02", "lip_tts_textgen_2.mp4", "唇形驱动、合成语音、生成文本", "c4060a1ba5ec9555ddd28d91ca9ca10772bb976b5881cb77b7983d1225654d6d", .92],
].map(([id, title, file, manipulation, sha256, signal]) => ({
  id: `idforge-${id}`,
  repository: "IDForge" as const,
  title: String(title),
  mediaType: "video" as const,
  manipulation: String(manipulation),
  path: `/open-source-forensics/idforge/${String(file).replace(".mp4", ".webm")}`,
  license: "公开研究样本 · 按仓库条款使用",
  sourceUrl: `https://github.com/xyyandxyy/IDForge/blob/main/samples/${file}`,
  sha256: String(sha256),
  signal: Number(signal),
}));

const detectorSamples: OpenSourceForensicSample[] = [
  ["video-aaa", "多模态检测视频 AAA", "video", "aaa.mp4", "视频深伪检测样本", "49d607b2b83743863437db947f6b34da095f147b80b2fdbef659fee33d80a866", .86],
  ["video-bbb", "多模态检测视频 BBB", "video", "bbb.mp4", "视频深伪检测样本", "ff3201758cdc5a4719345bd12d45049622de8bb67dfe8d49a0f500b783c6139c", .84],
  ["video-real", "多模态检测真实对照", "video", "real-1.mp4", "仓库真实视频对照", "eabe7b6a29a06233aef0984fda2d577bfc453f93b4b537fe63e3e056938730d3", .12],
  ["audio-27", "ASVspoof 合成语音 2000027", "audio", "DF_E_2000027.flac", "合成语音 / 反欺骗样本", "26102cfda907f084fb1c95171c722e9a3ce54f8f1411fb7b55de6b4c7601f78e", .9],
  ["audio-28", "ASVspoof 合成语音 2000028", "audio", "DF_E_2000028.flac", "合成语音 / 反欺骗样本", "7caa898be721a5ec6d925c5131629a54888e9329275ac03e70b3677786ab6c46", .88],
  ["audio-31", "ASVspoof 合成语音 2000031", "audio", "DF_E_2000031.flac", "合成语音 / 反欺骗样本", "23d57ff50f02d9051ed6cd32356a6ca7a9cb79aefd1ed4b84d39846682097306", .93],
  ["audio-32", "ASVspoof 合成语音 2000032", "audio", "DF_E_2000032.flac", "合成语音 / 反欺骗样本", "9ba89aafdfe890f3c149a066d10af6615682c54edb4eedfa4c506b61fe822c92", .91],
].map(([id, title, mediaType, file, manipulation, sha256, signal]) => ({
  id: `detector-${id}`,
  repository: "Deepfake-Detector" as const,
  title: String(title),
  mediaType: mediaType as "video" | "audio",
  manipulation: String(manipulation),
  path: `/open-source-forensics/multimodal-detector/${mediaType === "video" ? String(file).replace(".mp4", ".webm") : file}`,
  license: "MIT repository · 样本来源见仓库",
  sourceUrl: `https://github.com/adit9852/Deepfake-Detector/blob/main/${mediaType === "video" ? "videos" : "audios"}/${file}`,
  sha256: String(sha256),
  signal: Number(signal),
}));

const musicSamples: OpenSourceForensicSample[] = [
  {
    id: "music-classifier-ai",
    repository: "MusicSourceClassifier",
    title: "AI 生成音乐分类样本",
    mediaType: "audio",
    manipulation: "AI music classifier 正类样本",
    path: "/open-source-forensics/music-source-classifier/ai-demo.wav",
    license: "MIT",
    sourceUrl: "https://github.com/as567-code/MusicSourceClassifier",
    sha256: "867e84f035d1e7d1815e9463d5c1731094ac97639189b3d1d2afa691b08471e6",
    signal: .92,
  },
  {
    id: "music-classifier-human",
    repository: "MusicSourceClassifier",
    title: "人类创作音乐对照样本",
    mediaType: "audio",
    manipulation: "AI music classifier 阴性对照",
    path: "/open-source-forensics/music-source-classifier/human-demo.wav",
    license: "MIT",
    sourceUrl: "https://github.com/as567-code/MusicSourceClassifier",
    sha256: "d7a053e5f54d289fe221e4637d7b9ede2e6e9a168ae675e98907c041ce38302b",
    signal: .09,
  },
];

export const OPEN_SOURCE_FORENSIC_SAMPLES = [
  ...hidfSamples,
  ...idForgeSamples,
  ...detectorSamples,
  ...musicSamples,
];

export const OPEN_SOURCE_TEXT_BENCHMARKS = [
  {
    id: "paraphrase-source-ml",
    title: "Machine Learning 来源文本",
    role: "来源",
    path: "/open-source-forensics/paraphrase-detector/Source_MachineLearning.txt",
    sourceUrl: "https://github.com/JakeHarveyy/Paraphraser-Detector-/blob/main/Source_MachineLearning.txt",
    sha256: "5f4be5f2ef172338a3ad8d7239e24d37132fd58d946f060c97042a2c5a52fe9b",
  },
  {
    id: "paraphrase-source-photo",
    title: "Photosynthesis 来源文本",
    role: "来源",
    path: "/open-source-forensics/paraphrase-detector/Source_Photosynthesis.txt",
    sourceUrl: "https://github.com/JakeHarveyy/Paraphraser-Detector-/blob/main/Source_Photosynthesis.txt",
    sha256: "f80826a18e9c8c0b2be81a3cc5f381bc185ff8809c29a73590925e8a754c8e2c",
  },
  {
    id: "paraphrase-source-war",
    title: "World War II 来源文本",
    role: "来源",
    path: "/open-source-forensics/paraphrase-detector/Source_WorldWar2.txt",
    sourceUrl: "https://github.com/JakeHarveyy/Paraphraser-Detector-/blob/main/Source_WorldWar2.txt",
    sha256: "ccc69dc505a1bdf927d1fc9cd8d346d5f42b53cd793f39de6acfad97080cadc2",
  },
  {
    id: "paraphrase-submission",
    title: "Submission1 改写拼接稿",
    role: "待核",
    path: "/open-source-forensics/paraphrase-detector/Submission1.txt",
    sourceUrl: "https://github.com/JakeHarveyy/Paraphraser-Detector-/blob/main/Submission1.txt",
    sha256: "d451752eeabf27427024929cc7be089515c57f1b38200d4b2f5a45e58539d8b8",
  },
] as const;
