/** Text translation workspace: type or paste, translate between any two supported languages, romanize, save. */
import { api } from "../api.js";
import { lang, langName, languages, state, translationReady } from "../state.js";
import { clear, copyText, fmtMs, h, icon, toast } from "../ui.js";

const memo = { source: null, target: null, text: "", result: null };

export function mount(root) {
  const ready = translationReady();
  memo.source = memo.source || (state.settings.source !== "auto" ? state.settings.source : "en");
  memo.target = memo.target || state.settings.target || (memo.source === "te" ? "en" : "te");
  const langs = languages();

  const srcSel = h("select", { class: "select", "aria-label": "From", onchange: (e) => { memo.source = e.target.value; paint(); } },
    langs.map((l) => h("option", { value: l.code }, l.label)));
  const tgtSel = h("select", { class: "select", "aria-label": "To", onchange: (e) => { memo.target = e.target.value; paint(); } },
    langs.map((l) => h("option", { value: l.code, disabled: !l.translation && ready }, l.label)));
  const input = h("textarea", { class: "textarea", placeholder: "Type or paste text…  (Ctrl+Enter to translate)", maxLength: 5000, "aria-label": "Text to translate",
    oninput: (e) => { memo.text = e.target.value; count.textContent = `${memo.text.length} / 5000`; } });
  const onKey = (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !document.querySelector(".modal")) { e.preventDefault(); run(); } };
  document.addEventListener("keydown", onKey);
  input.value = memo.text;
  const count = h("span", {}, `${memo.text.length} / 5000`);
  const out = h("div", { class: "tr-out", "aria-live": "polite" });
  const info = h("span");
  const goBtn = h("button", { class: "btn primary", onclick: run }, icon("languages"), "Translate");
  const romBtn = h("button", { class: "btn", onclick: romanizeSource, title: "Spell the source text in Roman letters (works without the translation model)" }, icon("type"), "Romanize source");
  const copyBtn = h("button", { class: "btn icon sm ghost", "aria-label": "Copy translation", title: "Copy translation", onclick: () => memo.result && copyText(memo.result.text, "Translation copied") }, icon("copy"));
  const saveBtn = h("button", { class: "btn sm", onclick: saveToHistory }, icon("save"), "Save to history");

  function paint() {
    srcSel.value = memo.source; tgtSel.value = memo.target;
    input.dir = lang(memo.source)?.rtl ? "rtl" : "auto";
    out.dir = lang(memo.target)?.rtl ? "rtl" : "auto";
    clear(out);
    const r = memo.result;
    if (r) {
      out.append(r.text || "");
      if (r.romanized) out.append(h("span", { class: "rom", dir: "ltr" }, h("b", { class: "tiny" }, "ROMANIZED  "), r.romanized));
      info.textContent = r.kind === "roman" ? `${langName(r.source)} in Roman letters (transliteration)`
        : r.text ? `${langName(r.source)} → ${langName(r.target)} · ${r.cached ? "from cache" : fmtMs(r.latency_ms)}` : "";
    } else {
      out.append(h("span", { class: "faint" }, ready ? "The translation appears here." : "Romanized text appears here."));
      info.textContent = "";
    }
    goBtn.disabled = !ready;
    copyBtn.disabled = !(r && r.text);
    saveBtn.disabled = !(r && r.text && r.kind === "translation");
  }

  async function run() {
    if (!ready) return toast("info", "Translation is not installed on this server");
    const text = input.value.trim();
    if (!text) return input.focus();
    if (memo.source === memo.target) return toast("info", "Choose two different languages");
    goBtn.disabled = true; clear(out).append(h("div", { class: "skeleton", style: { height: "14px", width: "80%", margin: "6px 0" } }), h("div", { class: "skeleton", style: { height: "14px", width: "55%" } }));
    try {
      const r = await api.post("/api/translate", { text, source: memo.source, target: memo.target });
      memo.result = { ...r, kind: "translation", input: text };
    } catch (e) { toast("err", "Translation failed", e.message); }
    paint();
  }

  async function romanizeSource() {
    const text = input.value.trim();
    if (!text) return input.focus();
    try {
      const r = await api.post("/api/transliterate", { text, language: memo.source });
      if (!r.text) return toast("info", `Romanization is not available for ${langName(memo.source)}`);
      memo.result = { text: r.text, romanized: null, source: memo.source, target: memo.source, kind: "roman", cached: false, latency_ms: 0 };
      paint();
    } catch (e) { toast("err", "Could not romanize", e.message); }
  }

  async function saveToHistory() {
    const r = memo.result;
    if (!r) return;
    try {
      await api.post("/api/transcriptions", {
        title: `Translation · ${langName(r.source)} → ${langName(r.target)}`,
        text: r.input, language: r.source, target_language: r.target, translated_text: r.text, romanized_text: r.romanized || null, duration_seconds: 0,
      });
      toast("ok", "Saved to history", "", { label: "Open history", onClick: () => { location.hash = "#/history"; } });
    } catch (e) { toast("err", "Could not save", e.message); }
  }

  const swap = h("button", { class: "btn icon swap", "aria-label": "Swap languages", title: "Swap languages", onclick: () => {
    [memo.source, memo.target] = [memo.target, memo.source];
    if (memo.result?.text && memo.result.kind === "translation") { input.value = memo.text = memo.result.text; memo.result = null; }
    paint();
  } }, icon("arrow-right-left"));

  root.append(
    h("div", { class: "page-head" }, h("div", {}, h("div", { class: "eyebrow" }, "Translate"), h("h1", {}, "Translate text"),
      h("p", {}, "Translate between any two supported languages, and see Indic text in Roman letters. Names are usually transliterated, not translated."))),
    !ready && h("div", { class: "notice" }, icon("info"), h("span", {}, "The translation model is not installed on this server. Romanization still works. See “Model setup” in the README to enable translation.")),
    h("div", { class: "tr-grid" },
      h("section", { class: "card tr-pane" }, h("div", { class: "panel-head" }, h("h2", {}, "From"), srcSel), input,
        h("div", { class: "tr-foot" }, count, h("div", { class: "row" }, romBtn, goBtn))),
      swap,
      h("section", { class: "card tr-pane" }, h("div", { class: "panel-head" }, h("h2", {}, "To"), tgtSel), out,
        h("div", { class: "tr-foot" }, info, h("div", { class: "row" }, copyBtn, saveBtn)))));
  paint();
  return () => document.removeEventListener("keydown", onKey);
}
