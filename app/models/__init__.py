"""Tablas de la Fase 1. Importar este paquete registra todas las tablas."""
from app.models.base import ahora
from app.models.catalogo import Categoria, Modificador, Producto
from app.models.clientes import Cliente
from app.models.finanzas import CategoriaGasto, CierreDiario, Gasto, Periodo, Proveedor
from app.models.operacion import ColaImpresion, Colaborador, Importacion, Usuario
from app.models.socios import Participacion, Reparto, Socio
from app.models.ventas import Pago, Pedido, PedidoItem, TurnoCaja, VentaProductoDia

__all__ = [
    "ahora", "Categoria", "Producto", "Modificador", "Cliente", "CategoriaGasto",
    "CierreDiario", "Gasto", "Periodo", "Proveedor", "ColaImpresion", "Colaborador",
    "Importacion", "Usuario", "Participacion", "Reparto", "Socio", "Pago", "Pedido",
    "PedidoItem", "TurnoCaja", "VentaProductoDia",
]
