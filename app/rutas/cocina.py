"""Pantalla de cocina: comandas en vivo (actualiza cada segundo)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlmodel import Session

from app import ventas as v
from app.db import obtener_sesion
from app.models import Pedido
from app.seguridad import requiere
from app.web import render

router = APIRouter(prefix="/cocina", dependencies=[Depends(requiere("cocina", "caja"))])


@router.get("")
def cocina(request: Request, sesion: Session = Depends(obtener_sesion)):
    pedidos = v.pedidos_cocina(sesion)
    if request.headers.get("HX-Request"):
        return render(request, "_comandas.html", pedidos=pedidos)
    return render(request, "cocina.html", pedidos=pedidos)


@router.post("/{pedido_id}/avanzar")
def avanzar(pedido_id: int, request: Request, sesion: Session = Depends(obtener_sesion)):
    p = sesion.get(Pedido, pedido_id)
    if p is None:
        raise HTTPException(404)
    try:
        v.avanzar_estado(sesion, p)
    except v.ErrorVenta:
        pass
    return render(request, "_comandas.html", pedidos=v.pedidos_cocina(sesion))
