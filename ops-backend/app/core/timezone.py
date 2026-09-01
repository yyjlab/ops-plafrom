from datetime import datetime
from zoneinfo import ZoneInfo


BEIJING_TZ = ZoneInfo("Asia/Shanghai")


def beijing_now() -> datetime:
    """Return a naive datetime in Beijing time for MySQL DATETIME columns."""
    return datetime.now(BEIJING_TZ).replace(tzinfo=None)


def format_datetime(value: datetime | None) -> str:
    if not value:
        return ""
    return value.strftime("%Y-%m-%d %H:%M:%S")
