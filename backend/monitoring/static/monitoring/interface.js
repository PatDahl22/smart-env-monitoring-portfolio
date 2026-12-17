const navigationButton = document.querySelector(".nav-toggle");
const themeStorageKey = "smart-environmental-monitoring-theme";
document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
  const updateThemeButton = () => {
    const dark = document.documentElement.dataset.theme === "dark";
    button.setAttribute("aria-label", dark ? button.dataset.lightLabel : button.dataset.darkLabel);
    button.setAttribute("title", dark ? button.dataset.lightLabel : button.dataset.darkLabel);
    button.setAttribute("aria-pressed", String(dark));
  };
  updateThemeButton();
  button.addEventListener("click", () => {
    const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = theme;
    try { window.localStorage.setItem(themeStorageKey, theme); } catch (_error) { /* Privacy mode. */ }
    updateThemeButton();
    window.dispatchEvent(new CustomEvent("app-theme-change", { detail: { theme } }));
  });
});
document.querySelectorAll(".language-switcher select").forEach((select) => {
  document.body.classList.add("language-switching-ready");
  select.addEventListener("change", () => select.form.submit());
});
const navigation = document.getElementById("app-navigation");
if (navigationButton && navigation) {
  document.body.classList.add("navigation-ready");
  navigationButton.hidden = false;
  const closeNavigation = () => {
    document.body.classList.remove("navigation-open");
    navigationButton.setAttribute("aria-expanded", "false");
  };
  navigationButton.addEventListener("click", () => {
    const open = document.body.classList.toggle("navigation-open");
    navigationButton.setAttribute("aria-expanded", String(open));
  });
  navigation.addEventListener("click", (event) => {
    if (event.target.closest("a")) closeNavigation();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && document.body.classList.contains("navigation-open")) {
      closeNavigation();
      navigationButton.focus();
    }
  });
}
document.querySelectorAll(".account-menu").forEach((menu) => {
  menu.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      menu.open = false;
      menu.querySelector("summary").focus();
    }
  });
  document.addEventListener("click", (event) => {
    if (!menu.contains(event.target)) menu.open = false;
  });
});
