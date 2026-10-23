import { execFileSync } from "node:child_process";
import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const directory = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../public/sample-audio");
mkdirSync(directory, { recursive: true });

const sampleRate = 44_100;

function midiFrequency(note) {
  return 440 * (2 ** ((note - 69) / 12));
}

function envelope(time, duration) {
  const attack = Math.min(1, time / .025);
  const release = Math.min(1, Math.max(0, duration - time) / .09);
  return Math.max(0, Math.min(attack, release));
}

function renderTrack({
  notes,
  bpm,
  bars = 4,
  harmony = [],
  variation = 0,
  beat = false,
}) {
  const beatDuration = 60 / bpm;
  const totalDuration = bars * 4 * beatDuration;
  const samples = new Float32Array(Math.ceil(totalDuration * sampleRate));
  const events = [];

  notes.forEach((note, index) => {
    const startBeat = index * .5;
    const transformed = variation === 1 && index % 4 === 2 ? note + 2
      : variation === 2 && index % 3 === 1 ? note + 12
        : note;
    events.push({
      note: transformed,
      start: startBeat * beatDuration,
      duration: (variation === 2 && index % 2 ? .32 : .46) * beatDuration,
      gain: .24,
    });
  });
  harmony.forEach((note, index) => {
    events.push({
      note,
      start: index * 2 * beatDuration,
      duration: 1.85 * beatDuration,
      gain: .11,
    });
  });

  for (let index = 0; index < samples.length; index += 1) {
    const time = index / sampleRate;
    let value = 0;
    events.forEach((event) => {
      const local = time - event.start;
      if (local < 0 || local > event.duration) return;
      const frequency = midiFrequency(event.note);
      const tone = Math.sin(Math.PI * 2 * frequency * local)
        + Math.sin(Math.PI * 4 * frequency * local) * .18
        + Math.sin(Math.PI * 6 * frequency * local) * .07;
      value += tone * event.gain * envelope(local, event.duration);
    });
    if (beat) {
      const position = (time / beatDuration) % 1;
      if (position < .055) {
        value += Math.sin(Math.PI * 2 * (95 - position * 600) * time) * (1 - position / .055) * .22;
      }
      if (((time / beatDuration) % .5) < .025) {
        value += (Math.random() * 2 - 1) * .025;
      }
    }
    samples[index] = Math.max(-.92, Math.min(.92, value));
  }
  return samples;
}

function writeWave(filename, samples) {
  const bytesPerSample = 2;
  const dataSize = samples.length * bytesPerSample;
  const buffer = Buffer.alloc(44 + dataSize);
  buffer.write("RIFF", 0);
  buffer.writeUInt32LE(36 + dataSize, 4);
  buffer.write("WAVE", 8);
  buffer.write("fmt ", 12);
  buffer.writeUInt32LE(16, 16);
  buffer.writeUInt16LE(1, 20);
  buffer.writeUInt16LE(1, 22);
  buffer.writeUInt32LE(sampleRate, 24);
  buffer.writeUInt32LE(sampleRate * bytesPerSample, 28);
  buffer.writeUInt16LE(bytesPerSample, 32);
  buffer.writeUInt16LE(16, 34);
  buffer.write("data", 36);
  buffer.writeUInt32LE(dataSize, 40);
  samples.forEach((sample, index) => buffer.writeInt16LE(Math.round(sample * 32767), 44 + index * 2));
  writeFileSync(path.join(directory, filename), buffer);
}

const motif = [60, 64, 67, 69, 67, 64, 62, 60, 64, 67, 72, 71, 69, 67, 64, 62];
writeWave("music-original-motif.wav", renderTrack({ notes: motif, bpm: 104, harmony: [48, 53, 55, 48], beat: true }));
writeWave("music-ai-rearrangement.wav", renderTrack({ notes: motif, bpm: 104, harmony: [48, 52, 57, 53], variation: 1, beat: true }));
writeWave("music-ai-variation.wav", renderTrack({ notes: motif, bpm: 122, harmony: [48, 55, 57, 52], variation: 2, beat: true }));
writeWave("music-reharmonized.wav", renderTrack({ notes: motif, bpm: 94, harmony: [45, 52, 50, 55], variation: 1 }));
writeWave("music-unrelated-control.wav", renderTrack({
  notes: [55, 58, 61, 65, 63, 59, 56, 52, 57, 60, 66, 62, 57, 53, 50, 54],
  bpm: 87,
  harmony: [43, 46, 41, 48],
}));

function createVoice(baseName, text, rate, voice = "Tingting") {
  const wav = path.join(directory, `${baseName}.wav`);
  rmSync(path.join(directory, `${baseName}.aiff`), { force: true });
  rmSync(path.join(directory, `${baseName}.m4a`), { force: true });
  execFileSync("/usr/bin/say", [
    "-v",
    voice,
    "-r",
    String(rate),
    "-o",
    wav,
    "--data-format=LEI16@22050",
    text,
  ]);
}

createVoice(
  "voice-authorized-reference",
  "这里是授权基准声样本。请留意音色、停顿、尾音和呼吸节奏。本段仅用于本地技术核验。",
  168,
);
createVoice(
  "voice-cloned-commerce",
  "今天为大家推荐这套家庭教育读物。点击页面链接即可购买，数量有限，请尽快下单。",
  176,
);
createVoice(
  "voice-cloned-drama",
  "我从未答应离开这座城。真相公开之前，任何人都不能替我作出决定。",
  158,
);
createVoice(
  "voice-unrelated-control",
  "系统正在记录一段完全不同的对照声音，用于排除误判。",
  170,
  "Reed (中文（中国大陆）)",
);

console.log(`Generated audio assets in ${directory}`);
