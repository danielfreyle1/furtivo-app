"""Clientes (CRM)."""
from datetime import date

from sqlmodel import Field, SQLModel


class Cliente(SQLModel, table=True):
    __tablename__ = "clientes"
    id: int | None = Field(default=None, primary_key=True)
    nombre: str
    telefono: str | None = Field(default=None, index=True)
    direccion: str | None = None
    documento: str | None = None
    email: str | None = None
    cumpleanos: date | None = None
    fecha_alta: date | None = None
    # Ley 1581 de 2012 (habeas data)
    consentimiento_datos: bool = False
    codigo_crm: str | None = Field(default=None, unique=True)
