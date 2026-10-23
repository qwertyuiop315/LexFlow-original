import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const scriptDirectory = path.dirname(fileURLToPath(import.meta.url));
const outputDirectory = path.resolve(scriptDirectory, "../public/sample-videos");
const baseUrl = process.env.LEXFLOW_SAMPLE_BASE_URL || "http://127.0.0.1:3000";

const assets = {
  male: "/sample-videos/github-head-pose-male.mp4",
  female: "/sample-videos/github-head-pose-female.mp4",
  classroom: "/sample-videos/github-classroom.mp4",
  sequence: "/sample-videos/github-person-sequence.mp4",
  voiceReference: "/sample-audio/voice-authorized-reference.wav",
  voiceDrama: "/sample-audio/voice-cloned-drama.wav",
};

const variants = [
  { filename: "github-deepfake-reference.webm", mode: "face-reference", duration: 8, audio: assets.voiceReference, bitrate: 900_000 },
  { filename: "github-deepfake-subtle.webm", mode: "face-swap", duration: 8, audio: assets.voiceReference, bitrate: 820_000 },
  { filename: "github-drama-original.webm", mode: "drama-original", duration: 12, audio: assets.voiceReference, bitrate: 980_000 },
  { filename: "github-drama-screen-record.webm", mode: "drama-screen", duration: 12, audio: assets.voiceReference, bitrate: 620_000 },
  { filename: "github-drama-recut.webm", mode: "drama-recut", duration: 11, audio: assets.voiceDrama, bitrate: 700_000 },
  { filename: "github-drama-ai-dub.webm", mode: "drama-dub", duration: 12, audio: assets.voiceDrama, bitrate: 850_000 },
];

async function loadMedia(page, urls) {
  await page.evaluate(async (sources) => {
    window.__forensicMedia = {};
    for (const [key, source] of Object.entries(sources)) {
      const element = document.createElement(key.startsWith("voice") ? "audio" : "video");
      element.src = source;
      element.preload = "auto";
      element.muted = true;
      element.playsInline = true;
      document.body.appendChild(element);
      await new Promise((resolve, reject) => {
        element.addEventListener("loadeddata", resolve, { once: true });
        element.addEventListener("error", () => reject(new Error(`Cannot decode ${source}`)), { once: true });
      });
      window.__forensicMedia[key] = element;
    }
  }, urls);
}

