from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from monitoring.models import FavoritePlace


class FavoritePlaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.reader = users.create_user("favorite-reader")
        cls.other = users.create_user("other-favorite-reader")

    def setUp(self):
        self.url = reverse("favorite-places")

    def write(self, method, place_id, client=None, **headers):
        client = client or self.client
        return getattr(client, method)(
            self.url, {"place_id": place_id}, content_type="application/json", **headers,
        )

    def test_guest_has_no_favorites_controls_or_api_access(self):
        response = self.client.get(reverse("dashboard"))
        self.assertNotContains(response, 'id="place-favorites-only"')
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.write("put", "bath-1").status_code, 403)

    def test_changes_are_idempotent_and_private_to_each_account(self):
        self.client.force_login(self.reader)
        for place_id in ("bath-SE-1", "ice-2", "bath-SE-1"):
            self.assertEqual(self.write("put", place_id).status_code, 204)
        self.client.logout()
        self.client.force_login(self.reader)
        response = self.client.get(self.url)
        self.assertEqual(response.json(), {"place_ids": ["bath-SE-1", "ice-2"]})
        self.assertIn("no-store", response.headers["Cache-Control"])

        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url).json(), {"place_ids": []})
        self.assertEqual(self.write("delete", "bath-SE-1").status_code, 204)
        self.assertTrue(FavoritePlace.objects.filter(user=self.reader, place_id="bath-SE-1").exists())

        self.client.force_login(self.reader)
        for _ in range(2):
            self.assertEqual(self.write("delete", "bath-SE-1").status_code, 204)
        self.assertEqual(self.client.get(self.url).json(), {"place_ids": ["ice-2"]})
        self.assertEqual(self.write("put", "unknown-3").status_code, 400)

    def test_signed_in_dashboard_provides_controls_and_writes_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.reader)
        response = client.get(reverse("dashboard"))
        self.assertContains(response, 'id="place-favorites-only"')
        self.assertContains(response, f'data-favorites-url="{self.url}"')
        self.assertEqual(self.write("put", "ice-2", client).status_code, 403)
        headers = {"HTTP_X_CSRFTOKEN": client.cookies["csrftoken"].value}
        self.assertEqual(self.write("put", "ice-2", client, **headers).status_code, 204)
        self.assertEqual(self.write("delete", "ice-2", client).status_code, 403)
        self.assertEqual(self.write("delete", "ice-2", client, **headers).status_code, 204)
