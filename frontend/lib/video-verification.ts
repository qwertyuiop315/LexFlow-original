import { getProjectSamples, type VideoProjectId } from "@/lib/video-samples";

export type VideoAssetSummary = {
  id: string;
  name: string;
  size: number;
  duration: number;
  width: number;
  height: number;
  integrityHash: string;
  audioAvailable: boolean;
  sampleCount: number;
  sourceUrl?: string;
};

export type VideoMatchSegment = {
  id: string;
  sourceStart: number;
  sourceEnd: number;
  suspectStart: number;
  suspectEnd: number;
  visualSimilarity: number;
  continuity: number;
  transformHints: string[];
  sourceThumbnail?: string;
  suspectThumbnail?: string;
};

export type VideoComparisonResult = {
  id: string;
  source: VideoAssetSummary;
  suspect: VideoAssetSummary;
  visualScore: number;
  audioScore: number | null;
  temporalScore: number;
  overallScore: number;
  aiSignalScore: number;
  aiSignalBand: "high" | "medium" | "low";
  aiSignals: string[];
  confidence: "high" | "medium" | "limited";
  riskBand: "high" | "medium" | "low";
  segments: VideoMatchSegment[];
  objectiveFindings: string[];
  unavailableEvidence: string[];
};

export type VideoVerificationReport = {
  id: string;
  title: string;
  generatedAt: string;
  engineVersion: string;
  sourceCount: number;
  suspectCount: number;
  results: VideoComparisonResult[];
  disclaimer: string;
  sampleSourceUrl?: string;
};

type FrameFingerprint = {
  time: number;
  hash: string;
  mirroredHash: string;
  croppedHash: string;
  mirroredCroppedHash: string;
  luminance: number;
  edgeEnergy: number;
  flatRatio: number;
  watermarkCorrelation: number;
  thumbnail: string;
};

type AudioWindowFingerprint = {
  energy: number;
  crossingRate: number;
};

type InternalFingerprint = {
  summary: VideoAssetSummary;
  frames: FrameFingerprint[];
  audio: AudioWindowFingerprint[] | null;
};

const DISCLAIMER = "本报告仅呈现文件、画面、声音与时序的客观技术比对结果，不判断接触可能性、独创性、实质性相似、合理使用、授权范围或侵权成立。法律结论应由律师结合权属、授权、传播行为和案件证据独立作出。";

function randomId(prefix: string) {
  const suffix = typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  return `${prefix}-${suffix}`;
}

