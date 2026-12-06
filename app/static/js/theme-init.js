// Runs before first paint so the page never flashes the wrong theme (CSP forbids inline scripts).
(function () {
  try {
    var s = JSON.parse(localStorage.getItem("voxflow.settings.v1") || "{}");
    var t = s.theme || "light";
    if (t === "system") t = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    document.documentElement.dataset.theme = t;
  } catch (e) { /* default: light */ }
})();
