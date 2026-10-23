export type VideoProjectId = "short-drama-piracy" | "rights-transform" | "ai-edit-trace" | "distribution-chain";

export type TypicalVideoSample = {
  id: string;
  role: "source" | "suspect";
  title: string;
  pattern: string;
  filename: string;
  path: string;
  repository: "CHUG" | "videohash" | "STALL";
  license: string;
  sha256: string;
  sourceUrl: string;
  expected: "high" | "medium" | "control";
};

export type VideoSampleProject = {
  id: VideoProjectId;
  index: string;
  title: string;
  shortTitle: string;
  focus: string;
  description: string;
  sourceIds: string[];
  suspectIds: string[];
};

export const VIDEO_SAMPLE_PROJECTS: VideoSampleProject[] = [
  {
    id: "short-drama-piracy",
    index: "01",
    title: "AI 短剧盗录传播",
    shortTitle: "短剧侵权",
    focus: "CHUG 竖屏人物 UGC 同源传播梯度",
    description: "CHUG 竖屏人物短视频及三档平台编码。",
    sourceIds: ["chug-short-source"],
    suspectIds: ["chug-short-1m", "chug-short-720", "chug-short-360"],
  },
  {
    id: "rights-transform",
    index: "02",
    title: "版权变形传播",
    shortTitle: "侵权变形",
    focus: "videohash 片段的截取、镜像与转码",
    description: "videohash 仓库测试素材的可复现变形链。",
    sourceIds: ["videohash-rights-source"],
    suspectIds: ["videohash-rights-excerpt", "videohash-rights-mirror", "videohash-rights-transcode"],
  },
  {
    id: "ai-edit-trace",
    index: "03",
    title: "AI 编辑痕迹",
    shortTitle: "AI 成分",
    focus: "STALL 真实与生成视频空间时序信号",
    description: "STALL CVPR 2026 官方 demo_dataset。",
    sourceIds: ["stall-real-source"],
    suspectIds: ["stall-fake-veo3", "stall-fake-sora", "stall-fake-gen2"],
  },
  {
    id: "distribution-chain",
    index: "04",
    title: "平台传播链",
    shortTitle: "传播链",
    focus: "CHUG 同源多码率平台传播链",
    description: "CHUG 横屏 UGC 的 3M、1M、0.5M、0.2M 梯度。",
    sourceIds: ["chug-chain-source"],
    suspectIds: ["chug-chain-1m", "chug-chain-720", "chug-chain-360"],
  },
];

