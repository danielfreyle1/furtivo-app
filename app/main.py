"""Punto de entrada de la app web.

Arranque: `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000`
"""
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import HTTPException
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.mantenimiento import configurar_registro
from app.rutas import acceso, catalogo, clientes, finanzas, mantenimiento, pedidos, usuarios
from app.seguridad import NoAutenticado, clave_secreta, requiere, usuario_actual
from app.web import pesos, render  # noqa: F401  (pesos se reexporta para pruebas)

app = FastAPI(title="Furtivo")
app.add_middleware(SessionMiddleware, secret_key=clave_secreta(), session_cookie="furtivo",
                   max_age=60 * 60 * 14, same_site="lax")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
configurar_registro()
for r in (acceso, finanzas, catalogo, clientes, pedidos, usuarios, mantenimiento):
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


@app.get("/cocina")
def cocina(request: Request, usuario=Depends(requiere("cocina"))):
    # La pantalla de comandas llega en la Fase 1C
    return render(request, "error.html", codigo=200, mensaje="La pantalla de comandas estará lista en la Fase 1C.")
