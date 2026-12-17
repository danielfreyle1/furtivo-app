"""Pantalla de caja: turno, toma de pedidos y cobro (caja y admin)."""
import json

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlmodel import Session, select

from app import ventas as v
from app.impresion import datos_comprobante, encolar
from app.db import obtener_sesion
from app.models import Categoria, Modificador, Pago, Pedido, PedidoItem, Producto
from app.seguridad import requiere, solo_admin
from app.web import a_entero_pesos, render

router = APIRouter(prefix="/caja")


def _menu(sesion: Session) -> list[dict]:
    categorias = sesion.exec(select(Categoria).order_by(Categoria.orden, Categoria.nombre)).all()
    productos = sesion.exec(select(Producto).where(Producto.activo == True).order_by(Producto.nombre)).all()  # noqa: E712
    mods = sesion.exec(select(Modificador).order_by(Modificador.nombre)).all()
    mods_por_producto: dict[int, list[dict]] = {}
    for m in mods:
        mods_por_producto.setdefault(m.producto_id, []).append({"id": m.id, "nombre": m.nombre, "ajuste": m.ajuste_precio})
    grupos = []
    for cat in [*categorias, None]:
        cid = cat.id if cat else None
        prods = [{"id": p.id, "nombre": p.nombre, "precio": p.precio, "mods": mods_por_producto.get(p.id, [])}
                 for p in productos if p.categoria_id == cid]
        if prods:
            grupos.append({"nombre": cat.nombre if cat else "Otros", "productos": prods})
    return grupos


@router.get("")
def caja(request: Request, sesion: Session = Depends(obtener_sesion), usuario=Depends(requiere("caja"))):
    turno = v.turno_abierto(sesion)
    if turno is None:
        return render(request, "caja_abrir.html")
    return render(request, "caja.html", turno=turno, menu_json=json.dumps(_menu(sesion), ensure_ascii=False),
                  medios=v.MEDIOS_PAGO, tipos=v.TIPOS)


@router.post("/turno/abrir")
def abrir(base: str = Form("0"), sesion: Session = Depends(obtener_sesion), usuario=Depends(requiere("caja"))):
    try:
        v.abrir_turno(sesion, a_entero_pesos(base), usuario.id)
    except v.ErrorVenta:
        pass  # ya había uno abierto: se usa ese
    return RedirectResponse("/caja", 303)


@router.get("/turno/cerrar")
def cerrar_form(request: Request, sesion: Session = Depends(obtener_sesion), usuario=Depends(requiere("caja"))):
    turno = v.turno_abierto(sesion)
    if turno is None:
        return RedirectResponse("/caja", 303)
    pedidos = sesion.exec(select(Pedido).where(Pedido.turno_id == turno.id, Pedido.estado != "anulado")).all()
    return render(request, "caja_cerrar.html", turno=turno, totales=v.totales_turno(sesion, turno),
                  n_pedidos=len(pedidos), total=sum(p.total for p in pedidos))


@router.post("/turno/cerrar")
def cerrar(request: Request, sesion: Session = Depends(obtener_sesion), usuario=Depends(requiere("caja"))):
    turno = v.turno_abierto(sesion)
    if turno is None:
        return RedirectResponse("/caja", 303)
    totales = v.cerrar_turno(sesion, turno)
    return render(request, "caja_cerrado.html", turno=turno, totales=totales, efectivo_esperado=turno.base + totales.get("efectivo", 0))


class ItemIn(BaseModel):
    producto_id: int
    cantidad: int = 1
    modificador_ids: list[int] = []
    notas: str = ""


class PagoIn(BaseModel):
    medio: str
    valor: int


class PedidoIn(BaseModel):
    tipo: str
    mesa: str = ""
    cliente_id: int | None = None
    items: list[ItemIn]
    pagos: list[PagoIn]


@router.post("/pedidos")
def crear_pedido(datos: PedidoIn, sesion: Session = Depends(obtener_sesion), usuario=Depends(requiere("caja"))):
    turno = v.turno_abierto(sesion)
    if turno is None:
        return JSONResponse({"error": "No hay un turno abierto"}, 400)
    try:
        p = v.crear_pedido(
            sesion, turno, [v.ItemSolicitado(**i.model_dump()) for i in datos.items], datos.tipo,
            [v.PagoSolicitado(**pg.model_dump()) for pg in datos.pagos], mesa=datos.mesa, cliente_id=datos.cliente_id,
        )
    except v.ErrorVenta as e:
        return JSONResponse({"error": str(e)}, 400)
    return {"id": p.id, "numero": p.numero, "total": p.total, "cambio": p._cambio}


@router.post("/pedidos/{pedido_id}/anular")
def anular(pedido_id: int, sesion: Session = Depends(obtener_sesion), usuario=Depends(solo_admin)):
    p = sesion.get(Pedido, pedido_id)
    if p is None:
        raise HTTPException(404)
    try:
        v.anular_pedido(sesion, p)
    except v.ErrorVenta:
        pass
    return RedirectResponse(f"/pedidos/{pedido_id}", 303)


@router.post("/pedidos/{pedido_id}/comprobante")
def comprobante(pedido_id: int, sesion: Session = Depends(obtener_sesion), usuario=Depends(requiere("caja"))):
    p = sesion.get(Pedido, pedido_id)
    if p is None:
        raise HTTPException(404)
    items = sesion.exec(select(PedidoItem).where(PedidoItem.pedido_id == p.id)).all()
    pagos = sesion.exec(select(Pago).where(Pago.pedido_id == p.id)).all()
    encolar(sesion, "comprobante", datos_comprobante(p, items, pagos), pedido_id=p.id)
    sesion.commit()
    return {"ok": True}
