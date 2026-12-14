"""Cálculos financieros que hoy hace Airtable, ahora en Python.

Reglas (validadas con Daniel):
- Ventas del mes = suma de la venta bruta de los cierres del mes (Rappi ya va dentro).
- Gastos del mes = suma del monto de los gastos cuya fecha cae en el mes.
- Utilidad bruta = ventas - gastos; reserva = utilidad x % de reserva;
  utilidad distribuible = utilidad - reserva.
- Un cambio de participación rige desde el mes siguiente: se usa el % vigente el día 1.
- Divisiones protegidas contra cero.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func
from sqlmodel import Session, select

from app.config import RESERVA_POR_DEFECTO
from app.models import CierreDiario, Gasto, Participacion, Periodo, Reparto, Socio, ahora


def rango_mes(mes: str) -> tuple[date, date]:
    """'2026-02' -> (2026-02-01, 2026-02-28)."""
    anio, m = (int(x) for x in mes.split("-"))
    return date(anio, m, 1), date(anio, m, calendar.monthrange(anio, m)[1])


def mes_de(fecha: date) -> str:
    return f"{fecha.year:04d}-{fecha.month:02d}"


def dias_del_mes(mes: str) -> int:
    inicio, fin = rango_mes(mes)
    return fin.day


def dividir(a: float, b: float) -> float | None:
    return a / b if b else None


@dataclass
class ResumenPeriodo:
    mes: str
    ventas: int
    gastos: int
    porcentaje_reserva: float
    numero_ordenes: int
    dias_con_cierre: int
    dias_mes: int
    dias_transcurridos: int

    @property
    def utilidad_bruta(self) -> int:
        return self.ventas - self.gastos

    @property
    def reserva(self) -> int:
        return round(self.utilidad_bruta * self.porcentaje_reserva)

    @property
    def utilidad_distribuible(self) -> int:
        return self.utilidad_bruta - self.reserva

    @property
    def margen(self) -> float | None:
        return dividir(self.utilidad_bruta, self.ventas)

    @property
    def ratio_gastos(self) -> float | None:
        return dividir(self.gastos, self.ventas)

    @property
    def burn_rate(self) -> float:
        """Cuánto cuesta existir cada día."""
        return self.gastos / self.dias_mes

    @property
    def ticket_promedio(self) -> float | None:
        return dividir(self.ventas, self.numero_ordenes)

    @property
    def proyeccion_ventas(self) -> float | None:
        """Ventas ÷ días transcurridos × días del mes."""
        if not self.dias_transcurridos:
            return None
        return self.ventas / self.dias_transcurridos * self.dias_mes


def resumen_periodo(sesion: Session, mes: str, hoy: date | None = None) -> ResumenPeriodo:
    inicio, fin = rango_mes(mes)
    hoy = hoy or date.today()

    ventas, ordenes, dias = sesion.exec(
        select(
            func.coalesce(func.sum(CierreDiario.venta_bruta), 0),
            func.coalesce(func.sum(CierreDiario.numero_ordenes), 0),
            func.count(CierreDiario.id),
        ).where(CierreDiario.fecha >= inicio, CierreDiario.fecha <= fin)
    ).one()
    gastos = sesion.exec(
        select(func.coalesce(func.sum(Gasto.monto), 0)).where(
            Gasto.fecha >= inicio, Gasto.fecha <= fin
        )
    ).one()
    periodo = sesion.exec(select(Periodo).where(Periodo.mes == mes)).first()
    pct = periodo.porcentaje_reserva if periodo else RESERVA_POR_DEFECTO

    if hoy < inicio:
        transcurridos = 0
    elif hoy > fin:
        transcurridos = fin.day
    else:
        transcurridos = hoy.day

    return ResumenPeriodo(
        mes=mes, ventas=int(ventas), gastos=int(gastos), porcentaje_reserva=pct,
        numero_ordenes=int(ordenes), dias_con_cierre=int(dias),
        dias_mes=fin.day, dias_transcurridos=transcurridos,
    )


def participacion_vigente(sesion: Session, socio_id: int, mes: str) -> float:
    """% del socio vigente el día 1 del mes (un cambio rige desde el mes siguiente)."""
    dia1, _ = rango_mes(mes)
    fila = sesion.exec(
        select(Participacion)
        .where(Participacion.socio_id == socio_id, Participacion.vigente_desde <= dia1)
        .order_by(Participacion.vigente_desde.desc(), Participacion.id.desc())
    ).first()
    return fila.porcentaje if fila else 0.0


@dataclass
class LineaReparto:
    socio: Socio
    porcentaje: float
    monto: int
    fijado: bool
    desembolsado: bool


def calcular_repartos(sesion: Session, mes: str) -> list[LineaReparto]:
    """Reparto del mes por socio. Si el mes está cerrado, usa los montos fijados."""
    resumen = resumen_periodo(sesion, mes)
    periodo = sesion.exec(select(Periodo).where(Periodo.mes == mes)).first()
    guardados: dict[int, Reparto] = {}
    if periodo:
        for r in sesion.exec(select(Reparto).where(Reparto.periodo_id == periodo.id)):
            guardados[r.socio_id] = r

    lineas = []
    for socio in sesion.exec(select(Socio).order_by(Socio.id)):
        r = guardados.get(socio.id)
        if r is None and not socio.activo:
            continue
        pct = r.porcentaje_aplicado if r else participacion_vigente(sesion, socio.id, mes)
        if r and r.monto_fijado is not None:
            monto, fijado = r.monto_fijado, True
        else:
            monto, fijado = round(resumen.utilidad_distribuible * pct), False
        lineas.append(LineaReparto(socio, pct, monto, fijado, bool(r and r.desembolsado)))
    return lineas


def obtener_o_crear_periodo(sesion: Session, mes: str) -> Periodo:
    periodo = sesion.exec(select(Periodo).where(Periodo.mes == mes)).first()
    if periodo is None:
        periodo = Periodo(mes=mes, porcentaje_reserva=RESERVA_POR_DEFECTO)
        sesion.add(periodo)
        sesion.flush()
    return periodo


def cerrar_periodo(sesion: Session, mes: str) -> Periodo:
    """Fija el reparto del mes: un gasto cargado tarde ya no cambia lo pagado."""
    periodo = obtener_o_crear_periodo(sesion, mes)
    if periodo.cerrado:
        raise ValueError(f"El periodo {mes} ya está cerrado")
    for linea in calcular_repartos(sesion, mes):
        r = sesion.exec(
            select(Reparto).where(Reparto.periodo_id == periodo.id, Reparto.socio_id == linea.socio.id)
        ).first()
        if r is None:
            r = Reparto(periodo_id=periodo.id, socio_id=linea.socio.id, porcentaje_aplicado=linea.porcentaje)
        r.monto_fijado = linea.monto
        sesion.add(r)
    periodo.cerrado = True
    periodo.fecha_cierre = ahora()
    sesion.add(periodo)
    sesion.commit()
    return periodo


def meses_con_datos(sesion: Session) -> list[str]:
    fechas = set(sesion.exec(select(CierreDiario.fecha)).all()) | set(sesion.exec(select(Gasto.fecha)).all())
    meses = {mes_de(f) for f in fechas} | set(sesion.exec(select(Periodo.mes)).all())
    return sorted(meses)
