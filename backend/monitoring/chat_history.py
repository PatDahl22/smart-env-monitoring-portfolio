from time import time
from urllib.parse import urlencode
from uuid import uuid4

from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from django.views.generic import ListView

from .accounts import PlatformLoginView
from .models import ChatExchange

GUEST_ANSWERS_SESSION = "guest_chat_answers"
RESUMED_CHAT_SESSION = "resumed_chat_exchange"
GUEST_ANSWER_LIFETIME = 30 * 60
MAX_PENDING_GUEST_ANSWERS = 4


def remember_guest_answer(session, question, answer):
    now = time()
    pending = {
        key: item for key, item in session.get(GUEST_ANSWERS_SESSION, {}).items()
        if now - item["created_at"] < GUEST_ANSWER_LIFETIME
    }
    key = str(uuid4())
    pending[key] = {"question": question, "answer": answer, "created_at": now}
    session[GUEST_ANSWERS_SESSION] = dict(list(pending.items())[-MAX_PENDING_GUEST_ANSWERS:])
    return reverse("chat-resume-login", args=[key])


def store_chat_exchange(user, question, answer, *, guest_response_id=None):
    if answer.get("sources"):
        scope = answer["scope"]
        filters = {"sensor_id": scope["sensor_id"]}
        if scope["start"] and scope["end"]:
            filters.update(start=scope["start"], end=scope["end"])
        answer = {**answer, "history_url": f"{reverse('history')}?{urlencode(filters)}"}
    values = {"user": user, "question": question, "answer": answer}
    if guest_response_id is None:
        return ChatExchange.objects.create(**values)
    exchange, _ = ChatExchange.objects.get_or_create(guest_response_id=guest_response_id, defaults=values)
    return exchange if exchange.user_id == user.pk else None


def chat_result(exchange):
    return {
        **exchange.answer,
        "question": exchange.question,
        "history_url": f"{reverse('chat-history')}#svar-{exchange.pk}",
        "download_url": reverse("chat-download", args=[exchange.pk]),
    }


class ChatResumeLoginView(PlatformLoginView):
    def form_valid(self, form):
        key = str(self.kwargs["response_id"])
        pending = self.request.session.get(GUEST_ANSWERS_SESSION, {})
        guest_answer = pending.get(key)
        response = super().form_valid(form)
        if guest_answer is None:
            return response
        self.request.session[GUEST_ANSWERS_SESSION] = {
            token: item for token, item in self.request.session.get(GUEST_ANSWERS_SESSION, {}).items()
            if token != key
        }
        if time() - guest_answer["created_at"] >= GUEST_ANSWER_LIFETIME:
            return response
        exchange = store_chat_exchange(
            form.get_user(), guest_answer["question"], guest_answer["answer"], guest_response_id=key,
        )
        if exchange is None:
            return response
        self.request.session[RESUMED_CHAT_SESSION] = exchange.pk
        return redirect(f"{reverse('dashboard')}#measurement-chat")


@method_decorator(never_cache, name="dispatch")
class ChatHistoryView(LoginRequiredMixin, ListView):
    template_name = "monitoring/chat_history.html"
    context_object_name = "exchanges"
    paginate_by = 20

    def get_queryset(self):
        return ChatExchange.objects.filter(user=self.request.user)


@never_cache
@login_required
@require_safe
def download_chat_answer(request, pk):
    exchange = get_object_or_404(ChatExchange, pk=pk, user=request.user)
    response = HttpResponse(
        f"{exchange.question}\n\n{exchange.answer['text']}\n",
        content_type="text/plain; charset=utf-8",
    )
    response["Content-Disposition"] = 'attachment; filename="chattsvar.txt"'
    return response
