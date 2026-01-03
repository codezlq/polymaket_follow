"""
Time utilities for consistent timezone handling.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional, Union

import dateutil.parser


def utc_now() -> datetime:
    """Get current UTC datetime with timezone info."""
    return datetime.now(timezone.utc)


def to_utc(dt: datetime) -> datetime:
    """
    Convert datetime to UTC.
    
    Args:
        dt: Datetime to convert
    
    Returns:
        Datetime in UTC timezone
    """
    if dt.tzinfo is None:
        # Assume UTC if no timezone
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_ts(
    value: Union[str, int, float, datetime, None],
    default: Optional[datetime] = None,
) -> Optional[datetime]:
    """
    Parse various timestamp formats to datetime.
    
    Supports:
    - ISO 8601 strings
    - Unix timestamps (seconds or milliseconds)
    - Datetime objects
    
    Args:
        value: Timestamp value to parse
        default: Default value if parsing fails
    
    Returns:
        Parsed datetime or default
    """
    if value is None:
        return default
    
    if isinstance(value, datetime):
        return to_utc(value)
    
    if isinstance(value, (int, float)):
        # Handle milliseconds vs seconds
        if value > 1e12:  # Likely milliseconds
            value = value / 1000
        return datetime.fromtimestamp(value, tz=timezone.utc)
    
    if isinstance(value, str):
        try:
            # Try ISO 8601
            dt = dateutil.parser.isoparse(value)
            return to_utc(dt)
        except (ValueError, TypeError):
            pass
        
        try:
            # Try Unix timestamp as string
            ts = float(value)
            if ts > 1e12:
                ts = ts / 1000
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        except (ValueError, TypeError):
            pass
    
    return default


def format_ts(dt: Optional[datetime], fmt: str = "iso") -> Optional[str]:
    """
    Format datetime to string.
    
    Args:
        dt: Datetime to format
        fmt: Format type ('iso', 'unix', 'unix_ms', 'human')
    
    Returns:
        Formatted string or None
    """
    if dt is None:
        return None
    
    dt = to_utc(dt)
    
    if fmt == "iso":
        return dt.isoformat()
    elif fmt == "unix":
        return str(int(dt.timestamp()))
    elif fmt == "unix_ms":
        return str(int(dt.timestamp() * 1000))
    elif fmt == "human":
        return dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    else:
        return dt.isoformat()


def time_ago(dt: datetime) -> str:
    """
    Get human-readable time difference from now.
    
    Args:
        dt: Datetime to compare
    
    Returns:
        Human-readable string like "5 minutes ago"
    """
    diff = utc_now() - to_utc(dt)
    
    if diff < timedelta(seconds=60):
        return f"{int(diff.total_seconds())} seconds ago"
    elif diff < timedelta(hours=1):
        return f"{int(diff.total_seconds() / 60)} minutes ago"
    elif diff < timedelta(days=1):
        return f"{int(diff.total_seconds() / 3600)} hours ago"
    else:
        return f"{diff.days} days ago"


def window_start(
    ts: datetime,
    window_seconds: int,
) -> datetime:
    """
    Get the start of a time window containing the given timestamp.
    
    Args:
        ts: Timestamp
        window_seconds: Window size in seconds
    
    Returns:
        Window start timestamp
    """
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    elapsed = (to_utc(ts) - epoch).total_seconds()
    window_num = int(elapsed // window_seconds)
    return epoch + timedelta(seconds=window_num * window_seconds)


def window_end(
    ts: datetime,
    window_seconds: int,
) -> datetime:
    """
    Get the end of a time window containing the given timestamp.
    
    Args:
        ts: Timestamp
        window_seconds: Window size in seconds
    
    Returns:
        Window end timestamp
    """
    return window_start(ts, window_seconds) + timedelta(seconds=window_seconds)


def days_ago(days: int) -> datetime:
    """Get datetime N days ago from now."""
    return utc_now() - timedelta(days=days)


def hours_ago(hours: int) -> datetime:
    """Get datetime N hours ago from now."""
    return utc_now() - timedelta(hours=hours)


def minutes_ago(minutes: int) -> datetime:
    """Get datetime N minutes ago from now."""
    return utc_now() - timedelta(minutes=minutes)
