import path from "node:path";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";
import { remuxWebm } from "./remux-webm-media.mjs";

const directory = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../public/open-source-forensics");
const baseUrl = process.env.LEXFLOW_SAMPLE_BASE_URL || "http://127.0.0.1:3000";
const jobs = [
  ...[
    "face_rvc_textmismatch_1",
    "face_rvc_textmismatch_2",
    "lip_tts_textgen_1",
    "lip_tts_textgen_2",
  ].map((name) => ({ source: `idforge/${name}.mp4`, output: `idforge/${name}.webm` })),
  ...Array.from({ length: 10 }, (_, index) => {
    const name = String(51 + index);
    return { source: `hidf/${name}.mp4`, output: `hidf/${name}.webm` };
  }),
  ...["aaa", "bbb", "real-1"].map((name) => ({
    source: `multimodal-detector/${name}.mp4`,
    output: `multimodal-detector/${name}.webm`,
  })),
  ...[
    "short-portrait-3m",
    "short-portrait-1m",
    "short-portrait-720-05m",
    "short-portrait-360",
    "platform-3m",
    "platform-1m",
    "platform-720-05m",
    "platform-360",
  ].map((name) => ({ source: `chug/${name}.mp4`, output: `chug/${name}.webm` })),
  ...[
    "real-msrvtt-6282",
    "fake-veo3-12485",
    "fake-sora-10967",
    "fake-gen2-1087",
  ].map((name) => ({ source: `stall/${name}.mp4`, output: `stall/${name}.webm` })),
  { source: "videohash/rocket.mkv", output: "videohash/rocket.webm" },
];

const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const job of jobs) {
    const outputPath = path.join(directory, job.output);
    if (existsSync(outputPath)) continue;
    const page = await browser.newPage({ acceptDownloads: true });
    await page.goto(baseUrl, { waitUntil: "domcontentloaded" });
    const downloadPromise = page.waitForEvent("download", { timeout: 120_000 });
    const metadata = await page.evaluate(async ({ sourcePath, outputName }) => {
      const source = document.createElement("video");
      source.src = `/open-source-forensics/${sourcePath}`;
      source.preload = "auto";
      source.playsInline = true;
      source.crossOrigin = "anonymous";
      document.body.appendChild(source);
      await new Promise((resolve, reject) => {
        source.addEventListener("loadeddata", resolve, { once: true });
        source.addEventListener("error", () => reject(new Error(`Cannot decode ${source.src}`)), { once: true });
      });

      const width = 640;
      const height = Math.round(width / (source.videoWidth / source.videoHeight));
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = height;
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Canvas unavailable");

      const audioContext = new AudioContext();
      await audioContext.resume();
      const destination = audioContext.createMediaStreamDestination();
      const mediaSource = audioContext.createMediaElementSource(source);
      mediaSource.connect(destination);
      const stream = new MediaStream([
        ...canvas.captureStream(25).getVideoTracks(),
        ...destination.stream.getAudioTracks(),
      ]);
      const mime = ["video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm"]
        .find((candidate) => MediaRecorder.isTypeSupported(candidate));
      if (!mime) throw new Error("WebM unavailable");
      const recorder = new MediaRecorder(stream, {
        mimeType: mime,
        videoBitsPerSecond: 1_100_000,
        audioBitsPerSecond: 128_000,
      });
      const chunks = [];
      recorder.addEventListener("dataavailable", (event) => {
        if (event.data.size) chunks.push(event.data);
      });
      const stopped = new Promise((resolve) => recorder.addEventListener("stop", resolve, { once: true }));

      recorder.start(200);
      await source.play();
      await new Promise((resolve) => {
        function frame() {
          context.drawImage(source, 0, 0, width, height);
          if (source.ended || source.currentTime >= Math.min(source.duration, 14)) {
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
      link.download = outputName;
      link.click();
      return { size: blob.size, duration: source.duration, mime };
    }, { sourcePath: job.source, outputName: path.basename(job.output) });
    const download = await downloadPromise;
    await download.saveAs(outputPath);
    remuxWebm(outputPath);
    console.log(`${job.output} ${metadata.size} bytes ${metadata.duration.toFixed(2)}s ${metadata.mime}`);
    await page.close();
  }
} finally {
  await browser.close();
}
