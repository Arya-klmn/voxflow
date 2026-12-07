/** Shared transcript actions: view, edit (with version history), delete, copy, TXT, JSON and PDF export,
 * and "teach these words" vocabulary suggestions after a manual correction. */
import { api } from "../api.js";
import { invalidateVocabulary, lang, langLabel, langName, languages, translationReady, vocabulary } from "../state.js";
import {
  clear, confirmDialog, copyText, correctionCandidates, downloadText, esc, fmtDate, fmtDuration, h, icon, menu, modal,
  printHtml, printableDocument, safeName, toast,
} from "../ui.js";

const dirOf = (code) => (lang(code)?.rtl ? "rtl" : "auto");
const metaLine = (t) =>
  `${fmtDate(t.created_at || new Date().toISOString())} · ${langLabel(t.language)}${t.target_language ? " → " + langLabel(t.target_language) : ""}` +
  (t.duration_seconds ? ` · ${fmtDuration(t.duration_seconds)}` : "");

export function transcriptAsText(t) {
  const parts = [t.title, metaLine(t), "", "— Original —", t.text];
  if (t.translated_text) parts.push("", `— Translation (${langName(t.target_language)}) —`, t.translated_text);
  if (t.romanized_text) parts.push("", "— Roman transliteration of the translation —", t.romanized_text);
  return parts.join("\n") + "\n";
}

export function transcriptAsHtml(t) {
  const block = (label, text, code) => (text ? `<h2>${esc(label)}</h2><p dir="${dirOf(code)}">${esc(text)}</p>` : "");
  return printableDocument(
    t.title,
    `<h1>${esc(t.title)}</h1><div class="meta">${esc(metaLine(t))}</div>` +
      block(`Original · ${langName(t.language)}`, t.text, t.language) +
      block(`Translation · ${langName(t.target_language)}`, t.translated_text, t.target_language) +
      block("Roman transliteration", t.romanized_text),
  );
}

export function transcriptAsJson(t) {
  const fields = [
    "title", "text", "language", "target_language", "translated_text",
    "romanized_text", "duration_seconds", "created_at", "updated_at",
  ];
  // Export a portable transcript, not database IDs or account metadata.
  const record = Object.fromEntries(fields.map((key) => [key, t[key] ?? null]));
  return JSON.stringify({ format_version: 1, ...record }, null, 2) + "\n";
}

export const exportJson = (t) =>
  downloadText(`${safeName(t.title)}.json`, transcriptAsJson(t), "application/json");
export const exportTxt = (t) => downloadText(`${safeName(t.title)}.txt`, transcriptAsText(t));
export const exportPdf = (t) => printHtml(transcriptAsHtml(t));

export function copyMenu(anchor, t) {
  const items = [{ label: "Copy original", icon: "copy", onClick: () => copyText(t.text, "Original copied") }];
  if (t.translated_text) items.push({ label: "Copy translation", icon: "languages", onClick: () => copyText(t.translated_text, "Translation copied") });
  if (t.romanized_text) items.push({ label: "Copy romanized", icon: "type", onClick: () => copyText(t.romanized_text, "Romanized text copied") });
  if (items.length === 1) return items[0].onClick();
  menu(anchor, items);
}

export function downloadMenu(anchor, t) {
  menu(anchor, [
    { label: "Download TXT", icon: "file-text", onClick: () => exportTxt(t) },
    { label: "Download JSON", icon: "file-text", onClick: () => exportJson(t) },
    { label: "Export PDF (print dialog)", icon: "printer", onClick: () => exportPdf(t) },
  ]);
}

export async function askDelete(t, onDone) {
  const ok = await confirmDialog({
    title: "Delete this transcription?",
    message: `“${t.title}” and its edit history will be permanently removed.`,
    confirmLabel: "Delete", danger: true,
  });
  if (!ok) return;
  try {
    await api.del(`/api/transcriptions/${t.id}`);
    toast("ok", "Transcription deleted");
    onDone && onDone();
  } catch (e) { toast("err", "Could not delete", e.message); }
}

