"""Operación: usuarios, colaboradores, cola de impresión e importaciones."""
from datetime import date, datetime

from sqlmodel import Field, SQLModel

from app.models.base import ahora


class Usuario(SQLModel, table=True):
    __tablename__ = "usuarios"
    id: int | None = Field(default=None, primary_key=True)
    nombre: str = Field(unique=True)
    rol: str = "caja"  # admin | caja | cocina
    pin_hash: str
    activo: bool = True


class Colaborador(SQLModel, table=True):
    """Datos personales: solo visibles para admin."""
    __tablename__ = "colaboradores"
    id: int | None = Field(default=None, primary_key=True)
    nombre: str
    cedula: str | None = None
    email: str | None = None
    celular: str | None = None
    fecha_ingreso: date | None = None
    fecha_salida: date | None = None
    banco: str | None = None
    numero_cuenta: str | None = None
    airtable_id: str | None = Field(default=None, unique=True)


class ColaImpresion(SQLModel, table=True):
    __tablename__ = "cola_impresion"
    id: int | None = Field(default=None, primary_key=True)
    documento: str  # comanda | comprobante | cierre_caja
    pedido_id: int | None = Field(default=None, foreign_key="pedidos.id")
    impresora: str = "principal"
    contenido_json: str
    estado: str = Field(default="pendiente", index=True)  # pendiente | impreso | error
    intentos: int = 0
    error: str | None = None
    creado: datetime = Field(default_factory=ahora)


class Importacion(SQLModel, table=True):
    __tablename__ = "importaciones"
    id: int | None = Field(default=None, primary_key=True)
    origen: str  # airtable | crm_ventas | crm_clientes | ...
    archivo: str | None = None
    fecha: datetime = Field(default_factory=ahora)
    filas_leidas: int = 0
    insertadas: int = 0
    actualizadas: int = 0
    duplicadas: int = 0
    errores: int = 0
    detalle: str | None = None
