(() => {
  const panel = document.getElementById("measurement-chat");
  if (!panel) return;

  const launcher = document.getElementById("measurement-chat-launcher");
  const closeButton = panel.querySelector(".measurement-chat-close");
  const scrollArea = panel.querySelector(".measurement-chat-scroll");
  const transcript = panel.querySelector(".measurement-chat-log");
  const template = panel.querySelector(".measurement-chat-turn-template");
  const form = panel.querySelector("form");
  const question = form.elements.namedItem("question");
  const csrfToken = form.elements.namedItem("csrfmiddlewaretoken");
  const submit = form.querySelector('button[type="submit"]');
  const status = panel.querySelector('[role="status"]');
  const locale = document.documentElement.lang || "sv";
  const dates = new Intl.DateTimeFormat(locale, {
    dateStyle: "medium", timeStyle: "medium", timeZone: "UTC",
  });
  const numbers = new Intl.NumberFormat(locale, { maximumSignificantDigits: 21, useGrouping: false });
  let busy = false;

  function showStatus(key, error = false) {
    status.classList.toggle("text-danger", error);
    status.textContent = panel.dataset[key];
  }

  function renderSource(source) {
    const item = document.createElement("li");
    const time = document.createElement("time");
    time.dateTime = source.timestamp;
    time.textContent = dates.format(new Date(source.timestamp));
    const value = typeof source.value === "number" ? numbers.format(source.value) : source.value;
    item.textContent = `${source.sensor_id} · ${value} ${source.unit} · `;
    item.append(time);
    return item;
  }

  function renderAnswer(result, answer) {
    if (typeof answer.text !== "string" || typeof answer.status !== "string" || !Array.isArray(answer.sources)) throw new Error();
    const sources = result.querySelector(".measurement-chat-sources");
    const field = (name) => result.querySelector(`[data-result="${name}"]`);
    const ai = answer.source === "ai";
    const badge = field("badge");
    badge.textContent = panel.dataset[ai ? "ai" : "automatic"];
    badge.className = ai ? "badge bg-info text-dark" : "badge bg-secondary";
    field("text").textContent = answer.text;

    const historyLink = field("history-link");
    if (historyLink) {
      historyLink.hidden = !/^\/chat\/history\/#svar-\d+$/.test(answer.history_url);
      if (!historyLink.hidden) historyLink.href = answer.history_url;
    }
    const downloadLink = field("download-link");
    if (downloadLink) {
      downloadLink.hidden = !/^\/chat\/history\/\d+\/answer\.txt$/.test(answer.download_url);
      if (!downloadLink.hidden) downloadLink.href = answer.download_url;
    }
    const copy = field("copy");
    if (copy) {
      copy.hidden = !downloadLink || downloadLink.hidden;
      copy.addEventListener("click", async () => {
        try {
          const asked = result.closest(".measurement-chat-turn").querySelector('[data-result="question"]').textContent;
          await navigator.clipboard.writeText(`${asked}\n\n${answer.text}`);
          showStatus("copied");
        } catch {
          showStatus("copyError", true);
        }
      });
    }
    const login = field("login");
    if (login) {
      login.hidden = !/^\/chat\/login\/[0-9a-f-]{36}\/$/.test(answer.login_url);
      if (!login.hidden) login.href = answer.login_url;
    }

    const period = field("period");
    const scope = answer.scope;
    field("period-line").hidden = !scope?.end;
    if (scope?.end) {
      const end = dates.format(new Date(scope.end));
      period.textContent = scope.start ? `${dates.format(new Date(scope.start))} – ${end}` : `${panel.dataset.until} ${end}`;
    }

    const information = field("information");
    information.hidden = answer.status !== "bathing_information" ||
      answer.information_url !== information.querySelector("a").href;

    field("sources").replaceChildren(...answer.sources.map(renderSource));
    field("count").textContent = numbers.format(answer.sources.length);
    sources.open = false;
    sources.hidden = answer.sources.length === 0;
    result.hidden = false;

    if (answer.status === "login_required") {
      showStatus("loginRequired");
    } else if (answer.status.startsWith("clarify_") || ["invalid_period", "unknown_location", "unsupported"].includes(answer.status)) {
      showStatus("clarify");
    } else if (["no_data", "insufficient_data"].includes(answer.status)) {
      showStatus("unavailable");
    } else {
      showStatus(answer.stale ? "stale" : "complete");
    }
  }

  function scrollToLatest() {
    scrollArea.scrollTop = scrollArea.scrollHeight;
  }

  function createTurn(asked) {
    const turn = template.content.firstElementChild.cloneNode(true);
    turn.querySelector('[data-result="question"]').textContent = asked;
    transcript.append(turn);
    return turn;
  }

  function openConversation() {
    if (panel.open) return;
    panel.showModal();
    launcher.setAttribute("aria-expanded", "true");
    if (transcript.childElementCount) scrollToLatest();
  }

  launcher.addEventListener("click", openConversation);
  closeButton.addEventListener("click", () => panel.close());
  panel.addEventListener("close", () => {
    launcher.setAttribute("aria-expanded", "false");
    launcher.focus({ preventScroll: true });
  });

  for (const button of panel.querySelectorAll("[data-example]")) {
    button.addEventListener("click", () => {
      if (busy) return;
      question.value = button.dataset.example;
      question.focus();
    });
  }

  question.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    if (!busy) form.requestSubmit();
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    const asked = question.value.trim();
    if (!asked) {
      showStatus("empty", true);
      question.focus();
      return;
    }
    busy = true;
    question.readOnly = true;
    submit.setAttribute("aria-disabled", "true");
    const turn = createTurn(asked);
    const result = turn.querySelector(".measurement-chat-result");
    scrollToLatest();
    showStatus("loading");
    try {
      const response = await fetch(form.action, {
        method: "POST",
        mode: "same-origin",
        credentials: "same-origin",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken.value,
        },
        body: JSON.stringify({ question: asked }),
      });
      if (response.status === 401 || response.status === 403) {
        showStatus("accessError", true);
      } else if (response.status === 429) {
        showStatus("rateError", true);
      } else if (!response.ok) {
        showStatus("error", true);
      } else {
        const answer = await response.json();
        const nearEnd = scrollArea.scrollHeight - scrollArea.scrollTop - scrollArea.clientHeight <= 24;
        renderAnswer(result, answer);
        question.value = "";
        if (nearEnd) scrollToLatest();
      }
    } catch {
      result.hidden = true;
      showStatus("error", true);
    } finally {
      if (result.hidden) turn.remove();
      busy = false;
      question.readOnly = false;
      submit.removeAttribute("aria-disabled");
    }
  });
  launcher.hidden = false;
  const openFromHash = () => {
    if (window.location.hash === "#measurement-chat") openConversation();
  };
  window.addEventListener("hashchange", openFromHash);
  if (panel.hasAttribute("data-open-on-load")) openConversation();
  else openFromHash();

  const resumed = panel.querySelector("#resumed-chat-answer");
  if (resumed) {
    const answer = JSON.parse(resumed.textContent);
    const turn = createTurn(answer.question);
    renderAnswer(turn.querySelector(".measurement-chat-result"), answer);
    openConversation();
    scrollToLatest();
  }
})();
