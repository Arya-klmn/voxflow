/** Live workspace. State lives at module level so a recording survives navigating to other pages. */
import { api } from "../api.js";
import { LiveSession } from "../recorder.js";
import { lang, langLabel, langName, languages, setSetting, state, translationReady } from "../state.js";
import { Waveform } from "../waveform.js";
import { clear, confirmDialog, copyText, fmtMs, fmtTimer, h, icon, menu, toast } from "../ui.js";
import { exportJson, exportPdf, exportTxt, offerVocabulary } from "./transcript.js";

const live = {
  session: null, segs: new Map(), order: [], partial: null,
  speechActive: false, pendingFinals: 0, pendingTr: 0, accumMs: 0,
  savedId: null, dirty: false, title: "", errored: false, touched: false,
  opts: { source: "auto", target: "" }, view: null, lastErr: { code: "", at: 0 },
  lat: {}, lastPartialAt: 0, devices: [],
};

const STATUS = {
  idle: "Ready", connecting: "Connecting…", listening: "Listening", hearing: "Hearing speech",
  processing: "Processing", translating: "Translating", paused: "Paused", reconnecting: "Reconnecting…",
  saved: "Saved to history", error: "Stopped with an error",
};

const notify = () => live.view && live.view.render();
const ordered = () => live.order.map((id) => live.segs.get(id));
const hasText = () => live.order.length > 0;
const elapsed = () => live.accumMs + (live.session ? live.session.elapsedMs() : 0);
const translating = () => !!(state.settings.translate && live.opts.target && translationReady());
export const isRecording = () => !!live.session;

function status() {
  const s = live.session?.state ?? "idle";
  if (s === "connecting") return "connecting";
  if (s === "reconnecting") return "reconnecting";
  if (s === "stopping") return "processing";
  if (s === "paused") return "paused";
  if (s === "listening") {
    if (live.speechActive) return "hearing";
    if (live.pendingFinals > 0) return "processing";
    if (live.pendingTr > 0) return "translating";
    return "listening";
  }
  if (live.pendingTr > 0) return "translating";
  if (live.errored) return "error";
  if (live.savedId && !live.dirty) return "saved";
  return "idle";
}

// ---------------------------------------------------------------- session wiring
function resetTranscript() {
  Object.assign(live, { segs: new Map(), order: [], partial: null, speechActive: false, pendingFinals: 0, pendingTr: 0,
    accumMs: 0, savedId: null, dirty: false, title: "", errored: false, lat: {}, lastPartialAt: 0 });
}

function friendly(d) {
  if (live.lastErr.code === d.code && Date.now() - live.lastErr.at < 6000) return;
  live.lastErr = { code: d.code, at: Date.now() };
  toast("err", d.fatal ? "Recording stopped" : "Heads up", d.message);
}

