"""Importar los CSV del CRM: subir, ver la vista previa y confirmar (solo admin)."""
import secrets

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse
from sqlmodel import Session, select

from app import importador_crm as ic
from app.config import CARPETA_DATOS
from app.db import obtener_sesion
from app.models import Importacion
from app.seguridad import solo_admin
from app.web import render

router = APIRouter(prefix="/importar", dependencies=[Depends(solo_admin)])
CARPETA = CARPETA_DATOS / "importaciones"
MAX_BYTES = 20 * 1024 * 1024


def _ruta(token: str):
    if not token.isalnum():
        raise HTTPException(400, "Archivo no válido")
    return CARPETA / f"{token}.csv"


@router.get("")
def inicio(request: Request, sesion: Session = Depends(obtener_sesion)):
    historial = sesion.exec(select(Importacion).order_by(Importacion.fecha.desc()).limit(20)).all()
    return render(request, "importar.html", tipos=ic.TIPOS, historial=historial, error=None)


@router.post("")
async def subir(request: Request, archivo: UploadFile = File(...), tipo: str = Form(""),
                sesion: Session = Depends(obtener_sesion)):
    contenido = await archivo.read(MAX_BYTES + 1)
    historial = sesion.exec(select(Importacion).order_by(Importacion.fecha.desc()).limit(20)).all()
    if len(contenido) > MAX_BYTES:
        return render(request, "importar.html", tipos=ic.TIPOS, historial=historial, error="El archivo pesa más de 20 MB")
    try:
        analisis = ic.analizar(sesion, contenido, tipo or None)
    except (ValueError, UnicodeError) as e:
        return render(request, "importar.html", tipos=ic.TIPOS, historial=historial, error=str(e))
    CARPETA.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(8)
    _ruta(token).write_bytes(contenido)
    return render(request, "importar_vista_previa.html", a=analisis, token=token, nombre=archivo.filename,
                  tipo_nombre=ic.TIPOS[analisis.tipo])


@router.post("/confirmar")
def confirmar(token: str = Form(...), tipo: str = Form(...), nombre: str = Form(""),
              sesion: Session = Depends(obtener_sesion)):
    ruta = _ruta(token)
    if not ruta.exists():
        raise HTTPException(404, "El archivo ya se importó o expiró; súbelo de nuevo")
    analisis = ic.analizar(sesion, ruta.read_bytes(), tipo)
    imp = ic.aplicar(sesion, analisis, nombre or ruta.name)
    ruta.unlink()
    return RedirectResponse(f"/importar/{imp.id}", 303)


@router.get("/{imp_id}")
def ver(imp_id: int, request: Request, sesion: Session = Depends(obtener_sesion)):
    imp = sesion.get(Importacion, imp_id)
    if imp is None:
        raise HTTPException(404, "Importación no encontrada")
    return render(request, "importacion.html", imp=imp)
