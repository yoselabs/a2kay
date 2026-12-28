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
