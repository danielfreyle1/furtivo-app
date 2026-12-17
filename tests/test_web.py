from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.db import obtener_sesion
from app.main import app
from app.models import CierreDiario, Cliente, Gasto, Modificador, Participacion, Producto, Socio, Usuario
from app.seguridad import hash_pin, verificar_pin
from app.web import a_entero_pesos, pesos


def test_formatos():
    assert pesos(1234567) == "$1.234.567"
    assert pesos(-12943) == "-$12.943"
    assert pesos(None) == "—"
    assert a_entero_pesos("$12.500") == 12500
    assert a_entero_pesos("") == 0


def test_pin():
    h = hash_pin("1234")
    assert verificar_pin("1234", h) and not verificar_pin("4321", h)


@pytest.fixture
def cliente(sesion):
    app.dependency_overrides[obtener_sesion] = lambda: sesion
    yield TestClient(app)
    app.dependency_overrides.clear()


def entrar(c, sesion, nombre, rol, pin="1234"):
    u = Usuario(nombre=nombre, rol=rol, pin_hash=hash_pin(pin))
    sesion.add(u)
    sesion.commit()
    r = c.post("/entrar", data={"usuario_id": u.id, "pin": pin}, follow_redirects=False)
    assert r.status_code == 303
    return u


def test_primer_uso_crea_admin(cliente, sesion):
    r = cliente.get("/finanzas", follow_redirects=True)
    assert "Crear el primer administrador" in r.text
    r = cliente.post("/configuracion-inicial", data={"nombre": "Daniel", "pin": "12"})
    assert "PIN de 4 a 8" in r.text
    r = cliente.post("/configuracion-inicial", data={"nombre": "Daniel", "pin": "2468"}, follow_redirects=False)
    assert r.headers["location"] == "/catalogo"
    assert sesion.exec(select(Usuario)).one().rol == "admin"
    assert cliente.get("/finanzas").status_code == 200


def test_pin_incorrecto(cliente, sesion):
    u = Usuario(nombre="Ana", rol="caja", pin_hash=hash_pin("1111"))
    sesion.add(u)
    sesion.commit()
    r = cliente.post("/entrar", data={"usuario_id": u.id, "pin": "9999"})
    assert "PIN incorrecto" in r.text


def test_paginas_finanzas(cliente, sesion):
    entrar(cliente, sesion, "Admin", "admin")
    s = Socio(nombre="Socio A")
    sesion.add(s)
    sesion.flush()
    sesion.add_all([
        Participacion(socio_id=s.id, porcentaje=1.0, vigente_desde=date(2025, 1, 1)),
        CierreDiario(fecha=date(2026, 2, 1), venta_bruta=1_000_000, numero_ordenes=10),
        Gasto(fecha=date(2026, 2, 2), monto=400_000),
    ])
    sesion.commit()
    r = cliente.get("/finanzas")
    assert r.status_code == 200 and "Febrero 2026" in r.text and "$600.000" in r.text
    r = cliente.get("/finanzas/2026-02")
    assert "Socio A" in r.text and "$540.000" in r.text


def test_caja_no_ve_finanzas(cliente, sesion):
    entrar(cliente, sesion, "Caja", "caja")
    assert cliente.get("/finanzas").status_code == 403
    assert cliente.get("/catalogo").status_code == 403
    assert cliente.get("/clientes").status_code == 200


def test_catalogo(cliente, sesion):
    entrar(cliente, sesion, "Admin", "admin")
    cliente.post("/catalogo/categorias", data={"nombre": "Perros", "impresora_destino": "cocina"})
    cat_id = sesion.exec(select(Producto.id)).first()  # aún no hay productos
    assert cat_id is None
    r = cliente.post("/catalogo/productos", data={"nombre": "Perro clásico", "precio": "$18.500", "categoria_id": "1"},
                     follow_redirects=False)
    p = sesion.exec(select(Producto)).one()
    assert p.precio == 18500 and r.headers["location"] == f"/catalogo/productos/{p.id}"
    cliente.post(f"/catalogo/productos/{p.id}/modificadores", data={"nombre": "Extra queso", "ajuste_precio": "3.000"})
    assert sesion.exec(select(Modificador)).one().ajuste_precio == 3000
    cliente.post(f"/catalogo/productos/{p.id}", data={"nombre": "Perro clásico", "precio": "19000", "categoria_id": "1"})
    sesion.refresh(p)
    assert p.precio == 19000 and not p.activo
    assert "Perro clásico" in cliente.get("/catalogo").text


def test_clientes_busqueda(cliente, sesion):
    entrar(cliente, sesion, "Caja", "caja")
    cliente.post("/clientes", data={"nombre": "María Pérez", "telefono": "3001234567", "consentimiento": "si"})
    cliente.post("/clientes", data={"nombre": "Juan Gómez", "telefono": "3109876543"})
    r = cliente.get("/clientes?q=300", headers={"HX-Request": "true"})
    assert "María Pérez" in r.text and "Juan Gómez" not in r.text and "<html" not in r.text
    assert sesion.exec(select(Cliente).where(Cliente.nombre == "María Pérez")).one().consentimiento_datos


