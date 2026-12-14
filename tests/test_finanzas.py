from datetime import date

import pytest

from app import finanzas as f
from app.models import CierreDiario, Gasto, Participacion, Periodo, Reparto, Socio


def test_dias_del_mes_respeta_febrero():
    # En Airtable la fórmula "Dias del mes" devolvía 31 siempre
    assert f.dias_del_mes("2026-02") == 28
    assert f.dias_del_mes("2024-02") == 29
    assert f.dias_del_mes("2026-04") == 30


def _datos(sesion):
    sesion.add_all([
        CierreDiario(fecha=date(2026, 2, 1), venta_bruta=1_000_000, venta_rappi=200_000, numero_ordenes=40),
        CierreDiario(fecha=date(2026, 2, 2), venta_bruta=3_000_000, numero_ordenes=60),
        CierreDiario(fecha=date(2026, 3, 1), venta_bruta=999_999),
        Gasto(fecha=date(2026, 2, 10), monto=1_500_000),
        Gasto(fecha=date(2026, 2, 28), monto=500_000),
        Gasto(fecha=date(2026, 3, 1), monto=77),
        Periodo(mes="2026-02", porcentaje_reserva=0.10),
    ])
    sesion.commit()


def test_resumen_mes(sesion):
    _datos(sesion)
    r = f.resumen_periodo(sesion, "2026-02", hoy=date(2026, 12, 14))
    assert r.ventas == 4_000_000  # Rappi no se suma otra vez
    assert r.gastos == 2_000_000
    assert r.utilidad_bruta == 2_000_000
    assert r.reserva == 200_000
    assert r.utilidad_distribuible == 1_800_000
    assert r.margen == pytest.approx(0.5)
    assert r.ratio_gastos == pytest.approx(0.5)
    assert r.burn_rate == pytest.approx(2_000_000 / 28)
    assert r.ticket_promedio == pytest.approx(40_000)
    assert r.proyeccion_ventas == pytest.approx(4_000_000)  # mes completo


def test_proyeccion_mes_en_curso(sesion):
    _datos(sesion)
    r = f.resumen_periodo(sesion, "2026-02", hoy=date(2026, 2, 14))
    assert r.proyeccion_ventas == pytest.approx(4_000_000 / 14 * 28)


def test_mes_vacio_no_divide_por_cero(sesion):
    r = f.resumen_periodo(sesion, "2030-01", hoy=date(2026, 1, 1))
    assert r.ventas == 0 and r.margen is None and r.ratio_gastos is None
    assert r.ticket_promedio is None and r.proyeccion_ventas is None


def _socios(sesion):
    a, b, c = Socio(nombre="A"), Socio(nombre="B"), Socio(nombre="C")
    sesion.add_all([a, b, c])
    sesion.flush()
    sesion.add_all([
        Participacion(socio_id=a.id, porcentaje=0.6, vigente_desde=date(2025, 1, 1)),
        Participacion(socio_id=b.id, porcentaje=0.2, vigente_desde=date(2025, 1, 1)),
        Participacion(socio_id=c.id, porcentaje=0.2, vigente_desde=date(2025, 1, 1)),
        # Cambio a mitad de enero de 2026: rige desde febrero
        Participacion(socio_id=a.id, porcentaje=0.5, vigente_desde=date(2026, 1, 10)),
        Participacion(socio_id=b.id, porcentaje=0.3, vigente_desde=date(2026, 1, 10)),
    ])
    sesion.commit()
    return a, b, c


def test_cambio_de_participacion_rige_mes_siguiente(sesion):
    a, b, c = _socios(sesion)
    assert f.participacion_vigente(sesion, a.id, "2026-01") == 0.6
    assert f.participacion_vigente(sesion, a.id, "2026-02") == 0.5
    assert f.participacion_vigente(sesion, b.id, "2026-02") == 0.3
    assert f.participacion_vigente(sesion, c.id, "2026-02") == 0.2


def test_reparto_y_cierre_de_mes(sesion):
    _datos(sesion)
    a, b, c = _socios(sesion)
    lineas = f.calcular_repartos(sesion, "2026-02")
    assert [l.monto for l in lineas] == [900_000, 540_000, 360_000]
    assert not any(l.fijado for l in lineas)

    f.cerrar_periodo(sesion, "2026-02")
    # Un gasto cargado tarde no cambia lo ya fijado
    sesion.add(Gasto(fecha=date(2026, 2, 15), monto=1_000_000))
    sesion.commit()
    lineas = f.calcular_repartos(sesion, "2026-02")
    assert [l.monto for l in lineas] == [900_000, 540_000, 360_000]
    assert all(l.fijado for l in lineas)
    with pytest.raises(ValueError):
        f.cerrar_periodo(sesion, "2026-02")


def test_reparto_respeta_porcentaje_guardado(sesion):
    # Enero 2026 se repartió 60/20/20 en Airtable: se respeta lo registrado
    _datos(sesion)
    a, b, c = _socios(sesion)
    p = sesion.exec(f.select(Periodo).where(Periodo.mes == "2026-02")).one()
    sesion.add(Reparto(periodo_id=p.id, socio_id=a.id, porcentaje_aplicado=0.6))
    sesion.commit()
    lineas = f.calcular_repartos(sesion, "2026-02")
    assert lineas[0].porcentaje == 0.6
