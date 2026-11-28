from datetime import datetime
from zoneinfo import ZoneInfo
from app.config import settings
from app.models.stats import TimeBucketEnum


def to_local_tz(dt: datetime) -> datetime:
    """
    Converts timezone-aware datetimes (e.g. UTC from MongoDB) to the configured local timezone.
    Naive datetimes are treated as already being in local time (preserving unit test semantics).
    """
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(ZoneInfo(settings.TIMEZONE))


def get_time_bucket(dt: datetime) -> str:
    """
    Classifies a datetime timestamp into one of 4 standardized diurnal time buckets
    using local time (Asia/Jerusalem by default).
    - morning_06_12:   [06:00, 12:00)
    - afternoon_12_17: [12:00, 17:00)
    - evening_17_21:   [17:00, 21:00)
    - night_21_06:     [21:00, 06:00)
    """
    local_dt = to_local_tz(dt)
    hour = local_dt.hour
    if 6 <= hour < 12:
        return TimeBucketEnum.MORNING.value
    elif 12 <= hour < 17:
        return TimeBucketEnum.AFTERNOON.value
    elif 17 <= hour < 21:
        return TimeBucketEnum.EVENING.value
    else:
        return TimeBucketEnum.NIGHT.value
