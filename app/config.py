"""Configuración de la app. Se puede cambiar con variables de entorno."""
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_DATOS = Path(os.environ.get("FURTIVO_DATOS", RAIZ / "datos"))
CARPETA_DATOS.mkdir(parents=True, exist_ok=True)

# Archivo SQLite con toda la información del restaurante
DATABASE_URL = os.environ.get(
    "FURTIVO_DB_URL", f"sqlite:///{(CARPETA_DATOS / 'furtivo.db').as_posix()}"
)

# Carpeta donde se guardan PDF de cierres y facturas descargados de Airtable
CARPETA_ARCHIVOS = CARPETA_DATOS / "archivos"

# Porcentaje de reserva por defecto para un mes nuevo (10 %)
RESERVA_POR_DEFECTO = 0.10
