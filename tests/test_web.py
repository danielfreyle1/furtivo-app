from datetime import date

from fastapi.testclient import TestClient

from app.db import obtener_sesion
from app.main import app, pesos
from app.models import CierreDiario, Gasto, Participacion, Socio


def test_formato_pesos():
    assert pesos(1234567) == "$1.234.567"
    assert pesos(-12943) == "-$12.943"
    assert pesos(None) == "—"


def test_paginas_finanzas(sesion):
    s = Socio(nombre="Socio A")
    sesion.add(s)
    sesion.flush()
    sesion.add_all([
        Participacion(socio_id=s.id, porcentaje=1.0, vigente_desde=date(2025, 1, 1)),
        CierreDiario(fecha=date(2026, 2, 1), venta_bruta=1_000_000, numero_ordenes=10),
        Gasto(fecha=date(2026, 2, 2), monto=400_000),
    ])
    sesion.commit()
    app.dependency_overrides[obtener_sesion] = lambda: sesion
    try:
        c = TestClient(app)
        r = c.get("/finanzas")
        assert r.status_code == 200 and "Febrero 2026" in r.text and "$600.000" in r.text
        r = c.get("/finanzas/2026-02")
        assert r.status_code == 200 and "Socio A" in r.text and "$540.000" in r.text
    finally:
        app.dependency_overrides.clear()
