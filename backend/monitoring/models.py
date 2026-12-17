from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Reading(models.Model):
    """Ett tidsstämplat mätvärde från en sensor (tidsserie)."""

    class Quality(models.TextChoices):
        GOOD = "good", "Good"
        SUSPECT = "suspect", "Suspect"
        BAD = "bad", "Bad"

    class Status(models.TextChoices):
        OK = "OK", "OK"
        ANOMALY = "ANOMALY", _("Avvikelse")

    class Metric(models.TextChoices):
        TURBIDITY = "turbidity", _("Turbiditet")
        TEMPERATURE = "temperature", _("Temperatur")

    sensor_id = models.CharField(max_length=100)
    metric = models.CharField(max_length=20, choices=Metric.choices, default=Metric.TURBIDITY)
    timestamp = models.DateTimeField()
    value = models.FloatField()
    unit = models.CharField(max_length=20, default="NTU", blank=True)
    quality = models.CharField(max_length=10, choices=Quality.choices, default=Quality.GOOD)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OK)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]
        constraints = [
            models.UniqueConstraint(fields=["sensor_id", "timestamp"], name="uniq_sensor_timestamp")
        ]
        indexes = [
            models.Index(fields=["timestamp"], name="idx_reading_timestamp"),
            models.Index(fields=["sensor_id", "-timestamp"], name="idx_reading_sensor_ts"),
        ]

    def __str__(self):
        return f"{self.sensor_id} @ {self.timestamp:%Y-%m-%d %H:%M:%S} = {self.value}"


class ReadingAssessment(models.Model):
    """Statistisk bedömning av en mätning (misstänkt sensorfel eller avvikelse mot historiken)."""

    class Kind(models.TextChoices):
        SENSOR_FAULT = "sensor_fault", _("Misstänkt sensorfel")
        DEVIATION = "deviation", _("Statistisk avvikelse")

    class Reason(models.TextChoices):
        FLATLINE = "flatline", _("Fastfruset värde")
        ZERO = "zero", _("Plötsligt nollvärde")
        JUMP = "jump", _("Orimligt hopp")
        OUTLIER = "outlier", _("Avviker från tidigare värden")

    reading = models.OneToOneField(Reading, on_delete=models.CASCADE, related_name="assessment")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    reason = models.CharField(max_length=20, choices=Reason.choices)
    score = models.FloatField(default=0.0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-reading__timestamp", "-pk"]


class AccountInvitation(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    token_digest = models.CharField(max_length=64, blank=True)
    issued_at = models.DateTimeField()
    # Satt först när e-posttjänsten har accepterat utskicket; None betyder att inbjudan inte skickades.
    sent_at = models.DateTimeField(null=True, blank=True)
    registration_email = models.EmailField(null=True, blank=True, unique=True)


class UserLanguagePreference(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="language_preference")
    language = models.CharField(max_length=10, choices=settings.LANGUAGES)


class Alert(models.Model):
    reading = models.OneToOneField(Reading, on_delete=models.PROTECT)
    sensor_id = models.CharField(max_length=100)
    metric = models.CharField(max_length=20, choices=Reading.Metric.choices)
    timestamp = models.DateTimeField()
    value = models.FloatField()
    unit = models.CharField(max_length=20)
    threshold = models.FloatField()
    status = models.CharField(max_length=10, choices=Reading.Status.choices)
    created_at = models.DateTimeField(auto_now_add=True)


class Notification(models.Model):
    class DeliveryStatus(models.TextChoices):
        PENDING = "pending", _("Väntar på e-postförsök")
        SENDING = "sending", _("Påbörjat utskick, utfall ännu inte bekräftat")
        SENT = "sent", _("Accepterat av e-postservern")
        FAILED = "failed", _("E-postförsöket misslyckades")

    alert = models.ForeignKey(Alert, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    delivery_status = models.CharField(max_length=10, choices=DeliveryStatus.choices, default=DeliveryStatus.PENDING)
    delivery_error = models.CharField(max_length=255, blank=True)
    email_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def get_delivery_error_display(self):
        messages = {
            "E-post kunde inte skickas: kontot är inaktivt eller saknar giltig e-postadress. Meddelandet finns kvar i plattformen.": _(
                "E-post kunde inte skickas: kontot är inaktivt eller saknar giltig e-postadress. Meddelandet finns kvar i plattformen."),
            "Mottagaren är inte längre aktiv eller saknar giltig e-postadress.": _(
                "E-post kunde inte skickas: kontot är inaktivt eller saknar giltig e-postadress. Meddelandet finns kvar i plattformen."),
            "E-postförsöket misslyckades. Meddelandet finns kvar i plattformen.": _(
                "E-postförsöket misslyckades. Meddelandet finns kvar i plattformen."),
        }
        return messages.get(self.delivery_error, self.delivery_error)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["alert", "user"], name="uniq_alert_user")]


class ChatExchange(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    question = models.TextField()
    answer = models.JSONField()
    guest_response_id = models.UUIDField(null=True, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class FavoritePlace(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    place_id = models.CharField(max_length=100)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "place_id"], name="uniq_favorite_place_per_user"),
        ]