function attach(session) {
  const on = (type, fn) => session.addEventListener(type, (e) => { fn(e.detail); notify(); });
  on("state", () => {
    if (session.state === "reconnecting") { live.speechActive = false; live.pendingFinals = 0; live.partial = null; }
    live.view && live.view.syncAnalyser();
  });
  on("rtt", (d) => { live.lat.rtt = d.ms; });
  on("device_missing", () => { setSetting({ micId: "" }); toast("info", "Saved microphone not found", "Using the default microphone instead."); });
  on("vad", (d) => {
    if (d.state === "speech") { live.speechActive = true; live.lastPartialAt = 0; }
    else { live.speechActive = false; live.pendingFinals += 1; }
  });
  on("partial", (d) => {
    if (d.rejected) { live.partial = { id: d.id, stable: d.stable, tentative: "" }; return; }
    const now = performance.now();
    if (live.lastPartialAt) live.lat.interval = now - live.lastPartialAt;
    else live.lat.first = d.since_onset_ms;
    live.lastPartialAt = now;
    live.partial = { id: d.id, stable: d.stable, tentative: d.tentative, language: d.language };
  });
  on("final", (d) => {
    live.pendingFinals = Math.max(0, live.pendingFinals - 1);
    if (live.partial?.id === d.id) live.partial = null;
    if (!d.text) return;
    if (d.timings) live.lat.final = d.timings.final_latency_ms;
    const wants = d.translation_pending ?? !!(session.opts.translate && session.opts.target);
    live.segs.set(d.id, { id: d.id, text: d.text, recognised: d.text, romanized: d.romanized, language: d.language,
      translation: undefined, trRoman: null, trPending: wants, edited: false });
    live.order.push(d.id);
    if (wants) live.pendingTr += 1;
    live.dirty = true;
  });
  on("translation", (d) => {
    const seg = live.segs.get(d.id);
    if (!seg || !seg.trPending) return;
    live.pendingTr = Math.max(0, live.pendingTr - 1);
    seg.trPending = false;
    seg.translation = d.text;
    seg.trRoman = d.romanized || null;
    if (d.text && !d.cached) live.lat.translation = d.latency_ms;
    if (d.text) live.dirty = true;
  });
  on("error", (d) => { if (d.fatal) live.errored = true; friendly(d); });
  on("stopped", async () => {
    live.accumMs += session.elapsedMs();
    live.session = null;
    live.speechActive = false; live.pendingFinals = 0; live.partial = null;
    for (const seg of live.segs.values()) if (seg.trPending) { seg.trPending = false; live.pendingTr = Math.max(0, live.pendingTr - 1); }
    refreshDevices();
    notify();
    if (state.settings.autoSave && hasText() && live.dirty) await save(true);
  });
}

async function start() {
  if (live.session) return;
  if (live.savedId && !live.dirty) resetTranscript();  // a saved transcript is finished: start a fresh one
  const session = new LiveSession({
    source: live.opts.source, target: live.opts.target, translate: translating(), model: state.caps?.speech?.models?.includes(state.settings.model) ? state.settings.model : "",
    deviceId: state.settings.micId, echoCancellation: state.settings.echoCancellation, noiseSuppression: state.settings.noiseSuppression,
  });
  live.session = session;
  live.errored = false;
  attach(session);
  session.addEventListener("error", (e) => { if (["mic", "audio"].includes(e.detail.code)) live.session = null; notify(); });
  notify();
  await session.start();
  if (session.state === "idle" && live.session === session) live.session = null;
  refreshDevices();
  notify();
}

const stop = () => live.session && live.session.stop();
const toggle = () => (live.session ? stop() : start());
function pauseResume() {
  const s = live.session;
  if (!s) return;
  s.state === "paused" ? s.resume() : s.pause();
  notify();
}

async function refreshDevices() {
  try {
    const all = await navigator.mediaDevices.enumerateDevices();
    live.devices = all.filter((d) => d.kind === "audioinput" && d.deviceId !== "default" && d.deviceId !== "communications");
  } catch { live.devices = []; }
  notify();
}
if (navigator.mediaDevices?.addEventListener) navigator.mediaDevices.addEventListener("devicechange", refreshDevices);

// ---------------------------------------------------------------- text helpers
const originalText = () => ordered().map((s) => s.text).join("\n");
const translatedText = () => ordered().filter((s) => s.translation).map((s) => s.translation).join("\n");
const romanOf = (s) => s.trRoman || s.romanized || null;
const romanText = () => ordered().filter((s) => s.trRoman).map((s) => s.trRoman).join("\n");

function dominantLanguage() {
  if (live.opts.source !== "auto") return live.opts.source;
  const counts = {};
  for (const s of ordered()) if (s.language) counts[s.language] = (counts[s.language] || 0) + 1;
  return Object.entries(counts).sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
}

function currentAsTranscript() {
  const translated = translatedText();
  return {
    title: live.title.trim() || `Recording · ${new Date().toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}`,
    text: originalText(), language: dominantLanguage(),
    target_language: translated ? live.opts.target || null : null,
    translated_text: translated || null, romanized_text: romanText() || null,
    duration_seconds: Math.round(elapsed() / 100) / 10,
  };
}

