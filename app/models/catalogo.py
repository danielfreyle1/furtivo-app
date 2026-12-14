"""Catálogo: categorías de producto, productos y modificadores."""
from sqlmodel import Field, SQLModel


class Categoria(SQLModel, table=True):
    __tablename__ = "categorias"
    id: int | None = Field(default=None, primary_key=True)
    nombre: str = Field(unique=True)
    orden: int = 0
    # Impresora a la que van las comandas de esta categoría (ej. "cocina")
    impresora_destino: str | None = None


class Producto(SQLModel, table=True):
    __tablename__ = "productos"
    id: int | None = Field(default=None, primary_key=True)
    nombre: str
    categoria_id: int | None = Field(default=None, foreign_key="categorias.id")
    precio: int = Field(ge=0, description="Pesos, sin decimales")
    activo: bool = True
    codigo_crm: str | None = Field(default=None, unique=True, description="Código en el CRM anterior")


class Modificador(SQLModel, table=True):
    __tablename__ = "modificadores"
    id: int | None = Field(default=None, primary_key=True)
    producto_id: int = Field(foreign_key="productos.id", index=True)
    nombre: str  # "sin cebolla", "extra queso"
    ajuste_precio: int = 0
