"""Timezone- and holiday-aware deterministic cut-off calendar math."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from exc_assistant.models.reference import CutoffRule


def is_business_day(day: date, rule: CutoffRule) -> bool:
    return day.weekday() < 5 and day not in rule.holidays


def next_business_day(day: date, rule: CutoffRule) -> date:
    candidate = day
    while not is_business_day(candidate, rule):
        candidate += timedelta(days=1)
    return candidate


def effective_cutoff_dt(value_date: date, rule: CutoffRule) -> datetime:
    """Return timezone-aware cut-off datetime for a value date (shifts weekends/holidays)."""
    tz = ZoneInfo(rule.timezone_name)
    eff_day = next_business_day(value_date, rule)
    return datetime.combine(eff_day, time(rule.cutoff_hour, rule.cutoff_minute), tzinfo=tz)


def is_past_cutoff(
    created_at: datetime,
    value_date: date,
    rule: CutoffRule,
    *,
    inclusive: bool = True,
) -> bool:
    """True when message creation timestamp breaches scheme cut-off."""
    cutoff = effective_cutoff_dt(value_date, rule)
    created_local = created_at.astimezone(cutoff.tzinfo)
    return created_local > cutoff if inclusive else created_local >= cutoff


def hours_to_cutoff(reference_now: datetime, value_date: date, rule: CutoffRule) -> Decimal:
    """Exact rounded hours remaining until effective cut-off (0 if already past)."""
    cutoff = effective_cutoff_dt(value_date, rule)
    diff_seconds = Decimal(str((cutoff - reference_now.astimezone(cutoff.tzinfo)).total_seconds()))
    if diff_seconds <= Decimal("0"):
        return Decimal("0")
    return (diff_seconds / Decimal("3600")).quantize(Decimal("0.01"))
