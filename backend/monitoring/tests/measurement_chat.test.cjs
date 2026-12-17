const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const script = readFileSync(path.join(__dirname, "../static/monitoring/measurement_chat.js"), "utf8");
const infoUrl = "https://www.chicagoparkdistrict.com/beach-faqs";

class Element {
  constructor(selectors = {}) {
    this.selectors = selectors;
    this.textContent = "";
    this.children = [];
    this.attributes = new Map();
    this.handlers = new Map();
    this.classList = { toggle: () => {} };
  }
  querySelector(selector) { return this.selectors[selector]; }
  querySelectorAll() { return []; }
  get childElementCount() { return this.children.length; }
  hasAttribute(name) { return this.attributes.has(name); }
  setAttribute(name, value) { this.attributes.set(name, value); }
  removeAttribute(name) { this.attributes.delete(name); }
  addEventListener(event, handler) { this.handlers.set(event, handler); }
  closest(selector) { return selector === ".measurement-chat-turn" ? this.parent : undefined; }
  replaceChildren(...children) { this.children = children; }
  append(child) { this.children.push(child); child.parent = this; }
  remove() { this.parent.children = this.parent.children.filter(child => child !== this); }
  focus() { this.focused = true; }
  set innerHTML(_) { throw Error("Chat content must be rendered as text"); }
  set outerHTML(_) { throw Error("Chat content must be rendered as text"); }
  insertAdjacentHTML() { throw Error("Chat content must be rendered as text"); }
}

function setup(fetch) {
  const keys = ["badge", "question", "text", "period", "period-line", "information", "sources", "count",
    "history-link", "copy", "download-link", "login"];
  let latest;
  function makeTurn() {
    const fields = Object.fromEntries(keys.map(key => [key, new Element()]));
    fields.information.selectors.a = { href: infoUrl };
    const sources = new Element();
    const result = new Element({
      ...Object.fromEntries(keys.map(key => [`[data-result="${key}"]`, fields[key]])),
      ".measurement-chat-sources": sources,
    });
    result.hidden = true;
    const turn = new Element({ '[data-result="question"]': fields.question, ".measurement-chat-result": result });
    result.parent = turn;
    latest = { fields, result, sources };
    return turn;
  }
  const status = new Element();
  const launcher = new Element();
  const close = new Element();
  const log = new Element();
  const scroll = { scrollHeight: 160, scrollTop: 0, clientHeight: 100 };
  const template = { content: { firstElementChild: { cloneNode: makeTurn } } };
  const button = new Element();
  const question = new Element();
  question.value = "  senaste temperaturen  ";
  const form = new Element({ 'button[type="submit"]': button });
  form.action = "http://localhost/api/ai/chat/";
  form.elements = {
    namedItem(name) { return { question, csrfmiddlewaretoken: { value: "test-token" } }[name]; },
  };
  const panel = new Element({
    form, '[role="status"]': status, ".measurement-chat-close": close,
    ".measurement-chat-scroll": scroll, ".measurement-chat-log": log, ".measurement-chat-turn-template": template,
  });
  panel.open = false;
  panel.showModal = () => { panel.open = true; };
  panel.close = () => { panel.open = false; panel.handlers.get("close")(); };
  panel.dataset = Object.fromEntries(
    ["loading", "complete", "clarify", "unavailable", "stale", "error", "accessError", "rateError",
      "loginRequired", "copied", "copyError", "empty", "ai", "automatic", "until"]
      .map(key => [key, key]),
  );
  const clipboardWrites = [];
  const navigator = { clipboard: { writeText: async value => clipboardWrites.push(value) } };
  const document = {
    documentElement: { lang: "sv" },
    getElementById: (id) => id === "measurement-chat" ? panel : launcher,
    createElement: () => new Element(),
  };
  vm.runInNewContext(script, { document, fetch, Intl, navigator,
    window: { location: { hash: "" }, addEventListener() {} } });
  return {
    question, button, status, launcher, panel, log, clipboardWrites,
    get result() { return latest.result; },
    get fields() { return latest.fields; },
    get sources() { return latest.sources; },
    open() { launcher.handlers.get("click")(); },
    close() { close.handlers.get("click")(); },
    submit(value = question.value) {
      question.value = value;
      return form.handlers.get("submit")({ preventDefault() {} });
    },
  };
}

function answer(data = {}) {
  return { ok: true, json: async () => ({ status: "ok", text: "Fakta", source: "fallback",
    sources: [], scope: null, ...data }) };
}

