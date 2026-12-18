from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..models import User


def user_timezone(user: User) -> tuple[ZoneInfo, str]:
    timezone_name = user.profile.timezone if user.profile else "UTC"
    try:
        return ZoneInfo(timezone_name), timezone_name
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC"), "UTC"


def user_today(user: User) -> date:
    """Return the calendar date where the user is, not where the server is."""
    return datetime.now(user_timezone(user)[0]).date()
