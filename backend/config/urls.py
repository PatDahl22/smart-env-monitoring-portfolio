from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from monitoring import accounts
from monitoring.chat_history import ChatHistoryView, ChatResumeLoginView, download_chat_answer
from monitoring.message_views import MessageListView
from monitoring.error_report_views import error_report
from monitoring.views import DashboardView, HistoryView, ReportListView
from monitoring.language_preferences import set_language

urlpatterns = [
    path("i18n/setlang/", set_language, name="set_language"),
    path("history/", HistoryView.as_view(), name="history"),
    path("chat/history/", ChatHistoryView.as_view(), name="chat-history"),
    path("chat/history/<int:pk>/answer.txt", download_chat_answer, name="chat-download"),
    path("chat/login/<uuid:response_id>/", ChatResumeLoginView.as_view(), name="chat-resume-login"),
    path("reports/", ReportListView.as_view(), name="report-list"),
    path("reports/errors/", error_report, name="error-report"),
    path("messages/", MessageListView.as_view(), name="message-list"),
    path("admin/", admin.site.urls),
    path("accounts/login/", accounts.PlatformLoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/", include(accounts.urlpatterns)),
    path("api/", include("monitoring.urls")),
    path("", DashboardView.as_view(), name="dashboard"),
]
