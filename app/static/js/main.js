import { applyTheme, loadCaps, setSetting, state } from "./state.js";
import { clear, h, icon, toast } from "./ui.js";
import { showShortcuts } from "./shortcuts.js";
import * as analytics from "./views/analytics.js";
import * as dashboard from "./views/dashboard.js";
import * as history from "./views/history.js";
import * as live from "./views/live.js";
import * as settings from "./views/settings.js";
import * as translate from "./views/translate.js";
import * as vocabulary from "./views/vocabulary.js";

const ROUTES = {
  overview: { label: "Overview", icon: "layout-dashboard", view: dashboard },
  live: { label: "Live workspace", icon: "audio-lines", view: live },
  history: { label: "History", icon: "history", view: history },
  translate: { label: "Translate", icon: "languages", view: translate },
  vocabulary: { label: "Vocabulary", icon: "book-a", view: vocabulary },
  analytics: { label: "Analytics", icon: "chart-column", view: analytics },
  settings: { label: "Settings", icon: "settings", view: settings },
};
const ALIASES = { dashboard: "overview" };  // links from v2.0 keep working

const mainEl = document.getElementById("view");
const appEl = document.getElementById("app");
const sidebarEl = document.getElementById("sidebar");
const contentEl = document.getElementById("content");
const menuBtn = document.getElementById("menu-btn");
const closeNavBtn = document.getElementById("nav-close");
const narrowViewport = window.matchMedia("(max-width: 860px)");
let cleanup = null;

function setNav(open, restoreFocus = true) {
  const wasOpen = appEl.classList.contains("nav-open");
  const focusInSidebar = sidebarEl.contains(document.activeElement);
  open = open && narrowViewport.matches;
  appEl.classList.toggle("nav-open", open);
  sidebarEl.inert = narrowViewport.matches && !open;
  contentEl.inert = open;
  menuBtn.setAttribute("aria-expanded", String(open));
  if (open) {
    sidebarEl.setAttribute("role", "dialog");
    sidebarEl.setAttribute("aria-modal", "true");
    closeNavBtn.focus();
  } else {
    sidebarEl.removeAttribute("role");
    sidebarEl.removeAttribute("aria-modal");
    if (wasOpen && restoreFocus) (narrowViewport.matches ? menuBtn : mainEl).focus();
    if (!wasOpen && narrowViewport.matches && focusInSidebar) menuBtn.focus();
  }
}

