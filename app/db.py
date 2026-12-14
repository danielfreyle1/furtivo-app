"""Conexión a SQLite (modo WAL) y sesiones."""
from collections.abc import Iterator

from sqlalchemy import event
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, create_engine

from app.config import DATABASE_URL


def crear_motor(url: str = DATABASE_URL):
    extra = {"poolclass": StaticPool} if url == "sqlite://" else {}  # base en memoria (pruebas)
    motor = create_engine(url, connect_args={"check_same_thread": False}, **extra)

    if url.startswith("sqlite"):
        @event.listens_for(motor, "connect")
        def _pragmas(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            # WAL: varios lectores y un escritor a la vez (caja, cocina, admin)
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    return motor


motor = crear_motor()


def obtener_sesion() -> Iterator[Session]:
    with Session(motor) as sesion:
        yield sesion
