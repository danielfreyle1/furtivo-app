from fastapi import APIRouter, Depends, Request
from sqlmodel import Session

from app import finanzas
from app.db import obtener_sesion
from app.seguridad import solo_admin
from app.web import render

router = APIRouter(prefix="/finanzas", dependencies=[Depends(solo_admin)])


@router.get("")
def resumen(request: Request, sesion: Session = Depends(obtener_sesion)):
    resumenes = [finanzas.resumen_periodo(sesion, m) for m in reversed(finanzas.meses_con_datos(sesion))]
    return render(request, "finanzas.html", resumenes=resumenes)


@router.get("/{mes}")
def mes(mes: str, request: Request, sesion: Session = Depends(obtener_sesion)):
    return render(request, "finanzas_mes.html", r=finanzas.resumen_periodo(sesion, mes),
                  repartos=finanzas.calcular_repartos(sesion, mes))