test("sends one CSRF-protected question and renders untrusted content as text", async () => {
  const markup = "<script>throw new Error('must stay text')</script>";
  const time = "2026-12-02T05:10:00+00:00";
  let release;
  const calls = [];
  const pending = new Promise(resolve => { release = resolve; });
  const chat = setup((url, request) => {
    calls.push({ url, request });
    return pending;
  });
  chat.question.value = markup;
  const first = chat.submit();
  assert.equal(chat.status.textContent, "loading");
  assert.equal(chat.button.attributes.get("aria-disabled"), "true");
  assert.equal(chat.log.childElementCount, 1);
  await chat.submit();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "http://localhost/api/ai/chat/");
  assert.equal(calls[0].request.headers["X-CSRFToken"], "test-token");
  assert.deepEqual(JSON.parse(calls[0].request.body), { question: markup });
  release(answer({
    text: markup, source: "ai", scope: { start: "2026-12-01T05:10:00+00:00", end: time },
    sources: [{ sensor_id: markup, value: 22.7, unit: "°C", timestamp: time }],
  }));
  await first;
  assert.equal(chat.result.hidden, false);
  assert.equal(chat.status.textContent, "complete");
  assert.equal(chat.fields.badge.textContent, "ai");
  assert.equal(chat.fields.question.textContent, markup);
  assert.equal(chat.fields.text.textContent, markup);
  assert.equal(chat.fields.sources.children[0].textContent, `${markup} · 22,7 °C · `);
  assert.equal(chat.fields.sources.children[0].children[0].dateTime, time);
  assert.equal(chat.fields["period-line"].hidden, false);
  assert.match(chat.fields.period.textContent, / – /);
  assert.equal(chat.button.attributes.has("aria-disabled"), false);
  assert.equal(chat.question.value, "");
});

test("shows usable states and recovers after access and network failures", async () => {
  let response = answer({ stale: true });
  const chat = setup(async () => {
    if (response instanceof Error) throw response;
    return response;
  });
  await chat.submit();
  assert.equal(chat.fields.badge.textContent, "automatic");
  assert.equal(chat.status.textContent, "stale");
  response = { status: 403, ok: false };
  await chat.submit("second question");
  assert.equal(chat.status.textContent, "accessError");
  assert.equal(chat.result.hidden, true);
  assert.equal(chat.log.childElementCount, 1);
  assert.equal(chat.question.value, "second question");
  response = new Error("offline");
  await chat.submit();
  assert.equal(chat.status.textContent, "error");
  response = answer({ status: "clarify_period" });
  await chat.submit();
  assert.equal(chat.status.textContent, "clarify");
  response = answer({ status: "no_data" });
  await chat.submit("third question");
  assert.equal(chat.status.textContent, "unavailable");
  assert.equal(chat.sources.hidden, true);
  response = answer();
  await chat.submit("fourth question");
  assert.equal(chat.status.textContent, "complete");
  assert.equal(chat.result.hidden, false);
});

test("only shows the fixed official link for bathing information", async () => {
  let response = answer({ status: "bathing_information", information_url: "javascript:alert(1)" });
  const chat = setup(async () => response);
  await chat.submit();
  assert.equal(chat.fields.information.hidden, true);
  response = answer({ status: "bathing_information", information_url: infoUrl });
  await chat.submit("where can I find official information?");
  assert.equal(chat.fields.information.hidden, false);
  assert.equal(chat.fields.information.selectors.a.href, infoUrl);
});

test("keeps earlier turns when the chat closes and reopens", async () => {
  const chat = setup(async () => answer());
  chat.open();
  assert.equal(chat.panel.open, true);
  assert.equal(chat.launcher.attributes.get("aria-expanded"), "true");
  await chat.submit("first question");
  const firstTurn = chat.log.children[0];
  chat.close();
  assert.equal(chat.panel.open, false);
  assert.equal(chat.launcher.attributes.get("aria-expanded"), "false");
  assert.equal(chat.launcher.focused, true);
  chat.open();
  await chat.submit("second question");
  assert.equal(chat.log.childElementCount, 2);
  assert.equal(chat.log.children[0], firstTurn);
  assert.equal(firstTurn.querySelector('[data-result="question"]').textContent, "first question");
  assert.equal(chat.fields.question.textContent, "second question");
});

test("renders only validated private and guest actions and handles guest limits", async () => {
  let response = answer({
    history_url: "/chat/history/#svar-12",
    download_url: "/chat/history/12/answer.txt",
    login_url: "/chat/login/123e4567-e89b-12d3-a456-426614174000/",
  });
  const chat = setup(async () => response);
  await chat.submit("save this answer");
  assert.equal(chat.fields["history-link"].hidden, false);
  assert.equal(chat.fields["history-link"].href, "/chat/history/#svar-12");
  assert.equal(chat.fields["download-link"].hidden, false);
  assert.equal(chat.fields.login.hidden, false);
  await chat.fields.copy.handlers.get("click")();
  assert.deepEqual(chat.clipboardWrites, ["save this answer\n\nFakta"]);
  assert.equal(chat.status.textContent, "copied");

  response = answer({ status: "login_required" });
  await chat.submit("history question");
  assert.equal(chat.status.textContent, "loginRequired");

  response = { status: 429, ok: false };
  await chat.submit("too many questions");
  assert.equal(chat.status.textContent, "rateError");

  response = answer({ history_url: "https://evil.example/", download_url: "javascript:alert(1)", login_url: "//evil.example/" });
  await chat.submit("unsafe links");
  assert.equal(chat.fields["history-link"].hidden, true);
  assert.equal(chat.fields["download-link"].hidden, true);
  assert.equal(chat.fields.login.hidden, true);
});
