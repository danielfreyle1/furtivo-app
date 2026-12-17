from datetime import datetime
from zoneinfo import ZoneInfo

ZONA = ZoneInfo("America/Bogota")


def ahora() -> datetime:
    """Hora actual de Bogotá, con zona horaria."""
    return datetime.now(ZONA).replace(microsecond=0)


def local(momento: datetime | None) -> datetime | None:
    """La base guarda en UTC; para mostrar se pasa a hora de Bogotá."""
    if momento is None:
        return None
    if momento.tzinfo is None:
        from datetime import timezone
        momento = momento.replace(tzinfo=timezone.utc)
    return momento.astimezone(ZONA)
