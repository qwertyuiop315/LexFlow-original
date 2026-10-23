import { expect, test } from "@playwright/test";
import {
  AUDIO_COMPARISON_CASES,
  SYNTHETIC_MEDIA_CASES,
} from "../lib/content-verification-samples";
import { OPEN_SOURCE_FORENSIC_SAMPLES } from "../lib/open-source-forensic-samples";
import { TYPICAL_VIDEO_SAMPLES } from "../lib/video-samples";

const mediaPaths = Array.from(new Set([
  ...TYPICAL_VIDEO_SAMPLES.map((sample) => sample.path),
  ...SYNTHETIC_MEDIA_CASES.flatMap((sample) => [
    sample.sourceVideo,
    sample.suspectVideo,
    sample.sourceVoice,
    sample.suspectVoice,
  ]),
  ...AUDIO_COMPARISON_CASES.flatMap((sample) => [
    sample.sourceAudio,
    sample.suspectAudio,
  ]),
  ...OPEN_SOURCE_FORENSIC_SAMPLES.map((sample) => sample.path),
].filter((path): path is string => Boolean(path))));

test("every built-in media sample has finite duration and advances playback", async ({ page }) => {
  await page.goto("/");
  const results = await page.evaluate(async (paths) => {
    const output = [];
    for (const src of paths) {
      const media = document.createElement(/\.(wav|flac)$/i.test(src) ? "audio" : "video");
      media.preload = "auto";
      media.muted = true;
      media.src = src;
      document.body.appendChild(media);
      let event = "timeout";
      await Promise.race([
        new Promise<void>((resolve) => {
          media.addEventListener("canplay", () => {
            event = "canplay";
            resolve();
          }, { once: true });
          media.addEventListener("error", () => {
            event = "error";
            resolve();
          }, { once: true });
          media.load();
        }),
        new Promise<void>((resolve) => window.setTimeout(resolve, 8_000)),
      ]);
      const before = media.currentTime;
      let playError = "";
      if (event === "canplay") {
        try {
          await media.play();
          await new Promise((resolve) => window.setTimeout(resolve, 350));
          media.pause();
        } catch (error) {
          playError = error instanceof Error ? `${error.name}: ${error.message}` : String(error);
        }
      }
      output.push({
        src,
        event,
        duration: media.duration,
        advanced: media.currentTime > before + .03,
        playError,
        mediaError: media.error?.message ?? "",
      });
      media.remove();
    }
    return output;
  }, mediaPaths);

  const failures = results.filter((item) => (
    item.event !== "canplay"
    || !Number.isFinite(item.duration)
    || item.duration <= 0
    || !item.advanced
    || item.playError
    || item.mediaError
  ));
  expect(failures).toEqual([]);
});
