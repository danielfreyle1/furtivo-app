"""Historial de pedidos con filtros (admin y caja)."""
from datetime import date, datetime, time

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func
from sqlmodel import Session, select

from app.db import obtener_sesion
from app.models import Cliente, Pago, Pedido, PedidoItem
from app.models.base import ZONA
from app.seguridad import requiere
from app.web import render

router = APIRouter(prefix="/pedidos", dependencies=[Depends(requiere("caja"))])
TIPOS = ("mesa", "llevar", "domicilio")
ESTADOS = ("recibido", "preparacion", "listo", "entregado", "anulado")


@router.get("")
def historial(request: Request, desde: date | None = None, hasta: date | None = None, tipo: str = "",
              estado: str = "", cliente: str = "", pagina: int = 1, sesion: Session = Depends(obtener_sesion)):
    filtros = []
    if desde:
        filtros.append(Pedido.fecha_hora >= datetime.combine(desde, time.min, ZONA))
    if hasta:
        filtros.append(Pedido.fecha_hora <= datetime.combine(hasta, time.max, ZONA))
    if tipo in TIPOS:
        filtros.append(Pedido.tipo == tipo)
    if estado in ESTADOS:
        filtros.append(Pedido.estado == estado)
    if cliente.strip():
        filtros.append(Cliente.nombre.ilike(f"%{cliente.strip()}%"))
    consulta = select(Pedido, Cliente).join(Cliente, isouter=True).where(*filtros)
    total, suma = sesion.exec(
        select(func.count(Pedido.id), func.coalesce(func.sum(Pedido.total), 0))
        .select_from(Pedido).join(Cliente, isouter=True).where(*filtros)
    ).one()
    por_pagina = 50
    filas = sesion.exec(consulta.order_by(Pedido.fecha_hora.desc()).offset((pagina - 1) * por_pagina).limit(por_pagina)).all()
    return render(request, "pedidos.html", filas=filas, total=total, suma=suma, pagina=pagina,
                  paginas=max(1, -(-total // por_pagina)), tipos=TIPOS, estados=ESTADOS,
                  f=dict(desde=desde or "", hasta=hasta or "", tipo=tipo, estado=estado, cliente=cliente))


@router.get("/{pedido_id}")
def detalle(pedido_id: int, request: Request, sesion: Session = Depends(obtener_sesion)):
    p = sesion.get(Pedido, pedido_id)
    if p is None:
        raise HTTPException(404, "Pedido no encontrado")
    items = sesion.exec(select(PedidoItem).where(PedidoItem.pedido_id == p.id)).all()
    pagos = sesion.exec(select(Pago).where(Pago.pedido_id == p.id)).all()
    cli = sesion.get(Cliente, p.cliente_id) if p.cliente_id else None
    return render(request, "pedido.html", p=p, items=items, pagos=pagos, cliente=cli)
