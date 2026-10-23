import { copyFile, mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";
import { remuxWebm } from "./remux-webm-media.mjs";

const scriptDirectory = path.dirname(fileURLToPath(import.meta.url));
const publicDirectory = path.resolve(scriptDirectory, "../public");
const outputDirectory = path.join(publicDirectory, "open-source-forensics/derived");
const baseUrl = process.env.LEXFLOW_SAMPLE_BASE_URL || "http://127.0.0.1:3000";
const requested = new Set(
  (process.env.LEXFLOW_OPEN_SOURCE_VARIANTS || "")
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean),
);

const copyJobs = [
  {
    filename: "short-drama-platform-repost.webm",
    source: "open-source-forensics/idforge/face_rvc_textmismatch_1.webm",
  },
];

const renderJobs = [
  {
    filename: "short-drama-vertical-record.webm",
    input: "/open-source-forensics/idforge/face_rvc_textmismatch_1.webm",
    mode: "vertical-record",
    width: 360,
    height: 640,
    bitrate: 520_000,
    fps: 24,
    duration: 5,
  },
  {
    filename: "short-drama-mirror-recut.webm",
    input: "/open-source-forensics/idforge/face_rvc_textmismatch_1.webm",
    mode: "mirror-crop",
    width: 640,
    height: 360,
    bitrate: 680_000,
    fps: 24,
    duration: 5,
    playbackRate: 1.08,
  },
  {
    filename: "rights-excerpt.webm",
    input: "/open-source-forensics/videohash/rocket.webm",
    mode: "native",
    width: 640,
    height: 360,
    bitrate: 800_000,
    fps: 24,
    start: 1,
    duration: 4,
  },
  {
    filename: "rights-mirror-crop.webm",
    input: "/open-source-forensics/videohash/rocket.webm",
    mode: "mirror-crop",
    width: 640,
    height: 360,
    bitrate: 620_000,
    fps: 24,
    duration: 5,
  },
  {
    filename: "rights-platform-transcode.webm",
    input: "/open-source-forensics/videohash/rocket.webm",
    mode: "platform",
    width: 480,
    height: 270,
    bitrate: 300_000,
    fps: 20,
    duration: 5,
  },
  {
    filename: "ai-interpolated.webm",
    input: "/open-source-forensics/hidf/57.webm",
    mode: "interpolated",
    width: 640,
    height: 360,
    bitrate: 760_000,
    fps: 24,
    duration: 5,
  },
  {
    filename: "ai-local-reconstruction.webm",
    input: "/open-source-forensics/hidf/57.webm",
    mode: "local-reconstruction",
    width: 640,
    height: 360,
    bitrate: 720_000,
    fps: 24,
    duration: 5,
  },
  {
    filename: "ai-speed-reframe.webm",
    input: "/open-source-forensics/hidf/57.webm",
    mode: "reframe",
    width: 640,
    height: 360,
    bitrate: 600_000,
    fps: 20,
    duration: 5,
    playbackRate: 1.16,
  },
  {
    filename: "platform-generation-1.webm",
    input: "/open-source-forensics/multimodal-detector/aaa.webm",
    mode: "platform",
    width: 480,
    height: 270,
    bitrate: 360_000,
    fps: 22,
    duration: 5,
  },
  {
    filename: "platform-generation-2.webm",
    input: "/open-source-forensics/derived/platform-generation-1.webm",
    mode: "platform",
    width: 360,
    height: 202,
    bitrate: 220_000,
    fps: 18,
    duration: 5,
  },
  {
    filename: "platform-ai-repair.webm",
    input: "/open-source-forensics/derived/platform-generation-2.webm",
    mode: "repair",
    width: 640,
    height: 360,
    bitrate: 620_000,
    fps: 24,
    duration: 5,
  },
];

function selected(filename) {
  return requested.size === 0 || requested.has(filename);
}

