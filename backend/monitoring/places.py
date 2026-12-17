"""Official Stockholm places used by the public map.

The upstream services belong to Stockholms stad. Bathing-water samples are
originally published by Havs- och vattenmyndigheten. Natural and artificial
ice locations deliberately never receive a "safe" status: ice conditions
must always be assessed on site.
"""

import logging
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import requests
from django.core.cache import cache
from django.utils import timezone as django_timezone


LOGGER = logging.getLogger(__name__)

BATH_PROFILE_URL = (
    "https://services-eu1.arcgis.com/81H0sgjoIWj6WxIM/ArcGIS/rest/services/"
    "Badplatser_och_badvatten/FeatureServer/0/query"
)
BATH_SAMPLE_URL = (
    "https://services-eu1.arcgis.com/81H0sgjoIWj6WxIM/ArcGIS/rest/services/"
    "Badplatser_och_badvatten/FeatureServer/4/query"
)
ICE_URL = "https://motionera.stockholm/api/serviceunitsapi/smap"
DISTRICT_URL = (
    "https://services.arcgis.com/hrh7HJqpzvUrwY6X/ArcGIS/rest/services/"
    "Stockholms_stadsdelsomr%C3%A5den/FeatureServer/0/query"
)
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"

BATH_SOURCE_URL = "https://parker.stockholm/hitta-badplats/"
ICE_SOURCE_URL = "https://motionera.stockholm/hitta-skridskois/"
ICE_SAFETY_URL = "https://motionera.stockholm/skridskoakning/saker--pa--is/"
WEATHER_SOURCE_URL = "https://open-meteo.com/en/docs"

FRESH_CACHE_SECONDS = 15 * 60
STALE_CACHE_SECONDS = 24 * 60 * 60


class PlaceSourceError(RuntimeError):
    pass


def _request_json(url, params):
    try:
        response = requests.get(url, params=params, timeout=8)
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise PlaceSourceError(str(exc)) from exc
    if isinstance(payload, dict) and payload.get("error"):
        raise PlaceSourceError(str(payload["error"]))
    return payload


def _clean(value):
    if value in (None, ""):
        return None
    return str(value).strip() or None


def _float(value):
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _bathing_position(feature):
    attributes = feature.get("attributes") or {}
    geometry = feature.get("geometry") or {}
    latitude = _float(attributes.get("samplingPointPosition_latitude"))
    longitude = _float(attributes.get("samplingPointPosition_longitude"))
    latitude = latitude if latitude is not None else _float(geometry.get("y"))
    longitude = longitude if longitude is not None else _float(geometry.get("x"))
    if latitude is not None and longitude is not None:
        return [latitude, longitude]
    return None


