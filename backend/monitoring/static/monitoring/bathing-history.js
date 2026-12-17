(() => {
  const panel = document.getElementById("official-history-panel");
  if (!panel || !window.bathingHistoryData) return;

  const labels = panel.dataset;
  const $ = id => document.getElementById(id);
  const districtSelect = $("official-history-district");
  const categorySelect = $("official-history-category");
  const placeSelect = $("official-history-place");
  const compareSelect = $("official-history-compare");
  const metricSelect = $("official-history-metric");
  const fromInput = $("official-history-from");
  const toInput = $("official-history-to");
  const dateFormat = new Intl.DateTimeFormat(labels.locale, { dateStyle: "medium" });
  const numberFormat = new Intl.NumberFormat(labels.locale, { maximumFractionDigits: 1 });
  const stateColors = { available: "#17835b", attention: "#9a6500", advisory: "#bd2b25", unknown: "#53657a" };
  const comparisonStyles = [
    { color: "#17835b", pointStyle: "circle", symbol: "●" },
    { color: "#9253b5", pointStyle: "rectRot", symbol: "◆" },
  ];
  let places = [];
  let samples = [];
  let sampledPlaces = new Set();
  let favorites = new Set();
  let visibleSeries = [];
  let chart = null;

  function element(tag, className, value) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (value !== undefined && value !== null) node.textContent = value;
    return node;
  }

  function activePlace() {
    return places.find(place => place.id === placeSelect.value);
  }

  function option(value, text) {
    const node = element("option", "", text);
    node.value = value;
    return node;
  }

  function placeOptions(matches) {
    const makeOption = place => {
      const description = `${place.name} · ${labels[place.category]}`;
      return option(place.id, sampledPlaces.has(place.id) ? description : `${description} · ${labels.noHistory}`);
    };
    const saved = matches.filter(place => favorites.has(place.id));
    if (!saved.length) return matches.map(makeOption);
    const other = matches.filter(place => !favorites.has(place.id));
    const groups = [[labels.favoritesLabel, saved], [labels.otherPlaces, other]];
    return groups.filter(([, entries]) => entries.length).map(([label, entries]) => {
      const group = element("optgroup");
      group.label = label;
      group.append(...entries.map(makeOption));
      return group;
    });
  }

  function updateComparisonOptions() {
    const previous = compareSelect.value;
    const current = activePlace();
    const eligible = current?.category === "bath"
      ? places.filter(place => place.category === "bath" && place.id !== current.id)
      : [];
    const placeholder = eligible.length ? labels.noComparison : labels.compareUnavailable;
    compareSelect.replaceChildren(option("", placeholder), ...placeOptions(eligible));
    compareSelect.disabled = eligible.length === 0;
    if (eligible.some(place => place.id === previous)) compareSelect.value = previous;
  }

  function updatePlaceOptions(preferredId = placeSelect.value) {
    const matches = bathingHistoryData.filterPlaces(places, categorySelect.value, districtSelect.value);
    const selected = bathingHistoryData.selectPlace(matches, preferredId, samples, {
      from: fromInput.value, to: toInput.value, metric: metricSelect.value,
    });
    const options = placeOptions(matches);
    placeSelect.replaceChildren(...(options.length ? options : [option("", labels.noPlaces)]));
    placeSelect.disabled = matches.length === 0;
    if (selected) placeSelect.value = selected.id;
    updateComparisonOptions();
    render();
  }

  function metricLabel(metric = metricSelect.value) {
    return labels[metric === "water_temperature" ? "waterTemperature" : metric === "e_coli" ? "eColi" : "enterococci"];
  }

  function metricUnit(metric = metricSelect.value) {
    return metric === "water_temperature" ? "°C" : "/100 ml";
  }

  function displayValue(value, unit = "") {
    if (value === null || value === undefined || String(value).trim() === "") return labels.noValue;
    const numeric = bathingHistoryData.metricNumber(value);
    const displayed = typeof value === "number" && numeric !== null ? numberFormat.format(numeric) : String(value).trim();
    return `${displayed}${unit ? " " + unit : ""}`;
  }

  function renderTable(rows, showPlace) {
    $("official-history-table-place").hidden = !showPlace;
    const cells = rows.slice().reverse().map(({ place, sample }) => {
      const row = element("tr");
      const status = element("span", "history-assessment", sample.assessment || labels.noValue);
      status.dataset.state = sample.state || "unknown";
      if (showPlace) row.append(element("td", "", place.name));
      for (const value of [dateFormat.format(new Date(sample.measured_at)),
        displayValue(sample.water_temperature, "°C"), displayValue(sample.e_coli),
        displayValue(sample.enterococci)]) row.append(element("td", "", value));
      const statusCell = element("td");
      statusCell.append(status);
      row.append(statusCell);
      return row;
    });
    $("official-history-rows").replaceChildren(...cells);
  }

  function renderChart(series, comparing) {
    const canvas = $("official-history-chart");
    const metric = metricSelect.value;
    if (chart) { chart.destroy(); chart = null; }
    if (!series.some(({ points }) => points.length)) {
      canvas.hidden = true;
      return;
    }
    const datasets = series.map(({ place, points }, index) => {
      if (comparing) {
        const { color, pointStyle } = comparisonStyles[index];
        return {
          label: place.name, data: points, borderColor: color, backgroundColor: `${color}1a`,
          pointStyle, pointRadius: 4, pointBackgroundColor: color, pointBorderColor: color,
          borderWidth: 2, cubicInterpolationMode: "monotone", fill: true,
        };
      }
      const colors = points.map(point => stateColors[point.state] || stateColors.unknown);
      return {
        label: metricLabel(), data: points, borderColor: "#087d9b", backgroundColor: "#087d9b22",
        pointBackgroundColor: colors, pointBorderColor: colors, pointRadius: 4, tension: 0.18, fill: true,
      };
    });
    canvas.hidden = false;
    chart = new Chart(canvas, {
      type: "line",
      data: { datasets },
      options: {
        responsive: true, maintainAspectRatio: false, parsing: false, locale: labels.locale,
        scales: {
          x: { type: "linear", title: { display: true, text: labels.date }, ticks: { callback: value => dateFormat.format(new Date(value)) } },
          y: { title: { display: true, text: `${metricLabel()} (${metricUnit()})` }, beginAtZero: metric !== "water_temperature" },
        },
        plugins: {
          legend: { display: !comparing },
          tooltip: { callbacks: {
            title: items => items.length ? dateFormat.format(new Date(items[0].parsed.x)) : "",
            label: context => `${context.dataset.label}: ${displayValue(context.raw.rawValue, metricUnit())}`,
          } },
        },
      },
    });
  }

  function renderComparisonSummary(series) {
    $("official-history-compare-summary").hidden = !series.length;
    $("official-history-compare-series").replaceChildren(...series.map(({ place, rows, points }, index) => {
      const { color, symbol } = comparisonStyles[index];
      const mark = element("span", "me-2", symbol);
      mark.setAttribute("aria-hidden", "true");
      mark.style.color = color;
      let note = labels.comparePoints.replace("%(count)s", numberFormat.format(points.length));
      if (!rows.length) note = labels.compareNoSamples;
      else if (!points.length) note = labels.noMetric.replace("%(metric)s", metricLabel());
      const row = element("li", "mb-1");
      row.append(mark, element("strong", "", place.name), ` · ${note}`);
      return row;
    }));
  }

  function renderStats(rows) {
    const metric = metricSelect.value;
    const values = rows.map(sample => bathingHistoryData.metricNumber(sample[metric])).filter(value => value !== null);
    const stats = $("official-history-stats");
    stats.hidden = rows.length === 0;
    if (!rows.length) return;
    $("official-stat-count").textContent = String(rows.length);
    const latest = rows.slice().reverse().find(sample => bathingHistoryData.metricNumber(sample[metric]) !== null);
    $("official-stat-latest").textContent = latest ? displayValue(latest[metric], metricUnit()) : "—";
    $("official-stat-min").textContent = values.length ? displayValue(Math.min(...values), metricUnit()) : "—";
    $("official-stat-max").textContent = values.length ? displayValue(Math.max(...values), metricUnit()) : "—";
  }

  function render() {
    const place = activePlace();
    const isBath = place?.category === "bath";
    const isIce = place?.category === "ice";
    const comparison = isBath && places.find(candidate =>
      candidate.id === compareSelect.value && candidate.category === "bath" && candidate.id !== place.id
    );
    const invalidDates = isBath && fromInput.value && toInput.value && fromInput.value > toInput.value;
    visibleSeries = isBath && !invalidDates
      ? bathingHistoryData.seriesFor(comparison ? [place, comparison] : [place], samples, {
        from: fromInput.value, to: toInput.value, metric: metricSelect.value,
      })
      : [];
    const rows = bathingHistoryData.sampleRows(visibleSeries);
    const primary = visibleSeries[0];
    $("official-history-chart-heading").textContent = comparison ? labels.compareHeading : isIce ? labels.iceHeading : labels.bathHeading;
    let selection = place?.name || "";
    if (comparison) selection = metricLabel();
    else if (primary) selection += ` · ${labels.points.replace("%(count)s", primary.rows.length)}`;
    $("official-history-selection").textContent = selection;
    let message = "";
    if (!place) message = labels.noPlaces;
    else if (isIce) message = labels.iceEmpty;
    else if (invalidDates) message = labels.invalidDates;
    else if (!comparison && !primary?.rows.length) message = labels.empty;
    else if (!comparison && !primary.points.length) {
      message = labels.noMetric.replace("%(metric)s", metricLabel());
    }
    $("official-history-message").textContent = message;
    $("official-history-sample-filters").hidden = !isBath;
    $("official-history-bath-note").hidden = !isBath;
    $("official-history-bath-source").hidden = !isBath;
    $("official-history-ice-note").hidden = !isIce;
    $("official-history-details").hidden = rows.length === 0;
    renderComparisonSummary(comparison ? visibleSeries : []);
    renderTable(rows, Boolean(comparison));
    renderChart(visibleSeries, Boolean(comparison));
    renderStats(comparison ? [] : (primary?.rows || []));
    $("official-history-csv").disabled = rows.length === 0;
  }

  function selectTab(name) {
    for (const button of document.querySelectorAll("[data-history-tab]")) {
      const active = button.dataset.historyTab === name;
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", String(active));
    }
    panel.hidden = name !== "official";
    const demoPanel = $("demo-history-panel");
    if (demoPanel) demoPanel.hidden = name !== "demo";
    if (name === "official") chart?.resize();
  }

  async function load() {
    try {
      const response = await fetch(labels.historyUrl, { headers: { Accept: "application/json" } });
      const payload = await response.json();
      if (!response.ok) throw new Error("History unavailable");
      ({ places, samples } = bathingHistoryData.normalize(payload));
      if (!places.length) throw new Error("No places");
      const byName = new Intl.Collator(labels.locale);
      places.sort((first, second) => byName.compare(first.name, second.name));
      const districts = [...new Set(places.map(place => place.district).filter(Boolean))].sort(byName.compare);
      districtSelect.append(...districts.map(district => option(district, district)));
      if (districts.length && places.some(place => !place.district)) {
        districtSelect.append(option("unknown", labels.unknownDistrict));
      }
      districtSelect.disabled = districts.length === 0;
      categorySelect.disabled = false;
      const time = new Intl.DateTimeFormat(labels.locale, { timeStyle: "short" }).format(new Date(payload.fetched_at));
      let updated = labels.updated.replace("%(time)s", time);
      if (payload.stale) updated = labels.stale;
      if (payload.source_errors?.length) updated += ` · ${labels.partial}`;
      $("official-history-updated").textContent = updated;
      sampledPlaces = new Set(samples.map(sample => sample.place_id));
      const requestedPlace = new URLSearchParams(window.location.search).get("place_id");
      updatePlaceOptions(requestedPlace || placeSelect.value);
    } catch (_) {
      $("official-history-message").textContent = labels.error;
      $("official-history-updated").textContent = labels.error;
    }
  }

  async function loadFavorites() {
    try {
      const response = await fetch(labels.favoritesUrl, { headers: { Accept: "application/json" } });
      if (!response.ok) return;
      const payload = await response.json();
      favorites = new Set(payload.place_ids);
      if (places.length && favorites.size) updatePlaceOptions();
    } catch (_) {
      // History is still available when favorites cannot be loaded.
    }
  }

  document.querySelectorAll("[data-history-tab]").forEach(button => button.addEventListener("click", () => selectTab(button.dataset.historyTab)));
  districtSelect.addEventListener("change", () => updatePlaceOptions());
  categorySelect.addEventListener("change", () => updatePlaceOptions());
  placeSelect.addEventListener("change", () => { updateComparisonOptions(); render(); });
  compareSelect.addEventListener("change", render);
  metricSelect.addEventListener("change", render);
  $("official-history-apply").addEventListener("click", render);
  $("official-history-reset").addEventListener("click", () => { fromInput.value = ""; toInput.value = ""; render(); });
  $("official-history-csv").addEventListener("click", () => {
    const place = activePlace();
    if (!place || !visibleSeries.some(({ rows }) => rows.length)) return;
    const blob = new Blob([bathingHistoryData.csvFor(visibleSeries)], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = element("a");
    link.href = url;
    link.download = visibleSeries.length > 1 ? "jamforelse-badvattenprover.csv"
      : `${place.name.toLocaleLowerCase().replace(/[^a-z0-9åäö]+/gi, "-")}-badvattenprover.csv`;
    link.click();
    URL.revokeObjectURL(url);
  });
  load();
  loadFavorites();
})();
