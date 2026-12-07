/**
 * Microphone -> AudioWorklet (16 kHz PCM) -> WebSocket, with automatic reconnection.
 *
 * Events (CustomEvent.detail = payload): state, ready, vad, partial, final, translation, error, stopped.
 * States: idle | connecting | listening | paused | reconnecting | stopping
 */
const MAX_QUEUED_CHUNKS = 300; // 15 s of 50 ms chunks buffered while the socket is down
const PING_EVERY_MS = 3000;
const MAX_RETRIES = 6;

export class LiveSession extends EventTarget {
  constructor(opts) {
    super();
    this.opts = { source: "auto", target: "", model: "", translate: true, echoCancellation: true, noiseSuppression: true, ...opts };
    this.state = "idle";
    this.analyser = null;
    this._queue = [];
    this._retries = 0;
    this._ws = null;
    this._intentional = false;
    this._elapsed = 0;
    this._tick = null;
  }

  emit(type, detail) { this.dispatchEvent(new CustomEvent(type, { detail })); }
  _set(state) { if (this.state !== state) { this.state = state; this.emit("state", state); } }

  elapsedMs() { return this._elapsed + (this._tick ? performance.now() - this._tick : 0); }
  _resumeClock() { if (!this._tick) this._tick = performance.now(); }
  _pauseClock() { if (this._tick) { this._elapsed += performance.now() - this._tick; this._tick = null; } }