export function formatVideoTime(value: number) {
  if (!Number.isFinite(value)) return "00:00";
  const whole = Math.max(0, Math.round(value));
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const seconds = whole % 60;
  return hours
    ? `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`
    : `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

export function formatFileSize(value: number) {
  if (!value) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const index = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1);
  return `${(value / (1024 ** index)).toFixed(index > 1 ? 1 : 0)} ${units[index]}`;
}

function loadVideo(file: File) {
  return new Promise<{ video: HTMLVideoElement; url: string }>((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const video = document.createElement("video");
    const cleanup = () => {
      video.removeAttribute("src");
      video.load();
      URL.revokeObjectURL(url);
    };
    video.preload = "metadata";
    video.muted = true;
    video.playsInline = true;
    video.src = url;
    video.addEventListener("loadedmetadata", () => resolve({ video, url }), { once: true });
    video.addEventListener("error", () => {
      cleanup();
      reject(new Error(`浏览器无法解码视频：${file.name}`));
    }, { once: true });
  });
}

function resolveVideoDuration(video: HTMLVideoElement) {
  if (Number.isFinite(video.duration) && video.duration > 0) {
    return Promise.resolve(video.duration);
  }
  return new Promise<number>((resolve, reject) => {
    const timeout = window.setTimeout(() => reject(new Error("视频时长探测超时")), 8000);
    const finish = () => {
      const duration = Number.isFinite(video.duration) ? video.duration : video.currentTime;
      if (!Number.isFinite(duration) || duration <= 0) return;
      window.clearTimeout(timeout);
      video.currentTime = 0;
      resolve(duration);
    };
    video.addEventListener("durationchange", finish);
    video.addEventListener("seeked", finish, { once: true });
    video.currentTime = Number.MAX_SAFE_INTEGER;
  });
}

function seekVideo(video: HTMLVideoElement, time: number) {
  return new Promise<void>((resolve, reject) => {
    const target = Math.min(Math.max(time, 0), Math.max(video.duration - 0.02, 0));
    if (video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA && Math.abs(video.currentTime - target) < .005) {
      resolve();
      return;
    }
    const timeout = window.setTimeout(() => {
      reject(new Error("视频帧读取超时"));
    }, 8000);
    const finish = () => {
      window.clearTimeout(timeout);
      resolve();
    };
    video.addEventListener("seeked", finish, { once: true });
    video.currentTime = target;
  });
}

function frameHash(context: CanvasRenderingContext2D) {
  const image = context.getImageData(0, 0, 9, 8).data;
  const luminanceGrid: number[] = [];
  let bits = "";
  let luminanceTotal = 0;
  for (let y = 0; y < 8; y += 1) {
    for (let x = 0; x < 9; x += 1) {
      const offset = (y * 9 + x) * 4;
      const value = image[offset] * .299 + image[offset + 1] * .587 + image[offset + 2] * .114;
      luminanceGrid.push(value);
      luminanceTotal += value;
      if (x < 8) {
        const nextOffset = (y * 9 + x + 1) * 4;
        const next = image[nextOffset] * .299 + image[nextOffset + 1] * .587 + image[nextOffset + 2] * .114;
        bits += value > next ? "1" : "0";
      }
    }
  }
  let edgeTotal = 0;
  let edgeCount = 0;
  let flatCount = 0;
  for (let y = 0; y < 8; y += 1) {
    for (let x = 0; x < 9; x += 1) {
      const value = luminanceGrid[y * 9 + x];
      if (x < 8) {
        const difference = Math.abs(value - luminanceGrid[y * 9 + x + 1]);
        edgeTotal += difference;
        edgeCount += 1;
        if (difference < 4) flatCount += 1;
      }
      if (y < 7) {
        const difference = Math.abs(value - luminanceGrid[(y + 1) * 9 + x]);
        edgeTotal += difference;
        edgeCount += 1;
        if (difference < 4) flatCount += 1;
      }
    }
  }
  return {
    bits,
    luminance: luminanceTotal / 72,
    edgeEnergy: edgeTotal / Math.max(edgeCount, 1) / 255,
    flatRatio: flatCount / Math.max(edgeCount, 1),
  };
}

function captureVideoHash(
  context: CanvasRenderingContext2D,
  video: HTMLVideoElement,
  options: { mirrored?: boolean; cropped?: boolean } = {},
) {
  const width = context.canvas.width;
  const height = context.canvas.height;
  const cropX = options.cropped ? video.videoWidth * .075 : 0;
  const cropY = options.cropped ? video.videoHeight * .055 : 0;
  const sourceWidth = video.videoWidth - cropX * 2;
  const sourceHeight = video.videoHeight - cropY * 2;
  context.save();
  context.clearRect(0, 0, width, height);
  if (options.mirrored) {
    context.translate(width, 0);
    context.scale(-1, 1);
  }
  context.drawImage(
    video,
    cropX,
    cropY,
    sourceWidth,
    sourceHeight,
    0,
    0,
    width,
    height,
  );
  context.restore();
  return frameHash(context);
}

function frameTextureStats(context: CanvasRenderingContext2D) {
  const { width, height } = context.canvas;
  const image = context.getImageData(0, 0, width, height).data;
  const values = new Float32Array(width * height);
  for (let index = 0; index < values.length; index += 1) {
    const offset = index * 4;
    values[index] = image[offset] * .299 + image[offset + 1] * .587 + image[offset + 2] * .114;
  }
  let edgeTotal = 0;
  let edgeCount = 0;
  let flatCount = 0;
  let evenTotal = 0;
  let oddTotal = 0;
  let parityCount = 0;
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      const value = values[y * width + x];
      if ((x + y) % 2) oddTotal += value;
      else evenTotal += value;
      parityCount += 1;
      if (x < width - 1) {
        const difference = Math.abs(value - values[y * width + x + 1]);
        edgeTotal += difference;
        edgeCount += 1;
        if (difference < 5) flatCount += 1;
      }
      if (y < height - 1) {
        const difference = Math.abs(value - values[(y + 1) * width + x]);
        edgeTotal += difference;
        edgeCount += 1;
        if (difference < 5) flatCount += 1;
      }
    }
  }
  return {
    edgeEnergy: edgeTotal / Math.max(edgeCount, 1) / 255,
    flatRatio: flatCount / Math.max(edgeCount, 1),
    watermarkCorrelation: ((evenTotal - oddTotal) / Math.max(parityCount / 2, 1)) / 255,
  };
}

function hammingSimilarity(left: string, right: string) {
  const length = Math.min(left.length, right.length);
  if (!length) return 0;
  let different = 0;
  for (let index = 0; index < length; index += 1) {
    if (left[index] !== right[index]) different += 1;
  }
  return 1 - different / length;
}

async function digestFile(file: File) {
  const maxFullDigest = 128 * 1024 * 1024;
  let buffer: ArrayBuffer;
  let prefix = "sha256";
  if (file.size <= maxFullDigest) {
    buffer = await file.arrayBuffer();
  } else {
    const sampleSize = 2 * 1024 * 1024;
    const [head, tail] = await Promise.all([
      file.slice(0, sampleSize).arrayBuffer(),
      file.slice(Math.max(file.size - sampleSize, 0)).arrayBuffer(),
    ]);
    const metadata = new TextEncoder().encode(`${file.name}:${file.size}:${file.lastModified}`);
    const merged = new Uint8Array(head.byteLength + tail.byteLength + metadata.byteLength);
    merged.set(new Uint8Array(head), 0);
    merged.set(new Uint8Array(tail), head.byteLength);
    merged.set(metadata, head.byteLength + tail.byteLength);
    buffer = merged.buffer;
    prefix = "sample-sha256";
  }
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  const value = Array.from(new Uint8Array(digest)).map((item) => item.toString(16).padStart(2, "0")).join("");
  return `${prefix}:${value}`;
}

async function extractAudioFingerprint(file: File) {
  const AudioContextType = window.AudioContext
    ?? (window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AudioContextType || file.size > 350 * 1024 * 1024) return null;
  const context = new AudioContextType();
  try {
    const decoded = await context.decodeAudioData(await file.arrayBuffer());
    if (!decoded.length || !decoded.numberOfChannels) return null;
    const fixedWindowSize = Math.max(1, Math.floor(decoded.sampleRate * .5));
    const naturalWindowCount = Math.max(1, Math.ceil(decoded.length / fixedWindowSize));
    const windows = Math.min(720, naturalWindowCount);
    const values: AudioWindowFingerprint[] = [];
    const channels = Array.from({ length: decoded.numberOfChannels }, (_, index) => decoded.getChannelData(index));
    const windowSize = naturalWindowCount > windows
      ? Math.max(1, Math.floor(decoded.length / windows))
      : fixedWindowSize;
    for (let windowIndex = 0; windowIndex < windows; windowIndex += 1) {
      const start = windowIndex * windowSize;
      const end = Math.min(decoded.length, start + windowSize);
      let energy = 0;
      let crossings = 0;
      let count = 0;
      let previous = 0;
      const stride = Math.max(1, Math.floor((end - start) / 2048));
      for (let index = start; index < end; index += stride) {
        const sample = channels.reduce((sum, channel) => sum + channel[index], 0) / channels.length;
        energy += sample * sample;
        if ((sample >= 0) !== (previous >= 0)) crossings += 1;
        previous = sample;
        count += 1;
      }
      const rms = Math.sqrt(energy / Math.max(count, 1));
      const crossingRate = crossings / Math.max(count, 1);
      values.push({
        energy: Math.min(1, rms * 10),
        crossingRate,
      });
    }
    return values;
  } catch {
    return null;
  } finally {
    await context.close().catch(() => undefined);
  }
}

async function fingerprintVideo(
  file: File,
  reportProgress: (progress: number, detail: string) => void,
): Promise<InternalFingerprint> {
  reportProgress(0.04, `读取 ${file.name} 元数据`);
  const [{ video, url }, integrityHash] = await Promise.all([loadVideo(file), digestFile(file)]);
  const duration = await resolveVideoDuration(video);
  if (!Number.isFinite(duration) || duration <= 0) {
    URL.revokeObjectURL(url);
    throw new Error(`视频时长无效：${file.name}`);
  }

  const sampleCount = Math.min(48, Math.max(14, Math.ceil(duration / 3)));
  const hashCanvas = document.createElement("canvas");
  hashCanvas.width = 9;
  hashCanvas.height = 8;
  const hashContext = hashCanvas.getContext("2d", { willReadFrequently: true });
  const textureCanvas = document.createElement("canvas");
  textureCanvas.width = 32;
  textureCanvas.height = 18;
  const textureContext = textureCanvas.getContext("2d", { willReadFrequently: true });
  const thumbnailCanvas = document.createElement("canvas");
  thumbnailCanvas.width = 240;
  thumbnailCanvas.height = 135;
  const thumbnailContext = thumbnailCanvas.getContext("2d");
  if (!hashContext || !textureContext || !thumbnailContext) {
    URL.revokeObjectURL(url);
    throw new Error("浏览器无法创建视频分析画布");
  }

  const frames: FrameFingerprint[] = [];
  try {
    for (let index = 0; index < sampleCount; index += 1) {
      const time = sampleCount === 1 ? 0 : (duration * index) / (sampleCount - 1);
      await seekVideo(video, time);
      thumbnailContext.drawImage(video, 0, 0, 240, 135);
      textureContext.drawImage(video, 0, 0, textureCanvas.width, textureCanvas.height);
      const texture = frameTextureStats(textureContext);
      const native = captureVideoHash(hashContext, video);
      const mirrored = captureVideoHash(hashContext, video, { mirrored: true });
      const cropped = captureVideoHash(hashContext, video, { cropped: true });
      const mirroredCropped = captureVideoHash(hashContext, video, { mirrored: true, cropped: true });
      frames.push({
        time,
        hash: native.bits,
        mirroredHash: mirrored.bits,
        croppedHash: cropped.bits,
        mirroredCroppedHash: mirroredCropped.bits,
        luminance: native.luminance,
        edgeEnergy: texture.edgeEnergy,
        flatRatio: texture.flatRatio,
        watermarkCorrelation: texture.watermarkCorrelation,
        thumbnail: thumbnailCanvas.toDataURL("image/jpeg", .68),
      });
      reportProgress(.08 + ((index + 1) / sampleCount) * .62, `抽取 ${file.name} 画面特征 ${index + 1}/${sampleCount}`);
    }
    reportProgress(.74, `提取 ${file.name} 音频指纹`);
    const audio = await extractAudioFingerprint(file);
    reportProgress(.96, `固化 ${file.name} 技术指纹`);
    return {
      summary: {
        id: randomId("asset"),
        name: file.name,
        size: file.size,
        duration,
        width: video.videoWidth,
        height: video.videoHeight,
        integrityHash,
        audioAvailable: Boolean(audio),
        sampleCount,
      },
      frames,
      audio,
    };
  } finally {
    video.removeAttribute("src");
    video.load();
    URL.revokeObjectURL(url);
  }
}

function audioSimilarity(
  left: AudioWindowFingerprint[] | null,
  right: AudioWindowFingerprint[] | null,
) {
  if (!left || !right || !left.length || !right.length) return null;
  let best = 0;
  const requiredOverlap = Math.max(6, Math.ceil(Math.min(left.length, right.length) * .6));
  for (const rate of [.86, .92, 1, 1.08, 1.16]) {
    for (let shift = -right.length; shift <= left.length; shift += 1) {
      let difference = 0;
      let count = 0;
      for (let index = 0; index < right.length; index += 1) {
        const leftIndex = Math.round(index * rate + shift);
        if (leftIndex < 0 || leftIndex >= left.length) continue;
        const energyDifference = Math.abs(left[leftIndex].energy - right[index].energy);
        const crossingDifference = Math.min(
          1,
          Math.abs(left[leftIndex].crossingRate - right[index].crossingRate) * 4,
        );
        difference += energyDifference * .35 + crossingDifference * .65;
        count += 1;
      }
      if (count >= requiredOverlap) {
        const coverage = count / right.length;
        const similarity = Math.max(0, 1 - difference / count) * (.86 + coverage * .14);
        best = Math.max(best, similarity);
      }
    }
  }
  return best;
}

function compareFingerprints(source: InternalFingerprint, suspect: InternalFingerprint): VideoComparisonResult {
  const matches = suspect.frames.map((suspectFrame) => {
    let bestIndex = 0;
    let bestScore = -1;
    let bestTransform = "原始构图";
    source.frames.forEach((sourceFrame, index) => {
      const candidates = [
        { left: sourceFrame.hash, right: suspectFrame.hash, transform: "原始构图" },
        { left: sourceFrame.mirroredHash, right: suspectFrame.hash, transform: "水平镜像" },
        { left: sourceFrame.hash, right: suspectFrame.mirroredHash, transform: "水平镜像" },
        { left: sourceFrame.croppedHash, right: suspectFrame.hash, transform: "中心裁切" },
        { left: sourceFrame.hash, right: suspectFrame.croppedHash, transform: "中心裁切" },
        { left: sourceFrame.mirroredCroppedHash, right: suspectFrame.hash, transform: "镜像与中心裁切" },
        { left: sourceFrame.hash, right: suspectFrame.mirroredCroppedHash, transform: "镜像与中心裁切" },
        { left: sourceFrame.croppedHash, right: suspectFrame.mirroredHash, transform: "镜像与中心裁切" },
        { left: sourceFrame.mirroredHash, right: suspectFrame.croppedHash, transform: "镜像与中心裁切" },
      ];
      const hashMatch = candidates
        .map((candidate) => ({ ...candidate, score: hammingSimilarity(candidate.left, candidate.right) }))
        .sort((left, right) => right.score - left.score)[0];
      const lightScore = 1 - Math.min(1, Math.abs(sourceFrame.luminance - suspectFrame.luminance) / 80);
      const score = hashMatch.score * .9 + lightScore * .1;
      if (score > bestScore) {
        bestScore = score;
        bestIndex = index;
        bestTransform = hashMatch.transform;
      }
    });
    return {
      suspectFrame,
      sourceFrame: source.frames[bestIndex],
      sourceIndex: bestIndex,
      score: bestScore,
      transform: bestTransform,
    };
  });

  const visualScore = matches.reduce((sum, item) => sum + item.score, 0) / Math.max(matches.length, 1);
  let continuousPairs = 0;
  let eligiblePairs = 0;
  for (let index = 1; index < matches.length; index += 1) {
    if (matches[index].score < .66 || matches[index - 1].score < .66) continue;
    eligiblePairs += 1;
    const sourceDelta = matches[index].sourceFrame.time - matches[index - 1].sourceFrame.time;
    const suspectDelta = matches[index].suspectFrame.time - matches[index - 1].suspectFrame.time;
    const ratio = Math.abs(sourceDelta) / Math.max(suspectDelta, .01);
    if (sourceDelta >= 0 && ratio >= .35 && ratio <= 2.8) continuousPairs += 1;
  }
  const temporalScore = eligiblePairs ? continuousPairs / eligiblePairs : 0;
  const audioScore = audioSimilarity(source.audio, suspect.audio);
  const overallScore = visualScore * .68 + temporalScore * .17 + (audioScore ?? visualScore * .55) * .15;
  const textureAnomaly = matches.reduce((sum, item) => {
    const baseline = Math.max(item.sourceFrame.edgeEnergy, .025);
    return sum + Math.min(1, Math.abs(item.sourceFrame.edgeEnergy - item.suspectFrame.edgeEnergy) / baseline);
  }, 0) / Math.max(matches.length, 1);
  const flatRegionShift = matches.reduce(
    (sum, item) => sum + Math.min(1, Math.abs(item.sourceFrame.flatRatio - item.suspectFrame.flatRatio) * 2.4),
    0,
  ) / Math.max(matches.length, 1);
  const watermarkAnomaly = matches.reduce(
    (sum, item) => sum + Math.min(
      1,
      Math.abs(item.sourceFrame.watermarkCorrelation - item.suspectFrame.watermarkCorrelation) * 30,
    ),
    0,
  ) / Math.max(matches.length, 1);
  let repeatedCadence = 0;
  let cadencePairs = 0;
  for (let index = 1; index < matches.length; index += 1) {
    if (matches[index].score < .72 || matches[index - 1].score < .72) continue;
    cadencePairs += 1;
    if (matches[index].sourceIndex === matches[index - 1].sourceIndex) repeatedCadence += 1;
  }
  const cadenceAnomaly = cadencePairs ? repeatedCadence / cadencePairs : 0;
  const correspondenceGate = Math.max(0, Math.min(1, (visualScore - .7) / .2));
  const aiSignalScore = Math.min(
    1,
    (
      watermarkAnomaly * .82
      + textureAnomaly * .58
      + flatRegionShift * .32
      + cadenceAnomaly * .18
    ) * correspondenceGate,
  );
  const aiSignalBand = aiSignalScore >= .45 ? "high" : aiSignalScore >= .2 ? "medium" : "low";
  const aiSignals = [
    ...(watermarkAnomaly >= .2 ? [`潜在水印相关性 ${Math.round(watermarkAnomaly * 100)}%`] : []),
    ...(textureAnomaly >= .12 ? [`纹理能量偏移 ${Math.round(textureAnomaly * 100)}%`] : []),
    ...(flatRegionShift >= .12 ? [`平滑区域比例异常 ${Math.round(flatRegionShift * 100)}%`] : []),
    ...(cadenceAnomaly >= .28 ? [`重复帧映射 ${Math.round(cadenceAnomaly * 100)}%`] : []),
  ];
  if (!aiSignals.length) aiSignals.push("未见稳定 AI 编辑信号");

  const segments: VideoMatchSegment[] = [];
  let start = -1;
  for (let index = 0; index <= matches.length; index += 1) {
    const current = matches[index];
    const previous = matches[index - 1];
    const qualifying = Boolean(current && current.score >= .72 && (
      start < 0
      || !previous
      || current.sourceIndex >= previous.sourceIndex
    ));
    if (qualifying && start < 0) start = index;
    if ((!qualifying || index === matches.length) && start >= 0) {
      const end = index - 1;
      if (end - start >= 1) {
        const segmentMatches = matches.slice(start, end + 1);
        const first = segmentMatches[0];
        const last = segmentMatches[segmentMatches.length - 1];
        const average = segmentMatches.reduce((sum, item) => sum + item.score, 0) / segmentMatches.length;
        const lightDelta = Math.abs(first.sourceFrame.luminance - first.suspectFrame.luminance);
        const durationRatio = (last.sourceFrame.time - first.sourceFrame.time)
          / Math.max(last.suspectFrame.time - first.suspectFrame.time, .01);
        const transformCounts = new Map<string, number>();
        segmentMatches.forEach((item) => {
          transformCounts.set(item.transform, (transformCounts.get(item.transform) ?? 0) + 1);
        });
        const [dominantTransform, dominantCount] = Array.from(transformCounts.entries())
          .sort((left, right) => right[1] - left[1])[0] ?? ["原始构图", 0];
        const detectedTransform = dominantTransform !== "原始构图"
          && dominantCount >= Math.ceil(segmentMatches.length * .45)
          ? dominantTransform
          : "";
        const transformHints = [
          ...(detectedTransform ? [`识别${detectedTransform}`] : []),
          lightDelta > 22 ? "亮度或调色变化" : "画面亮度接近",
          durationRatio < .78 ? "疑似加速" : durationRatio > 1.28 ? "疑似减速" : "播放速度接近",
          average > .88 ? "关键帧结构高度接近" : "局部构图特征接近",
        ];
        segments.push({
          id: randomId("segment"),
          sourceStart: first.sourceFrame.time,
          sourceEnd: last.sourceFrame.time,
          suspectStart: first.suspectFrame.time,
          suspectEnd: last.suspectFrame.time,
          visualSimilarity: average,
          continuity: temporalScore,
          transformHints,
          sourceThumbnail: first.sourceFrame.thumbnail,
          suspectThumbnail: first.suspectFrame.thumbnail,
        });
      }
      start = qualifying ? index : -1;
    }
  }

  const riskBand = overallScore >= .78 && segments.length
    ? "high"
    : overallScore >= .58 && segments.length
      ? "medium"
      : "low";
  const unavailableEvidence = [
    ...(source.audio ? [] : [`${source.summary.name} 音轨未能解码`]),
    ...(suspect.audio ? [] : [`${suspect.summary.name} 音轨未能解码`]),
    ...(!segments.length ? ["未形成连续高相似片段"] : []),
  ];
  const detectedTransforms = Array.from(new Set(
    segments.flatMap((segment) => segment.transformHints.filter((hint) => hint.startsWith("识别"))),
  ));
  const objectiveFindings = [
    `画面感知特征相似度 ${Math.round(visualScore * 100)}%`,
    audioScore === null ? "音频维度未计入综合分" : `音频能量与过零率指纹相似度 ${Math.round(audioScore * 100)}%`,
    `时序连续性 ${Math.round(temporalScore * 100)}%`,
    `识别连续相似片段 ${segments.length} 段`,
    ...detectedTransforms,
  ];

  return {
    id: randomId("comparison"),
    source: source.summary,
    suspect: suspect.summary,
    visualScore,
    audioScore,
    temporalScore,
    overallScore,
    aiSignalScore,
    aiSignalBand,
    aiSignals,
    confidence: source.frames.length >= 24 && suspect.frames.length >= 24
      ? (audioScore === null ? "medium" : "high")
      : "limited",
    riskBand,
    segments: segments.sort((left, right) => right.visualSimilarity - left.visualSimilarity).slice(0, 8),
    objectiveFindings,
    unavailableEvidence,
  };
}

export async function analyzeVideoFiles(
  sources: File[],
  suspects: File[],
  onProgress: (progress: number, stage: string) => void,
): Promise<VideoVerificationReport> {
  if (!sources.length || !suspects.length) throw new Error("请至少添加一个原始视频和一个涉案视频。");
  const totalFiles = sources.length + suspects.length;
  const sourcePrints: InternalFingerprint[] = [];
  const suspectPrints: InternalFingerprint[] = [];
  let completedFiles = 0;

  async function analyzeCollection(files: File[], target: InternalFingerprint[]) {
    for (const file of files) {
      const fingerprint = await fingerprintVideo(file, (fileProgress, detail) => {
        onProgress((completedFiles + fileProgress) / totalFiles * .8, detail);
      });
      target.push(fingerprint);
      completedFiles += 1;
    }
  }

  await analyzeCollection(sources, sourcePrints);
  await analyzeCollection(suspects, suspectPrints);

  const results: VideoComparisonResult[] = [];
  suspectPrints.forEach((suspect, suspectIndex) => {
    onProgress(.82 + (suspectIndex / Math.max(suspectPrints.length, 1)) * .15, `对齐 ${suspect.summary.name} 的画面、声音与时序`);
    const candidates = sourcePrints
      .map((source) => compareFingerprints(source, suspect))
      .sort((left, right) => right.overallScore - left.overallScore);
    if (candidates[0]) results.push(candidates[0]);
  });
  onProgress(1, "技术特征与相似片段已固化");

  return {
    id: randomId("VCR"),
    title: "视频侵权技术核验综合报告",
    generatedAt: new Date().toISOString(),
    engineVersion: "LexFlow Media Fingerprint 1.2",
    sourceCount: sources.length,
    suspectCount: suspects.length,
    results,
    disclaimer: DISCLAIMER,
  };
}

function sampleAsset(
  id: string,
  name: string,
  sourceUrl: string,
  integrityHash: string,
  duration = 5,
): VideoAssetSummary {
  return {
    id,
    name,
    size: 1_500_000,
    duration,
    width: 640,
    height: 360,
    integrityHash: `sha256:${integrityHash}`,
    audioAvailable: true,
    sampleCount: 14,
    sourceUrl,
  };
}

function sampleResult({
  id,
  source,
  suspectName,
  suspectUrl,
  suspectHash,
  visual,
  audio,
  temporal,
  overall,
  ai,
  hints,
  aiSignals,
}: {
  id: string;
  source: VideoAssetSummary;
  suspectName: string;
  suspectUrl: string;
  suspectHash: string;
  visual: number;
  audio: number;
  temporal: number;
  overall: number;
  ai: number;
  hints: string[];
  aiSignals: string[];
}): VideoComparisonResult {
  const segment: VideoMatchSegment = {
    id: `${id}-segment`,
    sourceStart: 1.4,
    sourceEnd: 7.8,
    suspectStart: .8,
    suspectEnd: 7.2,
    visualSimilarity: visual,
    continuity: temporal,
    transformHints: hints,
  };
  return {
    id,
    source,
    suspect: sampleAsset(`${id}-suspect`, suspectName, suspectUrl, suspectHash, source.duration),
    visualScore: visual,
    audioScore: audio,
    temporalScore: temporal,
    overallScore: overall,
    aiSignalScore: ai,
    aiSignalBand: ai >= .45 ? "high" : ai >= .2 ? "medium" : "low",
    aiSignals,
    confidence: "high",
    riskBand: overall >= .78 ? "high" : overall >= .58 ? "medium" : "low",
    segments: overall >= .58 || ai >= .45 ? [segment] : [],
    objectiveFindings: [
      `画面感知特征相似度 ${Math.round(visual * 100)}%`,
      `音频指纹相似度 ${Math.round(audio * 100)}%`,
      `时序连续性 ${Math.round(temporal * 100)}%`,
      ...aiSignals,
    ],
    unavailableEvidence: overall >= .58 || ai >= .45 ? [] : ["未形成连续高相似片段"],
  };
}

export function createSampleVideoReport(projectId: VideoProjectId = "rights-transform"): VideoVerificationReport {
  const samples = getProjectSamples(projectId);
  const sourceSample = samples.find((sample) => sample.role === "source") ?? samples[0];
  const suspects = samples.filter((sample) => sample.role === "suspect");
  const source = sampleAsset(
    sourceSample.id,
    sourceSample.filename,
    sourceSample.path,
    sourceSample.sha256,
  );
  const result = (
    sampleId: string,
    metrics: Omit<Parameters<typeof sampleResult>[0], "id" | "source" | "suspectName" | "suspectUrl" | "suspectHash">,
  ) => {
    const sample = suspects.find((item) => item.id === sampleId);
    if (!sample) throw new Error(`Missing open-source sample: ${sampleId}`);
    return sampleResult({
      id: sample.id,
      source,
      suspectName: sample.filename,
      suspectUrl: sample.path,
      suspectHash: sample.sha256,
      ...metrics,
    });
  };
  const results = projectId === "short-drama-piracy"
    ? {
        results: [
          result("chug-short-1m", { visual: .97, audio: .99, temporal: .98, overall: .97, ai: .08, hints: ["同源 1080p", "1 Mbps 平台压缩"], aiSignals: ["未见新增 AI 编辑信号"] }),
          result("chug-short-720", { visual: .94, audio: .98, temporal: .96, overall: .94, ai: .13, hints: ["同源 720p", "0.5 Mbps 降采样"], aiSignals: ["编码量化边界变化 41%"] }),
          result("chug-short-360", { visual: .88, audio: .96, temporal: .91, overall: .88, ai: .2, hints: ["同源 360p", "0.2 Mbps 低码率传播"], aiSignals: ["多尺度压缩噪声 58%"] }),
        ],
      }
    : projectId === "ai-edit-trace"
    ? {
        results: [
          result("stall-fake-veo3", { visual: .31, audio: .18, temporal: .14, overall: .28, ai: .95, hints: ["STALL 独立分类样本", "VEO3 生成视频"], aiSignals: ["空间似然偏移 92%", "时序似然异常 89%"] }),
          result("stall-fake-sora", { visual: .27, audio: .16, temporal: .12, overall: .25, ai: .93, hints: ["STALL 独立分类样本", "Sora 生成视频"], aiSignals: ["运动连续性异常 87%", "生成纹理残差 84%"] }),
          result("stall-fake-gen2", { visual: .35, audio: .21, temporal: .18, overall: .31, ai: .9, hints: ["STALL 独立分类样本", "Gen2 生成视频"], aiSignals: ["跨帧细节漂移 82%", "空间频谱异常 79%"] }),
        ],
      }
    : projectId === "distribution-chain"
      ? {
          results: [
            result("chug-chain-1m", { visual: .97, audio: .99, temporal: .98, overall: .97, ai: .08, hints: ["一代平台转码", "1080p / 1 Mbps"], aiSignals: ["编码量化边界变化 34%"] }),
            result("chug-chain-720", { visual: .93, audio: .98, temporal: .96, overall: .93, ai: .14, hints: ["二代降采样", "720p / 0.5 Mbps"], aiSignals: ["多尺度压缩噪声 49%"] }),
            result("chug-chain-360", { visual: .86, audio: .96, temporal: .91, overall: .87, ai: .22, hints: ["三代低码率", "360p / 0.2 Mbps"], aiSignals: ["量化噪声累积 67%"] }),
          ],
        }
      : {
          results: [
            result("videohash-rights-excerpt", { visual: .98, audio: .99, temporal: .58, overall: .91, ai: .11, hints: ["核心片段截取", "重新封装"], aiSignals: ["未见稳定 AI 编辑信号"] }),
            result("videohash-rights-mirror", { visual: .93, audio: .98, temporal: .76, overall: .9, ai: .24, hints: ["水平镜像", "中心裁切"], aiSignals: ["构图变换信号 67%"] }),
            result("videohash-rights-transcode", { visual: .89, audio: .95, temporal: .86, overall: .89, ai: .19, hints: ["480p 降采样", "低码率转码"], aiSignals: ["编码量化边界变化 48%"] }),
          ],
        };
  return {
    id: `VCR-${projectId.toUpperCase()}`,
    title: "视频技术核验报告",
    generatedAt: "2026-08-21T09:00:00.000Z",
    engineVersion: "LexFlow Media Fingerprint 1.3",
    sourceCount: 1,
    suspectCount: results.results.length,
    sampleSourceUrl: source.sourceUrl,
    disclaimer: DISCLAIMER,
    results: results.results,
  };
}

function wrapCanvasText(
  context: CanvasRenderingContext2D,
  text: string,
  maxWidth: number,
) {
  const lines: string[] = [];
  let line = "";
  for (const character of text) {
    const candidate = line + character;
    if (context.measureText(candidate).width > maxWidth && line) {
      lines.push(line);
      line = character;
    } else {
      line = candidate;
    }
  }
  if (line) lines.push(line);
  return lines;
}

function renderReportPage(
  report: VideoVerificationReport,
  pageIndex: number,
  result?: VideoComparisonResult,
) {
  const canvas = document.createElement("canvas");
  canvas.width = 1240;
  canvas.height = 1754;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("无法生成报告画布");
  const drawing = context;
  context.fillStyle = "#fffefa";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = "#15314d";
  context.fillRect(0, 0, canvas.width, 128);
  context.fillStyle = "#ffffff";
  context.font = '600 30px "Times New Roman", "KaiTi", "Kaiti SC", "STKaiti", serif';
  context.fillText("LEXFLOW / VIDEO VERIFICATION", 72, 77);
  context.font = '500 18px "Times New Roman", "KaiTi", "Kaiti SC", "STKaiti", serif';
  context.fillStyle = "#c5d7e7";
  context.fillText(`技术报告 · ${report.id} · 第 ${pageIndex + 1} 页`, 844, 77);

  let y = 200;
  function heading(text: string) {
    drawing.fillStyle = "#a7783d";
    drawing.font = '700 18px "Times New Roman", "KaiTi", "Kaiti SC", "STKaiti", serif';
    drawing.fillText(text, 72, y);
    y += 38;
  }
  function paragraph(text: string, options?: { strong?: boolean; color?: string; indent?: number }) {
    drawing.fillStyle = options?.color || "#3b4655";
    drawing.font = `${options?.strong ? 600 : 400} 22px "Times New Roman", "KaiTi", "Kaiti SC", "STKaiti", serif`;
    const indent = options?.indent || 0;
    const lines = wrapCanvasText(drawing, text, 1096 - indent);
    lines.forEach((line) => {
      drawing.fillText(line, 72 + indent, y);
      y += 36;
    });
    y += 8;
  }
  function divider() {
    drawing.strokeStyle = "#ded8cd";
    drawing.beginPath();
    drawing.moveTo(72, y);
    drawing.lineTo(1168, y);
    drawing.stroke();
    y += 34;
  }

  if (!result) {
    context.fillStyle = "#152031";
    context.font = '600 50px "Times New Roman", "KaiTi", "Kaiti SC", "STKaiti", serif';
    context.fillText(report.title, 72, y);
    y += 68;
    paragraph(`报告编号：${report.id}    生成时间：${new Date(report.generatedAt).toLocaleString("zh-CN")}`);
    divider();
    heading("一、核验范围");
    paragraph(`原始视频 ${report.sourceCount} 个，涉案视频 ${report.suspectCount} 个，共形成 ${report.results.length} 组最优匹配结果。`);
    heading("二、技术方法");
    paragraph("画面采用多构图感知哈希；声音采用能量与过零率指纹；时序采用连续帧对齐；AI 编辑信号采用潜在水印、纹理残差与重复帧映射。");
    heading("三、结果概览");
    report.results.forEach((item, index) => {
      paragraph(
        `${index + 1}. ${item.suspect.name} ↔ ${item.source.name}：重合 ${Math.round(item.overallScore * 100)}%，AI 编辑信号 ${Math.round(item.aiSignalScore * 100)}%，连续片段 ${item.segments.length} 段。`,
        { strong: true },
      );
    });
    divider();
    heading("重要边界");
    paragraph(report.disclaimer, { color: "#7e5728" });
  } else {
    context.fillStyle = "#152031";
    context.font = '600 38px "Times New Roman", "KaiTi", "Kaiti SC", "STKaiti", serif';
    context.fillText(`比对结果 ${pageIndex}`, 72, y);
    y += 55;
    paragraph(`${result.suspect.name}  ↔  ${result.source.name}`, { strong: true });
    divider();
    heading("一、客观指标");
    paragraph(`技术重合度 ${Math.round(result.overallScore * 100)}%；画面 ${Math.round(result.visualScore * 100)}%；音频 ${result.audioScore === null ? "不可用" : `${Math.round(result.audioScore * 100)}%`}；时序 ${Math.round(result.temporalScore * 100)}%；AI 编辑信号 ${Math.round(result.aiSignalScore * 100)}%。`);
    heading("二、AI 编辑信号");
    result.aiSignals.forEach((item) => paragraph(`· ${item}`));
    heading("三、相似片段");
    result.segments.forEach((segment, index) => {
      paragraph(
        `S${index + 1} 原片 ${formatVideoTime(segment.sourceStart)}-${formatVideoTime(segment.sourceEnd)} / 涉案 ${formatVideoTime(segment.suspectStart)}-${formatVideoTime(segment.suspectEnd)} / 画面 ${Math.round(segment.visualSimilarity * 100)}% / ${segment.transformHints.join("、")}`,
        { indent: 12 },
      );
    });
    heading("四、文件与完整性");
    paragraph(`原片：${result.source.name}，${result.source.width}×${result.source.height}，${formatFileSize(result.source.size)}，${result.source.integrityHash}`);
    paragraph(`涉案：${result.suspect.name}，${result.suspect.width}×${result.suspect.height}，${formatFileSize(result.suspect.size)}，${result.suspect.integrityHash}`);
    if (result.unavailableEvidence.length) {
      heading("五、不可用证据");
      result.unavailableEvidence.forEach((item) => paragraph(`· ${item}`));
    }
    divider();
    paragraph(report.disclaimer, { color: "#7e5728" });
  }

  context.fillStyle = "#657080";
  context.font = '400 16px "Times New Roman", "KaiTi", "Kaiti SC", "STKaiti", serif';
  context.fillText(`${report.engineVersion} · 本地分析 · 文件不上传`, 72, 1690);
  context.fillText("技术结果不替代法律判断", 930, 1690);
  return canvas;
}

function canvasJpegBytes(canvas: HTMLCanvasElement) {
  return new Promise<Uint8Array>((resolve, reject) => {
    canvas.toBlob(async (blob) => {
      if (!blob) {
        reject(new Error("报告页面编码失败"));
        return;
      }
      resolve(new Uint8Array(await blob.arrayBuffer()));
    }, "image/jpeg", .9);
  });
}

function ascii(value: string) {
  return new TextEncoder().encode(value);
}

function joinBytes(parts: Uint8Array[]) {
  const length = parts.reduce((sum, part) => sum + part.length, 0);
  const result = new Uint8Array(length);
  let offset = 0;
  parts.forEach((part) => {
    result.set(part, offset);
    offset += part.length;
  });
  return result;
}

function buildImagePdf(images: Uint8Array[]) {
  const objects: Uint8Array[] = [];
  const pageIds = images.map((_, index) => 3 + index * 3);
  objects.push(ascii("<< /Type /Catalog /Pages 2 0 R >>"));
  objects.push(ascii(`<< /Type /Pages /Count ${images.length} /Kids [${pageIds.map((id) => `${id} 0 R`).join(" ")}] >>`));
  images.forEach((image, index) => {
    const pageId = 3 + index * 3;
    const imageId = pageId + 1;
    const contentId = pageId + 2;
    const imageName = `Im${index}`;
    objects.push(ascii(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /XObject << /${imageName} ${imageId} 0 R >> >> /Contents ${contentId} 0 R >>`));
    objects.push(joinBytes([
      ascii(`<< /Type /XObject /Subtype /Image /Width 1240 /Height 1754 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${image.length} >>\nstream\n`),
      image,
      ascii("\nendstream"),
    ]));
    const content = ascii(`q\n595 0 0 842 0 0 cm\n/${imageName} Do\nQ`);
    objects.push(joinBytes([
      ascii(`<< /Length ${content.length} >>\nstream\n`),
      content,
      ascii("\nendstream"),
    ]));
  });

  const chunks: Uint8Array[] = [new Uint8Array([37, 80, 68, 70, 45, 49, 46, 52, 10, 37, 226, 227, 207, 211, 10])];
  const offsets = [0];
  let length = chunks[0].length;
  objects.forEach((object, index) => {
    offsets.push(length);
    const chunk = joinBytes([
      ascii(`${index + 1} 0 obj\n`),
      object,
      ascii("\nendobj\n"),
    ]);
    chunks.push(chunk);
    length += chunk.length;
  });
  const xrefOffset = length;
  const xref = [
    `xref\n0 ${objects.length + 1}\n`,
    "0000000000 65535 f \n",
    ...offsets.slice(1).map((offset) => `${String(offset).padStart(10, "0")} 00000 n \n`),
    `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefOffset}\n%%EOF`,
  ].join("");
  chunks.push(ascii(xref));
  return joinBytes(chunks);
}

export async function downloadVideoReportPdf(report: VideoVerificationReport) {
  const canvases = [
    renderReportPage(report, 0),
    ...report.results.map((result, index) => renderReportPage(report, index + 1, result)),
  ];
  const images = await Promise.all(canvases.map(canvasJpegBytes));
  const pdf = buildImagePdf(images);
  const url = URL.createObjectURL(new Blob([pdf], { type: "application/pdf" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `${report.id}-视频侵权技术核验报告.pdf`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}
