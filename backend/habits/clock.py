"""The one place the application reads the wall clock.

Everything that needs "now" goes through here so tests can freeze time by
patching a single function. Scattering ``timezone.now()`` through the code
makes day-boundary behaviour untestable, and day boundaries are exactly
where a habit tracker gets its bugs.
"""
import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from django.utils import timezone

UTC = ZoneInfo("UTC")


def now():
    """Current instant as an aware UTC datetime."""
    return timezone.now()


def zone(name):
    """Resolve an IANA name to a tzinfo, falling back to UTC.

    Resolution is deliberately forgiving at read time: a zone that was valid
    when it was stored can be dropped by a later tzdata release, and a
    dashboard should not 500 because of it. Writes are strict — see
    ``validate_timezone``.
    """
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


def today_in(tz_name, at=None):
    """The local calendar date in ``tz_name`` at instant ``at`` (default now)."""
    instant = at or now()
    if timezone.is_naive(instant):
        instant = instant.replace(tzinfo=UTC)
    return instant.astimezone(zone(tz_name)).date()


def is_known_timezone(name):
    return name in available_timezones()


def day_bounds(day, tz_name):
    """The UTC half-open interval [start, end) covering local date ``day``.

    Computed from midnight of the *next* day rather than by adding 24 hours,
    so DST-shortened and DST-lengthened days both come out right. Some zones
    skip local midnight entirely on a spring-forward date (e.g. America/Santiago),
    which is why the start is normalised through UTC rather than trusted as-is.
    """
    tz = zone(tz_name)
    start = datetime.datetime.combine(day, datetime.time.min, tzinfo=tz)
    end = datetime.datetime.combine(
        day + datetime.timedelta(days=1), datetime.time.min, tzinfo=tz
    )
    return start.astimezone(UTC), end.astimezone(UTC)
