"""Importa un CSV del CRM desde la línea de comandos.

    python -m scripts.importar_crm ruta\\al\\archivo.csv            # vista previa
    python -m scripts.importar_crm ruta\\al\\archivo.csv --guardar  # importa
"""
import argparse
import sys
from pathlib import Path

from sqlmodel import Session

from app import importador_crm as ic
from app.db import motor
from scripts.crear_base import crear_base


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("archivo", type=Path)
    p.add_argument("--tipo", choices=list(ic.TIPOS))
    p.add_argument("--guardar", action="store_true")
    args = p.parse_args(argv)
    crear_base()
    with Session(motor) as sesion:
        a = ic.analizar(sesion, args.archivo.read_bytes(), args.tipo)
        print(a.como_markdown())
        if args.guardar and a.valido:
            ic.aplicar(sesion, a, args.archivo.name)
            print("Importado.")
        elif not args.guardar:
            print("Vista previa: no se guardó nada. Agrega --guardar para importar.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
