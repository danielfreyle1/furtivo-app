"""Impresión ESC/POS con cola: ninguna comanda se pierde.

Cada documento (comanda, comprobante, cierre de caja) entra a la tabla cola_impresion.
Un proceso de fondo la revisa cada 2 segundos y envía lo pendiente, en orden. Si la
impresora está apagada o sin papel, el documento queda pendiente, se ve en Mantenimiento
y se reintenta solo.

Conexiones (datos/impresoras.json, se edita desde Mantenimiento):
- windows: impresora instalada en Windows con su driver (lo normal para una térmica USB).
           "destino" es el nombre de la impresora tal como aparece en Windows.
- red:     IP de la impresora (puerto 9100).
- usb:     USB directo sin driver, "destino" = "vid:pid" en hexadecimal (ej. 0416:5011).
- archivo: guarda lo que se imprimiría en datos/impresiones (para probar sin impresora).
"""
from __future__ import annotations

import json
import logging
import socket
import threading
from datetime import datetime
from pathlib import Path

from escpos.printer import Dummy
from sqlmodel import Session, select

from app.config import CARPETA_DATOS
from app.models import ColaImpresion, ahora
from app.models.base import local

log = logging.getLogger("furtivo.impresion")
ARCHIVO_CONFIG = CARPETA_DATOS / "impresoras.json"
CARPETA_ARCHIVO = CARPETA_DATOS / "impresiones"
TIPOS_CONEXION = ("windows", "red", "usb", "archivo")
NOMBRE_NEGOCIO = "FURTIVO"


# ----------------------------------------------------------------------------- configuración
def leer_config(ruta: Path = ARCHIVO_CONFIG) -> dict[str, dict]:
    if not ruta.exists():
        return {}
    return json.loads(ruta.read_text(encoding="utf-8"))


def guardar_config(config: dict[str, dict], ruta: Path = ARCHIVO_CONFIG) -> None:
    ruta.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")


def impresora_para(config: dict[str, dict], nombre: str | None) -> dict | None:
    """La impresora pedida; si no existe, la principal."""
    return config.get(nombre or "principal") or config.get("principal")


def impresoras_windows() -> list[str]:
    try:
        import win32print  # solo existe en Windows (pywin32)
    except ImportError:
        return []
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    return [p[2] for p in win32print.EnumPrinters(flags)]


# ----------------------------------------------------------------------------- formato
def _linea(ancho: int, izq: str, der: str) -> str:
    espacio = max(1, ancho - len(izq) - len(der))
    if len(izq) + len(der) + 1 > ancho:
        izq = izq[: ancho - len(der) - 1]
    return f"{izq}{' ' * espacio}{der}\n"


def _pesos(v: int) -> str:
    return "$" + f"{v:,}".replace(",", ".")


def generar(documento: str, datos: dict, ancho: int = 48) -> bytes:
    """Convierte un documento de la cola en bytes ESC/POS."""
    p = Dummy()
    if documento == "comanda":
        p.set(align="center", bold=True, double_height=True, double_width=True)
        p.text(f"#{datos['numero']}\n")
        p.set(align="center", bold=True, double_height=True)
        lugar = datos["tipo"].upper() + (f" {datos['mesa']}" if datos.get("mesa") else "")
        p.text(f"{lugar}\n")
        p.set(normal_textsize=True, align="center")
        p.text(f"{datos['hora']}\n" + "-" * ancho + "\n")
        for it in datos["items"]:
            p.set(align="left", bold=True, double_height=True)
            p.text(f"{it['cantidad']} x {it['producto']}\n")
            p.set(normal_textsize=True, bold=False)
            if it.get("modificadores"):
                p.text(f"   > {it['modificadores']}\n")
            if it.get("notas"):
                p.text(f"   * {it['notas']}\n")
        p.text("-" * ancho + "\n")
    elif documento == "comprobante":
        p.set(align="center", bold=True, double_height=True)
        p.text(f"{NOMBRE_NEGOCIO}\n")
        p.set(normal_textsize=True, align="center")
        p.text(f"Pedido #{datos['numero']} - {datos['fecha']}\n" + "-" * ancho + "\n")
        p.set(align="left")
        for it in datos["items"]:
            p.text(_linea(ancho, f"{it['cantidad']} {it['producto']}", _pesos(it["subtotal"])))
            if it.get("modificadores"):
                p.text(f"  {it['modificadores']}\n")
        p.text("-" * ancho + "\n")
        p.set(bold=True, double_height=True)
        p.text(_linea(ancho, "TOTAL", _pesos(datos["total"])))
        p.set(normal_textsize=True, bold=False)
        for pg in datos["pagos"]:
            p.text(_linea(ancho, pg["medio"].capitalize(), _pesos(pg["valor"])))
        p.set(align="center")
        p.text("\nDocumento interno, no es factura.\nGracias por tu compra\n")
    elif documento == "cierre_caja":
        p.set(align="center", bold=True, double_height=True)
        p.text("CIERRE DE CAJA\n")
        p.set(normal_textsize=True, align="left")
        p.text(f"Apertura: {datos['apertura']}\nCierre:   {datos['cierre']}\n" + "-" * ancho + "\n")
        for medio, v in datos["totales"].items():
            p.text(_linea(ancho, medio.capitalize(), _pesos(v)))
        p.text(_linea(ancho, "Base inicial", _pesos(datos["base"])))
        p.set(bold=True)
        p.text(_linea(ancho, "Efectivo esperado", _pesos(datos["efectivo_esperado"])))
        p.set(bold=False)
        p.text(f"Pedidos: {datos['pedidos']}\n")
    elif documento == "prueba":
        p.set(align="center", bold=True, double_height=True)
        p.text("PRUEBA DE IMPRESORA\n")
        p.set(normal_textsize=True)
        p.text(f"{NOMBRE_NEGOCIO}\n{datos.get('hora', '')}\nÑandú, salchipapa costeñita: OK\n")
        p.text("-" * ancho + "\n")
    else:
        raise ValueError(f"Documento desconocido: {documento}")
    p.cut()
    return p.output