def test_admin_no_se_quita_admin(cliente, sesion):
    u = entrar(cliente, sesion, "Admin", "admin")
    r = cliente.post(f"/usuarios/{u.id}", data={"rol": "caja", "activo": "si"})
    assert "No puedes quitarte" in r.text
    cliente.post("/usuarios", data={"nombre": "Cocina", "rol": "cocina", "pin": "5555"})
    assert sesion.exec(select(Usuario).where(Usuario.nombre == "Cocina")).one().rol == "cocina"


def test_historial_pedidos(cliente, sesion):
    from app.models import Pedido
    from app.models.base import ahora
    entrar(cliente, sesion, "Caja", "caja")
    c = Cliente(nombre="María")
    sesion.add(c)
    sesion.flush()
    sesion.add_all([Pedido(numero=1, total=20000, tipo="mesa", cliente_id=c.id, fecha_hora=ahora()),
                    Pedido(numero=2, total=35000, tipo="domicilio", fecha_hora=ahora())])
    sesion.commit()
    r = cliente.get("/pedidos?tipo=domicilio")
    assert "1 pedidos" in r.text and "$35.000" in r.text
    r = cliente.get("/pedidos?cliente=mar")
    assert "1 pedidos" in r.text and "María" in r.text
    assert cliente.get("/mantenimiento").status_code == 403


def test_caja_y_cocina(cliente, sesion):
    from app.models import Pedido
    entrar(cliente, sesion, "Caja", "caja")
    r = cliente.get("/caja")
    assert "Abrir turno" in r.text
    cliente.post("/caja/turno/abrir", data={"base": "50.000"})
    p = Producto(nombre="Gaseosa", precio=4000)
    sesion.add(p)
    sesion.commit()
    r = cliente.get("/caja")
    assert "Gaseosa" in r.text and "Cobrar" in r.text
    pedido = {"tipo": "llevar", "items": [{"producto_id": p.id, "cantidad": 2}], "pagos": [{"medio": "efectivo", "valor": 10000}]}
    r = cliente.post("/caja/pedidos", json=pedido)
    assert r.status_code == 200 and r.json() == {"id": 1, "numero": 1, "total": 8000, "cambio": 2000}
    r = cliente.post("/caja/pedidos", json={**pedido, "pagos": []})
    assert r.status_code == 400 and "Faltan" in r.json()["error"]

    # La cocina lo ve de inmediato (la pantalla se actualiza cada segundo)
    r = cliente.get("/cocina", headers={"HX-Request": "true"})
    assert "#1" in r.text and "Gaseosa" in r.text and "Empezar" in r.text
    r = cliente.post("/cocina/1/avanzar")
    assert "Marcar listo" in r.text
    assert sesion.get(Pedido, 1).estado == "preparacion"

    r = cliente.get("/caja/turno/cerrar")
    assert "$58.000" in r.text  # base 50.000 + 8.000 en efectivo
    r = cliente.post("/caja/turno/cerrar")
    assert "Turno cerrado" in r.text
    assert "Abrir turno" in cliente.get("/caja").text


def test_cocina_solo_ve_cocina(cliente, sesion):
    entrar(cliente, sesion, "Cocina", "cocina")
    assert cliente.get("/cocina").status_code == 200
    assert cliente.get("/caja").status_code == 403
    assert cliente.get("/clientes").status_code == 403


def test_importar_web(cliente, sesion):
    from tests.test_importador_crm import CLIENTES
    entrar(cliente, sesion, "Admin", "admin")
    r = cliente.post("/importar", files={"archivo": ("Clientes.csv", CLIENTES, "text/csv")}, data={"tipo": ""})
    assert "Vista previa: Clientes" in r.text and "Confirmar e importar" in r.text
    assert sesion.exec(select(Cliente)).all() == []  # la vista previa no guarda
    import re
    token = re.search(r'name="token" value="(\w+)"', r.text).group(1)
    r = cliente.post("/importar/confirmar", data={"token": token, "tipo": "clientes", "nombre": "Clientes.csv"})
    assert r.status_code == 200 and "2 nuevas" in r.text
    assert len(sesion.exec(select(Cliente)).all()) == 2


def test_mantenimiento_impresoras(cliente, sesion, tmp_path, monkeypatch):
    from app import impresion as imp
    from app.models import ColaImpresion
    monkeypatch.setattr(imp, "ARCHIVO_CONFIG", tmp_path / "impresoras.json")
    monkeypatch.setattr(imp, "leer_config", lambda ruta=None: imp.json.loads((tmp_path / "impresoras.json").read_text()) if (tmp_path / "impresoras.json").exists() else {})
    monkeypatch.setattr(imp, "guardar_config", lambda c, ruta=None: (tmp_path / "impresoras.json").write_text(imp.json.dumps(c)))
    entrar(cliente, sesion, "Admin", "admin")
    cliente.post("/mantenimiento/impresoras", data={"nombre": "principal", "tipo": "windows", "destino": "POS-80", "ancho": "48"})
    r = cliente.get("/mantenimiento")
    assert "POS-80" in r.text and "Imprimir prueba" in r.text
    cliente.post("/mantenimiento/impresoras/prueba", data={"nombre": "principal"})
    t = sesion.exec(select(ColaImpresion)).one()
    assert t.documento == "prueba" and t.estado == "pendiente"
    cliente.post(f"/mantenimiento/cola/{t.id}/descartar")
    sesion.refresh(t)
    assert t.estado == "descartado"
