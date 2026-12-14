from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import FileResponse, RedirectResponse

from app import mantenimiento as m
from app.seguridad import solo_admin
from app.web import render

router = APIRouter(prefix="/mantenimiento", dependencies=[Depends(solo_admin)])


@router.get("")
def pagina(request: Request, aviso: str = ""):
    return render(request, "mantenimiento.html", respaldos=m.listar_respaldos(),
                  registro=m.ultimas_lineas_registro(), aviso=aviso)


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