export const TYPICAL_VIDEO_SAMPLES: TypicalVideoSample[] = [
  {
    id: "chug-short-source",
    role: "source",
    title: "CHUG 竖屏人物短视频母片",
    pattern: "1080p / 3 Mbps",
    filename: "CHUG_竖屏人物短视频_3M.webm",
    path: "/open-source-forensics/chug/short-portrait-3m.webm",
    repository: "CHUG",
    license: "CC BY-NC-SA 4.0 · 数据集原生样本",
    sha256: "3434431f001d8601a019e9cde39200d10c910eb2840e96ae04bd634fd28c8a4d",
    sourceUrl: "https://github.com/shreshthsaini/CHUG",
    expected: "high",
  },
  {
    id: "chug-short-1m",
    role: "suspect",
    title: "平台一代压缩传播",
    pattern: "1080p / 1 Mbps",
    filename: "CHUG_竖屏人物短视频_1M.webm",
    path: "/open-source-forensics/chug/short-portrait-1m.webm",
    repository: "CHUG",
    license: "CC BY-NC-SA 4.0 · 数据集原生样本",
    sha256: "3f33ab0965ac68ad4303423adaeef37f3533e216dafe67d013ea6419b3b572cb",
    sourceUrl: "https://github.com/shreshthsaini/CHUG",
    expected: "high",
  },
  {
    id: "chug-short-720",
    role: "suspect",
    title: "平台二代竖屏转码",
    pattern: "720p / 0.5 Mbps",
    filename: "CHUG_竖屏人物短视频_720P.webm",
    path: "/open-source-forensics/chug/short-portrait-720-05m.webm",
    repository: "CHUG",
    license: "CC BY-NC-SA 4.0 · 数据集原生样本",
    sha256: "24d452e275a6978456185add2e60bb29fd3fa9da224ddfd22dd762b916b92225",
    sourceUrl: "https://github.com/shreshthsaini/CHUG",
    expected: "high",
  },
  {
    id: "chug-short-360",
    role: "suspect",
    title: "低码率竖屏传播版",
    pattern: "360p / 0.2 Mbps",
    filename: "CHUG_竖屏人物短视频_360P.webm",
    path: "/open-source-forensics/chug/short-portrait-360.webm",
    repository: "CHUG",
    license: "CC BY-NC-SA 4.0 · 数据集原生样本",
    sha256: "fdcd0bdc45f5db622c3c29755df0a7dab8b3fa1cacc10606e6dbf3a3f7311c6a",
    sourceUrl: "https://github.com/shreshthsaini/CHUG",
    expected: "medium",
  },
  {
    id: "videohash-rights-source",
    role: "source",
    title: "videohash Rocket 测试母片",
    pattern: "仓库内置视频指纹样本",
    filename: "videohash_Rocket_母片.webm",
    path: "/open-source-forensics/videohash/rocket.webm",
    repository: "videohash",
    license: "MIT · 仓库内置测试素材",
    sha256: "4cd70a25b1f17085cfd1929b160544f578504e5bebdc67f2a334ee1873ecc49a",
    sourceUrl: "https://github.com/akamhy/videohash",
    expected: "high",
  },
  {
    id: "videohash-rights-excerpt",
    role: "suspect",
    title: "核心时段截取版",
    pattern: "1s–5s 片段截取",
    filename: "videohash_Rocket_片段截取.webm",
    path: "/open-source-forensics/derived/rights-excerpt.webm",
    repository: "videohash",
    license: "MIT 素材衍生 · 可复现截取",
    sha256: "a6774d25656e2939f6fde7bc953ac938ccd3181e453d93609a0e99f70abbdf0a",
    sourceUrl: "https://github.com/akamhy/videohash",
    expected: "high",
  },
  {
    id: "videohash-rights-mirror",
    role: "suspect",
    title: "镜像中心裁切版",
    pattern: "水平镜像 + 12% 裁切",
    filename: "videohash_Rocket_镜像裁切.webm",
    path: "/open-source-forensics/derived/rights-mirror-crop.webm",
    repository: "videohash",
    license: "MIT 素材衍生 · 可复现变形",
    sha256: "4eb2faca84a14c25cc50e69225e3a566d65d9b03054ed1c3a476e119733cf651",
    sourceUrl: "https://github.com/akamhy/videohash",
    expected: "high",
  },
  {
    id: "videohash-rights-transcode",
    role: "suspect",
    title: "平台压缩转载版",
    pattern: "480p + 低码率转码",
    filename: "videohash_Rocket_平台转码.webm",
    path: "/open-source-forensics/derived/rights-platform-transcode.webm",
    repository: "videohash",
    license: "MIT 素材衍生 · 可复现转码",
    sha256: "1f3d487d21dfcb016fd3ab77107ea9c3e2265cb98e7a082891857f18971355b7",
    sourceUrl: "https://github.com/akamhy/videohash",
    expected: "medium",
  },
  {
    id: "stall-real-source",
    role: "source",
    title: "STALL MSR-VTT 真实视频",
    pattern: "真实视频阴性参照",
    filename: "STALL_真实视频_MSRVTT_6282.webm",
    path: "/open-source-forensics/stall/real-msrvtt-6282.webm",
    repository: "STALL",
    license: "CC BY-NC 4.0",
    sha256: "ad1533bcab244199ad28653efd5fd418d0d9e6479e13383651c74f141f94f0d3",
    sourceUrl: "https://github.com/OmerBenHayun/STALL",
    expected: "control",
  },
  {
    id: "stall-fake-veo3",
    role: "suspect",
    title: "STALL VEO3 生成视频",
    pattern: "VEO3 空间时序生成",
    filename: "STALL_AI生成_VEO3_12485.webm",
    path: "/open-source-forensics/stall/fake-veo3-12485.webm",
    repository: "STALL",
    license: "CC BY-NC 4.0 · 官方 demo_dataset",
    sha256: "d062daeae52abd23ddec2b163adcb3df9f8d9396e53f5a05beef03ec7f15fb8c",
    sourceUrl: "https://github.com/OmerBenHayun/STALL",
    expected: "high",
  },
  {
    id: "stall-fake-sora",
    role: "suspect",
    title: "STALL Sora 生成视频",
    pattern: "Sora 生成纹理与运动",
    filename: "STALL_AI生成_Sora_10967.webm",
    path: "/open-source-forensics/stall/fake-sora-10967.webm",
    repository: "STALL",
    license: "CC BY-NC 4.0 · 官方 demo_dataset",
    sha256: "61cf4173401a8edcfa0b94d25c7026ad926d24e67e955f57fa85ca0932aeb881",
    sourceUrl: "https://github.com/OmerBenHayun/STALL",
    expected: "high",
  },
  {
    id: "stall-fake-gen2",
    role: "suspect",
    title: "STALL Gen2 生成视频",
    pattern: "Gen2 生成运动残差",
    filename: "STALL_AI生成_Gen2_1087.webm",
    path: "/open-source-forensics/stall/fake-gen2-1087.webm",
    repository: "STALL",
    license: "CC BY-NC 4.0 · 官方 demo_dataset",
    sha256: "d04c9a317462d1c8af6ae868a2f155c3bb2c52e07668768f896894a3b72616b0",
    sourceUrl: "https://github.com/OmerBenHayun/STALL",
    expected: "high",
  },
  {
    id: "chug-chain-source",
    role: "source",
    title: "CHUG 横屏平台母片",
    pattern: "1080p / 3 Mbps",
    filename: "CHUG_横屏平台传播_3M.webm",
    path: "/open-source-forensics/chug/platform-3m.webm",
    repository: "CHUG",
    license: "CC BY-NC-SA 4.0 · 数据集原生样本",
    sha256: "9791418cc82af88a49a40dba8d8cb26b6df90cc5e83984b5b01ea18f44581f7c",
    sourceUrl: "https://github.com/shreshthsaini/CHUG",
    expected: "high",
  },
  {
    id: "chug-chain-1m",
    role: "suspect",
    title: "平台一代转码",
    pattern: "1080p / 1 Mbps",
    filename: "CHUG_平台一代转码_1M.webm",
    path: "/open-source-forensics/chug/platform-1m.webm",
    repository: "CHUG",
    license: "CC BY-NC-SA 4.0 · 数据集原生样本",
    sha256: "b34bc37c4ccee62579efe534206acdd5269ad2f91fd85a6911c42b7868c8e8bd",
    sourceUrl: "https://github.com/shreshthsaini/CHUG",
    expected: "high",
  },
  {
    id: "chug-chain-720",
    role: "suspect",
    title: "平台二代降采样",
    pattern: "720p / 0.5 Mbps",
    filename: "CHUG_平台二代降采样_720P.webm",
    path: "/open-source-forensics/chug/platform-720-05m.webm",
    repository: "CHUG",
    license: "CC BY-NC-SA 4.0 · 数据集原生样本",
    sha256: "1f0a4ec7dd38caebe3f7f79087f5b06a123f3deb9451e9ca7baa9810290d2144",
    sourceUrl: "https://github.com/shreshthsaini/CHUG",
    expected: "medium",
  },
  {
    id: "chug-chain-360",
    role: "suspect",
    title: "平台三代低码率",
    pattern: "360p / 0.2 Mbps",
    filename: "CHUG_平台三代低码率_360P.webm",
    path: "/open-source-forensics/chug/platform-360.webm",
    repository: "CHUG",
    license: "CC BY-NC-SA 4.0 · 数据集原生样本",
    sha256: "8c162fdbb37e88937fa710736fec7572201a9f1a6faf1a1bafb08839127cb9e2",
    sourceUrl: "https://github.com/shreshthsaini/CHUG",
    expected: "medium",
  },
];

