"""Render chat answers from facts that the backend has already verified."""
from django.utils import formats
from django.utils.translation import gettext as _

from ..models import Reading, ReadingAssessment

OFFICIAL_BATHING_URL = "https://www.chicagoparkdistrict.com/beach-faqs"

STATUS_TEXT = {
    "login_required": lambda: _("Logga in för att fråga om mätningar över tid eller misstänkta sensorfel."),
    "unsupported": lambda: _("Fråga om senaste mätvärde, historik, avvikelser eller misstänkta sensorfel."),
    "read_only": lambda: _("Chatten kan läsa och förklara mätdata. Ändringar och åtgärder stöds inte."),
    "bathing_information": lambda: _("Plattformen visar simulerade mätningar. Se Chicago Park District för officiell information om badvatten."),
    "clarify_location": lambda: _("Ange en känd mätplats och välj temperatur eller turbiditet."),
    "unknown_location": lambda: _("Den valda mätpunkten och mätstorheten hittades inte."),
    "clarify_period": lambda: _("Ange vilken period frågan gäller, till exempel de senaste sju dagarna."),
    "invalid_period": lambda: _("Ange en giltig period på högst 30 dagar med en sluttid som inte ligger i framtiden."),
    "no_data": lambda: _("Det finns inga mätningar för den valda mätpunkten och perioden."),
    "insufficient_data": lambda: _("Förändringen kräver minst två mätningar med samma enhet."),
}

DISPLAY_EXAMPLES = 3


def _measurement(source):
    return "%(value)s %(unit)s (%(timestamp)s)" % {
        "value": formats.localize(source["value"]),
        "unit": source["unit"],
        "timestamp": source["timestamp"],
    }


def _reason(value):
    try:
        return ReadingAssessment.Reason(value).label
    except ValueError:
        return _("Okänd orsak")


def _render_fact(fact, sources):
    kind = fact["kind"]
    if kind == "latest":
        source = sources[fact["reading_id"]]
        status = {Reading.Status.ANOMALY: _("Avvikelse"), Reading.Status.OK: "OK"}.get(
            source["status"], _("Okänd status"),
        )
        template = _("Den senaste mätningen var %(measurement)s. Den sparade statusen är %(status)s.")
        return template % {"measurement": _measurement(source), "status": status}
    if kind == "history":
        if not fact["comparable"]:
            return STATUS_TEXT["insufficient_data"]()
        first, last = (sources[fact[key]] for key in ("first_id", "last_id"))
        direction = {
            "up": _("högre"),
            "down": _("lägre"),
            "equal": _("lika högt"),
        }[fact["direction"]]
        values = {"first": _measurement(first), "last": _measurement(last),
                  "direction": direction, "count": fact["count"]}
        template = _("Urvalet innehåller %(count)d mätningar. Det sista värdet, %(last)s, var %(direction)s jämfört med det första, %(first)s.")
        return template % values

    label = {
        "exceedance": _("Mätningar med sparat gränsöverskridande"),
        "statistical_deviation": _("Mätningar med statistisk avvikelse"),
        "sensor_fault": _("Mätningar med misstänkt sensorfel"),
    }[kind]
    lines = []
    for reading_id in fact["matching_ids"][:DISPLAY_EXAMPLES]:
        source = sources[reading_id]
        detail = _measurement(source)
        if kind == "exceedance" and source["threshold_at_recording"] is not None:
            detail += " " + _("Sparad gräns: %(limit)s %(unit)s.") % {
                "limit": formats.localize(source["threshold_at_recording"]), "unit": source["unit"],
            }
        if kind != "exceedance":
            detail += " " + _("Registrerad orsak: %(reason)s.") % {
                "reason": _reason(source["assessment"]["reason"]),
            }
        lines.append(detail)
    title = _("%(label)s i urvalet: %(count)d.") % {"label": label, "count": fact["count"]}
    if len(fact["matching_ids"]) > DISPLAY_EXAMPLES:
        title += " " + _("De senaste %(count)d exemplen visas här. Alla träffar i urvalet finns under källor.") % {
            "count": DISPLAY_EXAMPLES,
        }
    return " ".join([title, *lines])


def render_answer(data, explanations=()):
    sources = {source["reading_id"]: source for source in data["sources"]}
    scope = data["scope"]
    metric = Reading.Metric(scope["metric"]).label
    fields = {"sensor": scope["sensor_id"], "metric": metric, "start": scope["start"], "end": scope["end"]}
    if scope["start"]:
        heading = _("%(sensor)s, %(metric)s. Period: %(start)s till %(end)s (UTC).") % fields
    else:
        heading = _("%(sensor)s, %(metric)s. Senaste mätningen fram till %(end)s (UTC).") % fields
    paragraphs = [heading, *(_render_fact(fact, sources) for fact in data["facts"]), *explanations]
    if not sources:
        paragraphs.append(STATUS_TEXT["no_data"]())
    if data["coverage"]["truncated"]:
        paragraphs.append(_("Perioden innehåller fler mätningar. Svaret bygger på de senaste %(count)d i urvalet.") % {
            "count": data["coverage"]["count"],
        })
    if data["stale"]:
        paragraphs.append(_("Den senaste mätningen i urvalet är inaktuell enligt plattformens tidsgräns."))
    return "\n\n".join(paragraphs)
