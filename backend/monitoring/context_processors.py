"""Small, presentation-only feature flags available to every template."""

from django.conf import settings


def feature_flags(request):
    del request
    return {"show_sensor_demo": settings.SHOW_SENSOR_DEMO}
