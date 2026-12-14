"""Usuarios y roles (solo admin)."""
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlmodel import Session, select

from app.db import obtener_sesion
from app.models import Usuario
from app.seguridad import ROLES, hash_pin, pin_valido, solo_admin
from app.web import render

router = APIRouter(prefix="/usuarios", dependencies=[Depends(solo_admin)])


def _pagina(request, sesion, error=None):
    usuarios = sesion.exec(select(Usuario).order_by(Usuario.nombre)).all()
    return render(request, "usuarios.html", usuarios=usuarios, roles=ROLES, error=error)


@router.get("")
def lista(request: Request, sesion: Session = Depends(obtener_sesion)):
    return _pagina(request, sesion)


@router.post("")
def crear(request: Request, nombre: str = Form(...), rol: str = Form(...), pin: str = Form(...),
          sesion: Session = Depends(obtener_sesion)):
    nombre = nombre.strip()
    if rol not in ROLES or not nombre or not pin_valido(pin):
        return _pagina(request, sesion, "Escribe un nombre, elige el rol y un PIN de 4 a 8 números")
    if sesion.exec(select(Usuario).where(Usuario.nombre == nombre)).first():
        return _pagina(request, sesion, f"Ya existe un usuario llamado {nombre}")
    sesion.add(Usuario(nombre=nombre, rol=rol, pin_hash=hash_pin(pin)))
    sesion.commit()
    return RedirectResponse("/usuarios", 303)


@router.post("/{usuario_id}")
def editar(request: Request, usuario_id: int, rol: str = Form(...), pin: str = Form(""),
           activo: str = Form(""), sesion: Session = Depends(obtener_sesion)):
    u = sesion.get(Usuario, usuario_id)
    if u is None or rol not in ROLES:
        raise HTTPException(404)
    yo = request.state.usuario
    if u.id == yo.id and (rol != "admin" or activo != "si"):
        return _pagina(request, sesion, "No puedes quitarte a ti mismo el rol de admin ni desactivarte")
    if pin and not pin_valido(pin):
        return _pagina(request, sesion, "El PIN debe tener de 4 a 8 números")
    u.rol, u.activo = rol, activo == "si"
    if pin:
        u.pin_hash = hash_pin(pin)
    sesion.add(u)
    sesion.commit()
    return RedirectResponse("/usuarios", 303)