  async start() {
    if (this.state !== "idle") return;
    if (globalThis.isSecureContext === false || !globalThis.navigator?.mediaDevices?.getUserMedia) {
      this.emit("error", {
        code: "mic",
        fatal: true,
        message: globalThis.isSecureContext === false
          ? "Microphone recording requires HTTPS or localhost. Open the secure address and try again."
          : "This browser does not support microphone recording. Try an up-to-date browser.",
      });
      return;
    }
    this._set("connecting");
    this._intentional = false;
    try {
      this._stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          ...(this.opts.deviceId ? { deviceId: { exact: this.opts.deviceId } } : {}),
          echoCancellation: this.opts.echoCancellation,
          noiseSuppression: this.opts.noiseSuppression,
          autoGainControl: true,
        },
      });
    } catch (e) {
      this._set("idle");
      if (e && e.name === "OverconstrainedError" && this.opts.deviceId) {  // saved microphone was unplugged
        this.opts.deviceId = "";
        this.emit("device_missing", {});
        return this.start();
      }
      const denied = e && (e.name === "NotAllowedError" || e.name === "SecurityError");
      const busy = e && (e.name === "NotReadableError" || e.name === "AbortError");
      const missing = e && (e.name === "NotFoundError" || e.name === "OverconstrainedError");
      this.emit("error", {
        code: "mic",
        fatal: true,
        message: denied ? "Microphone access was blocked. Allow it in your browser's site settings and try again."
          : missing ? "No microphone was found. Connect one and try again."
          : busy ? "The microphone is unavailable. Close any app using it and check your system microphone settings."
          : "The microphone could not be started.",
      });
      return;
    }
    try {
      this._ctx = new (window.AudioContext || window.webkitAudioContext)({ latencyHint: "interactive" });
      await this._ctx.audioWorklet.addModule("/js/pcm-worklet.js");
      await this._ctx.resume();
      const source = this._ctx.createMediaStreamSource(this._stream);
      this._node = new AudioWorkletNode(this._ctx, "pcm-processor");
      this._node.port.onmessage = (e) => this._onChunk(e.data);
      this.analyser = this._ctx.createAnalyser();
      this.analyser.fftSize = 1024;
      this.analyser.smoothingTimeConstant = 0.75;
      source.connect(this._node);
      // Keep the audio processing graph pulled; mute output to avoid microphone feedback.
      const mute = this._ctx.createGain();
      mute.gain.value = 0;
      this._node.connect(mute).connect(this._ctx.destination);
      source.connect(this.analyser);
      // Safari/iOS can suspend audio (calls, other apps): try to resume, tell the user if it stays down.
      this._ctx.onstatechange = () => {
        const st = this._ctx && this._ctx.state;
        if ((st === "suspended" || st === "interrupted") && (this.state === "listening" || this.state === "reconnecting")) {
          this._ctx.resume().catch(() => {});
          setTimeout(() => {
            if (this._ctx && this._ctx.state !== "running" && this.state === "listening") {
              this.emit("error", { code: "audio_interrupted", fatal: false, message: "Audio capture was interrupted by the system. Recording resumes when audio is available." });
            }
          }, 1500);
        }
      };
      this._stream.getAudioTracks()[0].addEventListener("ended", () => {
        if (this.state !== "idle" && this.state !== "stopping") {
          this.emit("error", { code: "mic_lost", fatal: true, message: "The microphone was disconnected." });
          this.stop();
        }
      });
    } catch {
      this._teardownAudio();
      this._set("idle");
      this.emit("error", { code: "audio", fatal: true, message: "Audio processing is not supported in this browser. Try a recent Chrome, Edge or Firefox over HTTPS." });
      return;
    }
    this._resumeClock();
    this._connect();
  }

  _url() {
    const o = this.opts;
    const q = new URLSearchParams({ source: o.source || "auto", target: o.target || "", translate: o.translate ? "1" : "0" });
    if (o.model) q.set("model", o.model);
    return `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/transcribe?${q}`;
  }

  _connect() {
    const ws = new WebSocket(this._url());
    ws.binaryType = "arraybuffer";
    this._ws = ws;
    ws.onopen = () => {
      clearInterval(this._pinger);
      const ping = () => ws.readyState === WebSocket.OPEN && ws.send(JSON.stringify({ type: "ping", t: performance.now() }));
      this._pinger = setInterval(ping, PING_EVERY_MS);
      setTimeout(ping, 300);
      for (const chunk of this._queue.splice(0)) ws.send(chunk);  // flush audio captured while offline
    };
    ws.onmessage = (ev) => {
      let m;
      try { m = JSON.parse(ev.data); } catch { return; }
      if (m.type === "ready") { this._retries = 0; if (this.state !== "paused") this._set("listening"); }
      if (m.type === "pong" && typeof m.t === "number") {
        const rtt = performance.now() - m.t;
        this.rtt = rtt;
        this._send({ type: "rtt", ms: Math.round(rtt * 10) / 10 });  // server keeps it for the analytics page
        this.emit("rtt", { ms: rtt });
        return;
      }
      if (m.type === "error" && m.fatal) {
        this.emit(m.type, m);
        this._intentional = true;
        this._stoppedByServer = true;
        this.stop();
        return;
      }
      this.emit(m.type, m);
      if (m.type === "stopped") this._stoppedByServer = true;
    };
    ws.onclose = () => {
      if (this._ws !== ws) return;
      clearInterval(this._pinger);
      if (this._intentional || this.state === "idle" || this.state === "stopping") return;
      this._reconnect();
    };
    ws.onerror = () => { /* onclose follows */ };
  }

  _reconnect() {
    if (this._retries >= MAX_RETRIES) {
      this.emit("error", { code: "connection", fatal: true, message: "The connection to the server was lost and could not be restored." });
      this.stop();
      return;
    }
    this._set("reconnecting");
    const delay = Math.min(500 * 2 ** this._retries, 8000);
    this._retries += 1;
    this._timer = setTimeout(() => { if (this.state === "reconnecting") this._connect(); }, delay);
  }

  _onChunk(buffer) {
    if (this.state === "paused" || this.state === "stopping" || this.state === "idle") return;
    const ws = this._ws;
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(buffer);
    else if (this._queue.length < MAX_QUEUED_CHUNKS) this._queue.push(buffer);
  }

  _send(obj) { if (this._ws && this._ws.readyState === WebSocket.OPEN) this._ws.send(JSON.stringify(obj)); }

  configure(patch) {
    Object.assign(this.opts, patch);
    this._send({ type: "config", source: this.opts.source, target: this.opts.target || null, translate: !!this.opts.translate });
  }

  pause() {
    if (this.state !== "listening") return;
    this._send({ type: "flush" });  // finish the current utterance now
    this._pauseClock();
    this._set("paused");
  }

  resume() {
    if (this.state !== "paused") return;
    this._resumeClock();
    this._set("listening");
  }

  _teardownAudio() {
    try { this._stream && this._stream.getTracks().forEach((t) => t.stop()); } catch { /* ignore */ }
    try { this._node && this._node.disconnect(); } catch { /* ignore */ }
    try { this._ctx && this._ctx.state !== "closed" && this._ctx.close(); } catch { /* ignore */ }
    this._stream = this._node = this._ctx = this.analyser = null;
  }

  /** Stop capturing, let the server finish pending text and translations, then close. */
  async stop() {
    if (this.state === "idle" || this.state === "stopping") return;
    const wasOpen = !this._intentional && this._ws && this._ws.readyState === WebSocket.OPEN;
    this._set("stopping");
    clearTimeout(this._timer);
    clearInterval(this._pinger);
    this._pauseClock();
    this._teardownAudio();
    if (wasOpen) {
      this._stoppedByServer = false;
      this._send({ type: "stop" });
      const deadline = performance.now() + 45000;
      while (!this._stoppedByServer && this._ws?.readyState === WebSocket.OPEN && performance.now() < deadline) {
        await new Promise((r) => setTimeout(r, 80));
      }
      if (!this._stoppedByServer) this.emit("error", { code: "stop_timeout", fatal: false, message: "Final results did not arrive before the connection closed. Confirmed text is retained." });
    }
    this._intentional = true;
    try { this._ws && this._ws.close(); } catch { /* ignore */ }
    this._ws = null;
    this._queue = [];
    this._set("idle");
    this.emit("stopped", {});
  }
}