def _iso_from_milliseconds(value):
    try:
        return datetime.fromtimestamp(float(value) / 1000, tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _bath_state(profile, sample):
    discouraged = (_clean(profile.get("HarAvradan")) or "").casefold()
    assessment = (_clean(sample.get("sampleAssessIdText")) or "").casefold()
    if discouraged in {"ja", "yes", "true", "1"} or "otjän" in assessment:
        return "advisory", "Avrådan från bad"
    if "anm" in assessment:
        return "attention", "Tjänligt med anmärkning"
    if "saknas" in assessment or "uppgift" in assessment:
        return "unknown", _clean(sample.get("sampleAssessIdText"))
    if assessment:
        return "available", _clean(sample.get("sampleAssessIdText"))
    return "unknown", "Aktuellt provresultat saknas"


def _latest_samples(features):
    latest = {}
    for feature in features:
        attributes = feature.get("attributes") or {}
        sample_id = _clean(attributes.get("id"))
        if sample_id is None:
            continue
        current = latest.get(sample_id)
        if current is None or (attributes.get("takenAt") or 0) > (current.get("takenAt") or 0):
            latest[sample_id] = attributes
    return latest


def load_bathing_places():
    query = {"where": "1=1", "outFields": "*", "returnGeometry": "true", "outSR": 4326, "f": "json"}
    profiles = _request_json(BATH_PROFILE_URL, query).get("features", [])
    sample_query = {"where": "1=1", "outFields": "*", "returnGeometry": "false", "f": "json"}
    samples = _latest_samples(_request_json(BATH_SAMPLE_URL, sample_query).get("features", []))

    results = []
    for feature in profiles:
        attributes = feature.get("attributes") or {}
        place_id = _clean(attributes.get("id"))
        position = _bathing_position(feature)
        if not place_id or position is None:
            continue
        sample = samples.get(place_id, {})
        state, status_label = _bath_state(attributes, sample)
        results.append(
            {
                "id": f"bath-{place_id}",
                "category": "bath",
                "name": _clean(attributes.get("name")) or "Badplats",
                "position": position,
                "state": state,
                "status_label": status_label,
                "description": _clean(attributes.get("summary")) or _clean(attributes.get("description")),
                "classification": _clean(attributes.get("lastFourClass_0_qualClassIdText")),
                "classification_year": attributes.get("lastFourClass_0_year"),
                "measured_at": _iso_from_milliseconds(sample.get("takenAt")),
                "water_temperature": _float(sample.get("waterTemp")),
                "e_coli": _clean(sample.get("escherichiaColiCountNum")) or _clean(sample.get("results_escherichiaColiCount")),
                "enterococci": _clean(sample.get("intestinalEnterococciCountNum")) or _clean(sample.get("results_intestinalEnterococciCo")),
                "source_name": "Stockholms stad / Havs- och vattenmyndigheten",
                "source_url": BATH_SOURCE_URL,
            }
        )
    return sorted(results, key=lambda place: place["name"].casefold())


def load_bathing_history():
    query = {"where": "1=1", "outFields": "*", "returnGeometry": "true", "outSR": 4326, "f": "json"}
    profile_features = _request_json(BATH_PROFILE_URL, query).get("features", [])
    sample_query = {"where": "1=1", "outFields": "*", "returnGeometry": "false", "f": "json"}
    sample_features = _request_json(BATH_SAMPLE_URL, sample_query).get("features", [])

    profiles = {}
    history_places = []
    for feature in profile_features:
        attributes = feature.get("attributes") or {}
        place_id = _clean(attributes.get("id"))
        if not place_id:
            continue
        profiles[place_id] = attributes
        history_places.append({
            "id": f"bath-{place_id}",
            "name": _clean(attributes.get("name")) or "Badplats",
            "position": _bathing_position(feature),
            "classification": _clean(attributes.get("lastFourClass_0_qualClassIdText")),
            "classification_year": attributes.get("lastFourClass_0_year"),
            "source_url": BATH_SOURCE_URL,
        })

    samples = []
    for feature in sample_features:
        attributes = feature.get("attributes") or {}
        raw_place_id = _clean(attributes.get("id"))
        measured_at = _iso_from_milliseconds(attributes.get("takenAt"))
        if raw_place_id not in profiles or not measured_at:
            continue
        state, status_label = _bath_state(profiles[raw_place_id], attributes)
        samples.append({
            "place_id": f"bath-{raw_place_id}",
            "measured_at": measured_at,
            "water_temperature": _float(attributes.get("waterTemp")),
            "e_coli": _clean(attributes.get("escherichiaColiCountNum")) or _clean(attributes.get("results_escherichiaColiCount")),
            "enterococci": _clean(attributes.get("intestinalEnterococciCountNum")) or _clean(attributes.get("results_intestinalEnterococciCo")),
            "assessment": _clean(attributes.get("sampleAssessIdText")) or "Uppgift saknas",
            "state": state,
            "status_label": status_label,
        })

    return {
        "places": sorted(history_places, key=lambda place: place["name"].casefold()),
        "samples": sorted(samples, key=lambda sample: sample["measured_at"]),
    }


def sweref_99_18_00_to_wgs84(easting, northing):
    """Convert EPSG:3011 (SWEREF 99 18 00) to WGS84.

    Formula adapted from Lantmäteriet's published Gauss-Krüger equations.
    """
    axis = 6378137.0
    flattening = 1.0 / 298.257222101
    central_meridian = math.radians(18.0)
    false_easting = 150000.0

    e2 = flattening * (2.0 - flattening)
    n = flattening / (2.0 - flattening)
    a_roof = axis / (1.0 + n) * (1.0 + n**2 / 4.0 + n**4 / 64.0)
    delta1 = n / 2.0 - 2.0 * n**2 / 3.0 + 37.0 * n**3 / 96.0 - n**4 / 360.0 - 81.0 * n**5 / 512.0
    delta2 = n**2 / 48.0 + n**3 / 15.0 - 437.0 * n**4 / 1440.0 + 46.0 * n**5 / 105.0
    delta3 = 17.0 * n**3 / 480.0 - 37.0 * n**4 / 840.0 - 209.0 * n**5 / 4480.0
    delta4 = 4397.0 * n**4 / 161280.0 - 11.0 * n**5 / 504.0

    a_star = e2 + e2**2 + e2**3 + e2**4
    b_star = -(7.0 * e2**2 + 17.0 * e2**3 + 30.0 * e2**4) / 6.0
    c_star = (224.0 * e2**3 + 889.0 * e2**4) / 120.0
    d_star = -(4279.0 * e2**4) / 1260.0

    xi = float(northing) / a_roof
    eta = (float(easting) - false_easting) / a_roof
    xi_prim = xi
    eta_prim = eta
    for order, delta in ((1, delta1), (2, delta2), (3, delta3), (4, delta4)):
        xi_prim -= delta * math.sin(2.0 * order * xi) * math.cosh(2.0 * order * eta)
        eta_prim -= delta * math.cos(2.0 * order * xi) * math.sinh(2.0 * order * eta)

    phi_star = math.asin(math.sin(xi_prim) / math.cosh(eta_prim))
    delta_longitude = math.atan(math.sinh(eta_prim) / math.cos(phi_star))
    latitude = phi_star + math.sin(phi_star) * math.cos(phi_star) * (
        a_star
        + b_star * math.sin(phi_star) ** 2
        + c_star * math.sin(phi_star) ** 4
        + d_star * math.sin(phi_star) ** 6
    )
    return math.degrees(latitude), math.degrees(central_meridian + delta_longitude)


def load_ice_catalog():
    payload = _request_json(
        ICE_URL,
        {"page[limit]": 5000, "page[offset]": 0, "sort": "Name", "filter[servicetype.id]": 130},
    )
    features = payload.get("features", []) if isinstance(payload, dict) else []
    results = []
    for feature in features:
        properties = feature.get("properties") or {}
        coordinates = (feature.get("geometry") or {}).get("coordinates") or []
        if len(coordinates) < 2:
            continue
        try:
            latitude, longitude = sweref_99_18_00_to_wgs84(coordinates[0], coordinates[1])
        except (TypeError, ValueError, OverflowError):
            continue
        place_id = _clean(feature.get("id") or properties.get("fid"))
        if not place_id:
            continue
        slug = _clean(properties.get("furl"))
        source_url = f"{ICE_SOURCE_URL}skridskois/{slug}/" if slug else ICE_SOURCE_URL
        results.append(
            {
                "id": f"ice-{place_id}",
                "category": "ice",
                "name": _clean(properties.get("name")) or "Skridskois",
                "position": [latitude, longitude],
                "state": "unknown",
                "status_label": "Aktuell isstatus saknas – bedöm isen på plats",
                "address": _clean(properties.get("adress")),
                "ice_type": _clean(properties.get("typ")),
                "source_name": "Stockholms stad",
                "source_url": source_url,
                "safety_url": ICE_SAFETY_URL,
            }
        )
    return sorted(results, key=lambda place: place["name"].casefold())


def load_ice_places():
    results = load_ice_catalog()
    if not results:
        return results
    try:
        weather = _request_json(WEATHER_URL, {
            "latitude": ",".join(str(place["position"][0]) for place in results),
            "longitude": ",".join(str(place["position"][1]) for place in results),
            "current": "temperature_2m",
            "timezone": "Europe/Stockholm",
            "forecast_days": 1,
        })
        weather_items = weather if isinstance(weather, list) else [weather]
        for place, item in zip(results, weather_items):
            current = item.get("current") or {}
            place["air_temperature"] = _float(current.get("temperature_2m"))
            place["weather_observed_at"] = _clean(current.get("time"))
            place["weather_source_name"] = "Open-Meteo"
            place["weather_source_url"] = WEATHER_SOURCE_URL
    except PlaceSourceError as exc:
        LOGGER.warning("Could not load current air temperatures for ice places: %s", exc)
        for place in results:
            place["air_temperature"] = None
            place["weather_observed_at"] = None
    return results


def _source_result(source, loader):
    fresh_key = f"stockholm-places:{source}:fresh:v1"
    stale_key = f"stockholm-places:{source}:stale:v1"
    cached = cache.get(fresh_key)
    if cached is not None:
        return cached, False, None
    try:
        places = loader()
        cache.set(fresh_key, places, FRESH_CACHE_SECONDS)
        cache.set(stale_key, places, STALE_CACHE_SECONDS)
        return places, False, None
    except PlaceSourceError as exc:
        LOGGER.warning("Could not load Stockholm %s places: %s", source, exc)
        stale = cache.get(stale_key)
        if stale is not None:
            return stale, True, source
        return [], False, source


def get_stockholm_places():
    bathing, bathing_stale, bathing_error = _source_result("bath", load_bathing_places)
    ice, ice_stale, ice_error = _source_result("ice", load_ice_places)
    errors = [source for source in (bathing_error, ice_error) if source]
    return {
        "fetched_at": django_timezone.now().isoformat(),
        "results": bathing + ice,
        "source_errors": errors,
        "stale": bathing_stale or ice_stale,
    }


def get_stockholm_bathing_history(place_id=None, start=None, end=None):
    history, stale, error = _source_result("bath-history", load_bathing_history)
    if not history:
        history = {"places": [], "samples": []}
    samples = history.get("samples", [])
    if place_id:
        samples = [sample for sample in samples if sample["place_id"] == place_id]
    if start:
        samples = [sample for sample in samples if sample["measured_at"][:10] >= start.isoformat()]
    if end:
        samples = [sample for sample in samples if sample["measured_at"][:10] <= end.isoformat()]
    return {
        "fetched_at": django_timezone.now().isoformat(),
        "places": history.get("places", []),
        "samples": samples,
        "source_errors": [error] if error else [],
        "stale": stale,
        "source_name": "Stockholms stad / Havs- och vattenmyndigheten",
        "source_url": BATH_SOURCE_URL,
    }


def load_stockholm_districts():
    payload = _request_json(DISTRICT_URL, {
        "where": "1=1", "outFields": "Namn", "outSR": 4326,
        "returnZ": "false", "returnM": "false", "f": "json",
    })
    districts = []
    for feature in payload.get("features", []):
        name = _clean((feature.get("attributes") or {}).get("Namn"))
        rings = (feature.get("geometry") or {}).get("rings")
        if name and rings:
            districts.append((name, rings))
    if not districts:
        raise PlaceSourceError("Missing district boundaries")
    return districts


def _ring_contains(ring, longitude, latitude):
    inside = False
    previous_x, previous_y = ring[-1]
    for x, y in ring:
        if (y > latitude) != (previous_y > latitude):
            crossing_x = x + (previous_x - x) * (latitude - y) / (previous_y - y)
            if longitude < crossing_x:
                inside = not inside
        previous_x, previous_y = x, y
    return inside


def _place_district(position, districts):
    if position is None:
        return None
    latitude, longitude = position
    for name, rings in districts:
        # An odd number of containing rings puts the point inside, excluding holes.
        if sum(_ring_contains(ring, longitude, latitude) for ring in rings if len(ring) >= 3) % 2:
            return name
    return None


def get_stockholm_place_history(place_id=None, start=None, end=None):
    with ThreadPoolExecutor(max_workers=2) as pool:
        ice_task = pool.submit(_source_result, "ice-catalog", load_ice_catalog)
        districts_task = pool.submit(_source_result, "districts", load_stockholm_districts)
        history = get_stockholm_bathing_history(place_id, start, end)
        ice, ice_stale, ice_error = ice_task.result()
        districts, districts_stale, districts_error = districts_task.result()

    catalog = []
    for category, entries in (("bath", history["places"]), ("ice", ice)):
        for place in entries:
            catalog.append({
                "id": place["id"],
                "name": place["name"],
                "category": category,
                "district": _place_district(place.get("position"), districts),
            })
    return {
        **history,
        "places": catalog,
        "source_errors": history["source_errors"] + [error for error in (ice_error, districts_error) if error],
        "stale": history["stale"] or ice_stale or districts_stale,
    }
