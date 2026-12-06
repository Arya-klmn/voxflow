/** Animated audio waveform. Reads an AnalyserNode when recording, otherwise breathes gently. */
export class Waveform {
  constructor(canvas, onLevel) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.onLevel = onLevel;
    this.analyser = null;
    this.bars = 72;
    this.heights = new Float32Array(this.bars);
    this.raf = 0;
    this.t = 0;
    this.reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  setAnalyser(a) { this.analyser = a; this.data = a ? new Uint8Array(a.frequencyBinCount) : null; }

  start() { if (!this.raf) this.raf = requestAnimationFrame(this._frame); }
  stop() { cancelAnimationFrame(this.raf); this.raf = 0; }

  _resize() {
    const dpr = Math.min(devicePixelRatio || 1, 2);
    const w = this.canvas.clientWidth, h = this.canvas.clientHeight;
    if (this.canvas.width !== w * dpr || this.canvas.height !== h * dpr) {
      this.canvas.width = w * dpr; this.canvas.height = h * dpr;
    }
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return [w, h];
  }

  _frame = () => {
    this.raf = requestAnimationFrame(this._frame);
    const [w, h] = this._resize();
    const g = this.ctx;
    g.clearRect(0, 0, w, h);
    this.t += 0.03;
    let level = 0;
    if (this.analyser) {
      this.analyser.getByteFrequencyData(this.data);
      const usable = Math.floor(this.data.length * 0.55);  // voice band
      for (let i = 0; i < this.bars; i++) {
        const idx = Math.floor((i / this.bars) * usable);
        const v = this.data[idx] / 255;
        this.heights[i] += (v - this.heights[i]) * 0.35;
        level += v;
      }
      level = Math.min(1, (level / this.bars) * 2.2);
    } else {
      for (let i = 0; i < this.bars; i++) {
        const idle = this.reduced ? 0.05 : 0.07 + 0.04 * Math.sin(this.t + i * 0.42) * Math.sin(this.t * 0.6 + i * 0.13);
        this.heights[i] += (idle - this.heights[i]) * 0.1;
      }
    }
    this.onLevel && this.onLevel(level);
    const cs = getComputedStyle(this.canvas);
    g.fillStyle = this.analyser ? (cs.getPropertyValue("--mari").trim() || "#EAAA00") : (cs.getPropertyValue("--faint").trim() || "#6E5953");
    const gap = 3;
    const fit = Math.max(8, Math.min(72, Math.floor((w + gap) / (3 + gap))));  // bars >= 3 px wide at any width
    if (fit !== this.bars) {
      const old = this.heights;
      this.bars = fit;
      this.heights = new Float32Array(fit).map((_, i) => old[Math.floor((i / fit) * old.length)] || 0);
    }
    const bw = Math.max(1, (w - gap * (this.bars - 1)) / this.bars);
    if (w <= 0 || h <= 0) return;
    for (let i = 0; i < this.bars; i++) {
      const bh = Math.max(3, this.heights[i] * h * 0.95);
      const x = i * (bw + gap), y = (h - bh) / 2;
      g.globalAlpha = this.analyser ? 1 : 0.35;
      g.beginPath();
      g.roundRect ? g.roundRect(x, y, bw, bh, Math.min(bw, bh) / 2) : g.rect(x, y, bw, bh);
      g.fill();
    }
    g.globalAlpha = 1;
  };
}
