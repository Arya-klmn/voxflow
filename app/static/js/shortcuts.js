import { h, modal } from "./ui.js";

export const SHORTCUTS = [
  ["Alt + R", "Start or stop recording"],
  ["Alt + P", "Pause or resume recording"],
  ["Alt + S", "Save the current transcript"],
  ["Alt + C", "Copy the current original text"],
  ["Alt + N", "New transcription"],
  ["Alt + 1 … 7", "Overview · Live · History · Translate · Vocabulary · Analytics · Settings"],
  ["Ctrl + Enter", "Translate (Translate page)"],
  ["/", "Focus search (History)"],
  ["Esc", "Close dialogs and menus"],
];

export function showShortcuts() {
  modal({ title: "Keyboard shortcuts", size: "sm",
    body: h("div", { class: "shortcuts" }, SHORTCUTS.map(([k, d]) => h("div", {}, h("span", {}, d), h("span", { class: "kbd" }, k)))) });
}
