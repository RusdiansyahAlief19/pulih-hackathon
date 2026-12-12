from datetime import datetime, timezone
from zoneinfo import ZoneInfo

SINGKATAN = {"Asia/Jakarta": "WIB", "Asia/Makassar": "WITA", "Asia/Jayapura": "WIT"}


def as_utc(dt: datetime) -> datetime:
    """SQLite mengembalikan datetime tanpa zona; anggap UTC."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def lokal(dt: datetime | None, zona: str) -> str:
    if dt is None:
        return "-"
    t = as_utc(dt).astimezone(ZoneInfo(zona))
    return f"{t:%d/%m/%Y %H.%M} {SINGKATAN.get(zona, zona)}"


def lokal_pendek(dt: datetime | None, zona: str) -> str:
    if dt is None:
        return "-"
    t = as_utc(dt).astimezone(ZoneInfo(zona))
    return f"{t:%d/%m %H.%M}"
