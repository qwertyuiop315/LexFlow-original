import { copyFile, mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const scriptDirectory = path.dirname(fileURLToPath(import.meta.url));
const publicDirectory = path.resolve(scriptDirectory, "../public/sample-videos");
const baseUrl = process.env.LEXFLOW_SAMPLE_BASE_URL || "http://127.0.0.1:3000";
const requestedVariants = new Set(
  (process.env.LEXFLOW_SAMPLE_VARIANTS || "").split(",").map((item) => item.trim()).filter(Boolean),
);

const variants = [
  {
    filename: "rights-original-reference.webm",
    input: "/sample-videos/rights-original-bbb.mp4",
    mode: "native",
    audioProfile: "reference",
    width: 640,
    height: 360,
    bitrate: 1_400_000,
    start: 0,
    end: 10,
    playbackRate: 1,
  },
  {
    filename: "suspect-excerpt.webm",
    input: "/sample-videos/rights-original-bbb.mp4",
    mode: "native",
    audioProfile: "reference",
    width: 640,
    height: 360,
    bitrate: 950_000,
    start: 2,
    end: 7,
    playbackRate: 1,
  },
  {
    filename: "suspect-transcoded.webm",
    input: "/sample-videos/rights-original-bbb.mp4",
    mode: "native",
    audioProfile: "reference",
    width: 256,
    height: 144,
    bitrate: 150_000,
    start: 0,
    end: 10,
    playbackRate: 1,
  },
  {
    filename: "suspect-mirror-crop-overlay.webm",
    input: "/sample-videos/rights-original-bbb.mp4",
    mode: "mirror-crop-overlay",
    audioProfile: "reference",
    width: 640,
    height: 360,
    bitrate: 780_000,
    start: 0,
    end: 10,
    playbackRate: 1,
  },
  {
    filename: "suspect-speed-reframe.webm",
    input: "/sample-videos/rights-original-bbb.mp4",
    mode: "speed-reframe",
    audioProfile: "reference",
    width: 640,
    height: 360,
    bitrate: 650_000,
    start: 0,
    end: 10,
    playbackRate: 1.16,
  },
  {
    filename: "suspect-ai-interpolated.webm",
    input: "/sample-videos/rights-original-bbb.mp4",
    mode: "ai-interpolated",
    audioProfile: "reference",
    width: 640,
    height: 360,
    bitrate: 820_000,
    start: 0,
    end: 10,
    playbackRate: 1,
  },
  {
    filename: "suspect-ai-local-reconstruction.webm",
    input: "/sample-videos/rights-original-bbb.mp4",
    mode: "ai-local-reconstruction",
    audioProfile: "reference",
    width: 640,
    height: 360,
    bitrate: 760_000,
    start: 0,
    end: 10,
    playbackRate: 1,
  },
  {
    filename: "control-unrelated-flower.webm",
    input: "/sample-videos/control-unrelated-flower.mp4",
    mode: "native",
    audioProfile: "control",
    width: 640,
    height: 360,
    bitrate: 900_000,
    start: 0,
    end: 5,
    playbackRate: 1,
  },
  {
    filename: "suspect-flower-ai-restored.webm",
    input: "/sample-videos/control-unrelated-flower.mp4",
    mode: "ai-local-reconstruction",
    audioProfile: "control",
    width: 640,
    height: 360,
    bitrate: 740_000,
    start: 0,
    end: 5,
    playbackRate: 1,
  },
  {
    filename: "suspect-flower-platform-chain.webm",
    input: "/sample-videos/control-unrelated-flower.mp4",
    mode: "platform-chain",
    audioProfile: "control",
    width: 320,
    height: 180,
    bitrate: 180_000,
    start: 0,
    end: 5,
    playbackRate: 1.08,
  },
  {
    filename: "face-reference.webm",
    input: "/sample-videos/face-demographics-reference.mp4",
    mode: "native",
    audioProfile: "reference",
    width: 640,
    height: 360,
    bitrate: 980_000,
    start: 8,
    end: 16,
    playbackRate: 1,
  },
  {
    filename: "face-synthetic-reconstruction.webm",
    input: "/sample-videos/face-demographics-reference.mp4",
    mode: "ai-face-reconstruction",
    audioProfile: "reference",
    width: 640,
    height: 360,
    bitrate: 760_000,
    start: 8,
    end: 16,
    playbackRate: 1,
  },
  {
    filename: "face-voice-repost.webm",
    input: "/sample-videos/face-demographics-reference.mp4",
    mode: "face-voice-repost",
    audioProfile: "control",
    width: 480,
    height: 270,
    bitrate: 420_000,
    start: 8,
    end: 16,
    playbackRate: 1.04,
  },
  {
    filename: "face-swap-donor.webm",
    input: "/sample-videos/face-demographics-reference.mp4",
    donorInput: "/sample-videos/face-demographics-reference.mp4",
    donorStart: 30,
    mode: "face-swap-donor",
    audioProfile: "reference",
    width: 640,
    height: 360,
    bitrate: 820_000,
    start: 8,
    end: 16,
    playbackRate: 1,
  },
  {
    filename: "short-drama-reference.webm",
    input: "/sample-videos/face-demographics-reference.mp4",
    mode: "native",
    audioProfile: "reference",
    width: 640,
    height: 360,
    bitrate: 960_000,
    start: 8,
    end: 18,
    playbackRate: 1,
  },
  {
    filename: "short-drama-screen-record.webm",
    input: "/sample-videos/face-demographics-reference.mp4",
    mode: "short-drama-screen-record",
    audioProfile: "reference",
    width: 360,
    height: 640,
    bitrate: 470_000,
    start: 8,
    end: 18,
    playbackRate: 1,
  },
  {
    filename: "short-drama-mirror-recut.webm",
    input: "/sample-videos/face-demographics-reference.mp4",
    mode: "short-drama-recut",
    audioProfile: "reference",
    width: 640,
    height: 360,
    bitrate: 560_000,
    start: 8,
    end: 18,
    playbackRate: 1.08,
  },
];

async function recordVariant(page, variant) {
  const downloadPromise = page.waitForEvent("download", { timeout: 120_000 });
  const metadata = await page.evaluate(async (configuration) => {
    const video = document.createElement("video");
    video.src = configuration.input;
    video.preload = "auto";
    video.muted = true;
    video.playsInline = true;
    document.body.appendChild(video);
    await new Promise((resolve, reject) => {
      video.addEventListener("loadeddata", resolve, { once: true });
      video.addEventListener("error", () => reject(new Error(`Cannot decode ${configuration.input}`)), { once: true });
    });
    video.currentTime = configuration.start;
    await new Promise((resolve) => video.addEventListener("seeked", resolve, { once: true }));
    let donorVideo = null;
    if (configuration.donorInput) {
      donorVideo = document.createElement("video");
      donorVideo.src = configuration.donorInput;
      donorVideo.preload = "auto";
      donorVideo.muted = true;
      donorVideo.playsInline = true;
      document.body.appendChild(donorVideo);
      await new Promise((resolve, reject) => {
        donorVideo.addEventListener("loadeddata", resolve, { once: true });
        donorVideo.addEventListener("error", () => reject(new Error(`Cannot decode ${configuration.donorInput}`)), { once: true });
      });
      donorVideo.currentTime = configuration.donorStart || 0;
      await new Promise((resolve) => donorVideo.addEventListener("seeked", resolve, { once: true }));
    }

    const canvas = document.createElement("canvas");
    canvas.width = configuration.width;
    canvas.height = configuration.height;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Canvas 2D is unavailable");
    const previousCanvas = document.createElement("canvas");
    previousCanvas.width = configuration.width;
    previousCanvas.height = configuration.height;
    const previousContext = previousCanvas.getContext("2d");
    let previousReady = false;
    let frameCounter = 0;

    const canvasStream = canvas.captureStream(24);
    const audioContext = new AudioContext();
    await audioContext.resume();
    const audioDestination = audioContext.createMediaStreamDestination();
    const oscillator = audioContext.createOscillator();
    const gain = audioContext.createGain();
    oscillator.type = configuration.audioProfile === "control" ? "triangle" : "sine";
    oscillator.connect(gain);
    gain.connect(audioDestination);

    const wallDuration = (configuration.end - configuration.start) / configuration.playbackRate;
    const audioStart = audioContext.currentTime + .05;
    const interval = .25;
    for (let offset = 0; offset <= wallDuration + interval; offset += interval) {
      const sourceTime = configuration.start + offset * configuration.playbackRate;
      const index = Math.floor(sourceTime / interval);
      const referenceFrequency = 210 + ((index * 97 + 43) % 520);
      const controlFrequency = 940 + ((index * 173 + 29) % 760);
      oscillator.frequency.setValueAtTime(
        configuration.audioProfile === "control" ? controlFrequency : referenceFrequency,
        audioStart + offset,
      );
      gain.gain.setValueAtTime(
        configuration.audioProfile === "control"
          ? .012 + ((index * 7) % 5) * .003
          : .018 + ((index * 11) % 7) * .0035,
        audioStart + offset,
      );
    }

    const stream = new MediaStream([
      ...canvasStream.getVideoTracks(),
      ...audioDestination.stream.getAudioTracks(),
    ]);
    const mimeCandidates = [
      "video/webm;codecs=vp9,opus",
      "video/webm;codecs=vp8,opus",
      "video/webm",
    ];
    const mimeType = mimeCandidates.find((candidate) => MediaRecorder.isTypeSupported(candidate));
    if (!mimeType) throw new Error("No WebM MediaRecorder codec is available");
    const recorder = new MediaRecorder(stream, {
      mimeType,
      videoBitsPerSecond: configuration.bitrate,
      audioBitsPerSecond: 96_000,
    });
    const chunks = [];
    recorder.addEventListener("dataavailable", (event) => {
      if (event.data.size) chunks.push(event.data);
    });
    const stopped = new Promise((resolve) => recorder.addEventListener("stop", resolve, { once: true }));

    function drawFrame() {
      const { width, height } = canvas;
      const sourceWidth = video.videoWidth;
      const sourceHeight = video.videoHeight;
      context.save();
      context.fillStyle = "#0b0d0c";
      context.fillRect(0, 0, width, height);

      if (configuration.mode === "mirror-crop-overlay") {
        const cropX = sourceWidth * .075;
        const cropY = sourceHeight * .055;
        context.filter = "brightness(1.07) contrast(1.1) saturate(.82)";
        context.translate(width, 0);
        context.scale(-1, 1);
        context.drawImage(
          video,
          cropX,
          cropY,
          sourceWidth - cropX * 2,
          sourceHeight - cropY * 2,
          0,
          0,
          width,
          height,
        );
        context.restore();
        context.save();
        context.fillStyle = "rgba(7, 10, 9, .58)";
        context.fillRect(0, height - 54, width, 54);
        context.fillStyle = "rgba(247, 244, 231, .92)";
        context.font = "600 15px sans-serif";
        context.fillText("ARCHIVE / RE-CUT", 22, height - 23);
        context.strokeStyle = "rgba(231, 193, 122, .85)";
        context.lineWidth = 2;
        context.strokeRect(width - 58, 18, 34, 34);
      } else if (configuration.mode === "speed-reframe") {
        const zoom = 1.11;
        const cropWidth = sourceWidth / zoom;
        const cropHeight = sourceHeight / zoom;
        const drift = Math.sin(video.currentTime * 1.7) * sourceWidth * .018;
        const cropX = (sourceWidth - cropWidth) / 2 + drift;
        const cropY = (sourceHeight - cropHeight) / 2;
        context.filter = "brightness(1.03) contrast(1.06)";
        context.drawImage(video, cropX, cropY, cropWidth, cropHeight, 0, 0, width, height);
        context.fillStyle = "rgba(15, 18, 16, .7)";
        context.fillRect(0, 0, width, 14);
        context.fillRect(0, height - 14, width, 14);
      } else if (configuration.mode === "ai-interpolated") {
        context.drawImage(video, 0, 0, width, height);
        if (previousReady) {
          context.globalAlpha = .46;
          context.filter = "blur(.8px)";
          context.drawImage(previousCanvas, 0, 0, width, height);
          context.globalAlpha = 1;
        }
      } else if (configuration.mode === "ai-local-reconstruction") {
        context.drawImage(video, 0, 0, width, height);
        context.save();
        context.beginPath();
        context.ellipse(width * .62, height * .43, width * .18, height * .23, -.16, 0, Math.PI * 2);
        context.clip();
        context.filter = "blur(6px) saturate(1.12)";
        context.drawImage(
          video,
          sourceWidth * .43,
          sourceHeight * .2,
          sourceWidth * .38,
          sourceHeight * .48,
          width * .43,
          height * .2,
          width * .38,
          height * .48,
        );
        context.globalAlpha = .18;
        context.fillStyle = "#e4d5bf";
        context.fillRect(width * .43, height * .2, width * .38, height * .48);
        context.restore();
      } else if (configuration.mode === "platform-chain") {
        const inset = Math.max(6, Math.round(width * .035));
        context.filter = "contrast(1.08) saturate(.82) blur(.35px)";
        context.drawImage(video, 0, 0, width, height);
        context.filter = "none";
        context.fillStyle = "rgba(9, 12, 10, .52)";
        context.fillRect(0, height - inset * 2.1, width, inset * 2.1);
        context.fillStyle = "rgba(255, 255, 255, .78)";
        context.font = `600 ${Math.max(8, Math.round(width * .026))}px sans-serif`;
        context.fillText("REPOST / 03", inset, height - inset * .7);
      } else if (configuration.mode === "ai-face-reconstruction") {
        context.drawImage(video, 0, 0, width, height);
        const centerX = width * (.5 + Math.sin(video.currentTime * .7) * .045);
        const centerY = height * .42;
        context.save();
        context.beginPath();
        context.ellipse(centerX, centerY, width * .12, height * .2, 0, 0, Math.PI * 2);
        context.clip();
        context.filter = "blur(2.8px) contrast(1.12) saturate(.9)";
        context.drawImage(canvas, centerX - width * .13, centerY - height * .21, width * .26, height * .42);
        context.globalAlpha = .12;
        context.fillStyle = "#d7b89d";
        context.fillRect(centerX - width * .12, centerY - height * .2, width * .24, height * .4);
        context.restore();
      } else if (configuration.mode === "face-voice-repost") {
        context.filter = "contrast(1.06) saturate(.86)";
        context.drawImage(video, 0, 0, width, height);
        context.filter = "none";
        context.fillStyle = "rgba(7, 10, 9, .58)";
        context.fillRect(0, height - 38, width, 38);
        context.fillStyle = "#f3f0e8";
        context.font = "600 12px sans-serif";
        context.fillText("SYNTHETIC VOICE / REPOST", 14, height - 15);
      } else if (configuration.mode === "face-swap-donor" && donorVideo) {
        context.drawImage(video, 0, 0, width, height);
        const targetX = width * .49;
        const targetY = height * .44;
        const targetWidth = width * .11;
        const targetHeight = height * .24;
        context.save();
        context.beginPath();
        context.ellipse(targetX, targetY, targetWidth * .49, targetHeight * .49, 0, 0, Math.PI * 2);
        context.clip();
        context.filter = "blur(.7px) brightness(.96) saturate(.92)";
        context.drawImage(
          donorVideo,
          donorVideo.videoWidth * .505,
          donorVideo.videoHeight * .405,
          donorVideo.videoWidth * .055,
          donorVideo.videoHeight * .13,
          targetX - targetWidth / 2,
          targetY - targetHeight / 2,
          targetWidth,
          targetHeight,
        );
        context.restore();
      } else if (configuration.mode === "short-drama-screen-record") {
        const sourceRatio = sourceWidth / sourceHeight;
        const frameWidth = width * .78;
        const frameHeight = frameWidth / sourceRatio;
        const frameX = (width - frameWidth) / 2;
        const frameY = (height - frameHeight) / 2;
        context.fillStyle = "#070908";
        context.fillRect(0, 0, width, height);
        context.drawImage(video, 0, 0, sourceWidth, sourceHeight, frameX, frameY, frameWidth, frameHeight);
        context.fillStyle = "rgba(255,255,255,.92)";
        context.beginPath();
        context.arc(width - 32, 94, 18, 0, Math.PI * 2);
        context.fill();
        context.fillStyle = "rgba(255,255,255,.82)";
        context.fillRect(width - 48, 135, 32, 3);
        context.fillRect(width - 48, 155, 32, 3);
        context.fillStyle = "rgba(8,10,9,.72)";
        context.fillRect(frameX, frameY + frameHeight - 45, frameWidth, 45);
        context.fillStyle = "#fff";
        context.font = "600 12px sans-serif";
        context.fillText("第 18 集｜真相公开", frameX + 14, frameY + frameHeight - 18);
      } else if (configuration.mode === "short-drama-recut") {
        const cropX = sourceWidth * .08;
        const cropY = sourceHeight * .05;
        context.translate(width, 0);
        context.scale(-1, 1);
        context.filter = "contrast(1.08) saturate(.88)";
        context.drawImage(video, cropX, cropY, sourceWidth - cropX * 2, sourceHeight - cropY * 2, 0, 0, width, height);
        context.restore();
        context.save();
        context.fillStyle = "rgba(4, 7, 5, .65)";
        context.fillRect(0, height - 48, width, 48);
        context.fillStyle = "#f5eee0";
        context.font = "600 15px sans-serif";
        context.fillText("未经授权的镜像混剪版本", 20, height - 18);
      } else {
        context.drawImage(video, 0, 0, width, height);
      }
      context.restore();
      if (configuration.mode.startsWith("ai-")) {
        const cell = Math.max(10, Math.round(width / 32));
        context.save();
        context.globalAlpha = .026;
        for (let y = 0; y < height; y += cell) {
          for (let x = 0; x < width; x += cell) {
            context.fillStyle = ((x / cell + y / cell) % 2) ? "#000" : "#fff";
            context.fillRect(x, y, cell, cell);
          }
        }
        context.restore();
      }
      if (previousContext && (
        configuration.mode !== "ai-interpolated"
        || !previousReady
        || frameCounter % 10 === 0
      )) {
        previousContext.clearRect(0, 0, width, height);
        previousContext.drawImage(canvas, 0, 0);
        previousReady = true;
      }
      frameCounter += 1;
    }

    recorder.start(250);
    oscillator.start(audioStart);
    oscillator.stop(audioStart + wallDuration + .15);
    video.playbackRate = configuration.playbackRate;
    await video.play();
    await new Promise((resolve) => {
      function tick() {
        drawFrame();
        if (video.ended || video.currentTime >= configuration.end) {
          resolve();
          return;
        }
        requestAnimationFrame(tick);
      }
      tick();
    });
    video.pause();
    recorder.stop();
    await stopped;

    stream.getTracks().forEach((track) => track.stop());
    await audioContext.close();
    video.remove();
    donorVideo?.remove();
    const blob = new Blob(chunks, { type: mimeType });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = configuration.filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    return { size: blob.size, mimeType, duration: wallDuration };
  }, variant);
  const download = await downloadPromise;
  const output = path.join(publicDirectory, variant.filename);
  await download.saveAs(output);
  return { ...metadata, output };
}

await mkdir(publicDirectory, { recursive: true });
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(120_000);
  await page.goto(baseUrl, { waitUntil: "domcontentloaded" });
  const selectedVariants = requestedVariants.size
    ? variants.filter((variant) => requestedVariants.has(variant.filename))
    : variants;
  for (const variant of selectedVariants) {
    const result = await recordVariant(page, variant);
    console.log(`${variant.filename}: ${result.size} bytes, ${result.duration.toFixed(2)}s, ${result.mimeType}`);
  }
  if (!requestedVariants.size || requestedVariants.has("rights-original-reference.webm")) {
    await copyFile(
      path.join(publicDirectory, "rights-original-reference.webm"),
      path.join(publicDirectory, "suspect-exact-repost.webm"),
    );
    console.log("suspect-exact-repost.webm: copied from reference master");
  }
  if (!requestedVariants.size || requestedVariants.has("control-unrelated-flower.webm")) {
    await copyFile(
      path.join(publicDirectory, "control-unrelated-flower.webm"),
      path.join(publicDirectory, "rights-original-flower-reference.webm"),
    );
    console.log("rights-original-flower-reference.webm: copied from flower master");
  }
} finally {
  await browser.close();
}
