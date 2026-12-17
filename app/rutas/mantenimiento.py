from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import FileResponse, RedirectResponse
from sqlmodel import Session, select

from app import impresion as imp
from app import mantenimiento as m
from app.db import obtener_sesion
from app.models import ColaImpresion
from app.seguridad import solo_admin
from app.web import render

router = APIRouter(prefix="/mantenimiento", dependencies=[Depends(solo_admin)])


@router.get("")
def pagina(request: Request, aviso: str = "", sesion: Session = Depends(obtener_sesion)):
    cola = sesion.exec(select(ColaImpresion).where(ColaImpresion.estado != "impreso")
                       .order_by(ColaImpresion.id.desc()).limit(50)).all()
    return render(request, "mantenimiento.html", respaldos=m.listar_respaldos(),
                  registro=m.ultimas_lineas_registro(), aviso=aviso, impresoras=imp.leer_config(),
                  tipos_conexion=imp.TIPOS_CONEXION, impresoras_windows=imp.impresoras_windows(), cola=cola)


@router.post("/impresoras")
def guardar_impresora(nombre: str = Form("principal"), tipo: str = Form(...), destino: str = Form(""),
                      ancho: int = Form(48), quitar: str = Form("")):
    nombre = nombre.strip().lower() or "principal"
    config = imp.leer_config()
    if quitar:
        config.pop(nombre, None)
    elif tipo in imp.TIPOS_CONEXION:
        config[nombre] = {"tipo": tipo, "destino": destino.strip(), "ancho": 32 if ancho == 32 else 48}
    imp.guardar_config(config)
    return RedirectResponse(f"/mantenimiento?aviso=Impresora {nombre} guardada", 303)


@router.post("/impresoras/prueba")
def prueba(nombre: str = Form("principal"), sesion: Session = Depends(obtener_sesion)):
    imp.encolar(sesion, "prueba", {"hora": imp.hora_actual()}, impresora=nombre)
    sesion.commit()
    return RedirectResponse(f"/mantenimiento?aviso=Prueba enviada a {nombre}. Si no sale, mira la cola abajo", 303)


@router.post("/cola/{trabajo_id}/descartar")
def descartar(trabajo_id: int, sesion: Session = Depends(obtener_sesion)):
    t = sesion.get(ColaImpresion, trabajo_id)
    if t:
        t.estado = "descartado"
        sesion.add(t)
        sesion.commit()
    return RedirectResponse("/mantenimiento", 303)


@router.post("/respaldar")
def respaldar():
    ruta = m.respaldar()
    return RedirectResponse(f"/mantenimiento?aviso=Respaldo creado: {ruta.name}", 303)


@router.get("/respaldos/{nombre}")
def descargar(nombre: str):
    ruta = m.CARPETA_RESPALDOS / nombre
    if ruta not in m.listar_respaldos():
        return RedirectResponse("/mantenimiento?aviso=Respaldo no encontrado", 303)
    return FileResponse(ruta, filename=nombre)


@router.post("/restaurar")
def restaurar(nombre: str = Form(...), confirmar: str = Form("")):
    if confirmar.strip().upper() != "RESTAURAR":
        return RedirectResponse("/mantenimiento?aviso=Escribe RESTAURAR para confirmar", 303)
    seguridad = m.restaurar(m.CARPETA_RESPALDOS / nombre)
    return RedirectResponse(f"/mantenimiento?aviso=Restaurado {nombre}. El estado anterior quedó en {seguridad.name}", 303)
