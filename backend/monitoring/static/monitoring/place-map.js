(() => {
  const section = document.querySelector(".place-map-layout");
  if (!section || !window.placeData) return;

  const labels = section.dataset;
  const query = document.getElementById("place-query");
  const category = document.getElementById("place-category");
  const favoriteFilter = document.getElementById("place-favorites-only");
  const favoriteStatus = document.getElementById("place-favorites-status");
  const csrfToken = section.querySelector("[name=csrfmiddlewaretoken]")?.value;
  const results = document.getElementById("place-results");
  const count = document.getElementById("place-result-count");
  const sourceStatus = document.getElementById("place-source-status");
  const mapFrame = document.getElementById("place-map");
  const tileStatus = document.getElementById("place-tile-status");
  const zoomIn = document.getElementById("place-zoom-in");
  const zoomOut = document.getElementById("place-zoom-out");
  const reset = document.getElementById("place-map-reset");
  const numberFormat = new Intl.NumberFormat(labels.locale, { maximumFractionDigits: 1 });
  const dateFormat = new Intl.DateTimeFormat(labels.locale, { dateStyle: "medium" });
  const dateTimeFormat = new Intl.DateTimeFormat(labels.locale, { dateStyle: "short", timeStyle: "short" });
  const markers = new Map();
  const favoriteButtons = new Map();
  const pendingFavorites = new Set();
  const symbols = { available: "✓", attention: "!", advisory: "!", unknown: "?" };
  let places = [];
  let selected = null;
  let favorites = null;

  function element(tag, className, value) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (value !== undefined && value !== null) node.textContent = value;
    return node;
  }

  function safeLink(url) {
    try {
      const parsed = new URL(url);
      return parsed.protocol === "https:" ? parsed.href : null;
    } catch (_) {
      return null;
    }
  }

  const map = window.L && L.map(mapFrame, {
    zoomControl: false, scrollWheelZoom: false, minZoom: 8, maxZoom: 19, zoomSnap: 0.5,
  }).setView([59.3293, 18.0686], 10);
  if (map) {
    map.attributionControl.setPrefix(false);
    const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      maxZoom: 19,
      referrerPolicy: "strict-origin-when-cross-origin",
    });
    tiles.on("tileerror", () => { tileStatus.hidden = false; });
    tiles.addTo(map);
    zoomIn.addEventListener("click", () => map.zoomIn());
    zoomOut.addEventListener("click", () => map.zoomOut());
    reset.addEventListener("click", fitOverview);
    map.on("zoomend", () => {
      zoomIn.disabled = map.getZoom() >= map.getMaxZoom();
      zoomOut.disabled = map.getZoom() <= map.getMinZoom();
    });
  } else {
    tileStatus.hidden = false;
    zoomIn.disabled = zoomOut.disabled = reset.disabled = true;
  }

  function fitOverview() {
    if (!map) return;
    const visible = matchingPlaces();
    if (visible.length) map.fitBounds(L.latLngBounds(visible.map(place => place.position)), { padding: [28, 28], maxZoom: 13, animate: false });
    else map.setView([59.3293, 18.0686], 10, { animate: false });
  }

  function matchingPlaces() {
    return placeData.matchingPlaces(places, query.value, category.value, favoriteFilter?.checked ? favorites : null);
  }

  function favoriteMessage(message) {
    favoriteStatus.textContent = message;
    favoriteStatus.hidden = !message;
  }

  async function loadFavorites() {
    try {
      const response = await fetch(labels.favoritesUrl, { headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error("Favorites unavailable");
      const payload = await response.json();
      favorites = new Set(payload.place_ids);
      favoriteFilter.disabled = false;
      if (places.length) render();
    } catch (_) {
      favoriteMessage(labels.favoritesLoadError);
    }
  }

  async function toggleFavorite(place) {
    if (!favorites || pendingFavorites.has(place.id)) return;
    const removing = favorites.has(place.id);
    pendingFavorites.add(place.id);
    favoriteButtons.get(place.id)?.setAttribute("aria-disabled", "true");
    favoriteMessage("");
    try {
      const response = await fetch(labels.favoritesUrl, {
        method: removing ? "DELETE" : "PUT",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
        body: JSON.stringify({ place_id: place.id }),
      });
      if (!response.ok) throw new Error("Favorite update failed");
    } catch (_) {
      favoriteMessage(labels.favoritesSaveError);
      favoriteButtons.get(place.id)?.removeAttribute("aria-disabled");
      return;
    } finally {
      pendingFavorites.delete(place.id);
    }
    if (removing) favorites.delete(place.id);
    else favorites.add(place.id);
    const hasFocus = document.activeElement === favoriteButtons.get(place.id);
    render();
    if (hasFocus) {
      const currentButton = favoriteButtons.get(place.id);
      if (currentButton) currentButton.focus({ preventScroll: true });
      else favoriteFilter.focus();
    }
    if (favoriteFilter.checked) fitOverview();
  }

  function favoriteButton(place) {
    const saved = favorites?.has(place.id) || false;
    const button = element("button", "place-favorite-button");
    button.type = "button";
    button.disabled = !favorites;
    button.setAttribute("aria-label", labels.favoriteLabel.replace("%(place)s", () => place.name));
    button.setAttribute("aria-pressed", String(saved));
    if (pendingFavorites.has(place.id)) button.setAttribute("aria-disabled", "true");
    const star = element("span", "", saved ? "★" : "☆");
    star.setAttribute("aria-hidden", "true");
    button.append(star);
    button.addEventListener("click", () => toggleFavorite(place));
    favoriteButtons.set(place.id, button);
    return button;
  }

  function historyLink(place) {
    const node = element("a", "place-card-link", labels.openHistory);
    const url = new URL(labels.historyPage, window.location.href);
    url.searchParams.set("place_id", place.id);
    node.href = url.href;
    return node;
  }

  function metric(label, value) {
    if (value === null || value === undefined || value === "") return null;
    const row = element("span", "place-card-detail");
    row.append(element("span", "", label), element("strong", "", value));
    return row;
  }

  function link(label, url) {
    const href = safeLink(url);
    if (!href) return null;
    const node = element("a", "place-card-link", label);
    node.href = href;
    node.target = "_blank";
    node.rel = "noopener noreferrer";
    return node;
  }

  function primaryMetric(place) {
    const rawValue = place.category === "bath" ? place.water_temperature : place.air_temperature;
    if (!Number.isFinite(rawValue)) return null;
    const primary = element("span", "place-card-primary");
    const value = element("span", "place-card-primary-value");
    value.append(element("strong", "", numberFormat.format(rawValue)), element("small", "", "°C"));
    primary.append(value, element("span", "place-card-primary-label",
      place.category === "bath" ? labels.temperature : labels.airTemperature));
    return primary;
  }

  function placeDetails(place, skipPrimary = false) {
    const details = element("span", "place-card-details");
    if (place.category === "bath") {
      const temperature = Number.isFinite(place.water_temperature) ? numberFormat.format(place.water_temperature) + " °C" : null;
      const measured = place.measured_at ? dateFormat.format(new Date(place.measured_at)) : null;
      const bacteria = [place.e_coli && "E. coli " + place.e_coli, place.enterococci && "Enterokocker " + place.enterococci].filter(Boolean).join(" · ");
      for (const row of [!skipPrimary && metric(labels.temperature, temperature), metric(labels.measured, measured),
        metric(labels.classification, place.classification), metric(labels.bacteria, bacteria)]) if (row) details.append(row);
    } else {
      const address = metric(labels.address, place.address);
      if (address) details.append(address);
      const airTemperature = Number.isFinite(place.air_temperature) ? numberFormat.format(place.air_temperature) + " °C" : null;
      const temperature = !skipPrimary && metric(labels.airTemperature, airTemperature);
      if (temperature) details.append(temperature);
      if (place.weather_observed_at) {
        const weatherTime = metric(labels.weatherTime, dateTimeFormat.format(new Date(place.weather_observed_at)));
        if (weatherTime) details.append(weatherTime);
      }
    }
    return details;
  }

  function popup(place) {
    const content = element("div", "station-popup place-popup");
    content.append(element("strong", "", place.name), element("span", "place-kind", labels[place.category]));
    const status = element("span", "station-card-status", place.status_label);
    status.dataset.state = place.state;
    content.append(status, placeDetails(place));
    return content;
  }

  function select(place, openPopup = true) {
    selected = place.id;
    for (const button of results.querySelectorAll(".place-card-select")) {
      button.setAttribute("aria-pressed", String(button.dataset.placeId === selected));
    }
    for (const [id, marker] of markers) marker.getElement()?.setAttribute("aria-pressed", String(id === selected));
    if (map && openPopup) {
      map.setView(place.position, Math.max(map.getZoom(), 13), { animate: false });
      markers.get(place.id)?.openPopup();
    }
  }

  function renderMarkers(matches) {
    if (!map) return;
    for (const [id, marker] of markers) {
      if (!matches.some(place => place.id === id)) {
        marker.remove();
        markers.delete(id);
      }
    }
    for (const place of matches) {
      let marker = markers.get(place.id);
      if (!marker) {
        marker = L.marker(place.position, {
          icon: L.divIcon({ className: "station-marker place-marker", iconSize: [30, 30], iconAnchor: [15, 15] }),
        }).addTo(map).bindPopup(popup(place));
        marker.on("click", () => select(place, false));
        markers.set(place.id, marker);
      } else marker.setPopupContent(popup(place));
      const node = marker.getElement();
      node.dataset.state = place.state;
      node.dataset.category = place.category;
      node.textContent = place.category === "ice" ? "❄" : symbols[place.state] || "?";
      node.setAttribute("aria-label", place.name + " · " + place.status_label);
      node.setAttribute("aria-pressed", String(place.id === selected));
    }
  }

  function render() {
    const matches = matchingPlaces();
    const total = favoriteFilter?.checked ? places.filter(place => favorites?.has(place.id)).length : places.length;
    count.textContent = matches.length + " / " + total;
    favoriteButtons.clear();
    const cards = matches.map(place => {
      const card = element("article", "station-card place-card");
      if (favoriteFilter) card.classList.add("place-card-with-favorite");
      card.dataset.state = place.state;
      const button = element("button", "place-card-select");
      button.type = "button";
      button.dataset.placeId = place.id;
      button.setAttribute("aria-pressed", String(place.id === selected));
      const name = element("span", "station-card-name");
      name.append(place.name, element("span", "place-kind", labels[place.category]));
      const status = element("span", "station-card-status", place.status_label);
      status.dataset.state = place.state;
      const primary = primaryMetric(place);
      button.append(name, status);
      if (primary) button.append(primary);
      button.append(placeDetails(place, Boolean(primary)));
      button.addEventListener("click", () => select(place));
      const links = element("div", "place-card-links");
      for (const node of [link(labels.source, place.source_url),
        place.category === "ice" && link(labels.weatherSource, place.weather_source_url),
        place.category === "ice" && link(labels.safety, place.safety_url)]) if (node) links.append(node);
      if (place.category === "bath" && favorites?.has(place.id)) links.append(historyLink(place));
      card.append(button);
      if (favoriteFilter) card.append(favoriteButton(place));
      card.append(links);
      return card;
    });
    const emptyMessage = favoriteFilter?.checked && total === 0 ? labels.favoritesEmpty : labels.empty;
    results.replaceChildren(...(cards.length ? cards : [element("p", "", emptyMessage)]));
    renderMarkers(matches);
  }

  function showFetchedTime(value) {
    if (!value) return;
    const time = new Intl.DateTimeFormat(labels.locale, { timeStyle: "short" }).format(new Date(value));
    const message = labels.updated.replace("%(time)s", time);
    sourceStatus.textContent = message;
    const headingStatus = document.getElementById("updated");
    if (headingStatus) headingStatus.textContent = message;
  }

  async function load() {
    try {
      const response = await fetch(labels.apiUrl, { headers: { Accept: "application/json" } });
      const payload = await response.json();
      places = placeData.normalizePlaces(payload.results);
      if (!places.length) throw new Error("No places");
      if (payload.stale) sourceStatus.textContent = labels.stale;
      else if (payload.source_errors?.length) sourceStatus.textContent = labels.partial;
      else showFetchedTime(payload.fetched_at);
      render();
      fitOverview();
    } catch (_) {
      sourceStatus.textContent = labels.error;
      results.replaceChildren(element("p", "", labels.error));
    }
  }

  query.addEventListener("input", render);
  category.addEventListener("change", () => { render(); fitOverview(); });
  favoriteFilter?.addEventListener("change", () => { render(); fitOverview(); });
  if (favoriteFilter) loadFavorites();
  load();
})();
