"""Build chat evidence using bounded, read-only queries."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone as dt_timezone

from django.conf import settings

from ..models import Reading, ReadingAssessment
from ..serializers import SENSOR_ID_RE
from ..services import query_history

MAX_CHAT_DAYS = 30
MAX_CHAT_READINGS = 200
MAX_SENSOR_PAIRS = 500


@dataclass(frozen=True)
class ChatQuery:
    kind: str
    sensor_id: str
    metric: str
    start: datetime | None = None
    end: datetime | None = None


def sensor_pairs(sensor_id=None):
    readings = Reading.objects.filter(metric__in=Reading.Metric.values)
    if sensor_id:
        readings = readings.filter(sensor_id=sensor_id)
    pairs = list(readings.order_by("sensor_id", "metric")
                 .values_list("sensor_id", "metric").distinct()[:MAX_SENSOR_PAIRS + 1])
    return [(sensor, metric) for sensor, metric in pairs if SENSOR_ID_RE.fullmatch(sensor)]


def utc_text(value):
    return value.astimezone(dt_timezone.utc).isoformat() if value is not None else None


def _source(reading, include_assessments):
    assessment = getattr(reading, "assessment", None) if include_assessments else None
    alert = getattr(reading, "alert", None)
    return {
        "reading_id": reading.pk,
        "sensor_id": reading.sensor_id,
        "metric": reading.metric,
        "timestamp": utc_text(reading.timestamp),
        "value": reading.value,
        "unit": reading.unit,
        "status": reading.status,
        "threshold_at_recording": alert.threshold if alert else None,
        "assessment": {"kind": assessment.kind, "reason": assessment.reason} if assessment else None,
    }


def _fact(kind, reading_ids, **details):
    return {"id": kind, "kind": kind, "reading_ids": reading_ids, **details}


def _history_fact(sources, reading_ids):
    units = {source["unit"] for source in sources}
    if len(sources) < 2 or len(units) != 1 or "" in units:
        return _fact("history", reading_ids, count=len(sources), comparable=False)
    first, last = sources[0], sources[-1]
    direction = "up" if last["value"] > first["value"] else "down" if last["value"] < first["value"] else "equal"
    return _fact(
        "history", reading_ids, count=len(sources), comparable=True,
        first_id=first["reading_id"], last_id=last["reading_id"], direction=direction,
        elapsed_seconds=(datetime.fromisoformat(last["timestamp"]) -
                         datetime.fromisoformat(first["timestamp"])).total_seconds(),
    )


def _finding_facts(kind, sources, reading_ids):
    kinds = ("exceedance", "statistical_deviation") if kind == "deviation" else ("sensor_fault",)
    matches = {finding: [] for finding in kinds}
    for source in reversed(sources):
        reading_id = source["reading_id"]
        if "exceedance" in matches and source["status"] == Reading.Status.ANOMALY:
            matches["exceedance"].append(reading_id)
        assessment = source["assessment"]
        if not assessment:
            continue
        finding = {ReadingAssessment.Kind.DEVIATION: "statistical_deviation",
                   ReadingAssessment.Kind.SENSOR_FAULT: "sensor_fault"}.get(assessment["kind"])
        if finding in matches:
            matches[finding].append(reading_id)
    return [_fact(finding, reading_ids, count=len(ids), matching_ids=ids) for finding, ids in matches.items()]


def get_chat_data(query: ChatQuery, now: datetime, *, include_assessments=True):
    """Return facts, their exact source readings and the coverage of the query."""
    historical = query.start is not None and query.kind != "latest"
    limit = MAX_CHAT_READINGS if historical else 1
    end = query.end if query.end is not None else now
    rows = query_history(query.sensor_id, query.start, end, limit + int(historical), descending=True,
                         metric=query.metric, include_assessments=include_assessments)
    truncated = len(rows) > limit
    sources = [_source(reading, include_assessments) for reading in reversed(rows[:limit])]
    reading_ids = [source["reading_id"] for source in sources]
    latest = rows[0] if rows else None
    stale = latest is not None and now - latest.timestamp > timedelta(
        seconds=max(1, settings.READING_STALE_SECONDS))
    evidence = {
        "scope": {"sensor_id": query.sensor_id, "metric": query.metric,
                  "start": utc_text(query.start), "end": utc_text(end), "timezone": "UTC"},
        "coverage": {"count": len(sources), "truncated": truncated,
                     "first": sources[0]["timestamp"] if sources else None,
                     "last": sources[-1]["timestamp"] if sources else None},
        "stale": stale,
        "facts": [],
        "sources": sources,
    }
    if not sources:
        return evidence
    if query.kind == "latest":
        evidence["facts"] = [_fact("latest", reading_ids, reading_id=reading_ids[-1])]
    elif query.kind == "history":
        evidence["facts"] = [_history_fact(sources, reading_ids)]
    else:
        evidence["facts"] = _finding_facts(query.kind, sources, reading_ids)
    return evidence
