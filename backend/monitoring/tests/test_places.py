from unittest.mock import Mock, patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from monitoring import places


class StockholmPlaceTests(TestCase):
    def setUp(self):
        cache.clear()

    @staticmethod
    def response(payload):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = payload
        return response

    def test_bathing_places_use_latest_sample_and_official_advice(self):
        profile = {
            "features": [{
                "attributes": {"id": 7, "name": "Testbadet", "HarAvradan": "Ja",
                               "lastFourClass_0_qualClassIdText": "Utmärkt kvalitet"},
                "geometry": {"x": 18.1, "y": 59.3},
            }]
        }
        samples = {"features": [
            {"attributes": {"id": 7, "takenAt": 1000, "waterTemp": 12}},
            {"attributes": {"id": 7, "takenAt": 2000, "waterTemp": 18,
                            "sampleAssessIdText": "Tjänligt", "escherichiaColiCountNum": 5}},
        ]}
        with patch("monitoring.places.requests.get", side_effect=[self.response(profile), self.response(samples)]):
            actual = places.load_bathing_places()

        self.assertEqual(len(actual), 1)
        self.assertEqual(actual[0]["id"], "bath-7")
        self.assertEqual(actual[0]["water_temperature"], 18)
        self.assertEqual(actual[0]["state"], "advisory")
        self.assertEqual(actual[0]["status_label"], "Avrådan från bad")

    def test_missing_sample_assessment_and_whitespace_counts_stay_unknown(self):
        state, label = places._bath_state({}, {"sampleAssessIdText": "Uppgift saknas"})
        self.assertEqual((state, label), ("unknown", "Uppgift saknas"))
        self.assertIsNone(places._clean("  "))

    def test_ice_places_convert_coordinates_without_claiming_safe_ice(self):
        payload = {"features": [{
            "id": 3,
            "geometry": {"coordinates": [154062, 6579595, 0]},
            "properties": {"name": "Kungsträdgårdens isbana", "adress": "Kungsträdgården",
                           "furl": "kungstradgardens-isbana"},
        }]}
        with patch("monitoring.places.requests.get", return_value=self.response(payload)):
            actual = places.load_ice_places()

        latitude, longitude = actual[0]["position"]
        self.assertAlmostEqual(latitude, 59.33146, places=4)
        self.assertAlmostEqual(longitude, 18.07136, places=4)
        self.assertEqual(actual[0]["state"], "unknown")
        self.assertIn("bedöm isen på plats", actual[0]["status_label"])
        self.assertNotIn("säker", actual[0]["status_label"].casefold())

    def test_ice_places_include_current_air_temperature_without_changing_safety_status(self):
        ice_payload = {"features": [{"id": 3, "geometry": {"coordinates": [154062, 6579595, 0]},
                                      "properties": {"name": "Kungsträdgårdens isbana"}}]}
        weather_payload = [{"current": {"time": "2026-12-14T18:30", "temperature_2m": -2.4}}]
        with patch("monitoring.places.requests.get", side_effect=[self.response(ice_payload), self.response(weather_payload)]):
            actual = places.load_ice_places()[0]
        self.assertEqual(actual["air_temperature"], -2.4)
        self.assertEqual(actual["weather_observed_at"], "2026-12-14T18:30")
        self.assertEqual(actual["state"], "unknown")
        self.assertIn("bedöm isen på plats", actual["status_label"])

    def test_bathing_history_keeps_all_samples_and_profile_metadata(self):
        profiles = {"features": [{"attributes": {
            "id": "SE-1", "name": "Testbadet", "lastFourClass_0_qualClassIdText": "God kvalitet",
            "lastFourClass_0_year": 2026,
        }}]}
        samples = {"features": [
            {"attributes": {"id": "SE-1", "takenAt": 1000, "waterTemp": 17,
                            "sampleAssessIdText": "Tjänligt", "escherichiaColiCountNum": 4}},
            {"attributes": {"id": "SE-1", "takenAt": 2000, "waterTemp": 19,
                            "sampleAssessIdText": "Tjänligt med anmärkning", "intestinalEnterococciCountNum": 22}},
        ]}
        with patch("monitoring.places.requests.get", side_effect=[self.response(profiles), self.response(samples)]):
            actual = places.load_bathing_history()
        self.assertEqual(actual["places"][0]["id"], "bath-SE-1")
        self.assertEqual(actual["places"][0]["classification"], "God kvalitet")
        self.assertEqual(len(actual["samples"]), 2)
        self.assertEqual(actual["samples"][1]["state"], "attention")
        self.assertEqual(actual["samples"][1]["water_temperature"], 19)

    def test_stale_source_cache_is_used_when_refresh_fails(self):
        cache.set("stockholm-places:bath:stale:v1", [{"id": "bath-old"}], 60)
        with patch("monitoring.places.load_bathing_places", side_effect=places.PlaceSourceError("offline")):
            result, stale, error = places._source_result("bath", places.load_bathing_places)
        self.assertEqual(result, [{"id": "bath-old"}])
        self.assertTrue(stale)
        self.assertEqual(error, "bath")

    def test_public_api_returns_partial_results_and_503_only_when_empty(self):
        payload = {"fetched_at": "2026-12-14T12:00:00+00:00", "results": [{"id": "ice-1"}],
                   "source_errors": ["bath"], "stale": False}
        with patch("monitoring.views.get_stockholm_places", return_value=payload):
            response = self.client.get(reverse("stockholm-places"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), payload)

        payload["results"] = []
        with patch("monitoring.views.get_stockholm_places", return_value=payload):
            response = self.client.get(reverse("stockholm-places"))
        self.assertEqual(response.status_code, 503)

    def test_bathing_history_api_requires_login_and_validates_dates(self):
        url = reverse("stockholm-bathing-history")
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 403)
        user = self._get_user()
        self.client.force_login(user)
        self.assertEqual(self.client.get(url, {"start": "not-a-date"}).status_code, 400)
        self.assertEqual(self.client.get(url, {"start": "2026-08-02", "end": "2026-08-01"}).status_code, 400)

    def test_bathing_history_api_filters_with_service_arguments(self):
        user = self._get_user()
        self.client.force_login(user)
        payload = {"fetched_at": "2026-12-14T12:00:00+00:00", "places": [{"id": "bath-1"}],
                   "samples": [], "source_errors": [], "stale": False,
                   "source_name": "official", "source_url": "https://example.com"}
        with patch("monitoring.views.get_stockholm_bathing_history", return_value=payload) as service:
            response = self.client.get(reverse("stockholm-bathing-history"), {
                "place_id": "bath-1", "start": "2026-08-01", "end": "2026-08-31",
            })
        self.assertEqual(response.status_code, 200)
        service.assert_called_once()
        self.assertEqual(service.call_args.args[0], "bath-1")
        self.assertEqual(service.call_args.args[1].isoformat(), "2026-08-01")
        self.assertEqual(service.call_args.args[2].isoformat(), "2026-08-31")

    def test_history_catalog_assigns_districts_to_both_types_without_fetching_weather(self):
        bath = {"id": "bath-1", "name": "Badet", "position": [59.3, 18.1]}
        ice = {"id": "ice-1", "name": "Isbanan", "position": [59.4, 18.2]}
        outside = {"id": "ice-2", "name": "Is utanför gränsen", "position": [60, 18.1]}
        boundary = [[18, 59], [19, 59], [19, 59.5], [18, 59.5], [18, 59]]
        samples = [{"place_id": "bath-1", "water_temperature": 18}]
        history = {"places": [bath], "samples": samples, "stale": False, "source_errors": []}
        url = reverse("stockholm-bathing-history")
        self.assertEqual(self.client.get(url, {"catalog": "1"}).status_code, 403)
        self.client.force_login(self._get_user())
        with (
            patch("monitoring.places.get_stockholm_bathing_history", return_value=history),
            patch("monitoring.places.load_ice_catalog", return_value=[ice, outside]),
            patch("monitoring.places.load_stockholm_districts", return_value=[("Testområde", [boundary])]),
            patch("monitoring.places.requests.get") as request,
        ):
            response = self.client.get(url, {"catalog": "1"})
        request.assert_not_called()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["samples"], samples)
        self.assertEqual(
            [(place["category"], place["district"]) for place in response.json()["places"]],
            [("bath", "Testområde"), ("ice", "Testområde"), ("ice", None)],
        )

    @staticmethod
    def _get_user():
        from django.contrib.auth import get_user_model
        return get_user_model().objects.create_user(username=f"history-{get_user_model().objects.count()}")