async function save(auto = false) {
  if (!hasText()) return toast("info", "Nothing to save yet");
  const payload = currentAsTranscript();
  try {
    const row = live.savedId ? await api.put(`/api/transcriptions/${live.savedId}`, payload) : await api.post("/api/transcriptions", payload);
    live.savedId = row.id;
    live.dirty = false;
    toast("ok", auto ? "Saved automatically" : "Saved to history", row.title, { label: "Open history", onClick: () => { location.hash = "#/history"; } });
  } catch (e) { toast("err", "Could not save", e.message); }
  notify();
}

async function clearAll() {
  if (hasText() && live.dirty) {
    const ok = await confirmDialog({ title: "Clear this transcript?", message: "It has not been saved. Clearing removes it from the workspace.", confirmLabel: "Clear", danger: true });
    if (!ok) return;
  }
  const session = live.session;
  resetTranscript();
  if (session) live.accumMs = -session.elapsedMs();  // keeps the running timer consistent
  notify();
}

/** "New transcription": a fresh, empty workspace (asks first if there is unsaved text). */
export async function newTranscription() {
  if (live.session) { location.hash = "#/live"; return toast("info", "A recording is in progress", "Stop it before starting a new transcription."); }
  if (hasText() && live.dirty) {
    const ok = await confirmDialog({ title: "Start a new transcription?", message: "The current transcript has not been saved and will be cleared.", confirmLabel: "Start new", danger: true });
    if (!ok) return;
  }
  resetTranscript();
  location.hash = "#/live";
  notify();
}

async function editSegment(seg, newText) {
  newText = newText.trim();
  if (!newText || newText === seg.text) return;
  const before = seg.text;
  seg.text = newText; seg.edited = true; live.dirty = true;
  try { seg.romanized = seg.language ? (await api.post("/api/transliterate", { text: newText, language: seg.language })).text : null; } catch { seg.romanized = null; }
  notify();
  if (translating() && seg.language && seg.language !== live.opts.target) {
    seg.trPending = true; live.pendingTr += 1; notify();
    try {
      const r = await api.post("/api/translate", { text: newText, source: seg.language, target: live.opts.target });
      seg.translation = r.text; seg.trRoman = r.romanized; live.lat.translation = r.cached ? live.lat.translation : r.latency_ms;
    } catch (e) { toast("err", "Could not translate the corrected sentence", e.message); }
    seg.trPending = false; live.pendingTr = Math.max(0, live.pendingTr - 1);
  }
  notify();
  toast("ok", "Sentence corrected", "", { label: "Teach VoxFlow these words", onClick: () => offerVocabulary(before, newText, seg.language) });
}

export const liveActions = {
  toggle, pauseResume, save: () => save(false), newTranscription,
  copyOriginal: () => (hasText() ? copyText(originalText(), "Original copied") : toast("info", "Nothing to copy yet")),
};

window.addEventListener("beforeunload", (e) => {
  if (live.session || (hasText() && live.dirty)) { e.preventDefault(); e.returnValue = ""; }
});