/** After a manual correction, offer the new words as vocabulary hints. Never applied automatically. */
export async function offerVocabulary(before, after, language) {
  let known = [];
  try { known = (await vocabulary()).map((v) => v.term); } catch { /* offer anyway */ }
  const words = correctionCandidates(before, after, known);
  if (!words.length) return;
  const picked = new Set(words.filter((w) => /^\p{Lu}/u.test(w) || !/^[a-z]/.test(w)));  // names pre-selected
  const chips = h("div", { class: "chips" });
  const paint = () => clear(chips).append(...words.map((w) =>
    h("button", { class: `chip add ${picked.has(w) ? "done" : ""}`, type: "button", "aria-pressed": picked.has(w),
      onclick: () => { picked.has(w) ? picked.delete(w) : picked.add(w); paint(); } }, picked.has(w) ? icon("check") : icon("plus"), w)));
  paint();
  const scope = h("select", { class: "select" }, h("option", { value: "" }, "Use for every language"),
    language && lang(language) ? h("option", { value: language, selected: true }, `Only when speaking ${langName(language)}`) : null);
  modal({
    title: "Help VoxFlow recognise these words?", size: "sm",
    body: h("div", { class: "stack" },
      h("p", { class: "muted small" }, "You corrected the transcript. Selected words are added to your vocabulary and given to the speech model as hints in future recordings. Existing text is never changed automatically."),
      chips, h("label", { class: "field" }, h("span", {}, "Scope"), scope)),
    actions: [
      { label: "Not now" },
      { label: "Add to vocabulary", kind: "primary", icon: "book-a", onClick: async (close) => {
        let added = 0;
        for (const term of picked) {
          try { await api.post("/api/vocabulary", { term, language: scope.value || null }); added++; }
          catch (e) { if (e.status !== 409) toast("err", `Could not add “${term}”`, e.message); }
        }
        invalidateVocabulary();
        close();
        if (added) toast("ok", `Added ${added} word${added > 1 ? "s" : ""} to vocabulary`);
      } },
    ],
  });
}

export function openView(t, { onChange } = {}) {
  let mode = t.translated_text ? "both" : "original";
  const body = h("div", { class: "stack" });
  const modes = [["original", "Original"], ["both", "Side by side"], ["translation", "Translation"], ["roman", "Romanized"], ["versions", "Edit history"]]
    .filter(([m]) => m === "original" || m === "versions" || ((m === "both" || m === "translation") && t.translated_text) || (m === "roman" && t.romanized_text));
  const ctrl = h("div", { class: "seg-ctrl", role: "tablist" });
  const block = (label, text, code) => h("div", { class: "view-block" }, h("h4", {}, label), h("div", { dir: dirOf(code) }, text));
  const render = async () => {
    clear(ctrl).append(...modes.map(([m, label]) => h("button", { class: m === mode ? "on" : "", role: "tab", "aria-selected": m === mode, onclick: () => { mode = m; render(); } }, label)));
    clear(body);
    if (mode === "original" || mode === "both") body.append(block(`Original · ${langLabel(t.language)}`, t.text, t.language));
    if ((mode === "translation" || mode === "both") && t.translated_text) body.append(block(`Translation · ${langLabel(t.target_language)}`, t.translated_text, t.target_language));
    if (mode === "roman") body.append(block("Roman transliteration of the translation (spelling, not translation)", t.romanized_text));
    if (mode === "versions") {
      body.append(h("div", { class: "skeleton", style: { height: "60px" } }));
      let versions = [];
      try { versions = await api.get(`/api/transcriptions/${t.id}/versions`); } catch (e) { clear(body).append(h("p", { class: "muted" }, e.message)); return; }
      if (mode !== "versions") return;
      clear(body);
      if (!versions.length) { body.append(h("p", { class: "muted small" }, "No edits yet. Each time you save a change, the previous version is kept here (up to 20).")); return; }
      body.append(h("div", {}, versions.map((v) => h("div", { class: "version" },
        h("div", { style: { minWidth: 0 } }, h("b", { class: "small" }, `Before edit · ${fmtDate(v.created_at)}`), h("p", { dir: "auto" }, v.text)),
        h("button", { class: "btn sm", onclick: async () => {
          if (!(await confirmDialog({ title: "Restore this version?", message: "The current text is kept in the edit history, so you can undo this.", confirmLabel: "Restore" }))) return;
          try {
            const row = await api.post(`/api/transcriptions/${t.id}/versions/${v.id}/restore`);
            Object.assign(t, row); toast("ok", "Version restored"); m.close(); onChange && onChange(row);
          } catch (e) { toast("err", "Could not restore", e.message); }
        } }, icon("undo-2"), "Restore")))));
    }
  };
  render();
  const m = modal({
    title: t.title,
    body: h("div", { class: "stack" },
      h("div", { class: "row" },
        h("span", { class: "badge mari" }, icon("globe"), langLabel(t.language)),
        t.target_language && h("span", { class: "badge" }, icon("languages"), langLabel(t.target_language)),
        t.duration_seconds ? h("span", { class: "badge" }, icon("clock"), fmtDuration(t.duration_seconds)) : null,
        h("span", { class: "muted small" }, fmtDate(t.created_at))),
      ctrl, body),
    actions: [
      { label: "Copy", icon: "copy", onClick: () => copyMenu(m.overlay.querySelector(".modal-foot .btn"), t) },
      { label: "Export", icon: "download", onClick: () => downloadMenu(m.overlay.querySelectorAll(".modal-foot .btn")[1], t) },
      { label: "Edit", icon: "pencil", kind: "primary", onClick: (close) => { close(); openEdit(t, onChange); } },
    ],
  });
}

