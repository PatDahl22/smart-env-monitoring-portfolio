const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

class ThemeButton extends EventTarget {
  constructor() {
    super();
    this.dataset = { darkLabel: "Enable dark mode", lightLabel: "Enable light mode" };
    this.attributes = {};
  }
  setAttribute(name, value) { this.attributes[name] = value; }
}

const stored = new Map();
const button = new ThemeButton();
const document = {
  documentElement: { dataset: {} },
  body: { classList: { add() {}, remove() {}, toggle() { return false; }, contains() { return false; } } },
  querySelector: () => null,
  querySelectorAll: selector => selector === "[data-theme-toggle]" ? [button] : [],
  getElementById: () => null,
  addEventListener() {},
};
class CustomEvent extends Event {
  constructor(type, options) { super(type); this.detail = options?.detail; }
}
const window = new EventTarget();
window.localStorage = {
  getItem: key => stored.get(key) ?? null,
  setItem: (key, value) => stored.set(key, value),
};
window.matchMedia = () => ({ matches: true });
window.CustomEvent = CustomEvent;

const context = vm.createContext({ document, window, CustomEvent });
const staticDirectory = path.join(__dirname, "../static/monitoring");
vm.runInContext(readFileSync(path.join(staticDirectory, "theme.js"), "utf8"), context);
assert.equal(document.documentElement.dataset.theme, "dark");

vm.runInContext(readFileSync(path.join(staticDirectory, "interface.js"), "utf8"), context);
assert.equal(button.attributes["aria-label"], "Enable light mode");
assert.equal(button.attributes["aria-pressed"], "true");

button.dispatchEvent(new Event("click"));
assert.equal(document.documentElement.dataset.theme, "light");
assert.equal(stored.get("smart-environmental-monitoring-theme"), "light");
assert.equal(button.attributes["aria-label"], "Enable dark mode");
assert.equal(button.attributes["aria-pressed"], "false");

console.log("Theme follows the system setting, toggles accessibly and persists: OK");
