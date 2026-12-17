"""Lógica de caja: turnos, pedidos, pagos y estados de cocina.

Los precios siempre se toman de la base, nunca de lo que envía el navegador.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, time

from sqlalchemy import func
from sqlmodel import Session, select

from app.models import (
    Categoria, Modificador, Pago, Pedido, PedidoItem, Producto, TurnoCaja, ahora,
)
from app.impresion import encolar
from app.models.base import ZONA, local

MEDIOS_PAGO = ("efectivo", "tarjeta", "nequi", "daviplata", "transferencia")
TIPOS = ("mesa", "llevar", "domicilio")
# Flujo de cocina: cada estado avanza al siguiente
SIGUIENTE_ESTADO = {"recibido": "preparacion", "preparacion": "listo", "listo": "entregado"}


class ErrorVenta(ValueError):
    pass


# ----------------------------------------------------------------------------- turnos
def turno_abierto(sesion: Session) -> TurnoCaja | None:
    return sesion.exec(select(TurnoCaja).where(TurnoCaja.cierre.is_(None)).order_by(TurnoCaja.id.desc())).first()


def abrir_turno(sesion: Session, base: int, usuario_id: int | None) -> TurnoCaja:
    if turno_abierto(sesion):
        raise ErrorVenta("Ya hay un turno abierto")
    t = TurnoCaja(base=max(0, base), usuario_id=usuario_id)
    sesion.add(t)
    sesion.commit()
    return t


def totales_turno(sesion: Session, turno: TurnoCaja) -> dict[str, int]:
    filas = sesion.exec(
        select(Pago.medio, func.sum(Pago.valor))
        .join(Pedido, Pago.pedido_id == Pedido.id)
        .where(Pedido.turno_id == turno.id, Pedido.estado != "anulado")
        .group_by(Pago.medio)
    ).all()
    return {medio: int(v) for medio, v in filas}


def cerrar_turno(sesion: Session, turno: TurnoCaja) -> dict[str, int]:
    if turno.cierre is not None:
        raise ErrorVenta("El turno ya está cerrado")
    totales = totales_turno(sesion, turno)
    turno.cierre = ahora()
    turno.totales_json = json.dumps(totales)
    sesion.add(turno)
    n = sesion.exec(select(func.count(Pedido.id)).where(Pedido.turno_id == turno.id, Pedido.estado != "anulado")).one()
    encolar(sesion, "cierre_caja", {
        "apertura": local(turno.apertura).strftime("%Y-%m-%d %H:%M"), "cierre": local(turno.cierre).strftime("%Y-%m-%d %H:%M"),
        "totales": totales, "base": turno.base, "efectivo_esperado": turno.base + totales.get("efectivo", 0),
        "pedidos": n})
    sesion.commit()
    return totales


# ----------------------------------------------------------------------------- pedidos
@dataclass
class ItemSolicitado:
    producto_id: int
    cantidad: int = 1
    modificador_ids: list[int] = field(default_factory=list)
    notas: str = ""


@dataclass
class PagoSolicitado:
    medio: str
    valor: int


def siguiente_numero(sesion: Session) -> int:
    """El número de pedido vuelve a 1 cada día."""
    hoy = datetime.combine(ahora().date(), time.min, ZONA)
    ultimo = sesion.exec(select(func.max(Pedido.numero)).where(Pedido.fecha_hora >= hoy, Pedido.origen == "nuevo")).one()
    return (ultimo or 0) + 1


def crear_pedido(sesion: Session, turno: TurnoCaja, items: list[ItemSolicitado], tipo: str,
                 pagos: list[PagoSolicitado], mesa: str | None = None, cliente_id: int | None = None) -> Pedido:
    if turno.cierre is not None:
        raise ErrorVenta("El turno está cerrado")
    if tipo not in TIPOS:
        raise ErrorVenta("Tipo de pedido no válido")
    if not items:
        raise ErrorVenta("El pedido está vacío")

    lineas: list[PedidoItem] = []
    comanda = []
    total = 0
    for it in items:
        if it.cantidad < 1:
            raise ErrorVenta("Cantidad no válida")
        prod = sesion.get(Producto, it.producto_id)
        if prod is None or not prod.activo:
            raise ErrorVenta("Producto no disponible")
        mods = [sesion.get(Modificador, m) for m in it.modificador_ids]
        if any(m is None or m.producto_id != prod.id for m in mods):
            raise ErrorVenta(f"Modificador no válido para {prod.nombre}")
        unitario = prod.precio + sum(m.ajuste_precio for m in mods)
        texto_mods = ", ".join(m.nombre for m in mods) or None
        total += unitario * it.cantidad
        lineas.append(PedidoItem(pedido_id=0, producto_id=prod.id, descripcion=prod.nombre, cantidad=it.cantidad,
                                 precio_unitario=unitario, modificadores=texto_mods, notas=it.notas.strip() or None))
        cat = sesion.get(Categoria, prod.categoria_id) if prod.categoria_id else None
        comanda.append({"cantidad": it.cantidad, "producto": prod.nombre, "modificadores": texto_mods,
                        "notas": it.notas.strip() or None, "impresora": (cat.impresora_destino if cat else None)})

    for p in pagos:
        if p.medio not in MEDIOS_PAGO or p.valor <= 0:
            raise ErrorVenta("Pago no válido")
    pagado = sum(p.valor for p in pagos)
    efectivo = sum(p.valor for p in pagos if p.medio == "efectivo")
    if pagado < total:
        raise ErrorVenta(f"Faltan ${total - pagado:,} por pagar".replace(",", "."))
    cambio = pagado - total
    if cambio > efectivo:
        raise ErrorVenta("Solo el efectivo puede dar cambio")

    pedido = Pedido(numero=siguiente_numero(sesion), tipo=tipo, mesa=(mesa or "").strip() or None,
                    cliente_id=cliente_id, turno_id=turno.id, total=total)
    sesion.add(pedido)
    sesion.flush()
    for linea in lineas:
        linea.pedido_id = pedido.id
        sesion.add(linea)
    # El cambio se descuenta del efectivo: los pagos guardados suman exactamente el total
    restante_cambio = cambio
    for p in pagos:
        valor = p.valor
        if p.medio == "efectivo" and restante_cambio:
            descuento = min(valor, restante_cambio)
            valor -= descuento
            restante_cambio -= descuento
        if valor:
            sesion.add(Pago(pedido_id=pedido.id, medio=p.medio, valor=valor))
    # Una comanda por impresora (enrutamiento por categoría); sin destino va a la principal
    por_impresora: dict[str, list] = {}
    for c in comanda:
        por_impresora.setdefault(c.pop("impresora") or "principal", []).append(c)
    for impresora, lista in por_impresora.items():
        encolar(sesion, "comanda", {"numero": pedido.numero, "hora": local(pedido.fecha_hora).strftime("%H:%M"),
                                    "tipo": tipo, "mesa": pedido.mesa, "items": lista},
                impresora=impresora, pedido_id=pedido.id)
    sesion.commit()
    sesion.refresh(pedido)
    pedido._cambio = cambio  # para mostrarlo en caja
    return pedido


def avanzar_estado(sesion: Session, pedido: Pedido) -> Pedido:
    nuevo = SIGUIENTE_ESTADO.get(pedido.estado)
    if nuevo is None:
        raise ErrorVenta("El pedido ya no se puede avanzar")
    pedido.estado = nuevo
    sesion.add(pedido)
    sesion.commit()
    return pedido


def anular_pedido(sesion: Session, pedido: Pedido) -> Pedido:
    if pedido.estado == "anulado":
        raise ErrorVenta("El pedido ya está anulado")
    pedido.estado = "anulado"
    sesion.add(pedido)
    sesion.commit()
    return pedido


def pedidos_cocina(sesion: Session) -> list[tuple[Pedido, list[PedidoItem]]]:
    pedidos = sesion.exec(
        select(Pedido).where(Pedido.estado.in_(("recibido", "preparacion", "listo")), Pedido.origen == "nuevo")
        .order_by(Pedido.fecha_hora)
    ).all()
    return [(p, sesion.exec(select(PedidoItem).where(PedidoItem.pedido_id == p.id)).all()) for p in pedidos]
