"""
Date/Time Parsing Utilities

Translates text-based timestamps from the frontend into Python datetime objects.
Cleans up different formats (ISO 8601, timezone markers, milliseconds) so the backend can work with them.
"""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DEFAULT_SCHEDULE_TIMEZONE = "Europe/Berlin"


def get_schedule_timezone(timezone_name=None):
    try:
        return ZoneInfo(timezone_name or DEFAULT_SCHEDULE_TIMEZONE)
    except ZoneInfoNotFoundError:
        raise ValueError("Unknown timezone") from None


def resolve_local_datetime(value, timezone_name=None, ambiguous="reject",
                           nonexistent="reject"):
    if isinstance(value, str):
        normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
        try:
            parsed = datetime.fromisoformat(normalized)
        except (TypeError, ValueError):
            raise ValueError(f"Invalid datetime format: {value}") from None
    else:
        parsed = value
    if parsed is None:
        return None
    if not isinstance(parsed, datetime):
        raise ValueError("A datetime is required")
    tz = get_schedule_timezone(timezone_name)
    if parsed.tzinfo is not None:
        try:
            return parsed.astimezone(tz)
        except OverflowError:
            raise ValueError("Timestamp is outside the supported range") from None
    local = parsed
    if ambiguous not in ("earlier", "later", "reject"):
        raise ValueError("ambiguous must be 'earlier', 'later', or 'reject'")
    if nonexistent not in ("reject",):
        raise ValueError("unsupported nonexistent resolution mode")

    candidates = []
    for fold in (0, 1):
        aware = local.replace(tzinfo=tz, fold=fold)
        try:
            utc = aware.astimezone(timezone.utc)
            round_trip = utc.astimezone(tz)
        except OverflowError:
            raise ValueError("Timestamp is outside the supported range") from None
        if round_trip.replace(tzinfo=None) == local:
            candidates.append(aware)

    if not candidates:
        raise ValueError(
            f"Nonexistent local time: {local.isoformat()} in {tz.key}"
        )

    unique = []
    seen = set()
    for candidate in candidates:
        instant = candidate.astimezone(timezone.utc)
        if instant not in seen:
            seen.add(instant)
            unique.append(candidate)

    if len(unique) == 1:
        return unique[0]
    if ambiguous == "earlier":
        return min(unique, key=lambda candidate: candidate.astimezone(timezone.utc))
    if ambiguous == "later":
        return max(unique, key=lambda candidate: candidate.astimezone(timezone.utc))
    if ambiguous == "reject":
        raise ValueError(
            f"Ambiguous local time: {local.isoformat()} in {tz.key}"
        )
    raise ValueError("ambiguous must be 'earlier', 'later', or 'reject'")


def allocation_endpoint(value):
    """Resolve an endpoint that can round-trip through local wall-time storage."""
    aware = resolve_local_datetime(value)
    if aware is None:
        raise ValueError("Allocation timestamps are required")
    wall = aware.replace(tzinfo=None)
    resolve_local_datetime(wall)
    return aware, wall


def local_datetime_to_utc(value, timezone_name=None):
    aware = resolve_local_datetime(value, timezone_name)
    if aware is None:
        raise ValueError("A timestamp is required")
    return aware.astimezone(timezone.utc)


def utc_datetime_to_local(value, timezone_name=None):
    if isinstance(value, str):
        normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
        try:
            parsed = datetime.fromisoformat(normalized)
        except (TypeError, ValueError):
            raise ValueError(f"Invalid datetime format: {value}") from None
    else:
        parsed = value
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(get_schedule_timezone(timezone_name))


def elapsed_minutes(start, end):
    return int((local_datetime_to_utc(end) - local_datetime_to_utc(start)).total_seconds() / 60)


def schedule_now(timezone_name=None, preserve_instant=False):
    now = datetime.now(timezone.utc).astimezone(
        get_schedule_timezone(timezone_name)
    )
    return now if preserve_instant else now.replace(tzinfo=None)


def parse_datetime(date_string):
    """
    Parse ISO 8601 timestamps as local wall time for scheduling.

    Offset-aware inputs are converted to the configured schedule timezone
    (Europe/Berlin) before the timezone is removed, matching the database's
    local-time storage format. Naive timestamps remain naive wall time.
    
    Args:
        date_string: Timestamp text (ISO format: YYYY-MM-DDTHH:MM:SS)
        
    Returns:
        Python datetime object or None if empty/invalid
    """
    if date_string is None or date_string == "":
        return None
    if not isinstance(date_string, str):
        raise ValueError("A timestamp must be text")

    try:
        normalized = date_string[:-1] + "+00:00" if date_string.endswith("Z") else date_string
        parsed = datetime.fromisoformat(normalized)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid datetime format: {date_string}") from None
    if parsed.tzinfo is not None:
        return resolve_local_datetime(parsed).replace(tzinfo=None)
    return parsed


def parse_time_string(time_string):
    """
    Converts time-only strings (e.g., '09:00', '18:30') into Python time objects.
    Used for work hours, sleep times, and preferred time windows.
    
    Args:
        time_string: Time text in 24-hour format 'HH:MM'
        
    Returns:
        Python time object (no date attached)
    """
    try:
        return datetime.strptime(time_string, "%H:%M").time()
    except (TypeError, ValueError):
        raise ValueError(f"Invalid time format: {time_string}")


def round_to_interval(dt, minutes):
    """
    Snaps event times to clean intervals (prevents messy times like 14:07, rounds to 14:10).
    Creates neater schedules by rounding to user's preferred interval (5, 10, 15, or 30 minutes).
    
    Example: If interval=15, then 14:07 → 14:15, 14:15 → 14:15, 14:22 → 14:30
    
    Args:
        dt: datetime object to round
        minutes: rounding interval (5, 10, 15, or 30 minutes)
        
    Returns:
        Rounded datetime object (always rounds UP to next interval)
    """
    minute = dt.minute
    remainder = minute % minutes
    
    if remainder == 0:
        return dt  # Already aligned to interval
    
    # Round UP to next interval boundary
    return dt.replace(minute=0, second=0, microsecond=0) + timedelta(minutes=(minute // minutes + 1) * minutes)


def parse_preferred_time(preferred_time):
    """
    Parses preferred time window strings (e.g., '09:00 - 17:00' or '22:00 - 02:00').
    Detects overnight windows where end time is before start time (like '22:00 - 02:00' crosses midnight).
    
    Args:
        preferred_time: Time range text like '09:00 - 17:00' or None
        
    Returns:
        Tuple (start_time, end_time, is_overnight_bool)
        Example: ('09:00', '17:00', False) or ('22:00', '02:00', True)
    """
    if not preferred_time:
        return None, None, False  # No preferred time specified (for fixed events)
    
    try:
        # Split at hyphen: '09:00 - 17:00' → ['09:00', '17:00']
        start_time, end_time = preferred_time.split("-")
        
        # Remove extra spaces and convert to time objects
        start = datetime.strptime(start_time.strip(), "%H:%M").time()
        end = datetime.strptime(end_time.strip(), "%H:%M").time()
        
        # Detect overnight windows: if end ≤ start, it crosses midnight (22:00 - 02:00)
        is_overnight = end <= start
        
        return start, end, is_overnight
    except (ValueError, AttributeError):
        raise ValueError(f"Invalid preferred time format: {preferred_time}")
