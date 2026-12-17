"""Interpret measurement questions and accept only explanations backed by evidence."""
import json
import re
from threading import BoundedSemaphore

from django.utils import timezone

from . import client, config
from .chat_data import get_chat_data
from .chat_explanations import explanation_claims, render_explanation
from .chat_questions import interpret_question
from .chat_text import OFFICIAL_BATHING_URL, STATUS_TEXT, render_answer

MAX_CONCURRENT_CHAT_CALLS = 1
_chat_calls = BoundedSemaphore(MAX_CONCURRENT_CHAT_CALLS)

_INTENTS = ("latest", "history", "deviation", "sensor_fault", "unsupported")
# Only known measurement vocabulary is sent. Arbitrary names, identifiers and
# values in the question are not needed to understand what the user is asking.
_QUESTION_WORDS = frozenset("""
    vad hur vilken vilka är var blev varmt kallt temperaturen temperatur temperaturer turbiditet
    turbiditeten grumligt mätning mätningen mätningar mätvärde mätvärdet värdet vatten vattnet
    senaste aktuell aktuella just nu första sista över under gränsen gränsvärdet avvikelse avvikelser
    skillnad skillnaden stor mycket många förändrats ändrats högre lägre jämför varför tid mellan antal
    steg sjönk ökade minskade sensorfel fel flaggades misstänkt gammal gammalt ålder avlästes
    what how when which is was warm cold hot temperature turbidity cloudy water measurement
    measurements reading readings value latest current now first last above below limit threshold
    anomaly deviation change changed difference much many higher lower compare why time elapsed between
    count rose fell flagged suspected sensor fault error old age recorded
    was wie wann welche welcher ist war warm kalt temperatur wassertemperatur trübung messung
    messungen messwert messwerte wert neueste letzte letzten aktuell jetzt erste über unter grenzwert
    abweichung unterschied viel viele höher niedriger vergleich warum zeit zwischen anzahl
    gestiegen gesunken markiert vermutet sensorfehler fehler alt erfasst
""".split())


def _question_words(question):
    plain_words = re.findall(r"[^\W\d_]+", re.sub(r"\S*[@:/]\S*", "", question.casefold()))
    return " ".join(word for word in plain_words if word in _QUESTION_WORDS)


def _ask_model(instructions, context, schema):
    if not config.enabled():
        return None, None, "ai_disabled"
    if not client.available():
        return None, None, "model_unavailable"
    if not _chat_calls.acquire(blocking=False):
        return None, None, "busy"
    try:
        model = config.model()
        result = client.chat_json(instructions, json.dumps(context, ensure_ascii=False), schema, model=model)
        return result, model, None
    except client.AIUnavailable:
        return None, None, "model_unavailable"
    finally:
        _chat_calls.release()


def _infer_kind(words):
    result, model, _ = _ask_model(
        "Classify the intent of the measurement question from its keywords. "
        "latest asks for one recent measurement (e.g. how warm is the water), history asks about past changes, "
        "deviation asks about abnormal readings and sensor_fault about suspected faults. "
        "Choose unsupported if the intent is unclear or unrelated. Return only the intent.",
        {"question_keywords": words},
        {"type": "object", "properties": {"intent": {"type": "string", "enum": list(_INTENTS)}},
         "required": ["intent"], "additionalProperties": False},
    )
    if isinstance(result, dict) and set(result) == {"intent"} and result["intent"] in _INTENTS:
        return result["intent"], model
    return None, None


def _model_explanations(data, claims, words):
    # The model composes an explanation from facts it can link to specific readings.
    # It cannot supply the actual values or insert unverifiable text.
    result, model, reason = _ask_model(
        "Explain the answer to the measurement question using the given evidence. "
        "Select the claim references that help answer these question keywords. "
        "For a change, explain the difference and elapsed time. For a threshold question, "
        "cite the relevant excess above the recorded limit. For a latest reading, include its age. "
        "Do not repeat a reference. Return only the claim references.",
        {"question_keywords": words, "scope": data["scope"], "claims": claims},
        {"type": "object", "properties": {"claims": {
            "type": "array", "minItems": 1, "maxItems": len(claims),
            "items": {"type": "string", "enum": list(claims)},
        }}, "required": ["claims"], "additionalProperties": False},
    )
    if reason:
        return [], None, reason
    refs = result.get("claims") if isinstance(result, dict) and set(result) == {"claims"} else None
    if (not isinstance(refs, list) or not refs or len(refs) > len(claims)
            or any(not isinstance(ref, str) or ref not in claims for ref in refs)
            or len(set(refs)) != len(refs)):
        return [], None, "invalid_model_answer"
    return [render_explanation(ref, claims[ref]) for ref in refs], model, None


def get_chat_answer(question, sensor_id=None, metric=None, start=None, end=None, *, latest_only=False):
    now = timezone.now()
    words = _question_words(question)
    interpretation_model = None

    def infer_kind():
        nonlocal interpretation_model
        kind, interpretation_model = _infer_kind(words)
        return kind

    status, query = interpret_question(
        question, sensor_id, metric, start, end, now,
        infer_kind=infer_kind if words and config.enabled() else None,
    )
    if latest_only and (
        (query is not None and (query.kind != "latest" or query.start is not None or query.end is not None))
        or status == "clarify_period" or start is not None or end is not None
    ):
        status, query = "login_required", None
    if query is None:
        return {
            "status": status, "text": STATUS_TEXT[status](), "source": "fallback",
            "model": None, "fallback_reason": None, "scope": None, "coverage": None,
            "stale": False, "facts": [], "sources": [],
            "information_url": OFFICIAL_BATHING_URL if status == "bathing_information" else None,
        }

    data = get_chat_data(query, now, include_assessments=not latest_only)
    model = None
    fallback_reason = None
    explanations = []
    if not data["facts"]:
        status = "no_data"
    elif query.kind == "history" and not data["facts"][0]["comparable"]:
        status = "insufficient_data"
    else:
        claims = explanation_claims(data, now)
        if claims:
            explanations, model, fallback_reason = _model_explanations(data, claims, words)
        elif not config.enabled():
            fallback_reason = "ai_disabled"
        if not fallback_reason:
            model = model or interpretation_model

    return {
        **data, "status": status, "model": model, "fallback_reason": fallback_reason,
        "source": "ai" if model else "fallback", "information_url": None,
        "text": render_answer(data, explanations),
    }
