"""Punto de entrada de la app web.

Arranque: `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000`
"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import HTTPException
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.db import motor
from app.impresion import TrabajadorImpresion
from app.mantenimiento import configurar_registro
from app.rutas import acceso, caja, catalogo, clientes, cocina, finanzas, importar, mantenimiento, pedidos, usuarios
from app.seguridad import NoAutenticado, clave_secreta, usuario_actual
from app.web import pesos, render  # noqa: F401  (pesos se reexporta para pruebas)

@asynccontextmanager
async def ciclo_de_vida(_app: FastAPI):
    trabajador = TrabajadorImpresion(motor)
    trabajador.iniciar()
    yield
    trabajador.detener()


app = FastAPI(title="Furtivo", lifespan=ciclo_de_vida)
app.add_middleware(SessionMiddleware, secret_key=clave_secreta(), session_cookie="furtivo",
                   max_age=60 * 60 * 14, same_site="lax")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
configurar_registro()
for r in (acceso, caja, cocina, finanzas, catalogo, clientes, pedidos, usuarios, mantenimiento, importar):
    app.include_router(r.router)


@app.exception_handler(NoAutenticado)
def _no_autenticado(request: Request, exc: NoAutenticado):
    return RedirectResponse("/entrar", 303)


@app.exception_handler(HTTPException)
def _error(request: Request, exc: HTTPException):
    respuesta = render(request, "error.html", codigo=exc.status_code, mensaje=exc.detail)
    respuesta.status_code = exc.status_code
    return respuesta


@app.get("/salud")
def salud():
    return {"estado": "ok"}


@app.get("/")
def inicio(usuario=Depends(usuario_actual)):
    return RedirectResponse(acceso.INICIO_POR_ROL.get(usuario.rol, "/finanzas"), 303)

