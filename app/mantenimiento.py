"""Respaldos de la base SQLite y registro de errores."""
from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.config import CARPETA_DATOS, DATABASE_URL

CARPETA_RESPALDOS = CARPETA_DATOS / "respaldos"
ARCHIVO_REGISTRO = CARPETA_DATOS / "registro.log"
MAX_RESPALDOS = 30


def ruta_base(url: str = DATABASE_URL) -> Path:
    if not url.startswith("sqlite:///"):
        raise ValueError("Los respaldos solo funcionan con SQLite en archivo")
    return Path(url.removeprefix("sqlite:///"))


def respaldar(url: str = DATABASE_URL, carpeta: Path = CARPETA_RESPALDOS) -> Path:
    """Copia consistente de la base, aunque la app esté en uso (API de respaldo de SQLite)."""
    carpeta.mkdir(parents=True, exist_ok=True)
    base = f"furtivo_{datetime.now():%Y%m%d_%H%M%S}"
    destino, n = carpeta / f"{base}.db", 1
    while destino.exists():  # dos respaldos en el mismo segundo
        destino, n = carpeta / f"{base}_{n}.db", n + 1
    origen, copia = sqlite3.connect(ruta_base(url)), sqlite3.connect(destino)
    try:
        origen.backup(copia)
    finally:
        copia.close()
        origen.close()
    for viejo in listar_respaldos(carpeta)[MAX_RESPALDOS:]:
        viejo.unlink()
    return destino


def listar_respaldos(carpeta: Path = CARPETA_RESPALDOS) -> list[Path]:
    if not carpeta.exists():
        return []
    return sorted(carpeta.glob("furtivo_*.db"), reverse=True)


def restaurar(respaldo: Path, url: str = DATABASE_URL, carpeta: Path = CARPETA_RESPALDOS) -> Path:
    """Reemplaza la base por un respaldo. Antes guarda un respaldo del estado actual."""
    respaldo = respaldo.resolve()
    if respaldo.parent != carpeta.resolve() or not respaldo.exists():
        raise ValueError("Respaldo no válido")
    seguridad = respaldar(url, carpeta)
    origen, actual = sqlite3.connect(respaldo), sqlite3.connect(ruta_base(url))
    try:
        origen.backup(actual)
    finally:
        actual.close()
        origen.close()
    return seguridad


def configurar_registro() -> None:
    manejador = RotatingFileHandler(ARCHIVO_REGISTRO, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    manejador.setLevel(logging.WARNING)
    raiz = logging.getLogger()
    if not any(isinstance(h, RotatingFileHandler) for h in raiz.handlers):
        raiz.addHandler(manejador)


def ultimas_lineas_registro(n: int = 200) -> list[str]:
    if not ARCHIVO_REGISTRO.exists():
        return []
    return ARCHIVO_REGISTRO.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
