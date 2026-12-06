import { api } from "../api.js";
import { langLabel, langName } from "../state.js";
import { clear, fmtDate, fmtDuration, fmtMs, fmtNum, h, icon } from "../ui.js";
import { liveActions } from "./live.js";
import { openView } from "./transcript.js";

export function mount(root) {
  let alive = true;
  const content = h("div", {}, h("div", { class: "skeleton", style: { height: "86px", marginBottom: "20px" } }));
  const hour = new Date().getHours();
  root.append(
    h("div", { class: "page-head" },
      h("div", {}, h("div", { class: "eyebrow" }, "Overview"), h("h1", {}, hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening"),
        h("p", {}, "Your recordings, languages and performance at a glance.")),
      h("button", { class: "btn primary", onclick: liveActions.newTranscription }, icon("mic"), "New transcription")),
    content);

  const reload = () => Promise.all([api.get("/api/stats"), api.get("/api/metrics")]).then(([s, m]) => {
    if (!alive) return;
    clear(content).append(kpis(s),
      h("div", { class: "grid-2" },
        h("div", { class: "stack" }, recent(s, reload), recentTranslations(s, reload)),
        h("div", { class: "stack" }, languages(s), perf(m))));
  }).catch((e) => alive && clear(content).append(h("div", { class: "card empty" }, icon("triangle-alert"), e.message)));
  reload();
  return () => { alive = false; };
}

function kpis(s) {
  const k = (label, value, sub) => h("div", { class: "kpi" }, h("span", {}, label), h("b", {}, value), sub && h("small", {}, sub));
  return h("div", { class: "kpis" },
    k("Transcriptions", fmtNum(s.total), s.total ? `${fmtNum(s.total_words)} words` : "none yet"),
    k("Recorded time", fmtDuration(s.total_duration_seconds), s.total ? `avg ${fmtDuration(s.average_duration_seconds)}` : null),
    k("Languages used", fmtNum(s.languages.length), s.languages[0] ? `most: ${s.languages[0].name}` : null),
    k("Translations", fmtNum(s.translated), s.target_languages[0] ? `mostly into ${s.target_languages[0].name}` : null));
}

function rowFor(t, reload, translated = false) {
  return h("button", { class: "list-item", onclick: () => openView(t, { onChange: reload }) },
    h("div", { style: { minWidth: 0 } }, h("div", { class: "t" }, t.title),
      h("div", { class: "s", dir: "auto" }, translated ? t.translated_text : t.text)),
    h("div", { class: "m" }, h("div", {}, translated ? `${langName(t.language)} → ${langName(t.target_language)}` : langLabel(t.language)), h("div", {}, fmtDate(t.created_at))));
}

function recent(s, reload) {
  return h("section", { class: "card" },
    h("div", { class: "card-head" }, h("h2", {}, "Recent sessions"), h("a", { class: "btn sm ghost", href: "#/history" }, "All history", icon("chevron-right"))),
    s.recent.length ? h("div", { class: "list" }, s.recent.map((t) => rowFor(t, reload)))
      : h("div", { class: "empty" }, icon("audio-lines"), h("b", {}, "No recordings yet"), h("span", {}, "Start a live transcription; it appears here when you stop."),
          h("button", { class: "btn primary", onclick: liveActions.newTranscription }, icon("mic"), "Start recording")));
}

function recentTranslations(s, reload) {
  return h("section", { class: "card" },
    h("div", { class: "card-head" }, h("h2", {}, "Recent translations"), h("a", { class: "btn sm ghost", href: "#/translate" }, "Translate text", icon("chevron-right"))),
    s.recent_translations.length ? h("div", { class: "list" }, s.recent_translations.map((t) => rowFor(t, reload, true)))
      : h("p", { class: "muted small" }, "Translations of your recordings and of text you translate appear here."));
}

function languages(s) {
  const max = Math.max(1, ...s.languages.map((l) => l.count));
  return h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", {}, "Frequently used languages"), h("a", { class: "btn sm ghost", href: "#/analytics" }, "Analytics", icon("chevron-right"))),
    s.languages.length
      ? s.languages.slice(0, 6).map((l) => h("div", { class: "bar-row" }, h("span", {}, l.name), h("div", { class: "bar" }, h("i", { style: { width: `${(l.count / max) * 100}%` } })), h("b", { class: "num" }, l.count)))
      : h("p", { class: "muted small" }, "Language usage appears after your first saved recording."));
}

function perf(m) {
  const row = (key, label) => {
    const x = m.series[key];
    return h("div", { class: "metric" }, h("span", { class: "muted" }, label), h("b", {}, x && x.count ? fmtMs(x.p50) : "—"));
  };
  const any = Object.values(m.series).some((x) => x.count);
  return h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", {}, "Transcription performance"), h("span", { class: "muted small" }, "median, measured")),
    row("first_partial_ms", "Speech → first words"), row("partial_interval_ms", "Partial update interval"), row("final_latency_ms", "Pause → final sentence"),
    row("translation_ms", "Translation"), row("network_rtt_ms", "Network round trip"),
    !any && h("p", { class: "muted small", style: { marginTop: "8px" } }, "Nothing measured yet. Numbers come only from real sessions on this server."));
}
