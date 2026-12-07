// Synthetic worklet CPU benchmark (no browser, network, or speech provider).
// Usage: node tests/frontend/bench-pcm-worklet.cjs <baseline-git-revision>
const { execFileSync } = require("node:child_process");
const { readFileSync } = require("node:fs");
const { performance } = require("node:perf_hooks");
const path = require("node:path");

const root = path.resolve(__dirname, "../..");
const file = "app/static/js/pcm-worklet.js";
if (!process.argv[2]) {
  console.error("Pass the baseline Git revision as the first argument.");
  process.exit(1);
}
const before = execFileSync("git", ["show", `${process.argv[2]}:${file}`],
  { cwd: root, encoding: "utf8" });
const after = readFileSync(path.join(root, file), "utf8");
const rounds = 11;
const blocks = 50000;

function makeRun(code, sampleRate) {
  return new Function("sampleRate", "performance", "blocks", `
    let processor;
    let sent = 0;
    class AudioWorkletProcessor {
      // Count transfers; browser message delivery is deliberately outside the measurement.
      port = { postMessage(buffer) { sent += buffer.byteLength; } };
    }
    function registerProcessor(_, ctor) { processor = ctor; }
    ${code}
    const inputs = Array.from({ length: 64 }, (_, block) =>
      [[Float32Array.from({ length: 128 }, (_, i) => Math.sin((block * 128 + i) / 7))]]);
    return function run() {
      sent = 0;
      const worklet = new processor();
      const start = performance.now();
      for (let i = 0; i < blocks; i++) worklet.process(inputs[i & 63]);
      return { ms: performance.now() - start, bytes: sent };
    };
  `)(sampleRate, performance, blocks);
}

for (const rate of [48000, 44100]) {
  const runs = [makeRun(before, rate), makeRun(after, rate)];
  const time = [[], []];
  runs.forEach((run) => { run(); run(); });
  for (let trial = 0; trial < rounds; trial++) {
    const first = trial % 2;
    const a = runs[first]();
    const b = runs[1 - first]();
    if (a.bytes !== b.bytes) throw new Error("Mismatched output sizes");
    time[first].push(a.ms);
    time[1 - first].push(b.ms);
  }
  const [oldMs, newMs] = time.map((samples) => samples.sort((a, b) => a - b)[rounds >> 1]);
  console.log(`${rate} Hz, median of ${rounds} × ${blocks} blocks: ${oldMs.toFixed(2)} ms → ${newMs.toFixed(2)} ms (${(100 * (newMs / oldMs - 1)).toFixed(1)}% CPU time)`);
}
