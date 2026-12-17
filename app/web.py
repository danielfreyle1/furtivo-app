"""Plantillas y formatos compartidos por las páginas."""
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.models.base import local

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


def pesos(valor) -> str:
    if valor is None:
        return "—"
    signo = "-" if valor < 0 else ""
    return signo + "$" + f"{abs(round(valor)):,}".replace(",", ".")


def porcentaje(valor) -> str:
    return "—" if valor is None else f"{valor * 100:.1f} %".replace(".", ",")


def nombre_mes(mes: str) -> str:
    anio, m = mes.split("-")
    return f"{MESES[int(m) - 1].capitalize()} {anio}"


plantillas = Jinja2Templates(directory=Path(__file__).parent / "templates")
plantillas.env.filters.update(pesos=pesos, porcentaje=porcentaje, nombre_mes=nombre_mes, local=local)


def render(request: Request, plantilla: str, **contexto):
    contexto.setdefault("usuario", getattr(request.state, "usuario", None))
    return plantillas.TemplateResponse(request, plantilla, contexto)


def a_entero_pesos(texto: str | None) -> int:
    """'12.500' o '$12,500' -> 12500. Vacío -> 0."""
    digitos = "".join(c for c in (texto or "") if c.isdigit() or c == "-")
    return int(digitos) if digitos not in ("", "-") else 0
