(() => {
  const storageKey = "smart-environmental-monitoring-theme";
  let savedTheme;
  try {
    savedTheme = window.localStorage.getItem(storageKey);
  } catch (_error) {
    savedTheme = null;
  }
  const systemPrefersDark = window.matchMedia?.("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = savedTheme === "dark" || savedTheme === "light"
    ? savedTheme
    : systemPrefersDark ? "dark" : "light";
})();