async function renderVariant(browser, job) {
  const page = await browser.newPage({ acceptDownloads: true });
  page.setDefaultTimeout(120_000);
  try {
    await page.goto(baseUrl, { waitUntil: "domcontentloaded" });
    const downloadPromise = page.waitForEvent("download", { timeout: 120_000 });
    const metadata = await page.evaluate(async (configuration) => {
      const source = document.createElement("video");
      source.src = configuration.input;
      source.preload = "auto";
      source.playsInline = true;
      document.body.appendChild(source);
      await new Promise((resolve, reject) => {
        source.addEventListener("loadeddata", resolve, { once: true });
        source.addEventListener("error", () => reject(new Error(`Cannot decode ${configuration.input}`)), { once: true });
      });

      const start = Math.min(configuration.start || 0, Math.max(source.duration - .1, 0));
      const sourceDuration = Math.min(configuration.duration, Math.max(source.duration - start, .25));
      const playbackRate = configuration.playbackRate || 1;
      const wallDuration = sourceDuration / playbackRate;
      source.currentTime = start;
      await new Promise((resolve) => source.addEventListener("seeked", resolve, { once: true }));
      source.playbackRate = playbackRate;

      const canvas = document.createElement("canvas");
      canvas.width = configuration.width;
      canvas.height = configuration.height;
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Canvas unavailable");
      const previous = document.createElement("canvas");
      previous.width = configuration.width;
      previous.height = configuration.height;
      const previousContext = previous.getContext("2d");
      let previousReady = false;

      const audioContext = new AudioContext();
      await audioContext.resume();
      const destination = audioContext.createMediaStreamDestination();
      const mediaSource = audioContext.createMediaElementSource(source);
      mediaSource.connect(destination);
      const stream = new MediaStream([
        ...canvas.captureStream(configuration.fps).getVideoTracks(),
        ...destination.stream.getAudioTracks(),
      ]);
      const mime = ["video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm"]
        .find((candidate) => MediaRecorder.isTypeSupported(candidate));
      if (!mime) throw new Error("WebM recorder unavailable");
      const recorder = new MediaRecorder(stream, {
        mimeType: mime,
        videoBitsPerSecond: configuration.bitrate,
        audioBitsPerSecond: 96_000,
      });
      const chunks = [];
      recorder.addEventListener("dataavailable", (event) => {
        if (event.data.size) chunks.push(event.data);
      });
      const stopped = new Promise((resolve) => recorder.addEventListener("stop", resolve, { once: true }));

      function coverRect(targetWidth, targetHeight, zoom = 1) {
        const sourceRatio = source.videoWidth / source.videoHeight;
        const targetRatio = targetWidth / targetHeight;
        let sw = source.videoWidth;
        let sh = source.videoHeight;
        if (sourceRatio > targetRatio) sw = sh * targetRatio;
        else sh = sw / targetRatio;
        sw /= zoom;
        sh /= zoom;
        return {
          sx: (source.videoWidth - sw) / 2,
          sy: (source.videoHeight - sh) / 2,
          sw,
          sh,
        };
      }

      function drawCover(targetX = 0, targetY = 0, targetWidth = canvas.width, targetHeight = canvas.height, options = {}) {
        const crop = coverRect(targetWidth, targetHeight, options.zoom || 1);
        context.save();
        context.filter = options.filter || "none";
        if (options.mirror) {
          context.translate(targetX + targetWidth, targetY);
          context.scale(-1, 1);
          context.drawImage(source, crop.sx, crop.sy, crop.sw, crop.sh, 0, 0, targetWidth, targetHeight);
        } else {
          context.drawImage(source, crop.sx, crop.sy, crop.sw, crop.sh, targetX, targetY, targetWidth, targetHeight);
        }
        context.restore();
      }

      function drawFrame() {
        context.save();
        context.globalAlpha = 1;
        context.filter = "none";
        context.fillStyle = "#080b0a";
        context.fillRect(0, 0, canvas.width, canvas.height);
        if (configuration.mode === "vertical-record") {
          const targetHeight = Math.round(canvas.width * .5625);
          const targetY = Math.round((canvas.height - targetHeight) / 2);
          drawCover(0, targetY, canvas.width, targetHeight);
          context.fillStyle = "#eef1ec";
          context.fillRect(0, 0, canvas.width, 54);
          context.fillStyle = "#16221c";
          context.font = "600 15px sans-serif";
          context.fillText("FORENSIC EVIDENCE", 18, 33);
          context.fillStyle = "rgba(238,241,236,.92)";
          context.fillRect(0, canvas.height - 72, canvas.width, 72);
          context.fillStyle = "#223029";
          context.font = "600 13px sans-serif";
          context.fillText("IDForge / captured distribution copy", 18, canvas.height - 39);
          context.font = "11px sans-serif";
          context.fillText("vertical recording · platform overlay", 18, canvas.height - 19);
        } else if (configuration.mode === "mirror-crop") {
          drawCover(0, 0, canvas.width, canvas.height, { mirror: true, zoom: 1.12, filter: "contrast(1.05) saturate(.88)" });
        } else if (configuration.mode === "interpolated") {
          drawCover();
          if (previousReady) {
            context.save();
            context.globalAlpha = .42;
            context.filter = "blur(.7px)";
            context.drawImage(previous, 0, 0);
            context.restore();
          }
        } else if (configuration.mode === "local-reconstruction") {
          drawCover();
          context.save();
          context.beginPath();
          context.ellipse(canvas.width * .5, canvas.height * .43, canvas.width * .14, canvas.height * .26, 0, 0, Math.PI * 2);
          context.clip();
          drawCover(0, 0, canvas.width, canvas.height, { zoom: 1.015, filter: "blur(4px) contrast(.96) saturate(1.06)" });
          context.restore();
        } else if (configuration.mode === "reframe") {
          drawCover(0, 0, canvas.width, canvas.height, { zoom: 1.1, filter: "contrast(1.04)" });
        } else if (configuration.mode === "repair") {
          drawCover(0, 0, canvas.width, canvas.height, { filter: "blur(.55px) contrast(1.09) saturate(1.08)" });
        } else if (configuration.mode === "platform") {
          drawCover(0, 0, canvas.width, canvas.height, { filter: "contrast(1.03) saturate(.92)" });
        } else {
          drawCover();
        }
        context.restore();
        previousContext?.drawImage(canvas, 0, 0);
        previousReady = true;
      }

      recorder.start(200);
      await source.play();
      const started = performance.now();
      await new Promise((resolve) => {
        function frame(now) {
          drawFrame();
          if ((now - started) / 1000 >= wallDuration || source.ended) {
            resolve();
            return;
          }
          requestAnimationFrame(frame);
        }
        requestAnimationFrame(frame);
      });
      source.pause();
      recorder.stop();
      await stopped;
      stream.getTracks().forEach((track) => track.stop());
      await audioContext.close();

      const blob = new Blob(chunks, { type: mime });
      const link = document.createElement("a");
      const url = URL.createObjectURL(blob);
      link.href = url;
      link.download = configuration.filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      return { duration: wallDuration, size: blob.size, mime };
    }, job);
    const download = await downloadPromise;
    const outputPath = path.join(outputDirectory, job.filename);
    await download.saveAs(outputPath);
    remuxWebm(outputPath);
    console.log(`${job.filename}: ${metadata.size} bytes, ${metadata.duration.toFixed(2)}s, ${metadata.mime}`);
  } finally {
    await page.close();
  }
}

await mkdir(outputDirectory, { recursive: true });
for (const job of copyJobs) {
  if (!selected(job.filename)) continue;
  const outputPath = path.join(outputDirectory, job.filename);
  await copyFile(path.join(publicDirectory, job.source), outputPath);
  remuxWebm(outputPath);
  console.log(`${job.filename}: exact open-source repository copy`);
}

const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const job of renderJobs) {
    if (selected(job.filename)) await renderVariant(browser, job);
  }
} finally {
  await browser.close();
}
