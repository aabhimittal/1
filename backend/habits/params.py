"""Query-string parsing that answers 400 instead of 500.

``int(request.query_params["days"])`` is a crash waiting for its first crawler.
These helpers coerce and bound every value, and phrase the failure in terms the
caller can act on.
"""
import datetime

from rest_framework.exceptions import ValidationError


def int_param(params, name, default, minimum, maximum):
    """Read a bounded integer, rejecting junk rather than letting it through."""
    raw = params.get(name)
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValidationError({name: f"Expected a whole number, got {raw!r}."})
    if not minimum <= value <= maximum:
        raise ValidationError(
            {name: f"Must be between {minimum} and {maximum}, got {value}."}
        )
    return value


def date_param(params, name, default=None):
    raw = params.get(name)
    if raw in (None, ""):
        return default
    try:
        return datetime.date.fromisoformat(raw)
    except (TypeError, ValueError):
        raise ValidationError({name: f"Expected a YYYY-MM-DD date, got {raw!r}."})


def bool_param(params, name, default=False):
    raw = params.get(name)
    if raw in (None, ""):
        return default
    return raw.lower() in ("1", "true", "yes", "on")