function route() {
  const raw = location.hash.replace(/^#\/?/, "").split("?")[0];
  const key = ROUTES[raw] ? raw : ALIASES[raw] || "overview";
  const r = ROUTES[key];
  try { cleanup && cleanup(); } catch (e) { console.warn("view cleanup failed", e); }
  cleanup = null;
  clear(mainEl);
  document.querySelectorAll(".nav a").forEach((a) => {
    const on = a.dataset.route === key;
    a.classList.toggle("active", on);
    on ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
  });
  document.title = `${r.label} · VoxFlow`;
  const focusView = appEl.classList.contains("nav-open");
  setNav(false, false);
  try { cleanup = r.view.mount(mainEl); }
  catch (e) {
    console.error(e);
    mainEl.append(h("div", { class: "card empty" }, icon("triangle-alert"), h("b", {}, "This page could not be displayed"), h("span", {}, "Reload the page; if it keeps happening, check the browser console.")));
  }
  if (focusView) mainEl.focus({ preventScroll: true });
  window.scrollTo(0, 0);
  paintRecDot();
}

function paintRecDot() {
  const a = document.querySelector('.nav a[data-route="live"]');
  if (!a) return;
  const on = live.isRecording();
  const dot = a.querySelector(".rec-dot");
  if (on && !dot) a.append(h("span", { class: "rec-dot", title: "Recording" }));
  if (!on && dot) dot.remove();
}

function paintEngine() {
  const el = document.getElementById("engine-status");
  const c = state.caps;
  if (!c) return;
  const sp = c.speech.state, tr = c.translation.state;
  const word = { ready: "Ready", loading: "Loading", idle: "Starting", error: "Unavailable", disabled: "Off", missing: "Not installed" };
  const dot = (st) => (st === "ready" ? "ok" : st === "error" ? "bad" : st === "loading" || st === "idle" ? "warn pulse" : "");
  clear(el).append(
    h("div", { class: "engine-row" }, h("span", {}, h("span", { class: `dot ${dot(sp)}` }), "Speech"), h("b", {}, `${c.speech.default_model} · ${c.speech.provider === "sarvam" ? "Configured" : word[sp] || sp}`)),
    h("div", { class: "engine-row" }, h("span", {}, h("span", { class: `dot ${dot(tr)}` }), "Translation"), h("b", {}, c.speech.provider === "sarvam" ? "Configured" : word[tr] || tr)),
    h("div", { class: "engine-row" }, h("span", {}, h("span", { class: "dot ok" }), "Voice detection"), h("b", {}, c.vad === "provider" ? "Cloud" : c.vad === "silero" ? "Silero" : "Energy")));
}

function buildShell() {
  const nav = document.getElementById("nav");
  Object.entries(ROUTES).forEach(([name, r], i) => {
    const link = h("a", { href: `#/${name}`, "data-route": name, title: `${r.label} (Alt+${i + 1})` }, icon(r.icon), r.label);
    link.addEventListener("click", (e) => {
      if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
      // Clicking the current route does not dispatch a hashchange.
      if (appEl.classList.contains("nav-open") && link.hash === location.hash) {
        setNav(false, false);
        mainEl.focus({ preventScroll: true });
      }
    });
    nav.append(link);
  });
  paintEngine();
  // models load in the background after start-up: refresh the status until everything settles
  let tries = 0;
  const poll = setInterval(async () => {
    tries += 1;
    try { await loadCaps(); paintEngine(); } catch { /* offline: keep last */ }
    const c = state.caps;
    if (tries > 60 || (c && ["ready", "error"].includes(c.speech.state) && ["ready", "error", "disabled", "missing"].includes(c.translation.state))) clearInterval(poll);
  }, 3000);
  setInterval(paintRecDot, 1000);

  const themeBtn = document.getElementById("theme-btn");
  const paintTheme = () => themeBtn.replaceChildren(icon(document.documentElement.dataset.theme === "dark" ? "sun" : "moon"));
  paintTheme();
  themeBtn.addEventListener("click", () => { setSetting({ theme: document.documentElement.dataset.theme === "dark" ? "light" : "dark" }); paintTheme(); });
  document.getElementById("shortcuts-btn").prepend(icon("keyboard"));
  document.getElementById("shortcuts-btn").addEventListener("click", () => {
    setNav(false);
    showShortcuts();
  });
  const newBtn = document.getElementById("new-btn");
  newBtn.prepend(icon("plus"));
  newBtn.addEventListener("click", () => {
    setNav(false);
    live.liveActions.newTranscription();
  });
  menuBtn.append(icon("menu"));
  menuBtn.addEventListener("click", () => setNav(!appEl.classList.contains("nav-open")));
  closeNavBtn.addEventListener("click", () => setNav(false));
  document.getElementById("scrim").addEventListener("click", () => setNav(false));
  narrowViewport.addEventListener("change", () => setNav(false));
}

document.addEventListener("keydown", (e) => {
  if (appEl.classList.contains("nav-open")) {
    if (e.key === "Escape") { e.preventDefault(); setNav(false); return; }
    if (e.key === "Tab") {
      const controls = sidebarEl.querySelectorAll("button:not(:disabled), a[href]");
      const first = controls[0], last = controls[controls.length - 1];
      if (e.shiftKey ? document.activeElement === first : document.activeElement === last) {
        e.preventDefault();
        (e.shiftKey ? last : first).focus();
      }
    }
    return;
  }
  if (!e.altKey || e.ctrlKey || e.metaKey) return;
  const num = /^Digit([1-7])$/.exec(e.code);
  if (num) { e.preventDefault(); location.hash = `#/${Object.keys(ROUTES)[Number(num[1]) - 1]}`; return; }
  const map = { KeyR: live.liveActions.toggle, KeyP: live.liveActions.pauseResume, KeyS: live.liveActions.save, KeyC: live.liveActions.copyOriginal, KeyN: live.liveActions.newTranscription };
  const fn = map[e.code];
  if (fn) {
    e.preventDefault();
    if ((e.code === "KeyR" || e.code === "KeyP") && !location.hash.startsWith("#/live")) location.hash = "#/live";
    fn();
  }
});

window.addEventListener("unhandledrejection", (e) => {
  console.error("unhandled", e.reason);
  toast("err", "Something went wrong", "The last action did not complete. Please try again.");
});

async function boot() {
  applyTheme();
  try {
    const me = await fetch('/api/auth/me', {cache:'no-store'});
    if (me.status === 401) { location.replace('/login.html'); return; }
    if (!me.ok) throw new Error('Account check failed');
    const user = await me.json();
    document.getElementById('account-email').textContent = user.email;
    document.getElementById('logout-btn').addEventListener('click', async () => {
      if (!confirm('Sign out of VoxFlow? Unsaved recording text may be lost.')) return;
      try {
        const r = await fetch('/api/auth/logout', {method:'POST'});
        if (!r.ok) throw new Error('Sign out failed');
        location.replace('/login.html');
      } catch { toast('err','Sign out failed','Please try again.'); }
    });
    document.getElementById('app').removeAttribute('inert');
    document.getElementById('app').classList.remove('auth-pending');
    document.getElementById('auth-loading').hidden = true;
  } catch {
    document.getElementById('auth-loading').textContent = 'Could not check your account. Refresh to retry.';
    return;
  }
  try { await loadCaps(); }
  catch {
    toast("err", "Cannot reach the server", "Some features are unavailable. Retrying in the background.");
    state.caps = state.caps || { languages: [], speech: { state: "idle", models: [], default_model: "—" }, translation: { state: "missing" }, vad: "energy" };
  }
  buildShell();
  window.addEventListener("hashchange", route);
  route();
}
boot();