async function renderVariant(page, variant) {
  const downloadPromise = page.waitForEvent("download", { timeout: 120_000 });
  const metadata = await page.evaluate(async (configuration) => {
    const media = window.__forensicMedia;
    const width = configuration.mode === "drama-screen" ? 360 : 640;
    const height = configuration.mode === "drama-screen" ? 640 : 360;
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Canvas unavailable");

    const faceCanvas = document.createElement("canvas");
    faceCanvas.width = 180;
    faceCanvas.height = 190;
    const faceContext = faceCanvas.getContext("2d");
    if (!faceContext) throw new Error("Face canvas unavailable");

    const videoStream = canvas.captureStream(24);
    const audioContext = new AudioContext();
    await audioContext.resume();
    const destination = audioContext.createMediaStreamDestination();
    const audio = Object.values(media).find((item) => item.currentSrc.endsWith(configuration.audio.split("/").at(-1)));
    const audioSource = audioContext.createMediaElementSource(audio);
    const gain = audioContext.createGain();
    gain.gain.value = .84;
    audioSource.connect(gain);
    gain.connect(destination);
    const stream = new MediaStream([
      ...videoStream.getVideoTracks(),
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

    const videos = [media.male, media.female, media.classroom, media.sequence];
    videos.forEach((video) => {
      video.pause();
      video.muted = true;
      video.currentTime = 1;
    });

    function drawCover(video, x = 0, y = 0, targetWidth = width, targetHeight = height, mirror = false) {
      const sourceRatio = video.videoWidth / video.videoHeight;
      const targetRatio = targetWidth / targetHeight;
      let sx = 0;
      let sy = 0;
      let sw = video.videoWidth;
      let sh = video.videoHeight;
      if (sourceRatio > targetRatio) {
        sw = sh * targetRatio;
        sx = (video.videoWidth - sw) / 2;
      } else {
        sh = sw / targetRatio;
        sy = (video.videoHeight - sh) / 2;
      }
      context.save();
      if (mirror) {
        context.translate(x + targetWidth, y);
        context.scale(-1, 1);
        context.drawImage(video, sx, sy, sw, sh, 0, 0, targetWidth, targetHeight);
      } else {
        context.drawImage(video, sx, sy, sw, sh, x, y, targetWidth, targetHeight);
      }
      context.restore();
    }

    function drawFeatheredFace() {
      const donor = media.female;
      faceContext.clearRect(0, 0, faceCanvas.width, faceCanvas.height);
      faceContext.drawImage(
        donor,
        donor.videoWidth * .34,
        donor.videoHeight * .12,
        donor.videoWidth * .32,
        donor.videoHeight * .65,
        0,
        0,
        faceCanvas.width,
        faceCanvas.height,
      );
      faceContext.globalCompositeOperation = "destination-in";
      const gradient = faceContext.createRadialGradient(90, 90, 50, 90, 90, 94);
      gradient.addColorStop(0, "rgba(0,0,0,1)");
      gradient.addColorStop(.68, "rgba(0,0,0,.96)");
      gradient.addColorStop(1, "rgba(0,0,0,0)");
      faceContext.fillStyle = gradient;
      faceContext.fillRect(0, 0, faceCanvas.width, faceCanvas.height);
      faceContext.globalCompositeOperation = "source-over";
      context.save();
      context.filter = "brightness(.99) contrast(.98) saturate(.9)";
      context.drawImage(faceCanvas, width * .37, height * .14, width * .26, height * .58);
      context.restore();
    }

    function caption(text, subtext = "") {
      context.fillStyle = "rgba(8, 12, 9, .74)";
      context.fillRect(0, height - 64, width, 64);
      context.fillStyle = "#f7f4ec";
      context.font = "600 17px sans-serif";
      context.fillText(text, 20, height - 34);
      if (subtext) {
        context.fillStyle = "#bdc8c1";
        context.font = "11px sans-serif";
        context.fillText(subtext, 20, height - 16);
      }
    }

    function selectScene(elapsed, recut) {
      const order = recut
        ? [media.female, media.classroom, media.male, media.sequence]
        : [media.male, media.female, media.classroom, media.sequence];
      return order[Math.min(order.length - 1, Math.floor(elapsed / 3))];
    }

    recorder.start(200);
    audio.currentTime = 0;
    audio.muted = false;
    await audio.play();
    const started = performance.now();
    await new Promise((resolve) => {
      function frame(now) {
        const elapsed = (now - started) / 1000;
        if (elapsed >= configuration.duration) {
          resolve();
          return;
        }
        context.fillStyle = "#0b0f0c";
        context.fillRect(0, 0, width, height);
        if (configuration.mode === "face-reference" || configuration.mode === "face-swap") {
          drawCover(media.male);
          if (configuration.mode === "face-swap") drawFeatheredFace();
        } else {
          const recut = configuration.mode === "drama-recut";
          const scene = selectScene(elapsed, recut);
          const localTime = (elapsed % 3) + 1;
          if (Math.abs(scene.currentTime - localTime) > .35) scene.currentTime = localTime;
          if (configuration.mode === "drama-screen") {
            context.fillStyle = "#080a09";
            context.fillRect(0, 0, width, height);
            drawCover(scene, 18, 86, width - 36, 360, false);
            context.fillStyle = "#fff";
            context.font = "600 14px sans-serif";
            context.fillText("第 12 集｜遗失的证词", 20, 58);
            context.fillStyle = "#d1d8d3";
            context.font = "11px sans-serif";
            context.fillText("平台录屏 · 未授权传播", 20, 76);
            context.fillStyle = "rgba(255,255,255,.86)";
            context.beginPath();
            context.arc(width - 38, 500, 18, 0, Math.PI * 2);
            context.fill();
          } else {
            drawCover(scene, 0, 0, width, height, recut);
            if (configuration.mode === "drama-original") {
              caption(
                elapsed < 3 ? "“你终于回来了。”" : elapsed < 6 ? "“证据就在档案室。”" : elapsed < 9 ? "失踪案重新启动" : "下一集：匿名来信",
                "授权剧情母版 / CC BY 4.0 素材重组",
              );
            } else if (configuration.mode === "drama-recut") {
              caption("镜像重剪版｜情节顺序已调整", "变速、镜像、字幕替换");
            } else {
              caption("AI 合成配音版｜台词为全新生成", "画面沿用母版，声轨替换");
            }
          }
        }
        requestAnimationFrame(frame);
      }
      requestAnimationFrame(frame);
    });
    audio.pause();
    recorder.stop();
    await stopped;
    stream.getTracks().forEach((track) => track.stop());
    await audioContext.close();
    const blob = new Blob(chunks, { type: mime });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = configuration.filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    return { size: blob.size, mime };
  }, variant);
  const download = await downloadPromise;
  await download.saveAs(path.join(outputDirectory, variant.filename));
  return metadata;
}

const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const variant of variants) {
    const page = await browser.newPage();
    page.setDefaultTimeout(120_000);
    await page.goto(baseUrl, { waitUntil: "domcontentloaded" });
    await loadMedia(page, assets);
    const metadata = await renderVariant(page, variant);
    console.log(`${variant.filename}: ${metadata.size} bytes (${metadata.mime})`);
    await page.close();
  }
} finally {
  await browser.close();
}
