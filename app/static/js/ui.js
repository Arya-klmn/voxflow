import { ICONS } from "./icons.js";

/** Tiny hyperscript. Children are text nodes or elements, never raw HTML (no XSS surface). */
export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k in el && typeof v !== "string") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  append(el, children);
  return el;
}
function append(el, children) {
  for (const c of children.flat(Infinity)) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
}
export const clear = (el) => { el.replaceChildren(); return el; };

export function icon(name, extra = "") {
  const wrap = document.createElement("span");
  wrap.innerHTML = `<svg class="i ${extra}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
  return wrap.firstChild;
}

// ---------- toasts ----------
export function toast(kind, title, text = "", action = null) {
  const root = document.getElementById("toasts");
  const iconName = kind === "ok" ? "circle-check" : kind === "err" ? "triangle-alert" : "info";
  const el = h("div", { class: `toast ${kind}`, role: kind === "err" ? "alert" : "status" },
    icon(iconName),
    h("p", {}, h("b", {}, title), text && h("span", {}, text),
      action && h("div", {}, h("button", { class: "act", onclick: () => { el.remove(); action.onClick(); } }, action.label))),
    h("button", { class: "btn icon sm ghost", "aria-label": "Dismiss", onclick: () => el.remove() }, icon("x")));
  root.append(el);
  setTimeout(() => el.remove(), action ? 9000 : kind === "err" ? 8000 : 4000);
  while (root.children.length > 3) root.firstChild.remove();
}

// ---------- modal / confirm / menu ----------
export function modal({ title, size = "", body, actions = [], onClose }) {
  const previous = document.activeElement;
  const close = () => {
    document.removeEventListener("keydown", onKey);
    overlay.remove();
    previous && previous.focus && previous.focus();
    onClose && onClose();
  };
  const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
  const overlay = h("div", { class: "overlay", onmousedown: (e) => { if (e.target === overlay) close(); } },
    h("div", { class: `modal ${size}`, role: "dialog", "aria-modal": "true", "aria-label": title },
      h("div", { class: "modal-head" }, h("h2", {}, title),
        h("button", { class: "btn icon sm ghost", "aria-label": "Close", onclick: close }, icon("x"))),
      h("div", { class: "modal-body" }, body),
      actions.length ? h("div", { class: "modal-foot" }, actions.map((a) =>
        h("button", { class: `btn ${a.kind || ""}`, onclick: () => a.onClick ? a.onClick(close) : close() }, a.icon && icon(a.icon), a.label))) : null));
  document.addEventListener("keydown", onKey);
  document.body.append(overlay);
  const focusable = overlay.querySelector("input, textarea, select, .modal-foot .btn:last-child, .modal-head button");
  focusable && focusable.focus();
  return { close, overlay };
}

export function confirmDialog({ title, message, confirmLabel = "Confirm", danger = false }) {
  return new Promise((resolve) => {
    let decided = false;
    const done = (v, close) => { decided = true; resolve(v); close && close(); };
    modal({
      title, size: "sm", body: h("p", { class: "muted" }, message),
      onClose: () => !decided && resolve(false),
      actions: [
        { label: "Cancel", onClick: (close) => done(false, close) },
        { label: confirmLabel, kind: danger ? "danger solid" : "primary", onClick: (close) => done(true, close) },
      ],
    });
  });
}

export function menu(anchor, items) {
  document.querySelectorAll(".menu").forEach((m) => m.remove());
  const r = anchor.getBoundingClientRect();
  const el = h("div", { class: "menu", role: "menu" }, items.map((it) =>
    h("button", { role: "menuitem", onclick: () => { cleanup(); it.onClick(); } }, it.icon && icon(it.icon), it.label)));
  document.body.append(el);
  const w = el.offsetWidth, hgt = el.offsetHeight;
  el.style.left = Math.max(8, Math.min(r.right - w, innerWidth - w - 8)) + "px";
  el.style.top = (r.bottom + hgt + 12 > innerHeight ? Math.max(8, r.top - hgt - 6) : r.bottom + 6) + "px";
  const off = (e) => { if (!el.contains(e.target)) cleanup(); };
  const esc = (e) => e.key === "Escape" && cleanup();
  function cleanup() { el.remove(); document.removeEventListener("mousedown", off); document.removeEventListener("keydown", esc); }
  setTimeout(() => { document.addEventListener("mousedown", off); document.addEventListener("keydown", esc); });
  el.querySelector("button")?.focus();
}

// ---------- formatting ----------
export const fmtTimer = (ms) => {
  const s = Math.floor(ms / 1000);
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
};
export const fmtDuration = (sec) => {
  sec = Math.round(sec || 0);
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  if (m < 60) return `${m}m ${String(sec % 60).padStart(2, "0")}s`;
  return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
};
export const fmtDate = (iso) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
export const fmtNum = (n) => new Intl.NumberFormat().format(n || 0);
export const fmtMs = (ms) => (ms == null ? "—" : ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.round(ms)} ms`);

