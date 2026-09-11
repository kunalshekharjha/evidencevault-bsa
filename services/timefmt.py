"""
EvidenceVault BSA — Indian Standard Time formatting.

The documents this application produces are filed in Indian courts, so
they carry Indian Standard Time, not UTC and not the server's local zone.
Checklist rule: certificates use DD/MM/YYYY with a 24-hour IST clock;
logs use ISO 8601 with the +05:30 offset.

WHY A FIXED OFFSET RATHER THAN A NAMED ZONE
───────────────────────────────────────────
IST is UTC+05:30 and has no daylight saving. It has not changed since
1945 and there is no mechanism by which it drifts. A fixed offset is
therefore exactly correct, and it removes a real deployment hazard:
``zoneinfo.ZoneInfo("Asia/Kolkata")`` needs the IANA database, which
Windows does not ship, so a named zone would work on the Linux host and
raise on a developer's machine. Nothing here depends on tzdata.

NAIVE DATETIMES
───────────────
Rows written by earlier versions store naive datetimes that were UTC by
convention. Those are treated as UTC rather than guessed at, so an old
record converts to the same instant it always represented.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

# Indian Standard Time. No DST, no historical drift.
IST = timezone(timedelta(hours=5, minutes=30), name="IST")

IST_LABEL = "IST"
IST_OFFSET = "+05:30"


def to_ist(value: Optional[datetime]) -> Optional[datetime]:
    """
    Convert a datetime to IST.

    A naive datetime is taken to be UTC, which is what every naive value
    in this database means.
    """
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(IST)


def now_ist() -> datetime:
    """The current moment in IST."""
    return datetime.now(IST)


def fmt_date(value: Optional[datetime]) -> str:
    """``DD/MM/YYYY`` in IST — the form used on certificates."""
    value = to_ist(value)
    return value.strftime("%d/%m/%Y") if value else "—"


def fmt_datetime(value: Optional[datetime]) -> str:
    """``DD/MM/YYYY at HH:MM hrs IST`` — 24-hour, for documents."""
    value = to_ist(value)
    if not value:
        return "—"
    return value.strftime("%d/%m/%Y at %H:%M hrs ") + IST_LABEL


def fmt_datetime_seconds(value: Optional[datetime]) -> str:
    """``DD/MM/YYYY HH:MM:SS IST`` — where a second matters."""
    value = to_ist(value)
    if not value:
        return "—"
    return value.strftime("%d/%m/%Y %H:%M:%S ") + IST_LABEL


def fmt_iso(value: Optional[datetime]) -> str:
    """ISO 8601 with the +05:30 offset — the form used in logs."""
    value = to_ist(value)
    return value.isoformat() if value else ""
