from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import activate, get_language

from monitoring.models import Alert, Notification, Reading


@override_settings(SHOW_SENSOR_DEMO=True)
class InterfaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.reader = get_user_model().objects.create_user("reader")
        cls.other = get_user_model().objects.create_user("other")
        for owner, sensor in ((cls.reader, "own-sensor"), (cls.other, "private-sensor")):
            reading = Reading.objects.create(sensor_id=sensor, timestamp=timezone.now(), value=31, status="ANOMALY")
            alert = Alert.objects.create(reading=reading, sensor_id=sensor, metric="turbidity", timestamp=reading.timestamp, value=31, unit="NTU", threshold=30, status="ANOMALY")
            Notification.objects.create(user=owner, alert=alert)

    def test_new_workspaces_require_login_for_get_and_head(self):
        for route in ("history", "report-list"):
            for method in (self.client.get, self.client.head):
                with self.subTest(route=route, method=method):
                    response = method(reverse(route))
                    self.assertRedirects(response, reverse("login") + "?next=" + reverse(route), fetch_redirect_response=False)

    def test_overview_shows_only_own_messages_and_history_is_separate(self):
        self.client.force_login(self.reader)
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "Min översikt")
        self.assertContains(response, 'class="account-role">Användare')
        self.assertContains(response, "own-sensor")
        self.assertNotContains(response, "private-sensor")
        self.assertContains(response, 'id="summary-total"')
        self.assertContains(response, 'id="overview-location-cards"')
        self.assertContains(response, 'id="history-panel"')
        self.assertContains(response, 'id="history-dashboard-stats"')
        self.assertContains(response, 'id="place-map"')
        self.assertContains(response, "leaflet.js")
        self.assertContains(response, "place-map.js")
        self.assertContains(response, "SIMULERAD DEMODATA")
        self.assertIn("no-store", response["Cache-Control"])

    def test_history_defaults_to_official_stockholm_samples_and_separates_demo(self):
        self.client.force_login(self.reader)
        response = self.client.get(reverse("history"))
        self.assertContains(response, 'id="official-history-panel"')
        self.assertContains(response, 'id="official-history-tab"')
        self.assertContains(response, 'aria-selected="true"')
        self.assertContains(response, reverse("stockholm-bathing-history"))
        self.assertContains(response, "bathing-history.js")
        self.assertContains(response, 'id="demo-history-panel"')
        self.assertContains(response, "SIMULERAD DEMODATA")
        self.assertContains(response, 'id="download-pdf"')
        self.assertContains(response, 'id="official-history-csv"')

    def test_public_html_has_no_user_messages(self):
        response = self.client.get(reverse("dashboard"))
        self.assertNotContains(response, "own-sensor")
        self.assertNotContains(response, "private-sensor")

    def test_header_has_persistent_theme_control_and_matching_auth_actions(self):
        guest = self.client.get(reverse("dashboard"))
        self.assertContains(guest, "theme.js")
        self.assertContains(guest, "data-theme-toggle")
        self.assertContains(guest, 'class="btn btn-primary" href="/accounts/login/"')

        self.client.force_login(self.reader)
        authenticated = self.client.get(reverse("dashboard"))
        self.assertContains(authenticated, "data-theme-toggle")
        self.assertContains(authenticated, 'class="header-auth-form" method="post" action="/accounts/logout/"')
        self.assertContains(authenticated, '<button class="btn btn-primary" type="submit">')

    def test_public_place_map_uses_official_stockholm_endpoint(self):
        self.addCleanup(activate, get_language())
        response = self.client.get(reverse("dashboard"), HTTP_ACCEPT_LANGUAGE="en")
        for value in ('id="place-category"', 'id="place-results"', "Stockholm",
                      "leaflet.js", "place-data.js", "place-map.js", reverse("stockholm-places")):
            self.assertContains(response, value)
        self.assertNotContains(response, "station-map.js")

    def test_dedicated_assistant_keeps_dashboard_route_and_guest_boundary(self):
        self.addCleanup(activate, get_language())
        url = reverse("dashboard") + "?section=assistant"
        guest = self.client.get(url)
        self.assertContains(guest, 'id="measurement-chat"')
        self.assertContains(guest, f'action="{reverse("ai-chat-guest")}" method="post"')
        self.client.force_login(self.reader)
        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="en")
        self.assertContains(response, "<h1>AI assistant</h1>")
        self.assertContains(response, '<dialog id="measurement-chat"')
        self.assertContains(response, "data-open-on-load")
        self.assertContains(response, f'action="{reverse("ai-chat")}" method="post"')
        self.assertNotContains(response, "place-map.js")

    def test_dashboard_shows_chat_and_limits_guest_options(self):
        self.addCleanup(activate, get_language())
        url = reverse("dashboard")
        guest = self.client.get(url)
        self.assertContains(guest, 'id="measurement-chat"')
        self.assertContains(guest, 'id="measurement-chat-launcher"')
        self.assertContains(guest, f'action="{reverse("ai-chat-guest")}" method="post"')
        self.assertContains(guest, "measurement_chat.js")
        self.assertContains(guest, "data-example=", count=1)
        self.assertNotContains(guest, 'data-result="copy"')

        self.client.force_login(self.reader)
        for language, heading in (
            ("sv", "Fråga om mätvärden"),
            ("en", "Ask about measurements"),
            ("de", "Fragen zu Messwerten"),
        ):
            with self.subTest(language=language):
                response = self.client.get(url, HTTP_ACCEPT_LANGUAGE=language)
                self.assertContains(response, '<dialog id="measurement-chat"')
                self.assertContains(response, 'aria-haspopup="dialog" aria-controls="measurement-chat"')
                self.assertNotContains(response, "data-open-on-load")
                self.assertContains(response, heading)
                self.assertContains(response, f'action="{reverse("ai-chat")}" method="post"')
                self.assertContains(response, "measurement_chat.js")
                self.assertContains(response, "data-example=", count=4)

    def test_shared_navigation_has_active_page_and_post_logout(self):
        self.client.force_login(self.reader)
        for route in ("history", "message-list", "report-list", "password_change"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'id="app-navigation"')
                self.assertContains(response, 'aria-current="page"')
                self.assertContains(response, 'method="post" action="/accounts/logout/"')
                self.assertNotContains(response, 'href="/admin/"')

    @override_settings(DEBUG=False)
    def test_missing_page_uses_safe_shared_error_view(self):
        response = self.client.get("/missing-page/")
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "Sidan kunde inte hittas", status_code=404)
        self.assertNotContains(response, "Traceback", status_code=404)

    def test_administration_keeps_native_tools_with_platform_branding(self):
        self.reader.is_staff = True
        self.reader.is_superuser = True
        self.reader.save()
        self.client.force_login(self.reader)
        response = self.client.get(reverse("admin:index"))
        self.assertContains(response, "Badvattenkvalitet · Administration")
        self.assertContains(response, "Till plattformen")
        self.assertContains(response, "administration.css")

    def test_error_templates_do_not_expose_exception_details(self):
        from django.template.loader import render_to_string
        for code in (400, 403, 404, 500):
            with self.subTest(code=code):
                html = render_to_string(f"{code}.html", {"exception": "private-detail"})
                self.assertIn("Till startsidan", html)
                self.assertNotIn("private-detail", html)

    def test_admin_overview_respects_model_permissions(self):
        from django.contrib.auth.models import Permission
        self.reader.is_staff = True
        self.reader.save()
        self.reader.user_permissions.add(Permission.objects.get(codename="view_reading"))
        self.client.force_login(self.reader)
        response = self.client.get(reverse("admin:index"))
        self.assertContains(response, 'class="administration-model"')
        self.assertContains(response, reverse("admin:monitoring_reading_changelist"))
        self.assertNotContains(response, reverse("admin:monitoring_reading_add"))
        self.assertNotContains(response, reverse("admin:auth_user_changelist"))
        self.assertNotContains(response, reverse("admin:auth_group_changelist"))

    def test_admin_login_keeps_csrf_form_and_rejects_nonstaff(self):
        response = self.client.get(reverse("admin:login"))
        self.assertContains(response, 'id="login-form"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, "Logga in som administratör")
        self.client.force_login(self.reader)
        response = self.client.get(reverse("admin:index"))
        self.assertRedirects(response, reverse("admin:login") + "?next=" + reverse("admin:index"), fetch_redirect_response=False)


@override_settings(SHOW_SENSOR_DEMO=False)
class SensorDemoHiddenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.reader = get_user_model().objects.create_user("official-reader")

    def test_dashboard_hides_sensor_demo_for_guests_and_authenticated_users(self):
        for authenticated in (False, True):
            with self.subTest(authenticated=authenticated):
                if authenticated:
                    self.client.force_login(self.reader)
                else:
                    self.client.logout()
                response = self.client.get(reverse("dashboard"))
                self.assertContains(response, 'id="place-results"')
                self.assertContains(response, "place-map.js")
                self.assertNotContains(response, "Chicago")
                self.assertNotContains(response, "SIMULERAD DEMODATA")
                self.assertNotContains(response, 'id="measurement-chat"')
                self.assertNotContains(response, "measurement_chat.js")
                self.assertNotContains(response, "dashboard.js")

    def test_history_is_official_only_when_sensor_demo_is_hidden(self):
        self.client.force_login(self.reader)
        response = self.client.get(reverse("history"))
        self.assertContains(response, 'id="official-history-panel"')
        self.assertContains(response, 'id="official-history-csv"')
        self.assertContains(response, "bathing-history.js")
        self.assertContains(response, 'id="official-history-compare"')
        self.assertContains(response, f'data-favorites-url="{reverse("favorite-places")}"')
        self.assertNotContains(response, 'id="demo-history-panel"')
        self.assertNotContains(response, 'id="demo-history-tab"')
        self.assertNotContains(response, "dashboard.js")
        self.assertNotContains(response, "Chicago")

    def test_assistant_query_falls_back_to_official_overview(self):
        self.client.force_login(self.reader)
        response = self.client.get(reverse("dashboard") + "?section=assistant")
        self.assertContains(response, "Min översikt")
        self.assertContains(response, 'id="place-map"')
        self.assertNotContains(response, 'id="measurement-chat"')
