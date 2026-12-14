"""Trae los datos de Airtable a la base local. Solo LEE Airtable: no cambia nada allá.

Uso (desde la carpeta del proyecto, con el entorno activado):

    set AIRTABLE_TOKEN=pat...           (Windows)   |  export AIRTABLE_TOKEN=pat... (Mac/Linux)
    python -m scripts.migrar_airtable --plantillas      # 1a vez: crea ajustes/*.csv
    python -m scripts.migrar_airtable                   # migra y escribe reportes/migracion_*.md
    python -m scripts.migrar_airtable --archivos        # además descarga PDF de cierres y facturas

El token se crea en https://airtable.com/create/tokens con permiso "data.records:read"
y "schema.bases:read", solo para la base Panel Furtivo.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

from sqlmodel import Session

from app.config import CARPETA_ARCHIVOS, RAIZ
from app.db import motor
from app.migracion_airtable import BASE_ID, T, Ajustes, migrar, plantilla_proveedores
from scripts.crear_base import crear_base

CARPETA_AJUSTES = RAIZ / "ajustes"
CARPETA_REPORTES = RAIZ / "reportes"


def descargar_airtable(token: str) -> dict[str, list[dict]]:
    from pyairtable import Api

    api = Api(token)
    datos = {}
    for nombre, tabla_id in T.items():
        print(f"  Leyendo {nombre}...", end=" ", flush=True)
        datos[nombre] = api.table(BASE_ID, tabla_id).all(use_field_ids=True)
        print(len(datos[nombre]))
    return datos


def leer_json(carpeta: Path) -> dict[str, list[dict]]:
    return {n: json.loads((carpeta / f"{n}.json").read_text(encoding="utf-8")) for n in T}


def descargar_adjuntos(adjuntos: list[tuple[str, str, str]]) -> None:
    nuevos = 0
    for url, sub, nombre in adjuntos:
        destino = CARPETA_ARCHIVOS / sub / nombre
        if destino.exists():
            continue
        destino.parent.mkdir(parents=True, exist_ok=True)
        try:
            urllib.request.urlretrieve(url, destino)
            nuevos += 1
        except Exception as e:  # un archivo que falla no detiene la migración
            print(f"  No se pudo descargar {nombre}: {e}")
    print(f"  Archivos descargados: {nuevos} (de {len(adjuntos)})")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--plantillas", action="store_true", help="crea los archivos de ajustes vacíos")
    p.add_argument("--archivos", action="store_true", help="descarga PDF de cierres y facturas")
    p.add_argument("--desde-json", type=Path, help="usa una copia en JSON en vez de leer Airtable")
    p.add_argument("--guardar-json", type=Path, help="guarda lo leído de Airtable en esta carpeta")
    args = p.parse_args(argv)

    if args.desde_json:
        datos = leer_json(args.desde_json)
    else:
        token = os.environ.get("AIRTABLE_TOKEN")
        if not token:
            print("Falta la variable AIRTABLE_TOKEN (ver instrucciones al inicio del archivo).")
            return 1
        print("Leyendo Airtable (solo lectura)...")
        datos = descargar_airtable(token)
    if args.guardar_json:
        args.guardar_json.mkdir(parents=True, exist_ok=True)
        for n, regs in datos.items():
            (args.guardar_json / f"{n}.json").write_text(json.dumps(regs, ensure_ascii=False), encoding="utf-8")

    CARPETA_AJUSTES.mkdir(exist_ok=True)
    if args.plantillas:
        ruta = CARPETA_AJUSTES / "proveedores_equivalencias.csv"
        if ruta.exists():
            print(f"Ya existe {ruta}, no se sobrescribe.")
        else:
            plantilla_proveedores(datos["proveedores"], ruta)
            print(f"Creado {ruta}: escribe en 'nombre_final' el nombre unificado, o '-' para descartarlo.")
        return 0

    crear_base()
    ajustes = Ajustes.leer(CARPETA_AJUSTES)
    with Session(motor) as sesion:
        reporte = migrar(sesion, datos, ajustes)

    CARPETA_REPORTES.mkdir(exist_ok=True)
    ruta = CARPETA_REPORTES / f"migracion_{datetime.now():%Y%m%d_%H%M}.md"
    ruta.write_text(reporte.como_markdown(), encoding="utf-8")
    for k, v in sorted(reporte.contadores.items()):
        print(f"  {k}: {v}")
    print(f"Reporte completo en {ruta}")

    if args.archivos:
        descargar_adjuntos(reporte.adjuntos)
    return 0


if __name__ == "__main__":
    sys.exit(main())
