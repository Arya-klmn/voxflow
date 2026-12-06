import { api } from "./api.js";

const KEY = "voxflow.settings.v1";
const DEFAULTS = {
  source: "auto", target: "", model: "", theme: "light", micId: "",
  autoSave: true, echoCancellation: true, noiseSuppression: true,
  translate: true, showRoman: false, view: "both",
};

function load() {
  try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || "{}") }; }
  catch { return { ...DEFAULTS }; }
}

export const state = { caps: null, settings: load() };

export function setSetting(patch) {
  Object.assign(state.settings, patch);
  try { localStorage.setItem(KEY, JSON.stringify(state.settings)); } catch { /* private mode */ }
  if ("theme" in patch) applyTheme();
}

export function applyTheme() {
  let t = state.settings.theme;
  if (t === "system") t = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.dataset.theme = t;
}

export async function loadCaps() {
  state.caps = await api.get("/api/capabilities");
  return state.caps;
}

export const languages = () => state.caps?.languages ?? [];
export const lang = (code) => languages().find((l) => l.code === code);
export const langLabel = (code) => (code ? lang(code)?.label ?? code : "—");
export const langName = (code) => (code ? lang(code)?.name ?? code : "—");
export const translationReady = () => state.caps?.translation?.state === "ready";

let vocabCache = null;
export async function vocabulary(force = false) {
  if (!vocabCache || force) vocabCache = await api.get("/api/vocabulary");
  return vocabCache;
}
export const invalidateVocabulary = () => { vocabCache = null; };
