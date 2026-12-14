"""Crea o actualiza las tablas de la base local aplicando las migraciones (Alembic)."""
from alembic import command
from alembic.config import Config

from app.config import DATABASE_URL, RAIZ


def crear_base() -> None:
    cfg = Config(str(RAIZ / "alembic.ini"))
    cfg.set_main_option("script_location", str(RAIZ / "alembic"))
    cfg.set_main_option("sqlalchemy.url", DATABASE_URL)
    command.upgrade(cfg, "head")


if __name__ == "__main__":
    crear_base()
    print("Base de datos al día.")
