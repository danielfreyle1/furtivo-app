"""Entrar con PIN, salir, y crear el primer administrador."""
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlmodel import Session, select

from app.db import obtener_sesion
from app.models import Usuario
from app.seguridad import hash_pin, pin_valido, verificar_pin
from app.web import render

router = APIRouter()

INICIO_POR_ROL = {"admin": "/finanzas", "caja": "/clientes", "cocina": "/cocina"}


def _hay_usuarios(sesion: Session) -> bool:
    return sesion.exec(select(Usuario.id)).first() is not None


@router.get("/entrar")
def entrar_form(request: Request, sesion: Session = Depends(obtener_sesion)):
    if not _hay_usuarios(sesion):
        return RedirectResponse("/configuracion-inicial", 303)
    usuarios = sesion.exec(select(Usuario).where(Usuario.activo == True).order_by(Usuario.nombre)).all()  # noqa: E712
    return render(request, "entrar.html", usuarios=usuarios, error=None)


@router.post("/entrar")
def entrar(request: Request, usuario_id: int = Form(...), pin: str = Form(...),
           sesion: Session = Depends(obtener_sesion)):
    u = sesion.get(Usuario, usuario_id)
    if u is None or not u.activo or not verificar_pin(pin, u.pin_hash):
        usuarios = sesion.exec(select(Usuario).where(Usuario.activo == True).order_by(Usuario.nombre)).all()  # noqa: E712
        return render(request, "entrar.html", usuarios=usuarios, error="PIN incorrecto")
    request.session["usuario_id"] = u.id
    return RedirectResponse(INICIO_POR_ROL.get(u.rol, "/"), 303)


@router.get("/salir")
def salir(request: Request):
    request.session.clear()
    return RedirectResponse("/entrar", 303)


@router.get("/configuracion-inicial")
def inicial_form(request: Request, sesion: Session = Depends(obtener_sesion)):
    if _hay_usuarios(sesion):
        return RedirectResponse("/entrar", 303)
    return render(request, "configuracion_inicial.html", error=None)


@router.post("/configuracion-inicial")
def inicial(request: Request, nombre: str = Form(...), pin: str = Form(...),
            sesion: Session = Depends(obtener_sesion)):
    if _hay_usuarios(sesion):
        return RedirectResponse("/entrar", 303)
    if not nombre.strip() or not pin_valido(pin):
        return render(request, "configuracion_inicial.html", error="Escribe un nombre y un PIN de 4 a 8 números")
    u = Usuario(nombre=nombre.strip(), rol="admin", pin_hash=hash_pin(pin))
    sesion.add(u)
    sesion.commit()
    request.session["usuario_id"] = u.id
    return RedirectResponse("/finanzas", 303)