export function getVideoProject(projectId: VideoProjectId) {
  return VIDEO_SAMPLE_PROJECTS.find((project) => project.id === projectId) ?? VIDEO_SAMPLE_PROJECTS[0];
}

export function getProjectSamples(projectId: VideoProjectId) {
  const project = getVideoProject(projectId);
  const ids = new Set([...project.sourceIds, ...project.suspectIds]);
  return TYPICAL_VIDEO_SAMPLES.filter((sample) => ids.has(sample.id));
}

async function sampleToFile(sample: TypicalVideoSample) {
  const response = await fetch(sample.path);
  if (!response.ok) throw new Error(`样本文件读取失败：${sample.title}`);
  const data = await response.arrayBuffer();
  const digest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", data))).map(value => value.toString(16).padStart(2, "0")).join("");
  if (digest !== sample.sha256) throw new Error(`材料完整性校验失败：${sample.title}`);
  return new File([data], sample.filename, {
    type: sample.path.endsWith(".webm") ? "video/webm" : "video/mp4",
    lastModified: 1_787_200_000_000,
  });
}

export async function loadVideoProjectFiles(projectId: VideoProjectId) {
  const samples = getProjectSamples(projectId);
  const loaded = await Promise.all(samples.map(async (sample) => ({
    sample,
    file: await sampleToFile(sample),
  })));
  return {
    sources: loaded.filter((item) => item.sample.role === "source").map((item) => item.file),
    suspects: loaded.filter((item) => item.sample.role === "suspect").map((item) => item.file),
  };
}
