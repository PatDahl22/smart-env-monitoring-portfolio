from django.urls import path

from . import views
from .ai import views as ai_views
from .message_views import MessageListAPI
from .error_report_views import error_report_pdf
from .favorite_views import FavoritePlaceView

urlpatterns = [
    path("reports/errors.pdf", error_report_pdf, name="error-report-pdf"),
    path("messages/", MessageListAPI.as_view(), name="messages-api"),
    path("ai/summary/", ai_views.AISummaryView.as_view(), name="ai-summary"),
    path("ai/chat/", ai_views.AIChatView.as_view(), name="ai-chat"),
    path("ai/chat/guest/", ai_views.GuestChatView.as_view(), name="ai-chat-guest"),
    path("ai/assessments/", ai_views.AIAssessmentListView.as_view(), name="ai-assessments"),
    path("health/", views.HealthView.as_view(), name="health"),
    path("places/stockholm/", views.StockholmPlaceListView.as_view(), name="stockholm-places"),
    path("places/stockholm/favorites/", FavoritePlaceView.as_view(), name="favorite-places"),
    path("places/stockholm/bathing-history/", views.StockholmBathingHistoryView.as_view(), name="stockholm-bathing-history"),
    path("sensors/", views.SensorListView.as_view(), name="sensors"),
    path("readings/", views.ReadingListCreateView.as_view(), name="readings"),
    path("readings/latest/", views.LatestReadingView.as_view(), name="readings-latest"),
    path("reports/history.pdf", views.history_pdf, name="history-pdf"),
]