export function openEdit(t, onSaved) {
  const canTranslate = translationReady();
  const f = {
    title: h("input", { class: "input", value: t.title, maxLength: 200 }),
    text: h("textarea", { class: "textarea", dir: dirOf(t.language) }),
    translated: h("textarea", { class: "textarea", style: { minHeight: "110px" }, dir: dirOf(t.target_language), placeholder: "No translation" }),
    source: h("select", { class: "select" }, h("option", { value: "" }, "Unknown"), languages().map((l) => h("option", { value: l.code, selected: l.code === t.language }, l.label))),
    target: h("select", { class: "select" }, h("option", { value: "" }, "None"), languages().map((l) => h("option", { value: l.code, selected: l.code === t.target_language }, l.label))),
  };
  f.text.value = t.text; f.translated.value = t.translated_text || "";
  let romanized = t.romanized_text, translatedByModel = false;
  const translateBtn = h("button", { class: "btn sm", type: "button", disabled: !canTranslate,
    title: canTranslate ? "Translate the (edited) original again" : "The translation model is not installed on this server",
    onclick: async () => {
      const src = f.source.value, tgt = f.target.value;
      if (!src || !tgt || src === tgt) return toast("info", "Choose two different languages first");
      translateBtn.disabled = true;
      try {
        const r = await api.post("/api/translate", { text: f.text.value, source: src, target: tgt });
        f.translated.value = r.text; romanized = r.romanized; translatedByModel = true;
        toast("ok", "Translated", `${Math.round(r.latency_ms)} ms`);
      } catch (e) { toast("err", "Translation failed", e.message); }
      translateBtn.disabled = !canTranslate;
    } }, icon("refresh-cw"), "Translate again");
  const field = (label, el) => h("label", { class: "field" }, h("span", {}, label), el);
  modal({
    title: "Edit transcription",
    body: h("div", { class: "stack" },
      field("Title", f.title), field("Original transcript", f.text),
      h("div", { class: "row" }, h("div", { class: "grow" }, field("Source language", f.source)), h("div", { class: "grow" }, field("Target language", f.target))),
      field("Translation", f.translated), h("div", { class: "row" }, translateBtn, h("span", { class: "muted small" }, "Previous versions are kept and can be restored."))),
    actions: [
      { label: "Cancel" },
      { label: "Save changes", kind: "primary", icon: "save", onClick: async (close) => {
        if (!f.text.value.trim()) return toast("err", "The original transcript can't be empty");
        const translated = f.translated.value.trim() || null;
        if (!translatedByModel && translated !== (t.translated_text || null)) romanized = null;  // stale after a manual edit
        const before = t.text;
        try {
          const row = await api.put(`/api/transcriptions/${t.id}`, {
            title: f.title.value.trim() || "Untitled", text: f.text.value,
            language: f.source.value || null, target_language: translated ? f.target.value || null : null,
            translated_text: translated, romanized_text: translated ? romanized : null,
          });
          toast("ok", "Changes saved");
          close(); onSaved && onSaved(row);
          if (row.text !== before) offerVocabulary(before, row.text, row.language);
        } catch (e) { toast("err", "Could not save", e.message); }
      } },
    ],
  });
}
