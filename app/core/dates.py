from datetime import date, datetime, timedelta, timezone

TZ_AR = timezone(timedelta(hours=-3))


def hoy_ar() -> date:
    """Devuelve la fecha local actual de Argentina (UTC-3, sin DST)."""
    return datetime.now(TZ_AR).date()
