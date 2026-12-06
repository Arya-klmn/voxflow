/** Analytics: usage from the database and latency measured from real sessions since the server started. */
import { api } from "../api.js";
import { state } from "../state.js";
import { clear, fmtDuration, fmtMs, fmtNum, h, icon } from "../ui.js";

export function mount(root) {
  let alive = true;
  const body = h("div", { class: "stack" }, h("div", { class: "skeleton", style: { height: "90px" } }));
  root.append(h("div", { class: "page-head" }, h("div", {}, h("div", { class: "eyebrow" }, "Analytics"), h("h1", {}, "Usage and performance"),
    h("p", {}, "Usage comes from your saved transcriptions. Latency is measured from live sessions on this server; nothing is estimated."))), body);

  const load = () => Promise.all([api.get("/api/stats?days=14"), api.get("/api/metrics")]).then(([s, m]) => {
    if (!alive) return;
    clear(body).append(kpis(s), h("div", { class: "grid-2 even" }, activity(s), langs(s)), latency(m));
  }).catch((e) => alive && clear(body).append(h("div", { class: "card empty" }, icon("triangle-alert"), e.message)));
  load();
  const refresh = setInterval(load, 15000);
  return () => { alive = false; clearInterval(refresh); };
}

function kpis(s) {
  const k = (label, value, sub) => h("div", { class: "kpi" }, h("span", {}, label), h("b", {}, value), sub && h("small", {}, sub));
  return h("div", { class: "kpis" },
    k("Transcriptions", fmtNum(s.total), `${fmtNum(s.total_words)} words`),
    k("Recorded time", fmtDuration(s.total_duration_seconds), s.total ? `average ${fmtDuration(s.average_duration_seconds)}` : null),
    k("Longest recording", fmtDuration(s.longest_duration_seconds)),
    k("Translated", fmtNum(s.translated), s.total ? `${Math.round((s.translated / s.total) * 100)}% of transcriptions` : null));
}

function activity(s) {
  const max = Math.max(1, ...s.daily.map((d) => d.count));
  const today = s.daily[s.daily.length - 1]?.date;
  const fmt = (iso) => new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { day: "numeric", month: "short", timeZone: "UTC" });
  return h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", {}, "Activity, last 14 days"), h("span", { class: "muted small" }, "transcriptions per day (UTC)")),
    s.total ? h("div", { class: "chart", role: "img", "aria-label": "Transcriptions per day" }, s.daily.map((d, i) => h("div", { class: `col ${d.date === today ? "today" : ""}`, title: `${fmt(d.date)}: ${d.count} · ${fmtDuration(d.seconds)}` },
      h("b", {}, d.count || ""), h("i", { style: { height: `${(d.count / max) * 100}%` } }), h("span", {}, i % 2 === 0 || d.date === today ? fmt(d.date) : " "))))
      : h("p", { class: "muted small" }, "No recordings yet."));
}

function langs(s) {
  const bars = (rows) => {
    const max = Math.max(1, ...rows.map((r) => r.count));
    return rows.length ? rows.slice(0, 8).map((r) => h("div", { class: "bar-row" }, h("span", {}, r.name), h("div", { class: "bar" }, h("i", { style: { width: `${(r.count / max) * 100}%` } })), h("b", { class: "num" }, r.count)))
      : [h("p", { class: "muted small" }, "No data yet.")];
  };
  return h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", {}, "Languages")),
    h("div", { class: "eyebrow" }, "Spoken (source)"), ...bars(s.languages),
    h("div", { class: "divider" }), h("div", { class: "eyebrow" }, "Translated into"), ...bars(s.target_languages));
}

function latency(m) {
  const rows = Object.entries(m.series);
  const any = rows.some(([, x]) => x.count);
  const caps = state.caps || {};
  return h("section", { class: "card" },
    h("div", { class: "card-head" }, h("h2", {}, "Measured latency"), h("span", { class: "muted small" }, `${m.sessions} session${m.sessions === 1 ? "" : "s"} since the server started · last 500 samples per metric`)),
    any ? h("table", { class: "mtable" },
      h("thead", {}, h("tr", {}, h("th", {}, "Metric"), h("th", {}, "Median"), h("th", {}, "p95"), h("th", {}, "Last"), h("th", {}, "Samples"))),
      h("tbody", {}, rows.map(([, x]) => h("tr", {}, h("td", {}, x.label), h("td", {}, x.count ? fmtMs(x.p50) : "—"), h("td", {}, x.count ? fmtMs(x.p95) : "—"), h("td", {}, x.count ? fmtMs(x.last) : "—"), h("td", {}, x.count)))))
      : h("div", { class: "empty" }, icon("gauge"), h("b", {}, "No measurements yet"), h("span", {}, "Record something in the live workspace. Every number here comes from a real session.")),
    h("p", { class: "muted small", style: { marginTop: "12px" } },
      `How to read this: the browser sends audio in 50 ms chunks; the server waits ${caps.vad_min_silence_ms ?? 600} ms of silence before it finalises a sentence (so “Pause → final” starts after that wait), and refreshes partial text about every ${caps.partial_interval_ms ?? 600} ms of new speech. Decode times depend on the model (${caps.speech?.default_model ?? "?"}) and on this computer’s ${caps.speech?.device === "cuda" ? "GPU" : "CPU"}.`));
}
