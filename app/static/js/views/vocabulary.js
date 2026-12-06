/** Custom vocabulary: names and terms given to the speech model as hints (never used for find-and-replace). */
import { api } from "../api.js";
import { invalidateVocabulary, langName, languages, state } from "../state.js";
import { clear, fmtDate, h, icon, toast } from "../ui.js";

export function mount(root) {
  const limit = state.caps?.vocabulary_limit ?? 200;
  const input = h("input", { class: "input", placeholder: "e.g. Arya, Hyderabad, Procucev (comma-separated for several)", maxLength: 1000, "aria-label": "Word or name",
    onkeydown: (e) => e.key === "Enter" && add() });
  const scope = h("select", { class: "select", "aria-label": "Language" }, h("option", { value: "" }, "All languages"),
    languages().filter((l) => l.stt).map((l) => h("option", { value: l.code }, `Only ${l.label}`)));
  const addBtn = h("button", { class: "btn primary", onclick: add }, icon("plus"), "Add");
  const filter = h("input", { class: "input", type: "search", placeholder: "Filter…", "aria-label": "Filter vocabulary", oninput: () => paint() });
  const list = h("div");
  const count = h("span", { class: "badge" });
  let terms = [];

  async function load() {
    try { terms = await api.get("/api/vocabulary"); } catch (e) { toast("err", "Could not load vocabulary", e.message); }
    invalidateVocabulary();
    paint();
  }

  function paint() {
    count.textContent = `${terms.length} / ${limit}`;
    const q = filter.value.trim().toLocaleLowerCase();
    const shown = terms.filter((t) => !q || t.term.toLocaleLowerCase().includes(q));
    clear(list);
    if (!terms.length) {
      list.append(h("div", { class: "empty" }, icon("book-a"), h("b", {}, "No custom words yet"),
        h("span", {}, "Add names, places and technical terms the recogniser often gets wrong. You can also add words straight from a corrected transcript.")));
      return;
    }
    if (!shown.length) { list.append(h("p", { class: "muted small", style: { padding: "12px 0" } }, "No words match the filter.")); return; }
    list.append(h("table", { class: "mtable" },
      h("thead", {}, h("tr", {}, h("th", {}, "Word or name"), h("th", {}, "Used for"), h("th", {}, "Added"), h("th", {}, h("span", { class: "sr-only" }, "Actions")))),
      h("tbody", {}, shown.map((t) => h("tr", {},
        h("td", { dir: "auto", style: { fontWeight: 600 } }, t.term),
        h("td", {}, t.language ? langName(t.language) : h("span", { class: "muted" }, "All languages")),
        h("td", { class: "muted" }, fmtDate(t.created_at)),
        h("td", {}, h("button", { class: "btn icon sm ghost danger", "aria-label": `Remove ${t.term}`, title: "Remove", onclick: async () => {
          try { await api.del(`/api/vocabulary/${t.id}`); toast("ok", "Removed", t.term); load(); }
          catch (e) { toast("err", "Could not remove", e.message); }
        } }, icon("trash-2"))))))));
  }

  async function add() {
    const items = [...new Set(input.value.split(/[,\n]/).map((s) => s.trim()).filter(Boolean))];
    if (!items.length) return input.focus();
    addBtn.disabled = true;
    let added = 0;
    for (const term of items) {
      try { await api.post("/api/vocabulary", { term, language: scope.value || null }); added++; }
      catch (e) { toast(e.status === 409 ? "info" : "err", e.status === 409 ? `“${term}” is already in your vocabulary` : `Could not add “${term}”`, e.status === 409 ? "" : e.message); }
    }
    if (added) { toast("ok", `Added ${added} word${added > 1 ? "s" : ""}`); input.value = ""; }
    addBtn.disabled = false; input.focus();
    load();
  }

  root.append(
    h("div", { class: "page-head" }, h("div", {}, h("div", { class: "eyebrow" }, "Vocabulary"), h("h1", {}, "Custom vocabulary"),
      h("p", {}, "Words you add are passed to the speech model as hints (hotwords and context), so names like “Arya” are more likely to be spelled correctly. Recognised text is never find-and-replaced, so sentences and translations stay intact. Hints improve the odds; they cannot guarantee a spelling."))),
    h("div", { class: "grid-2" },
      h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", {}, "Your words"), h("div", { class: "row" }, count, h("div", { style: { width: "180px" } }, filter))), list),
      h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", {}, "Add words")),
        h("div", { class: "stack" },
          h("label", { class: "field" }, h("span", {}, "Word, name or phrase"), input),
          h("label", { class: "field" }, h("span", {}, "Use for"), scope),
          h("div", {}, addBtn),
          h("p", { class: "muted small" }, "Tip: scope a word to a language when it is written in that language’s script, for example ఆర్య for Telugu. Words for “all languages” are always sent. About 400 characters of hints fit in the model’s prompt; the newest words are used first.")))));
  load();
  return () => {};
}
