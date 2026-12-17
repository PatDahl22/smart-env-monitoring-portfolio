const assert = require("node:assert/strict");
const { test } = require("node:test");
const { normalizePlaces, matchingPlaces } = require("../static/monitoring/place-data.js");

const bath = { id: "bath-1", category: "bath", name: "Fredhällsbadet", position: [59.33, 18.0] };
const ice = { id: "ice-1", category: "ice", name: "Kungsträdgårdens isbana", address: "Jussi Björlings allé", position: [59.33, 18.07] };

test("accepts only named Stockholm places with valid coordinates and categories", () => {
  assert.deepEqual(normalizePlaces([bath, ice, { ...bath, position: [NaN, 18] }, { ...bath, category: "sensor" }]), [bath, ice]);
  assert.deepEqual(normalizePlaces(null), []);
});

test("combines category and case-insensitive place or address search", () => {
  const places = [bath, ice];
  assert.deepEqual(matchingPlaces(places, "FREDHÄLL", "bath"), [bath]);
  assert.deepEqual(matchingPlaces(places, "björlings", "ice"), [ice]);
  assert.deepEqual(matchingPlaces(places, "bad", "ice"), []);
  assert.deepEqual(matchingPlaces(places, "", "all"), places);
});

test("combines favorites with type and text filters and treats an empty set as no matches", () => {
  const places = [bath, ice];
  const favorites = new Set([ice.id]);
  assert.deepEqual(matchingPlaces(places, "björlings", "all", favorites), [ice]);
  assert.deepEqual(matchingPlaces(places, "björlings", "bath", favorites), []);
  assert.deepEqual(matchingPlaces(places, "", "all", new Set()), []);
});
