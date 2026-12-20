// Blocking, before the module: sets the theme class before first paint. Same rule as src/shared/lib/theme.ts (key a2kay-theme).
(() => {
  var saved = null;
  try {
    saved = localStorage.getItem("a2kay-theme");
  } catch (_) {}
  var dark =
    saved === "dark" ||
    (saved !== "light" && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  if (dark) document.documentElement.classList.add("dark");
})();
