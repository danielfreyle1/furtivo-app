"""Usuarios con PIN y roles (admin, caja, cocina)."""
from __future__ import annotations

import hashlib
import hmac
import secrets

from fastapi import Depends, HTTPException, Request
from sqlmodel import Session

from app.config import CARPETA_DATOS
from app.db import obtener_sesion
from app.models import Usuario

ROLES = ("admin", "caja", "cocina")
ITERACIONES = 200_000


def hash_pin(pin: str) -> str:
    sal = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(sal), ITERACIONES).hex()
    return f"{sal}${h}"


def verificar_pin(pin: str, guardado: str) -> bool:
    try:
        sal, h = guardado.split("$", 1)
    except ValueError:
        return False
    calc = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(sal), ITERACIONES).hex()
    return hmac.compare_digest(calc, h)


def pin_valido(pin: str) -> bool:
    return pin.isdigit() and 4 <= len(pin) <= 8


def clave_secreta() -> str:
    """Clave para firmar la sesión; se crea una vez y queda en datos/."""
    ruta = CARPETA_DATOS / "clave_sesion.txt"
    if not ruta.exists():
        ruta.write_text(secrets.token_hex(32), encoding="utf-8")
    return ruta.read_text(encoding="utf-8").strip()


class NoAutenticado(Exception):
    pass


def usuario_actual(request: Request, sesion: Session = Depends(obtener_sesion)) -> Usuario:
    uid = request.session.get("usuario_id")
    usuario = sesion.get(Usuario, uid) if uid else None
    if usuario is None or not usuario.activo:
        raise NoAutenticado()
    request.state.usuario = usuario
    return usuario


def requiere(*roles: str):
    """Dependencia: deja pasar solo a los roles indicados (admin siempre pasa)."""
    def _dep(usuario: Usuario = Depends(usuario_actual)) -> Usuario:
        if usuario.rol != "admin" and usuario.rol not in roles:
            raise HTTPException(status_code=403, detail="No tienes permiso para esta sección")
        return usuario
    return _dep


solo_admin = requiere("admin")
