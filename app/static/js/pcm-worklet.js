// Runs on the audio thread. Streaming linear resampler: mic rate (44.1/48 kHz) -> 16 kHz mono int16,
// posted to the main thread in 50 ms (800-sample) chunks: small enough for low latency, large enough to keep
// WebSocket overhead negligible (20 messages/s). No per-block allocations.
class PCMProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    // At integer downsampling ratios (notably 48 -> 16 kHz), interpolation
    // lands exactly on input samples. Retain the initial zero at t = -1.
    this.integerStep = Number.isInteger(this.ratio) && this.ratio > 1 ? this.ratio : 0;
    this.nextInput = null;
    this.p = 0;      // position of the next output sample, relative to `prev` (0 <= p < ratio)
    this.prev = 0;
    this.out = new Int16Array(800);
    this.n = 0;
  }

  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch || !ch.length) return true;
    if (this.integerStep) {
      this.processInteger(ch);
      return true;
    }
    for (let i = 0; i < ch.length; i++) {
      const cur = ch[i];
      while (this.p <= 1) {
        let s = this.prev + (cur - this.prev) * this.p;
        s = s > 1 ? 1 : s < -1 ? -1 : s;
        this.out[this.n++] = Math.round(s * 32767);
        this.p += this.ratio;
        if (this.n === 800) {
          this.port.postMessage(this.out.buffer, [this.out.buffer]);
          this.out = new Int16Array(800);
          this.n = 0;
        }
      }
      this.p -= 1;
      this.prev = cur;
    }
    return true;
  }
  processInteger(ch) {
    let i = this.nextInput;
    let out = this.out;
    let n = this.n;
    if (i === null) {
      out[n++] = 0;
      i = this.integerStep - 1;
    }
    for (; i < ch.length; i += this.integerStep) {
      const s = ch[i];
      out[n++] = Math.round((s > 1 ? 1 : s < -1 ? -1 : s) * 32767);
      if (n === 800) {
        this.port.postMessage(out.buffer, [out.buffer]);
        out = new Int16Array(800);
        n = 0;
      }
    }
    this.nextInput = i - ch.length;
    this.out = out;
    this.n = n;
  }
}
registerProcessor("pcm-processor", PCMProcessor);
