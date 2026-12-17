const assert = require("node:assert/strict");
const { test } = require("node:test");
const { normalize, filterPlaces, selectPlace, filterSamples, metricNumber, seriesFor, csvFor } = require("../static/monitoring/bathing-history-data.js");

const place = { id: "bath-1", name: "Testbadet" };
const samples = [
  { place_id: "bath-1", measured_at: "2026-06-01T00:00:00Z", water_temperature: 18, e_coli: "<10", assessment: "Tjänligt" },
  { place_id: "bath-1", measured_at: "2026-07-01T00:00:00Z", water_temperature: 21, e_coli: "40", assessment: "Tjänligt" },
  { place_id: "bath-2", measured_at: "2026-07-01T00:00:00Z", water_temperature: 19 },
];

test("normalizes official history and rejects unknown places or invalid dates", () => {
  const actual = normalize({ places: [place], samples: [...samples, { ...samples[0], measured_at: "invalid" }] });
  assert.deepEqual(actual.places, [place]);
  assert.deepEqual(actual.samples, samples.slice(0, 2));
});

test("filters by place and inclusive dates", () => {
  assert.deepEqual(filterSamples(samples, "bath-1", "2026-06-15", "2026-07-01"), [samples[1]]);
  assert.deepEqual(filterSamples(samples, "bath-1", "", ""), samples.slice(0, 2));
});

test("combines type and district and keeps unclassified places in the full list", () => {
  const bath = { ...place, category: "bath", district: "Bromma" };
  const ice = { id: "ice-1", category: "ice", district: "Bromma" };
  const unknown = { id: "ice-2", category: "ice", district: null };
  const catalog = [bath, ice, unknown];
  assert.deepEqual(filterPlaces(catalog, "", ""), catalog);
  assert.deepEqual(filterPlaces(catalog, "", "Bromma"), [bath, ice]);
  assert.deepEqual(filterPlaces(catalog, "ice", "Bromma"), [ice]);
  assert.deepEqual(filterPlaces(catalog, "ice", "unknown"), [unknown]);
  assert.deepEqual(filterPlaces(catalog, "bath", "Farsta"), []);
});

test("after a filter change, keeps a matching selection or prefers a place with data", () => {
  const ice = { id: "ice-1", category: "ice" };
  const recent = { id: "bath-2", category: "bath" };
  const older = { ...place, category: "bath" };
  const catalog = [ice, older, recent];
  const dateRange = { from: "2026-07-01", to: "2026-07-01", metric: "water_temperature" };
  const rows = [
    { place_id: older.id, measured_at: "2026-06-01", water_temperature: 19 },
    { place_id: older.id, measured_at: "2026-07-01", water_temperature: null, e_coli: "10" },
    { place_id: recent.id, measured_at: "2026-07-01", water_temperature: 0 },
  ];
  assert.equal(selectPlace(catalog, "other-district", rows, dateRange), recent);
  assert.equal(selectPlace(catalog, ice.id, rows, dateRange), ice);
  assert.equal(selectPlace([ice, older], "", rows, dateRange), older);
  assert.equal(selectPlace([ice], older.id, rows, dateRange), ice);
  assert.equal(selectPlace([], older.id, rows, dateRange), undefined);
});

test("parses qualified bacteria values without inventing missing numbers", () => {
  assert.equal(metricNumber("<10"), 10);
  assert.equal(metricNumber(" 12,5 "), 12.5);
  assert.equal(metricNumber(" "), null);
  assert.equal(metricNumber("<"), null);
  assert.equal(metricNumber(null), null);
});

test("creates a semicolon CSV with UTF-8 BOM and escaped place names", () => {
  const csv = csvFor([{ place: { ...place, name: 'Badet "Viken"' }, rows: samples.slice(0, 1) }]);
  assert.ok(csv.startsWith("\ufeff"));
  assert.match(csv, /"Badet ""Viken"""/);
  assert.match(csv, /2026-06-01/);
  assert.match(csv, /"<10"/);
});

test("compares the same inclusive period without adding points for missing measurements", () => {
  const second = { id: "bath-2", name: "Andra badet" };
  const selected = seriesFor([place, second], samples, { from: "2026-07-01", to: "2026-07-01", metric: "e_coli" });
  assert.equal(selected[0].rows.length, 1);
  assert.equal(selected[0].points[0].y, 40);
  assert.equal(selected[1].rows.length, 1);
  assert.deepEqual(selected[1].points, []);
  const csv = csvFor(selected);
  assert.match(csv, /"Testbadet";"2026-07-01";"21";"40"/);
  assert.match(csv, /"Andra badet";"2026-07-01";"19";""/);
  assert.doesNotMatch(csv, /2026-06-01/);
});

test("keeps the original dates for samples collected on different days", () => {
  const second = { id: "bath-2", name: "Andra badet" };
  const selected = seriesFor([place, second], [samples[0], samples[2]], { from: "", to: "", metric: "water_temperature" });
  assert.deepEqual(selected.map(series => series.points.map(point => point.x)), [
    [Date.parse("2026-06-01")], [Date.parse("2026-07-01")],
  ]);
});
