from datetime import datetime
from zoneinfo import ZoneInfo

ZONA = ZoneInfo("America/Bogota")


def ahora() -> datetime:
    """Hora actual de Bogotá, con zona horaria."""
    return datetime.now(ZONA).replace(microsecond=0)
