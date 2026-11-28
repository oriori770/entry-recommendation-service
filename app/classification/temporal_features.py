from datetime import datetime, timezone
from app.models.stats import DayOfWeekEnum
from app.classification.time_buckets import to_local_tz

# In Python: Monday is 0 and Sunday is 6
_WEEKDAY_MAP = {
    6: DayOfWeekEnum.SUNDAY.value,
    0: DayOfWeekEnum.MONDAY.value,
    1: DayOfWeekEnum.TUESDAY.value,
    2: DayOfWeekEnum.WEDNESDAY.value,
    3: DayOfWeekEnum.THURSDAY.value,
    4: DayOfWeekEnum.FRIDAY.value,
    5: DayOfWeekEnum.SATURDAY.value,
}


def _ensure_utc_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_day_of_week(dt: datetime) -> str:
    """
    Returns the standardized day of week string (sunday..saturday) in local time.
    """
    local_dt = to_local_tz(dt)
    return _WEEKDAY_MAP[local_dt.weekday()]


def is_arrival_on_time(
    entry_time: datetime,
    event_start_time: datetime,
    grace_period_minutes: int = 15,
) -> bool:
    """
    Determines if participant arrived on time or early (up to grace_period_minutes after event start).
    Normalizes both datetimes to avoid naive-vs-aware TypeError.
    """
    if (entry_time.tzinfo is None) != (event_start_time.tzinfo is None):
        entry_norm = _ensure_utc_aware(entry_time)
        start_norm = _ensure_utc_aware(event_start_time)
    else:
        entry_norm = entry_time
        start_norm = event_start_time

    delta_seconds = (entry_norm - start_norm).total_seconds()
    return delta_seconds <= (grace_period_minutes * 60)
