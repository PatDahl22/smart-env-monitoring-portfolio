(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.placeData = api;
})(typeof self !== "undefined" ? self : this, function () {
  function validPosition(value) {
    return Array.isArray(value) && value.length === 2 && value.every(Number.isFinite);
  }

  function normalizePlaces(values) {
    if (!Array.isArray(values)) return [];
    return values.filter(place => place && typeof place.id === "string" &&
      typeof place.name === "string" && ["bath", "ice"].includes(place.category) &&
      validPosition(place.position));
  }

  function matchingPlaces(places, query, category, favoriteIds = null) {
    const needle = String(query || "").trim().toLocaleLowerCase();
    return places.filter(place => (!favoriteIds || favoriteIds.has(place.id)) &&
      (category === "all" || place.category === category) &&
      (!needle || place.name.toLocaleLowerCase().includes(needle) ||
        String(place.address || "").toLocaleLowerCase().includes(needle)));
  }

  return { normalizePlaces, matchingPlaces };
});
