import { languages, setSetting, state, translationReady } from "../state.js";
import { h, icon, toast } from "../ui.js";
import { showShortcuts } from "../shortcuts.js";

export function mount(root) {
  const s = state.settings;
  const caps = state.caps;
  const langs = languages();
  const saved = () => toast("ok", "Preference saved");

  const row = (title, hint, control) => h("div", { class: "set-row" }, h("div", {}, h("div", { class: "lbl" }, title), hint && h("small", {}, hint)), control);
  const select = (value, options, onChange, disabled = false, label = "") =>
    h("select", { class: "select", disabled, "aria-label": label, onchange: (e) => onChange(e.target.value) }, options.map(([v, text, dis]) => h("option", { value: v, selected: v === value, disabled: !!dis }, text)));
  const toggle = (checked, onChange, label, disabled = false) => h("span", { class: "switch" }, h("input", { type: "checkbox", checked, disabled, "aria-label": label, onchange: (e) => { onChange(e.target.checked); saved(); } }), h("i"));

  const ready = translationReady();
  const models = caps?.speech?.models ?? [];

  const general = h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", {}, "Languages and model")),
    row("Default spoken language", "Used when you open the live workspace.",
      select(s.source, [["auto", "Detect automatically"], ...langs.map((l) => [l.code, l.stt ? l.label : `${l.label} (not supported for speech)`, !l.stt])], (v) => { setSetting({ source: v }); saved(); }, false, "Default spoken language")),
    row("Default translation language", ready ? "Finished sentences are translated into this language." : "The translation model is not installed on this server.",
      select(s.target, [["", ready ? "None" : "Unavailable"], ...langs.map((l) => [l.code, l.label, !ready || !l.translation])], (v) => { setSetting({ target: v }); saved(); }, !ready, "Default translation language")),
    row("Translate while recording", "Can also be switched in the live workspace.", toggle(!!s.translate && ready, (v) => setSetting({ translate: v }), "Translate while recording", !ready)),
    row("Show romanized panel", "Roman-letter spelling of Indic text (transliteration).", toggle(!!s.showRoman, (v) => setSetting({ showRoman: v }), "Show romanized panel")),
    models.length > 1
      ? row("Transcription model", "Larger models are more accurate but slower. Only models enabled on the server are listed.",
          select(s.model || caps.speech.default_model, models.map((m) => [m, m + (m === caps.speech.default_model ? " (default)" : "")]), (v) => { setSetting({ model: v === caps.speech.default_model ? "" : v }); saved(); }, false, "Transcription model"))
      : row("Transcription model", "Chosen on the server with WHISPER_MODEL. List several in WHISPER_MODELS to choose here.",
          h("span", { class: "badge" }, icon("cpu"), `${caps?.speech?.default_model ?? "—"} · ${caps?.speech?.device ?? ""} ${caps?.speech?.compute_type ?? ""}`)));

  const themeCtl = h("div", { class: "seg-ctrl", role: "radiogroup", "aria-label": "Theme" });
  const paintTheme = () => themeCtl.replaceChildren(...[["light", "Light"], ["dark", "Dark"], ["system", "System"]].map(([v, label]) =>
    h("button", { class: state.settings.theme === v ? "on" : "", role: "radio", "aria-checked": state.settings.theme === v, onclick: () => { setSetting({ theme: v }); paintTheme(); } }, label)));
  paintTheme();
  const look = h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", {}, "Appearance and shortcuts")),
    row("Theme", "Light uses Ice Silver; dark uses Deep Aubergine.", themeCtl),
    row("Keyboard shortcuts", "Record, pause, save and navigate without the mouse.", h("button", { class: "btn sm", onclick: showShortcuts }, icon("keyboard"), "View shortcuts")));

  const rec = h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", {}, "Recording")),
    row("Save automatically when I stop", "Adds the transcript to History as soon as a recording ends.", toggle(s.autoSave, (v) => setSetting({ autoSave: v }), "Auto-save")),
    row("Echo cancellation", "Helps when speakers play near the microphone. Applies to the next recording.", toggle(s.echoCancellation, (v) => setSetting({ echoCancellation: v }), "Echo cancellation")),
    row("Noise suppression", "Reduces steady background noise. Applies to the next recording.", toggle(s.noiseSuppression, (v) => setSetting({ noiseSuppression: v }), "Noise suppression")),
    row("Microphone", "Choose the input device in the live workspace; the choice is remembered.", h("a", { class: "btn sm", href: "#/live" }, icon("mic"), "Open workspace")));

  const vocab = h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", {}, "Vocabulary")),
    h("p", { class: "muted small", style: { marginBottom: "12px" } }, "Names and terms that help the speech model spell things correctly are managed on their own page."),
    h("a", { class: "btn", href: "#/vocabulary" }, icon("book-a"), "Manage vocabulary"));

  const current = h("input", { class: "input", type: "password", autocomplete: "current-password", required: true, maxlength: 128, placeholder: "Current password" });
  const next = h("input", { class: "input", type: "password", autocomplete: "new-password", required: true, minlength: 12, maxlength: 128, placeholder: "New password (12+ characters)" });
  const confirmPass = h("input", { class: "input", type: "password", autocomplete: "new-password", required: true, minlength: 12, maxlength: 128, placeholder: "Confirm new password" });
  const notice = h("p", { role: "status", class: "muted small" });
  const submit = h("button", { type: "submit", class: "btn primary" }, "Change password");
  const passwordForm = h("form", { class: "stack", onsubmit: async (e) => {
    e.preventDefault(); notice.textContent = "";
    if (next.value !== confirmPass.value) { notice.textContent = "New passwords do not match."; return; }
    submit.disabled = true;
    try {
      const r = await fetch("/api/auth/change-password", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ current_password: current.value, new_password: next.value }) });
      const data = await r.json();
      if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Check your password and try again.");
      location.replace("/login.html");
    } catch (err) { notice.textContent = err.message; } finally { submit.disabled = false; }
  } }, h("label", {}, "Current password", current), h("label", {}, "New password", next), h("label", {}, "Confirm new password", confirmPass), notice, submit);
  const security = h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", {}, "Account security")),
    h("p", { class: "muted small" }, "Changing your password signs you out on every device. Save any unsaved recordings first."), passwordForm,
    row("Sign out everywhere", "Revoke all current login sessions.", h("button", { class: "btn", onclick: async () => {
      if (!confirm("Sign out on all devices? Save any unsaved recordings first.")) return;
      try { const r = await fetch("/api/auth/logout-all", { method: "POST" }); if (!r.ok) throw new Error(); location.replace("/login.html"); }
      catch { toast("err", "Could not sign out", "Please try again."); }
    } }, "Sign out all devices")));
  root.append(h("div", { class: "page-head" }, h("div", {}, h("div", { class: "eyebrow" }, "Settings"), h("h1", {}, "Preferences"),
    h("p", {}, "Preferences are stored in this browser. Vocabulary and transcripts are stored on the server."))),
    h("div", { class: "set-grid" }, general, h("div", { class: "stack" }, look, rec, vocab, security)));
  return () => {};
}
