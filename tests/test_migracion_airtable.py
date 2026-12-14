"""Pruebas de la migración con registros de ejemplo con la misma forma que devuelve Airtable."""
from datetime import date

from sqlmodel import select

from app.migracion_airtable import F, Ajustes, migrar
from app.models import CategoriaGasto, CierreDiario, Gasto, Periodo, Proveedor, Reparto, Socio
from app import finanzas


def reg(rid, creado="2026-01-01T00:00:00.000Z", **campos):
    return {"id": rid, "createdTime": creado, "fields": {F[k]: v for k, v in campos.items()}}


def datos_base():
    return {
        "periodos": [
            reg("recPerMar", per_nombre="Marzo 2025", per_inicio="2025-03-01", per_ventas=1_200_421.01,
                per_gastos=300_000),
            reg("recPerVacio"),
        ],
        "cierres": [
            reg("recC1", cie_fecha="2025-03-25", cie_venta=1_200_000.0, cie_rappi=100_000.0, cie_ordenes=30),
            reg("recC2", cie_fecha="2025-03-26", cie_venta=421.01, cie_ordenes=12),
            reg("recC2dup", "2026-02-01T00:00:00.000Z", cie_fecha="2025-03-26", cie_venta=999.0),
        ],
        "gastos": [
            reg("recG1", gas_fecha="2025-03-02", gas_manual=100_000.0, gas_categoria={"name": "Insumos"},
                gas_subcategoria={"name": "Pan"}, gas_proveedor=["recP1"], gas_operacion={"name": " Manual"},
                gas_periodo=["recPerMar"]),
            # Manual y OCR a la vez: Airtable lo contaba doble
            reg("recG2", gas_fecha="2025-03-05", gas_manual=150_000.0, gas_ocr=150_000.0,
                gas_categoria={"name": "Categoria"}, gas_proveedor=["recP2"], gas_proveedor_ia=["recP3"]),
            reg("recG3", gas_fecha="2025-03-31", gas_ocr=50_000.4, gas_subcategoria={"name": "Domicilio"},
                gas_categoria={"name": "Operacional"}),
            reg("recG4", gas_fecha="2025-03-31"),
        ],
        "repartos": [
            reg("recR1", rep_periodo=["recPerMar"], rep_socio=["recS1"], rep_pct=0.6,
                rep_regalias=123_456.7, rep_desembolsado=True),
            reg("recR2", rep_periodo=["recPerMar"], rep_socio=["recS2"], rep_pct=0.4, rep_regalias=1.0),
        ],
        "proveedores": [
            reg("recP1", pro_nombre="Fadel"), reg("recP2", pro_nombre="Fadel SAS"),
            reg("recP3", pro_nombre="Gasolina"), reg("recP4"),
        ],
        "socios": [
            reg("recS1", soc_nombre="Socio A", soc_cuenta=123456789.0, soc_activo=True),
            reg("recS2", soc_nombre="Socio B", soc_cuenta=12345.5, soc_activo=True),
        ],
        "historial": [reg("recH1", his_fecha="2025-01-01", his_socio=["recS1"], his_pct=0.6)],
        "colaboradores": [reg("recCol1", col_nombre="Ana", col_cedula=1012345678)],
    }


def ajustes_ejemplo():
    a = Ajustes(proveedores={"Fadel": "Fadel SAS", "Gasolina": "-"}, omitir={"recC2dup"})
    a.correcciones["recC2"]["venta_bruta"] = "$421.010"
    return a


def test_migracion_completa(sesion):
    rep = migrar(sesion, datos_base(), ajustes_ejemplo())

    # Periodos: el vacío se descarta
    assert sesion.exec(select(Periodo.mes)).all() == ["2025-03"]

    # Cierres: corrección aplicada, duplicado omitido, Rappi solo informativo
    cierres = sesion.exec(select(CierreDiario).order_by(CierreDiario.fecha)).all()
    assert [(c.fecha, c.venta_bruta) for c in cierres] == [(date(2025, 3, 25), 1_200_000), (date(2025, 3, 26), 421_010)]

    # Gastos: un solo monto, origen, proveedores unificados
    g = {x.airtable_id: x for x in sesion.exec(select(Gasto))}
    assert g["recG2"].monto == 150_000 and g["recG2"].origen_monto == "manual"
    assert g["recG3"].monto == 50_000 and g["recG3"].origen_monto == "ocr"
    assert g["recG4"].monto == 0
    fadel = sesion.exec(select(Proveedor).where(Proveedor.razon_social == "Fadel SAS")).one()
    assert g["recG1"].proveedor_id == g["recG2"].proveedor_id == fadel.id
    assert sesion.exec(select(Proveedor.razon_social)).all() == ["Fadel SAS"]

    # Categorías: relleno "Categoria" = vacío; "Domicilio" -> "Domicilios" bajo su categoría
    assert g["recG2"].categoria_id is None
    sub = sesion.get(CategoriaGasto, g["recG3"].subcategoria_id)
    assert sub.nombre == "Domicilios" and sesion.get(CategoriaGasto, sub.padre_id).nombre == "Operacional"

    # Socios: cuenta como texto; reparto pagado queda fijo, el no pagado se recalcula
    assert sesion.exec(select(Socio).where(Socio.nombre == "Socio A")).one().numero_cuenta == "123456789"
    reps = {r.airtable_id: r for r in sesion.exec(select(Reparto))}
    assert reps["recR1"].monto_fijado == 123_457 and reps["recR1"].desembolsado
    assert reps["recR2"].monto_fijado is None

    r = finanzas.resumen_periodo(sesion, "2025-03")
    assert r.ventas == 1_621_010 and r.gastos == 300_000

    textos = "\n".join(f"{k}: {v}" for k, v in rep.avisos.items())
    assert "recG2" in textos  # manual + OCR
    assert "Números de cuenta con decimales" in textos
    assert "2025-03 ventas" in textos  # diferencia esperada por la corrección
    assert rep.contadores["gastos sin proveedor"] == 2


def test_migracion_repetida_no_duplica(sesion):
    datos = datos_base()
    migrar(sesion, datos, ajustes_ejemplo())
    # Segunda corrida: un gasto cambia y otro se borró en Airtable
    datos["gastos"][0]["fields"][F["gas_manual"]] = 110_000.0
    datos["gastos"].pop()
    rep = migrar(sesion, datos, ajustes_ejemplo())
    assert len(sesion.exec(select(Gasto)).all()) == 3
    assert sesion.exec(select(Gasto).where(Gasto.airtable_id == "recG1")).one().monto == 110_000
    assert len(sesion.exec(select(CierreDiario)).all()) == 2
    assert len(sesion.exec(select(Periodo)).all()) == 1
    assert rep.contadores["gastos borrados (ya no están en Airtable u omitidos)"] == 1


def test_duplicado_sin_resolver_se_reporta(sesion):
    rep = migrar(sesion, datos_base(), Ajustes())
    assert len(sesion.exec(select(CierreDiario)).all()) == 2
    assert any("Cierres repetidos" in k for k in rep.avisos)
    assert any("sospechosamente bajas" in k for k in rep.avisos)
