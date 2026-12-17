import json

import pytest
from sqlmodel import select

from app import ventas as v
from app.models import Categoria, ColaImpresion, Modificador, Pago, Producto


@pytest.fixture
def menu(sesion):
    cat = Categoria(nombre="Perros", impresora_destino="cocina")
    sesion.add(cat)
    sesion.flush()
    perro = Producto(nombre="Perro clásico", precio=18_000, categoria_id=cat.id)
    gaseosa = Producto(nombre="Gaseosa", precio=4_000)
    viejo = Producto(nombre="Descontinuado", precio=1_000, activo=False)
    sesion.add_all([perro, gaseosa, viejo])
    sesion.flush()
    queso = Modificador(producto_id=perro.id, nombre="Extra queso", ajuste_precio=3_000)
    cebolla = Modificador(producto_id=perro.id, nombre="Sin cebolla", ajuste_precio=0)
    sesion.add_all([queso, cebolla])
    sesion.commit()
    return perro, gaseosa, viejo, queso, cebolla


def test_turno_unico(sesion):
    v.abrir_turno(sesion, 100_000, None)
    with pytest.raises(v.ErrorVenta):
        v.abrir_turno(sesion, 0, None)


def test_pedido_con_modificadores_y_cambio(sesion, menu):
    perro, gaseosa, _, queso, cebolla = menu
    t = v.abrir_turno(sesion, 100_000, None)
    items = [v.ItemSolicitado(perro.id, 2, [queso.id, cebolla.id], "bien tostado"), v.ItemSolicitado(gaseosa.id)]
    # 2 x (18.000 + 3.000) + 4.000 = 46.000; paga 10.000 tarjeta + 40.000 efectivo
    p = v.crear_pedido(sesion, t, items, "mesa", [v.PagoSolicitado("tarjeta", 10_000), v.PagoSolicitado("efectivo", 40_000)], mesa="4")
    assert p.total == 46_000 and p.numero == 1 and p._cambio == 4_000
    pagos = {pg.medio: pg.valor for pg in sesion.exec(select(Pago))}
    assert pagos == {"tarjeta": 10_000, "efectivo": 36_000}
    trabajos = {t.impresora: json.loads(t.contenido_json) for t in sesion.exec(select(ColaImpresion))}
    # Perros va a la impresora de cocina; la gaseosa (sin categoría) a la principal
    assert set(trabajos) == {"cocina", "principal"}
    assert trabajos["cocina"]["items"][0]["modificadores"] == "Extra queso, Sin cebolla"
    assert trabajos["cocina"]["mesa"] == "4" and trabajos["principal"]["items"][0]["producto"] == "Gaseosa"
    p2 = v.crear_pedido(sesion, t, [v.ItemSolicitado(gaseosa.id)], "llevar", [v.PagoSolicitado("nequi", 4_000)])
    assert p2.numero == 2
    assert v.cerrar_turno(sesion, t) == {"tarjeta": 10_000, "efectivo": 36_000, "nequi": 4_000}


def test_validaciones(sesion, menu):
    perro, gaseosa, viejo, queso, _ = menu
    t = v.abrir_turno(sesion, 0, None)
    efectivo = [v.PagoSolicitado("efectivo", 100_000)]
    with pytest.raises(v.ErrorVenta, match="Faltan"):
        v.crear_pedido(sesion, t, [v.ItemSolicitado(perro.id)], "mesa", [v.PagoSolicitado("efectivo", 1_000)])
    with pytest.raises(v.ErrorVenta, match="Solo el efectivo"):
        v.crear_pedido(sesion, t, [v.ItemSolicitado(gaseosa.id)], "mesa", [v.PagoSolicitado("tarjeta", 10_000)])
    with pytest.raises(v.ErrorVenta, match="no disponible"):
        v.crear_pedido(sesion, t, [v.ItemSolicitado(viejo.id)], "mesa", efectivo)
    with pytest.raises(v.ErrorVenta, match="Modificador"):
        v.crear_pedido(sesion, t, [v.ItemSolicitado(gaseosa.id, 1, [queso.id])], "mesa", efectivo)
    with pytest.raises(v.ErrorVenta, match="vacío"):
        v.crear_pedido(sesion, t, [], "mesa", efectivo)


def test_flujo_cocina_y_anulacion(sesion, menu):
    perro, gaseosa, *_ = menu
    t = v.abrir_turno(sesion, 0, None)
    p = v.crear_pedido(sesion, t, [v.ItemSolicitado(gaseosa.id)], "llevar", [v.PagoSolicitado("efectivo", 4_000)])
    assert [x.id for x, _ in v.pedidos_cocina(sesion)] == [p.id]
    for esperado in ("preparacion", "listo", "entregado"):
        assert v.avanzar_estado(sesion, p).estado == esperado
    assert v.pedidos_cocina(sesion) == []
    with pytest.raises(v.ErrorVenta):
        v.avanzar_estado(sesion, p)
    p2 = v.crear_pedido(sesion, t, [v.ItemSolicitado(gaseosa.id)], "llevar", [v.PagoSolicitado("efectivo", 4_000)])
    v.anular_pedido(sesion, p2)
    assert v.totales_turno(sesion, t) == {"efectivo": 4_000}


def test_horas_en_bogota(sesion, menu):
    from datetime import timedelta
    from app.models.base import ZONA, local
    perro, gaseosa, *_ = menu
    t = v.abrir_turno(sesion, 0, None)
    p = v.crear_pedido(sesion, t, [v.ItemSolicitado(gaseosa.id)], "llevar", [v.PagoSolicitado("efectivo", 4_000)])
    sesion.expire_all()
    leido = sesion.get(type(p), p.id).fecha_hora  # como viene de la base (UTC)
    assert local(leido).utcoffset() == timedelta(hours=-5)
    assert local(leido).tzinfo == ZONA
