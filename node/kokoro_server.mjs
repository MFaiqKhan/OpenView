// Local text-to-speech server. One JSON request per stdin line: {"id":1,"text":"...","out":"/path.wav"}
// Replies with one JSON line per request: {"id":1,"ok":true,"seconds":0.8,"audio_s":1.9}
import { KokoroTTS } from "kokoro-js";
import { writeFileSync } from "node:fs";
import readline from "node:readline";

const voice = process.env.TANDEM_VOICE || "af_heart";
const t0 = performance.now();
const tts = await KokoroTTS.from_pretrained("onnx-community/Kokoro-82M-v1.0-ONNX", { dtype: process.env.TANDEM_TTS_DTYPE || "fp32", device: "cpu" });
console.log(JSON.stringify({ ready: true, load_s: +((performance.now() - t0) / 1000).toFixed(2), voice }));

function wav(x, sr) {
  const n = x.length, b = Buffer.alloc(44 + n * 2);
  b.write("RIFF", 0); b.writeUInt32LE(36 + n * 2, 4); b.write("WAVEfmt ", 8); b.writeUInt32LE(16, 16);
  b.writeUInt16LE(1, 20); b.writeUInt16LE(1, 22); b.writeUInt32LE(sr, 24); b.writeUInt32LE(sr * 2, 28);
  b.writeUInt16LE(2, 32); b.writeUInt16LE(16, 34); b.write("data", 36); b.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) b.writeInt16LE(Math.round(Math.max(-1, Math.min(1, x[i])) * 32767), 44 + i * 2);
  return b;
}

const rl = readline.createInterface({ input: process.stdin });
for await (const line of rl) {
  if (!line.trim()) continue;
  let req;
  try { req = JSON.parse(line); } catch { continue; }
  const t = performance.now();
  try {
    const a = await tts.generate(req.text, { voice: req.voice || voice, speed: req.speed || 1.05 });
    writeFileSync(req.out, wav(a.audio, a.sampling_rate));
    console.log(JSON.stringify({ id: req.id, ok: true, seconds: +((performance.now() - t) / 1000).toFixed(2), audio_s: +(a.audio.length / a.sampling_rate).toFixed(2) }));
  } catch (e) {
    console.log(JSON.stringify({ id: req.id, ok: false, error: String(e).slice(0, 200) }));
  }
}
