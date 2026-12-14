"""Punto de entrada de la app web. Arranque: `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000`."""
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlmodel import Session

from app import finanzas
from app.db import obtener_sesion

CARPETA = Path(__file__).parent
app = FastAPI(title="Furtivo")
app.mount("/static", StaticFiles(directory=CARPETA / "static"), name="static")
plantillas = Jinja2Templates(directory=CARPETA / "templates")


def pesos(valor) -> str:
    if valor is None:
        return "—"
    signo = "-" if valor < 0 else ""
    return signo + "$" + f"{abs(round(valor)):,}".replace(",", ".")


def porcentaje(valor) -> str:
    return "—" if valor is None else f"{valor * 100:.1f} %".replace(".", ",")


MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


def nombre_mes(mes: str) -> str:
    anio, m = mes.split("-")
    return f"{MESES[int(m) - 1].capitalize()} {anio}"


plantillas.env.filters.update(pesos=pesos, porcentaje=porcentaje, nombre_mes=nombre_mes)


@app.get("/salud")
def salud():
    return {"estado": "ok"}


@app.get("/")
def inicio():
    return RedirectResponse("/finanzas")


@app.get("/finanzas", response_class=HTMLResponse)
def finanzas_resumen(request: Request, sesion: Session = Depends(obtener_sesion)):
    resumenes = [finanzas.resumen_periodo(sesion, m) for m in reversed(finanzas.meses_con_datos(sesion))]
    return plantillas.TemplateResponse(request, "finanzas.html", {"resumenes": resumenes})


@app.get("/finanzas/{mes}", response_class=HTMLResponse)
def finanzas_mes(mes: str, request: Request, sesion: Session = Depends(obtener_sesion)):
    resumen = finanzas.resumen_periodo(sesion, mes)
    repartos = finanzas.calcular_repartos(sesion, mes)
    return plantillas.TemplateResponse(request, "finanzas_mes.html", {"r": resumen, "repartos": repartos})