// ---------------------------------------------------------------- view
export function mount(root) {
  if (!live.touched && !live.session) live.opts = { source: state.settings.source, target: state.settings.target };
  if (!translationReady()) live.opts.target = live.opts.target || "";
  let editing = null;  // segment id being edited inline

  const statusEl = h("span", { class: "status", role: "status", "aria-live": "polite" }, h("span", { class: "dot" }), h("span"));
  const timer = h("div", { class: "timer", "aria-label": "Recording time" }, "00:00");
  const canvas = h("canvas", { class: "wave", "aria-hidden": "true" });
  const levelBar = h("i");
  const mic = h("button", { class: "mic", onclick: toggle }, icon("mic"));
  const pauseBtn = h("button", { class: "btn", onclick: pauseResume }, icon("pause"), h("span", {}, "Pause"));
  const stopBtn = h("button", { class: "btn", onclick: stop }, icon("square"), "Stop");
  const sourceSel = h("select", { class: "select", id: "src", onchange: (e) => changeLang("source", e.target.value) });
  const targetSel = h("select", { class: "select", id: "tgt", onchange: (e) => changeLang("target", e.target.value) });
  const micSel = h("select", { class: "select", id: "micsel", onchange: (e) => { setSetting({ micId: e.target.value }); if (live.session) toast("info", "Microphone changed", "It is used from the next recording."); } });
  const trSwitch = h("input", { type: "checkbox", id: "tr-on", onchange: (e) => { setSetting({ translate: e.target.checked }); live.touched = true; reconfigure(); render(); } });
  const romanSwitch = h("input", { type: "checkbox", id: "roman", onchange: (e) => { setSetting({ showRoman: e.target.checked }); render(); } });
  const titleIn = h("input", { class: "input", placeholder: "Untitled recording", maxLength: 200, "aria-label": "Title", value: live.title, oninput: (e) => { live.title = e.target.value; live.dirty = live.dirty || hasText(); } });
  const layoutCtl = h("div", { class: "seg-ctrl", role: "group", "aria-label": "Panel layout" });
  const notices = h("div");
  const latency = h("div", { class: "latency", "aria-label": "Measured latency for this session" });
  const panels = h("div", { class: "panels" });
  const origBody = h("div", { class: "panel-body" });
  const trBody = h("div", { class: "panel-body" });
  const romBody = h("div", { class: "panel-body" });
  const saveBtn = h("button", { class: "btn primary", onclick: () => save(false) }, icon("save"), h("span", {}, "Save"));
  const copyBtn = h("button", { class: "btn", onclick: (e) => copyMenu(e.currentTarget) }, icon("copy"), "Copy");
  const exportBtn = h("button", { class: "btn", onclick: (e) => exportMenu(e.currentTarget) }, icon("download"), "Export");
  const clearBtn = h("button", { class: "btn ghost", onclick: clearAll }, icon("eraser"), "Clear");

  const wave = new Waveform(canvas, (lv) => { mic.style.setProperty("--level", lv.toFixed(3)); levelBar.style.width = `${Math.round(lv * 100)}%`; });
  wave.start();

  function reconfigure() {
    live.session && live.session.configure({ source: live.opts.source, target: live.opts.target, translate: translating() });
  }
  function changeLang(which, value) {
    live.touched = true;
    live.opts[which] = value;
    if (which === "source" && value !== "auto" && live.opts.target === value) live.opts.target = "";
    reconfigure();
    render();
  }

  function copyMenu(anchor) {
    if (!hasText()) return toast("info", "Nothing to copy yet");
    const items = [{ label: "Copy original", icon: "copy", onClick: () => copyText(originalText(), "Original copied") }];
    if (translatedText()) items.push({ label: "Copy translation", icon: "languages", onClick: () => copyText(translatedText(), "Translation copied") });
    if (romanText()) items.push({ label: "Copy romanized", icon: "type", onClick: () => copyText(romanText(), "Romanized text copied") });
    items.length === 1 ? items[0].onClick() : menu(anchor, items);
  }
  function exportMenu(anchor) {
    if (!hasText()) return toast("info", "Nothing to export yet");
    const t = { ...currentAsTranscript(), created_at: new Date().toISOString() };
    menu(anchor, [
      { label: "Download TXT", icon: "file-text", onClick: () => exportTxt(t) },
      { label: "Download JSON", icon: "file-text", onClick: () => exportJson(t) },
      { label: "Export PDF (print dialog)", icon: "printer", onClick: () => exportPdf(t) },
    ]);
  }

  function fillControls() {
    const langs = languages();
    clear(sourceSel).append(h("option", { value: "auto" }, "Auto-detect"),
      ...langs.map((l) => h("option", { value: l.code, disabled: !l.stt }, l.stt ? l.label : `${l.label} (not supported for speech)`)));
    sourceSel.value = live.opts.source;
    const ready = translationReady();
    clear(targetSel).append(h("option", { value: "" }, ready ? "Choose a language" : "Translation not installed"),
      ...langs.map((l) => h("option", { value: l.code, disabled: !ready || !l.translation || l.code === live.opts.source }, l.label)));
    targetSel.value = live.opts.target;
    targetSel.disabled = !ready || !state.settings.translate;
    trSwitch.checked = !!state.settings.translate && ready; trSwitch.disabled = !ready;
    romanSwitch.checked = !!state.settings.showRoman;
    clear(micSel).append(h("option", { value: "" }, "System default"),
      ...live.devices.map((d, i) => h("option", { value: d.deviceId }, d.label || `Microphone ${i + 1}`)));
    micSel.value = live.devices.some((d) => d.deviceId === state.settings.micId) ? state.settings.micId : "";
  }

  function lineTools(seg) {
    const b = (ico, label, fn) => h("button", { class: "btn icon sm ghost", type: "button", "aria-label": label, title: label, onclick: fn }, icon(ico));
    return h("span", { class: "tools" },
      b("pencil", "Correct this sentence", () => { editing = seg.id; render(); }),
      b("copy", "Copy sentence", () => copyText(seg.text, "Sentence copied")));
  }

  function editBox(seg) {
    const ta = h("textarea", { class: "textarea", dir: lang(seg.language)?.rtl ? "rtl" : "auto" });
    ta.value = seg.text;
    const done = (ok) => { editing = null; if (ok) editSegment(seg, ta.value); render(); };
    ta.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); done(true); }
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(false); }
    });
    setTimeout(() => { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); });
    return h("div", { class: "line" }, h("div", { class: "edit-box" }, ta,
      h("div", { class: "row" },
        h("button", { class: "btn sm primary", onclick: () => done(true) }, icon("check"), translating() ? "Save & translate again" : "Save"),
        h("button", { class: "btn sm ghost", onclick: () => done(false) }, "Cancel"),
        h("span", { class: "muted tiny" }, "Enter to save · Shift+Enter for a new line · Esc to cancel"))));
  }

  const keepBottom = (el, fn) => {
    const near = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    fn();
    if (near) el.scrollTop = el.scrollHeight;
  };

  function renderOriginal() {
    keepBottom(origBody, () => {
      clear(origBody);
      for (const s of ordered()) {
        if (editing === s.id) { origBody.append(editBox(s)); continue; }
        origBody.append(h("p", { class: `line final ${s.edited ? "edited" : ""}`, dir: lang(s.language)?.rtl ? "rtl" : "auto", tabIndex: 0 },
          lineTools(s), s.text));
      }
      const p = live.partial;
      if (p && (p.stable || p.tentative)) {
        origBody.append(h("p", { class: "line partial", dir: "auto", "aria-live": "off" },
          h("span", { class: "stable" }, p.stable), p.stable && p.tentative ? " " : "", h("span", { class: "tentative" }, p.tentative)));
      }
      if (!origBody.children.length) {
        const st = status();
        origBody.append(h("p", { class: "ph" }, st === "listening" || st === "hearing"
          ? "Listening. Words appear here while you speak: confirmed words in full colour, words still being recognised in grey."
          : st === "processing" ? "Finishing recognition. If no text appears, check microphone input or the server log." : "Press the record button (or Alt+R) and speak. Your words appear here as you talk."));
      }
    });
  }

  function renderTranslation() {
    keepBottom(trBody, () => {
      clear(trBody);
      for (const s of ordered()) {
        if (s.trPending) trBody.append(h("div", { class: "line", "aria-label": "Translating" }, h("div", { class: "skeleton sk", style: { width: "88%" } }), h("div", { class: "skeleton sk", style: { width: "52%" } })));
        else if (s.translation) trBody.append(h("p", { class: "line final tr", dir: lang(live.opts.target)?.rtl ? "rtl" : "auto" },
          h("span", { class: "tools" }, h("button", { class: "btn icon sm ghost", "aria-label": "Copy translation", title: "Copy", onclick: () => copyText(s.translation, "Translation copied") }, icon("copy"))), s.translation));
        else trBody.append(h("p", { class: "line faint" }, "—"));
      }
      if (!trBody.children.length) trBody.append(h("p", { class: "ph" }, live.opts.target
        ? `Each sentence is translated into ${langName(live.opts.target)} as soon as it is finished.`
        : "Choose a target language to translate while you speak."));
    });
  }

  function renderRoman() {
    keepBottom(romBody, () => {
      clear(romBody);
      for (const s of ordered()) {
        const r = romanOf(s);
        romBody.append(r ? h("p", { class: "line final" }, r, h("span", { class: "rom" }, s.trRoman ? `of the ${langName(live.opts.target)} translation` : `of the ${langName(s.language)} original`))
          : h("p", { class: "line faint" }, "—"));
      }
      if (!romBody.children.length) romBody.append(h("p", { class: "ph" }, "Roman-letter spelling of Indic-script text (transliteration, not translation), e.g. నా పేరు → Na peru."));
    });
  }

  function panel(kind, label, badge, body, onCopy, canCopy) {
    return h("section", { class: `card panel ${kind}` },
      h("div", { class: "panel-head" }, h("h2", {}, label, badge && h("span", { class: "badge" }, badge)),
        onCopy && h("button", { class: "btn icon sm ghost", "aria-label": `Copy ${label.toLowerCase()}`, title: `Copy ${label.toLowerCase()}`, disabled: !canCopy, onclick: onCopy }, icon("copy"))),
      body);
  }

  function renderNotices() {
    clear(notices);
    const add = (msg) => notices.append(h("div", { class: "notice" }, icon("info"), h("span", {}, msg)));
    if (!window.isSecureContext) add("The microphone only works over HTTPS (or on http://localhost). Open the secure address of this app to record.");
    const sp = state.caps?.speech?.state;
    if (sp === "loading" || sp === "idle") add("The speech model is loading on the server. The first words may take a few seconds to appear.");
    if (sp === "error") add("The speech model could not be loaded on the server, so recordings cannot be transcribed. Run “python scripts/prepare_models.py --whisper base” and restart (see README).");
    if (state.caps?.speech?.provider === "sarvam") add("Online recognition: audio and translation text are sent to Sarvam. Credentials and credits are checked when you use the service.");
    if (!translationReady()) add(state.caps?.translation?.state === "disabled" ? "Translation is turned off on this server. Transcription works normally." : "The translation model is not installed, so only transcription and romanization are available. See “Model setup” in the README.");
  }

  function renderLatency() {
    const L = live.lat;
    const item = (label, v, title) => h("span", { title }, `${label} `, h("b", {}, v == null ? "—" : fmtMs(v)));
    clear(latency).append(
      h("span", {}, icon("gauge"), " Measured now"),
      item("Speech → first words", L.first, "Server clock: speech onset detected → first partial text sent"),
      item("Updates every", L.interval, "Time between the last two partial updates, measured in the browser"),
      item("Pause → final", L.final, "Server clock: end of speech detected → final sentence sent"),
      item("Translation", L.translation, "Server: time to translate the last sentence"),
      item("Round trip", L.rtt, "Browser ↔ server WebSocket round trip"));
  }

  function render() {
    const st = status();
    const s = live.session?.state ?? "idle";
    const active = !!live.session;
    statusEl.dataset.s = st;
    statusEl.lastChild.textContent = STATUS[st];
    mic.className = `mic ${active ? (s === "paused" ? "paused" : "rec") : ""}`;
    mic.disabled = s === "connecting" || s === "stopping";
    mic.setAttribute("aria-label", active ? "Stop recording (Alt+R)" : "Start recording (Alt+R)");
    mic.title = mic.getAttribute("aria-label");
    mic.replaceChildren(icon(active ? "square" : "mic"));
    pauseBtn.disabled = !(s === "listening" || s === "paused");
    pauseBtn.replaceChildren(icon(s === "paused" ? "play" : "pause"), h("span", {}, s === "paused" ? "Resume" : "Pause"));
    stopBtn.disabled = !active || s === "stopping";
    saveBtn.disabled = !hasText() || (!!live.savedId && !live.dirty);
    saveBtn.lastChild.textContent = live.savedId && !live.dirty ? "Saved" : "Save";
    clearBtn.disabled = !hasText() && !live.partial;
    copyBtn.disabled = exportBtn.disabled = !hasText();
    fillControls();
    renderNotices();
    renderLatency();

    const tr = translating();
    const mode = tr ? state.settings.view : "original";
    clear(layoutCtl);
    if (tr) layoutCtl.append(...[["both", "Both"], ["original", "Original"], ["translation", "Translation"]].map(([v, label]) =>
      h("button", { class: state.settings.view === v ? "on" : "", "aria-pressed": state.settings.view === v, onclick: () => { setSetting({ view: v }); render(); } }, label)));
    layoutCtl.hidden = !tr;

    const list = [];
    const currentLanguage = live.partial?.language || dominantLanguage();
    const srcBadge = live.opts.source === "auto" ? (currentLanguage ? `${langLabel(currentLanguage)} · detected` : "Detecting") : langLabel(live.opts.source);
    if (mode !== "translation") list.push(panel("orig", "Original", srcBadge, origBody, () => copyText(originalText(), "Original copied"), hasText()));
    if (tr && mode !== "original") list.push(panel("trans", "Translation", langLabel(live.opts.target), trBody, () => copyText(translatedText(), "Translation copied"), !!translatedText()));
    if (state.settings.showRoman) list.push(panel("roman", "Romanized", "transliteration", romBody, null, false));
    panels.style.setProperty("--cols", list.length);
    panels.className = `panels ${list.length === 1 ? "single" : ""}`;
    clear(panels).append(...list);
    renderOriginal(); renderTranslation(); renderRoman();
  }

  function syncAnalyser() { wave.setAnalyser(live.session?.analyser ?? null); if (!live.session) levelBar.style.width = "0"; }

  const tick = setInterval(() => { timer.textContent = fmtTimer(elapsed()); }, 250);
  const field = (label, el, forId) => h("label", { class: "field", for: forId }, h("span", {}, label), el);

  root.append(
    h("div", { class: "page-head" },
      h("div", {}, h("div", { class: "eyebrow" }, "Live workspace"), h("h1", {}, "Speak, and read along"),
        h("p", {}, "Words appear while you talk. Each finished sentence is confirmed, then translated.")),
      statusEl),
    notices,
    h("section", { class: "card", style: { padding: 0 } },
      h("div", { class: "recbar" },
        h("div", { class: "rec-cluster" }, mic, timer),
        h("div", { class: "meter" }, canvas, h("div", { class: "level", "aria-hidden": "true" }, levelBar)),
        h("div", { class: "transport" }, pauseBtn, stopBtn)),
      h("div", { class: "options" },
        field("Spoken language", sourceSel, "src"),
        field("Translate into", targetSel, "tgt"),
        field("Microphone", micSel, "micsel"),
        h("div", { class: "toggles" },
          h("label", { class: "toggle", for: "tr-on" }, h("span", { class: "switch" }, trSwitch, h("i")), "Translate"),
          h("label", { class: "toggle", for: "roman" }, h("span", { class: "switch" }, romanSwitch, h("i")), "Romanize"),
          layoutCtl)),
      latency),
    panels,
    h("div", { class: "actions-bar" }, titleIn, saveBtn, copyBtn, exportBtn, clearBtn,
      h("span", { class: "muted small grow", style: { textAlign: "right" } }, state.settings.autoSave ? "Auto-save is on: saved to History when you stop." : "Auto-save is off: press Save to keep this transcript.")));

  live.view = { render, syncAnalyser };
  if (!live.devices.length) refreshDevices();
  syncAnalyser();
  render();
  return () => { clearInterval(tick); wave.stop(); live.view = null; };
}
