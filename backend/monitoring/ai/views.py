"""Public latest summary and authenticated historical assessments."""
from datetime import datetime, timezone

from django.utils.translation import get_language, gettext as _
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from ..chat_history import chat_result, remember_guest_answer, store_chat_exchange
from ..models import Reading, ReadingAssessment
from ..serializers import SENSOR_ID_RE
from . import chat, config, summary
from .chat_questions import MAX_QUESTION_LENGTH

MAX_ASSESSMENTS = 50


class ChatQuestionSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=MAX_QUESTION_LENGTH)
    sensor_id = serializers.RegexField(SENSOR_ID_RE, required=False)
    metric = serializers.ChoiceField(choices=Reading.Metric.choices, required=False)
    start = serializers.DateTimeField(default_timezone=timezone.utc, required=False)
    end = serializers.DateTimeField(default_timezone=timezone.utc, required=False)

    def to_internal_value(self, data):
        if isinstance(data, dict):
            if set(data).difference(self.fields):
                raise serializers.ValidationError({"detail": _("Skicka endast frågan och tillåtna mätfilter.")})
            if "question" in data and not isinstance(data["question"], str):
                raise serializers.ValidationError({"question": _("Ange frågan som text.")})
        return super().to_internal_value(data)


@method_decorator(never_cache, name="dispatch")
class AIChatView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        question = ChatQuestionSerializer(data=request.data)
        question.is_valid(raise_exception=True)
        answer = chat.get_chat_answer(**question.validated_data)
        exchange = store_chat_exchange(
            request.user, question.validated_data["question"], answer,
        )
        return Response(chat_result(exchange))


class GuestChatThrottle(AnonRateThrottle):
    scope = "guest_chat"
    rate = "10/min"


@method_decorator((never_cache, csrf_protect), name="dispatch")
class GuestChatView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [GuestChatThrottle]

    def post(self, request):
        question = ChatQuestionSerializer(data=request.data)
        question.is_valid(raise_exception=True)
        answer = chat.get_chat_answer(**question.validated_data, latest_only=True)
        login_url = remember_guest_answer(request.session, question.validated_data["question"], answer)
        return Response({**answer, "login_url": login_url})


@method_decorator(never_cache, name="dispatch")
class AISummaryView(APIView):
    def get(self, request):
        data = summary.get_summary(get_language() or "sv")
        return Response({
            "text": data["text"], "source": data["source"], "model": data["model"],
            "ai_enabled": config.enabled(),
            "generated_at": datetime.fromtimestamp(data["generated_at"], timezone.utc).isoformat(),
        })


@method_decorator(never_cache, name="dispatch")
class AIAssessmentListView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            limit = min(max(int(request.query_params.get("limit", 20)), 1), MAX_ASSESSMENTS)
        except ValueError:
            limit = 20
        rows = ReadingAssessment.objects.select_related("reading")
        if request.query_params.get("sensor_id"):
            rows = rows.filter(reading__sensor_id=request.query_params["sensor_id"])
        results = []
        for item in rows[:limit]:
            reading = item.reading
            results.append({
                "reading_id": reading.pk, "sensor_id": reading.sensor_id, "metric": reading.metric,
                "metric_label": reading.get_metric_display(), "timestamp": reading.timestamp,
                "value": reading.value, "unit": reading.unit, "quality": reading.quality,
                "kind": item.kind, "kind_label": item.get_kind_display(),
                "reason": item.reason, "reason_label": item.get_reason_display(), "score": item.score,
            })
        return Response({"results": results})