// ---------- clipboard / files ----------
export async function copyText(text, label = "Copied") {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const ta = h("textarea", { value: text, style: { position: "fixed", opacity: "0" } });
    document.body.append(ta); ta.select();
    try { document.execCommand("copy"); } finally { ta.remove(); }
  }
  toast("ok", label);
}

export function downloadText(filename, text, type = "text/plain;charset=utf-8") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = h("a", { href: url, download: filename });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const safeName = (s) => (s || "").replace(/[^\p{L}\p{N}\-_ ]+/gu, "").trim().slice(0, 60) || "transcript";

/** Self-contained printable document. Script fonts are linked from this server, so every Indian script and
 * Urdu renders correctly even on machines without those fonts installed. */
export function printableDocument(title, bodyHtml, rtl = false) {
  return `<!doctype html><html><head><meta charset="utf-8"><title>${esc(title)}</title>
<link rel="stylesheet" href="${location.origin}/css/fonts.css"><style>
  @page{margin:18mm 16mm}
  body{font-family:Inter,"Noto Sans Telugu","Noto Sans Devanagari","Noto Sans Tamil","Noto Sans Kannada","Noto Sans Malayalam","Noto Sans Bengali","Noto Sans Gujarati","Noto Sans Gurmukhi","Noto Sans Oriya","Noto Naskh Arabic",sans-serif;
       font-size:12pt;line-height:1.7;color:#3A0F04;margin:0}
  .brand{display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid #EAAA00;padding-bottom:8px;margin-bottom:18px;font-size:9pt;color:#5C4640}
  .brand b{color:#3A0F04;font-size:11pt}
  h1{font-size:18pt;margin:0 0 4px;letter-spacing:-.01em}.meta{color:#5C4640;font-size:9.5pt;margin-bottom:18px}
  h2{font-size:8.5pt;letter-spacing:.1em;text-transform:uppercase;color:#5C4640;margin:20px 0 6px;font-family:Inter,sans-serif}
  p{white-space:pre-wrap;margin:0}[dir=rtl]{font-family:"Noto Naskh Arabic",serif;line-height:2}
</style></head><body dir="${rtl ? "rtl" : "ltr"}"><div class="brand" dir="ltr"><b>VoxFlow</b><span>Your words, understood.</span></div>${bodyHtml}</body></html>`;
}

/** Print-to-PDF through the browser's print dialog ("Save as PDF"). Waits for fonts before printing. */
export async function printHtml(html) {
  const frame = h("iframe", { title: "print", style: { position: "fixed", right: "0", bottom: "0", width: "0", height: "0", border: "0" } });
  document.body.append(frame);
  const doc = frame.contentDocument;
  doc.open(); doc.write(html); doc.close();
  await new Promise((r) => (doc.readyState === "complete" ? r() : frame.addEventListener("load", r, { once: true })));
  try { void doc.body.offsetHeight; await Promise.race([doc.fonts.ready, new Promise((r) => setTimeout(r, 4000))]); } catch { /* print anyway */ }
  frame.contentWindow.focus();
  frame.contentWindow.print();
  setTimeout(() => frame.remove(), 2000);
}

/** Words that appear in `after` but not in `before`: candidates to teach the recogniser after a manual correction.
 * Nothing is ever replaced automatically; the user chooses which ones to add. */
export function correctionCandidates(before, after, known = []) {
  const split = (t) => (t || "").split(/\s+/).map((w) => w.replace(/^[\p{P}\p{S}]+|[\p{P}\p{S}]+$/gu, "")).filter(Boolean);
  const old = new Set(split(before).map((w) => w.toLocaleLowerCase()));
  const skip = new Set(known.map((w) => w.toLocaleLowerCase()));
  const out = [];
  for (const w of split(after)) {
    const k = w.toLocaleLowerCase();
    if (old.has(k) || skip.has(k) || w.length < 2 || !/\p{L}/u.test(w) || out.some((x) => x.toLocaleLowerCase() === k)) continue;
    out.push(w);
    if (out.length >= 8) break;
  }
  return out;
}

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
