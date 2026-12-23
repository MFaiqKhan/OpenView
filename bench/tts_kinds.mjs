// How long the voice takes to load and to speak, for the model in different sizes.
// node bench/tts_kinds.mjs CACHE_FOLDER OUT_FOLDER fp32 q8 ...      (from the project folder)
import { writeFileSync, mkdirSync } from "node:fs";
import { pathToFileURL } from "node:url";
import path from "node:path";
const load = f => import(pathToFileURL(path.resolve("node/node_modules", f)).href);
const [cache, out, ...kinds] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const t00 = performance.now();
const { env } = await load("@huggingface/transformers/dist/transformers.node.mjs");
env.cacheDir = cache;
const { KokoroTTS } = await load("kokoro-js/dist/kokoro.js");
console.log(`packages ${((performance.now() - t00) / 1000).toFixed(2)} s`);
const TEXTS = ["On it.", "Your room is booked for Monday, the twenty-first of December.", "I moved nine files into three folders. Two of them had the same name, so I kept both and added a number.",
  "The cheapest flight leaves at six forty in the morning and costs two hundred and twelve dollars."];
function wav(x, sr) {
  const n = x.length, b = Buffer.alloc(44 + n * 2);
  b.write("RIFF", 0); b.writeUInt32LE(36 + n * 2, 4); b.write("WAVEfmt ", 8); b.writeUInt32LE(16, 16); b.writeUInt16LE(1, 20); b.writeUInt16LE(1, 22);
  b.writeUInt32LE(sr, 24); b.writeUInt32LE(sr * 2, 28); b.writeUInt16LE(2, 32); b.writeUInt16LE(16, 34); b.write("data", 36); b.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) b.writeInt16LE(Math.round(Math.max(-1, Math.min(1, x[i])) * 32767), 44 + i * 2);
  return b;
}
for (const kind of kinds) {
  let t = performance.now();
  const tts = await KokoroTTS.from_pretrained("onnx-community/Kokoro-82M-v1.0-ONNX", { dtype: kind, device: "cpu" });
  const loaded = (performance.now() - t) / 1000, row = [];
  for (const [i, text] of TEXTS.entries()) {
    const times = [];
    let a;
    for (let k = 0; k < 3; k++) { t = performance.now(); a = await tts.generate(text, { voice: "af_heart", speed: 1.05 }); times.push((performance.now() - t) / 1000); }
    writeFileSync(path.join(out, `${kind}-${i}.wav`), wav(a.audio, a.sampling_rate));
    row.push(`${Math.min(...times).toFixed(2)} s for ${(a.audio.length / a.sampling_rate).toFixed(1)} s`);
  }
  console.log(`${kind.padEnd(6)} loaded in ${loaded.toFixed(2)} s; ${row.join("; ")}; memory ${(process.memoryUsage().rss / 1e6).toFixed(0)} MB`);
}
