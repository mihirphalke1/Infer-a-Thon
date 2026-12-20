// Runs before the page is drawn, so it never flashes the wrong theme. A saved choice wins;
// otherwise the theme follows the system setting.
(() => {
  let saved = null;
  try { saved = localStorage.getItem("landmark-theme"); } catch { /* storage can be blocked */ }
  const dark = saved ? saved === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "dark" : "light";
})();
