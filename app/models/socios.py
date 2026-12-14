"""Socios, su participación en el tiempo y el reparto mensual de utilidades."""
from datetime import date

from sqlmodel import Field, SQLModel, UniqueConstraint


class Socio(SQLModel, table=True):
    __tablename__ = "socios"
    id: int | None = Field(default=None, primary_key=True)
    nombre: str = Field(unique=True)
    banco: str | None = None
    numero_cuenta: str | None = None  # texto: conserva ceros iniciales
    activo: bool = True
    airtable_id: str | None = Field(default=None, unique=True)


class Participacion(SQLModel, table=True):
    """Porcentaje de un socio desde una fecha. Rige desde el mes siguiente."""
    __tablename__ = "participaciones"
    id: int | None = Field(default=None, primary_key=True)
    socio_id: int = Field(foreign_key="socios.id", index=True)
    porcentaje: float = Field(ge=0, le=1)
    vigente_desde: date
    nota: str | None = None
    airtable_id: str | None = Field(default=None, unique=True)


class Reparto(SQLModel, table=True):
    __tablename__ = "repartos"
    __table_args__ = (UniqueConstraint("periodo_id", "socio_id"),)
    id: int | None = Field(default=None, primary_key=True)
    periodo_id: int = Field(foreign_key="periodos.id", index=True)
    socio_id: int = Field(foreign_key="socios.id")
    porcentaje_aplicado: float
    # Se fija al cerrar el mes; mientras esté vacío, se calcula en vivo
    monto_fijado: int | None = None
    desembolsado: bool = False
    fecha_pago: date | None = None
    airtable_id: str | None = Field(default=None, unique=True)
