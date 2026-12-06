import { api } from "../api.js";
import { langLabel, languages } from "../state.js";
import { clear, fmtDate, fmtDuration, h, icon, toast } from "../ui.js";
import { askDelete, copyMenu, downloadMenu, openEdit, openView } from "./transcript.js";
import { liveActions } from "./live.js";

const PAGE = 8;

export function mount(root) {
  const f = { q: "", language: "", from: "", to: "", sort: "newest", offset: 0 };
  const list = h("div", { class: "rows" });
  const pager = h("div", { class: "pager" });
  let seq = 0, timer;

  const search = h("input", { class: "input", type: "search", placeholder: "Search titles and transcripts…  ( / )", "aria-label": "Search",
    oninput: (e) => { clearTimeout(timer); timer = setTimeout(() => { f.q = e.target.value.trim(); f.offset = 0; load(); }, 250); } });
  const sel = (key, options, label) => h("select", { class: "select", "aria-label": label, onchange: (e) => { f[key] = e.target.value; f.offset = 0; load(); } },
    options.map(([v, l]) => h("option", { value: v }, l)));
  const dateIn = (key, label) => h("label", { class: "date" }, h("span", {}, label),
    h("input", { class: "input", type: "date", "aria-label": label, onchange: (e) => { f[key] = e.target.value; f.offset = 0; load(); } }));

  root.append(
    h("div", { class: "page-head" }, h("div", {}, h("div", { class: "eyebrow" }, "History"), h("h1", {}, "Transcription history"), h("p", {}, "Search, review, correct and export everything you have recorded or translated.")),
      h("button", { class: "btn primary", onclick: liveActions.newTranscription }, icon("mic"), "New transcription")),
    h("div", { class: "toolbar" },
      h("div", { class: "search" }, icon("search"), search),
      sel("language", [["", "All languages"], ...languages().map((l) => [l.code, l.label])], "Filter by language"),
      dateIn("from", "From date"), dateIn("to", "To date"),
      sel("sort", [["newest", "Newest first"], ["oldest", "Oldest first"]], "Sort order")),
    list, pager);

  const dayStart = (d) => (d ? new Date(`${d}T00:00:00`).toISOString() : "");
  const dayAfter = (d) => { if (!d) return ""; const x = new Date(`${d}T00:00:00`); x.setDate(x.getDate() + 1); return x.toISOString(); };

  async function load() {
    const mine = ++seq;
    list.setAttribute("aria-busy", "true");
    let data;
    try {
      data = await api.list({ q: f.q, language: f.language, created_from: dayStart(f.from), created_to: dayAfter(f.to), sort: f.sort, limit: PAGE, offset: f.offset });
    } catch (e) { if (mine === seq) { clear(list).append(h("div", { class: "empty" }, icon("triangle-alert"), e.message)); } return; }
    if (mine !== seq) return;
    if (!data.items.length && f.offset > 0) { f.offset = Math.max(0, f.offset - PAGE); return load(); }
    list.removeAttribute("aria-busy");
    clear(list);
    const filtered = f.q || f.language || f.from || f.to;
    if (!data.items.length) {
      list.append(h("div", { class: "empty" }, icon(filtered ? "search" : "audio-lines"),
        h("b", {}, filtered ? "No matching transcriptions" : "No recordings yet"),
        h("span", {}, filtered ? "Try a different search or clear the filters." : "Start a live transcription and it will appear here."),
        !filtered && h("button", { class: "btn primary", onclick: liveActions.newTranscription }, icon("mic"), "Start recording")));
    }
    for (const t of data.items) list.append(card(t));
    clear(pager);
    if (data.total) {
      const to = f.offset + data.items.length;
      pager.append(h("span", { class: "muted small" }, `Showing ${f.offset + 1}–${to} of ${data.total}`),
        h("div", { class: "row" },
          h("button", { class: "btn sm", disabled: f.offset === 0, onclick: () => { f.offset = Math.max(0, f.offset - PAGE); load(); } }, icon("chevron-left"), "Previous"),
          h("button", { class: "btn sm", disabled: to >= data.total, onclick: () => { f.offset += PAGE; load(); } }, "Next", icon("chevron-right"))));
    }
  }

  function card(t) {
    const act = (name, label, fn, cls = "") => h("button", { class: `btn icon sm ghost ${cls}`, "aria-label": label, title: label, onclick: (e) => fn(e.currentTarget) }, icon(name));
    return h("article", { class: "item" },
      h("div", { style: { minWidth: 0 } },
        h("h3", {}, t.title,
          h("span", { class: "badge mari" }, langLabel(t.language)),
          t.target_language && h("span", { class: "badge" }, icon("arrow-right-left"), langLabel(t.target_language))),
        h("p", { class: "txt", dir: "auto" }, t.text),
        t.translated_text && h("p", { class: "tr-txt", dir: "auto" }, t.translated_text),
        h("div", { class: "meta" }, t.duration_seconds ? h("span", {}, icon("clock"), fmtDuration(t.duration_seconds)) : h("span", {}, icon("languages"), "Text translation"), h("span", {}, fmtDate(t.created_at)),
          t.updated_at && new Date(t.updated_at) - new Date(t.created_at) > 2000 ? h("span", {}, icon("pen-line"), "edited") : null)),
      h("div", { class: "acts" },
        act("eye", "View", () => openView(t, { onChange: load })),
        act("copy", "Copy", (b) => copyMenu(b, t)),
        act("download", "Export", (b) => downloadMenu(b, t)),
        act("pencil", "Edit", () => openEdit(t, load)),
        act("trash-2", "Delete", () => askDelete(t, load), "danger")));
  }

  const onKey = (e) => {
    if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName)) { e.preventDefault(); search.focus(); }
  };
  document.addEventListener("keydown", onKey);
  load();
  return () => { document.removeEventListener("keydown", onKey); clearTimeout(timer); seq++; };
}