# ----------------------------------------------------------------------------- envío
def enviar(impresora: dict, datos: bytes) -> None:
    tipo, destino = impresora.get("tipo"), (impresora.get("destino") or "").strip()
    if tipo == "windows":
        import win32print
        h = win32print.OpenPrinter(destino)
        try:
            win32print.StartDocPrinter(h, 1, ("Furtivo", None, "RAW"))
            win32print.StartPagePrinter(h)
            win32print.WritePrinter(h, datos)
            win32print.EndPagePrinter(h)
            win32print.EndDocPrinter(h)
        finally:
            win32print.ClosePrinter(h)
    elif tipo == "red":
        host, _, puerto = destino.partition(":")
        with socket.create_connection((host, int(puerto or 9100)), timeout=5) as s:
            s.sendall(datos)
    elif tipo == "usb":
        from escpos.printer import Usb
        vid, pid = (int(x, 16) for x in destino.split(":"))
        u = Usb(vid, pid)
        try:
            u._raw(datos)
        finally:
            u.close()
    elif tipo == "archivo":
        CARPETA_ARCHIVO.mkdir(parents=True, exist_ok=True)
        ruta = CARPETA_ARCHIVO / f"{datetime.now():%Y%m%d_%H%M%S_%f}.bin"
        ruta.write_bytes(datos)
    else:
        raise RuntimeError("Impresora sin configurar: configúrala en Mantenimiento")


# ----------------------------------------------------------------------------- cola
def encolar(sesion: Session, documento: str, datos: dict, impresora: str = "principal",
            pedido_id: int | None = None) -> ColaImpresion:
    trabajo = ColaImpresion(documento=documento, pedido_id=pedido_id, impresora=impresora,
                            contenido_json=json.dumps(datos, ensure_ascii=False))
    sesion.add(trabajo)
    return trabajo


def procesar_cola(sesion: Session, config: dict | None = None, enviar_fn=enviar) -> int:
    """Envía lo pendiente en orden. Si una impresora falla, sus siguientes trabajos esperan
    (para no imprimir comandas desordenadas). Devuelve cuántos se imprimieron."""
    config = leer_config() if config is None else config
    pendientes = sesion.exec(
        select(ColaImpresion).where(ColaImpresion.estado.in_(("pendiente", "error"))).order_by(ColaImpresion.id)
    ).all()
    caidas: set[str] = set()
    impresos = 0
    for t in pendientes:
        imp = impresora_para(config, t.impresora)
        clave = json.dumps(imp, sort_keys=True) if imp else "ninguna"
        if clave in caidas:
            continue
        try:
            if imp is None:
                raise RuntimeError("Impresora sin configurar: configúrala en Mantenimiento")
            enviar_fn(imp, generar(t.documento, json.loads(t.contenido_json), int(imp.get("ancho", 48))))
        except Exception as e:  # impresora apagada, sin papel, desconectada...
            t.intentos += 1
            t.estado, t.error = "error", str(e)[:300]
            caidas.add(clave)
            if t.intentos in (1, 10, 100):
                log.warning("No se pudo imprimir %s #%s: %s", t.documento, t.id, e)
        else:
            t.estado, t.error = "impreso", None
            impresos += 1
        sesion.add(t)
        sesion.commit()
    return impresos


class TrabajadorImpresion:
    """Hilo de fondo que procesa la cola cada `intervalo` segundos."""

    def __init__(self, motor, intervalo: float = 2.0):
        self.motor, self.intervalo = motor, intervalo
        self._parar = threading.Event()
        self._hilo = threading.Thread(target=self._bucle, name="impresion", daemon=True)

    def iniciar(self) -> None:
        self._hilo.start()

    def detener(self) -> None:
        self._parar.set()
        self._hilo.join(timeout=5)

    def _bucle(self) -> None:
        while not self._parar.is_set():
            try:
                with Session(self.motor) as sesion:
                    procesar_cola(sesion)
            except Exception:
                log.exception("Error en la cola de impresión")
            self._parar.wait(self.intervalo)


def datos_comprobante(pedido, items, pagos) -> dict:
    return {"numero": pedido.numero, "fecha": local(pedido.fecha_hora).strftime("%Y-%m-%d %H:%M"), "total": pedido.total,
            "items": [{"cantidad": i.cantidad, "producto": i.descripcion, "modificadores": i.modificadores,
                       "subtotal": i.cantidad * i.precio_unitario} for i in items],
            "pagos": [{"medio": p.medio, "valor": p.valor} for p in pagos]}


def hora_actual() -> str:
    return ahora().strftime("%Y-%m-%d %H:%M:%S")


