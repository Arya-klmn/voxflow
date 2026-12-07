// Run with: node --test tests/frontend/pcm-worklet.test.cjs
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../app/static/js/pcm-worklet.js"), "utf8");

function createWorklet(rate) {
  const chunks = [];
  let Processor;
  vm.runInNewContext(source, {
    sampleRate: rate,
    AudioWorkletProcessor: class {
      constructor() {
        this.port = {
          postMessage(buffer, transfer) {
            assert.equal(transfer[0], buffer);
            chunks.push(new Int16Array(structuredClone(buffer, { transfer: [buffer] })));
            assert.equal(buffer.byteLength, 0);
          },
        };
      }
    },
    registerProcessor(name, ctor) {
      assert.equal(name, "pcm-processor");
      Processor = ctor;
    },
  });
  return { worklet: new Processor(), chunks };
}

function reference(input, rate) {
  let prev = 0;
  let phase = 0;
  const expected = [];
  for (const current of input) {
    while (phase <= 1) {
      const interpolated = prev + (current - prev) * phase;
      expected.push(Math.round(Math.max(-1, Math.min(1, interpolated)) * 32767));
      phase += rate / 16000;
    }
    phase -= 1;
    prev = current;
  }
  return Int16Array.from(expected);
}

for (const rate of [8000, 16000, 24000, 32000, 44100, 48000, 96000]) {
  test(`matches streaming PCM at ${rate} Hz across uneven render quanta`, () => {
    const input = Float32Array.from({ length: rate / 4 + 17 }, (_, i) =>
      1.15 * Math.sin(i / 37) * Math.cos(i / 11));
    const { worklet, chunks } = createWorklet(rate);
    assert.equal(worklet.process([]), true);
    assert.equal(worklet.process([[new Float32Array(0)]]), true);
    const sizes = [1, 3, 128, 256, 2, 64, 31];
    for (let i = 0, block = 0; i < input.length; block++) {
      const end = Math.min(i + sizes[block % sizes.length], input.length);
      assert.equal(worklet.process([[input.subarray(i, end)]]), true);
      if (block % 11 === 0) assert.equal(worklet.process([]), true);
      i = end;
    }
    const expected = reference(input, rate);
    assert.equal(chunks.length, Math.floor(expected.length / 800));
    chunks.forEach((chunk, i) => {
      assert.equal(chunk.byteLength, 1600);
      assert.deepEqual(chunk, expected.slice(i * 800, (i + 1) * 800));
    });
    assert.deepEqual(Int16Array.from(worklet.out.subarray(0, worklet.n)),
      expected.slice(chunks.length * 800));
  });
}
