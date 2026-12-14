"""Finanzas: lo que hoy vive en la base "Panel Furtivo" de Airtable.

Montos en pesos enteros. Ventas, gastos y utilidad de un mes NO se guardan:
se calculan en app/finanzas.py a partir de cierres y gastos.
"""
from datetime import date, datetime

from sqlmodel import Field, SQLModel

from app.models.base import ahora


class Periodo(SQLModel, table=True):
    __tablename__ = "periodos"
    id: int | None = Field(default=None, primary_key=True)
    mes: str = Field(unique=True, description="AAAA-MM", regex=r"^\d{4}-\d{2}$")
    porcentaje_reserva: float = 0.10
    cerrado: bool = False
    fecha_cierre: datetime | None = None
    airtable_id: str | None = Field(default=None, unique=True)


class CierreDiario(SQLModel, table=True):
    __tablename__ = "cierres_diarios"
    id: int | None = Field(default=None, primary_key=True)
    fecha: date = Field(unique=True, index=True)  # un solo cierre por día
    venta_bruta: int = 0  # incluye Rappi
    venta_rappi: int | None = None  # solo informativo: ya está dentro de venta_bruta
    desembolso_nomaad: int | None = None
    desembolso_rappi: int | None = None
    numero_ordenes: int | None = None
    archivo_pdf: str | None = None
    airtable_id: str | None = Field(default=None, unique=True)


class Proveedor(SQLModel, table=True):
    __tablename__ = "proveedores"
    id: int | None = Field(default=None, primary_key=True)
    razon_social: str = Field(unique=True)
    nit: str | None = None
    tipo: str | None = None
    descripcion: str | None = None
    emite_factura_electronica: bool | None = None
    tiempo_entrega_dias: int | None = None
    dias_pedido: str | None = None  # ej. "lun,jue"
    activo: bool = True


class CategoriaGasto(SQLModel, table=True):
    __tablename__ = "categorias_gasto"
    id: int | None = Field(default=None, primary_key=True)
    nombre: str
    # Las subcategorías cuelgan de una categoría; las categorías no tienen padre
    padre_id: int | None = Field(default=None, foreign_key="categorias_gasto.id")


class Gasto(SQLModel, table=True):
    __tablename__ = "gastos"
    id: int | None = Field(default=None, primary_key=True)
    fecha: date = Field(index=True)  # el mes del gasto sale de esta fecha
    fecha_factura: date | None = None
    categoria_id: int | None = Field(default=None, foreign_key="categorias_gasto.id")
    subcategoria_id: int | None = Field(default=None, foreign_key="categorias_gasto.id")
    proveedor_id: int | None = Field(default=None, foreign_key="proveedores.id", index=True)
    descripcion: str | None = None
    monto: int = 0  # un solo monto por gasto
    origen_monto: str = "manual"  # manual | ocr
    operacion: str | None = None
    archivo_factura: str | None = None
    registrado_por: str | None = None
    creado: datetime = Field(default_factory=ahora)
    airtable_id: str | None = Field(default=None, unique=True)
