(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.bathingHistoryData = api;
})(typeof self !== "undefined" ? self : this, function () {
  function normalize(payload) {
    const places = Array.isArray(payload?.places) ? payload.places.filter(place =>
      place && typeof place.id === "string" && typeof place.name === "string") : [];
    const placeIds = new Set(places.map(place => place.id));
    const samples = Array.isArray(payload?.samples) ? payload.samples.filter(sample =>
      sample && placeIds.has(sample.place_id) && Number.isFinite(Date.parse(sample.measured_at))) : [];
    return { places, samples };
  }

  function filterSamples(samples, placeId, from, to) {
    return samples.filter(sample => sample.place_id === placeId && inRange(sample, from, to));
  }

  function inRange(sample, from, to) {
    const date = sample.measured_at.slice(0, 10);
    return (!from || date >= from) && (!to || date <= to);
  }

  function selectPlace(places, previousId, samples, { from, to, metric }) {
    const previous = places.find(place => place.id === previousId);
    if (previous) return previous;
    const inPeriod = samples.filter(sample => inRange(sample, from, to));
    const matchingMetric = new Set(inPeriod.filter(sample => metricNumber(sample[metric]) !== null)
      .map(sample => sample.place_id));
    const sampledInPeriod = new Set(inPeriod.map(sample => sample.place_id));
    const sampledAnywhere = new Set(samples.map(sample => sample.place_id));
    return places.find(place => matchingMetric.has(place.id))
      || places.find(place => sampledInPeriod.has(place.id))
      || places.find(place => sampledAnywhere.has(place.id))
      || places[0];
  }

  function filterPlaces(places, category, district) {
    return places.filter(place =>
      (!category || place.category === category) &&
      (!district || (district === "unknown" ? !place.district : place.district === district))
    );
  }

  function metricNumber(value) {
    if (typeof value === "number") return Number.isFinite(value) ? value : null;
    if (typeof value !== "string") return null;
    const text = value.trim().replace(",", ".").replace(/^[<>]=?\s*/, "");
    if (!text) return null;
    const parsed = Number(text);
    return Number.isFinite(parsed) ? parsed : null;
  }

  function seriesFor(places, samples, { from, to, metric }) {
    return places.map(place => {
      const rows = filterSamples(samples, place.id, from, to);
      const points = rows.flatMap(sample => {
        const value = metricNumber(sample[metric]);
        if (value === null) return [];
        return [{ x: Date.parse(sample.measured_at), y: value, state: sample.state, rawValue: sample[metric] }];
      });
      return { place, rows, points };
    });
  }

  function sampleRows(series) {
    return series.flatMap(({ place, rows }) => rows.map(sample => ({ place, sample })))
      .sort((first, second) => first.sample.measured_at.localeCompare(second.sample.measured_at));
  }

  function csvCell(value) {
    const text = value === null || value === undefined ? "" : String(value);
    return `"${text.replaceAll('"', '""')}"`;
  }

  function csvFor(series) {
    const rows = [["Badplats", "Provtagningsdatum", "Vattentemperatur (°C)", "E. coli (per 100 ml)",
      "Intestinala enterokocker (per 100 ml)", "Bedömning"]];
    for (const { place, sample } of sampleRows(series)) {
      rows.push([place.name, sample.measured_at.slice(0, 10), sample.water_temperature,
        sample.e_coli, sample.enterococci, sample.assessment]);
    }
    return "\ufeff" + rows.map(row => row.map(csvCell).join(";")).join("\r\n");
  }

  return { normalize, filterPlaces, selectPlace, filterSamples, metricNumber, seriesFor, sampleRows, csvFor };
});
