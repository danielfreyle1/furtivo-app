"""Ventas: pedidos, ítems, pagos y turnos de caja."""
from datetime import datetime

from datetime import date

from sqlmodel import Field, SQLModel, UniqueConstraint

from app.models.base import ahora


class TurnoCaja(SQLModel, table=True):
    __tablename__ = "turnos_caja"
    id: int | None = Field(default=None, primary_key=True)
    apertura: datetime = Field(default_factory=ahora)
    cierre: datetime | None = None
    base: int = 0
    usuario_id: int | None = Field(default=None, foreign_key="usuarios.id")
    # Totales por medio de pago al cerrar, como JSON {"efectivo": 120000, ...}
    totales_json: str | None = None


class Pedido(SQLModel, table=True):
    __tablename__ = "pedidos"
    id: int | None = Field(default=None, primary_key=True)
    numero: int = Field(index=True)
    fecha_hora: datetime = Field(default_factory=ahora, index=True)
    tipo: str = "mesa"  # mesa | llevar | domicilio
    mesa: str | None = None
    estado: str = "recibido"  # recibido | preparacion | listo | entregado | anulado
    cliente_id: int | None = Field(default=None, foreign_key="clientes.id")
    turno_id: int | None = Field(default=None, foreign_key="turnos_caja.id")
    total: int = 0
    origen: str = "nuevo"  # nuevo | importado
    codigo_crm: str | None = Field(default=None, unique=True)


class PedidoItem(SQLModel, table=True):
    __tablename__ = "pedido_items"
    id: int | None = Field(default=None, primary_key=True)
    pedido_id: int = Field(foreign_key="pedidos.id", index=True)
    producto_id: int | None = Field(default=None, foreign_key="productos.id")
    descripcion: str  # nombre del producto al momento de la venta
    cantidad: int = 1
    precio_unitario: int = 0
    modificadores: str | None = None  # texto legible: "sin cebolla, extra queso"
    notas: str | None = None


class Pago(SQLModel, table=True):
    __tablename__ = "pagos"
    id: int | None = Field(default=None, primary_key=True)
    pedido_id: int = Field(foreign_key="pedidos.id", index=True)
    medio: str  # efectivo | tarjeta | nequi | ...
    valor: int


class VentaProductoDia(SQLModel, table=True):
    """Ventas históricas del CRM anterior: unidades y valor por artículo y día (sin pedidos)."""
    __tablename__ = "ventas_producto_dia"
    __table_args__ = (UniqueConstraint("fecha", "articulo", "detalle"),)
    id: int | None = Field(default=None, primary_key=True)
    fecha: date = Field(index=True)
    articulo: str
    detalle: str = ""  # lo que se escribió en la venta: "SALCHIPAPA   SIN PIÑA"
    producto_id: int | None = Field(default=None, foreign_key="productos.id", index=True)
    unidades: float = 0
    total: int = 0
    total_con_descuento: int = 0
