"""Importador de los CSV que exporta el CRM anterior.

Dos tipos de archivo:
- ventas: "Venta artículos" (Articulo; Detalle Venta; Fecha; Unidades; Total; Total con descuento)
  Son ventas por artículo y por día, sin número de pedido.
- clientes: "Clientes" (Código; Nombre Cliente; Teléfono; Dirección; E-Mail; Cumpleaños; Fecha Primera Compra)

Flujo: `analizar()` lee el archivo y muestra qué pasaría sin guardar nada (vista previa);
`aplicar()` guarda. Importar el mismo archivo dos veces no duplica: las ventas se identifican por
(fecha, artículo, detalle) y los clientes por teléfono.
"""
from __future__ import annotations

import csv
import io
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlmodel import Session, select

from app.models import CierreDiario, Cliente, Importacion, Producto, VentaProductoDia

TIPOS = {"ventas": "Ventas por artículo", "clientes": "Clientes"}

# Nombres de columna aceptados (sin tildes, en minúscula) -> campo interno
COLUMNAS = {
    "ventas": {
        "articulo": ["articulo", "producto", "item"],
        "detalle": ["detalle venta", "detalle", "descripcion"],
        "fecha": ["fecha", "fecha venta"],
        "unidades": ["unidades", "cantidad"],
        "total": ["total", "valor"],
        "total_con_descuento": ["total con descuento", "total neto", "neto"],
    },
    "clientes": {
        "codigo": ["codigo", "id"],
        "nombre": ["nombre cliente", "nombre", "cliente"],
        "telefono": ["telefono", "celular", "movil"],
        "direccion": ["direccion"],
        "email": ["e-mail", "email", "correo"],
        "cumpleanos": ["cumpleanos", "fecha nacimiento"],
        "primera_compra": ["fecha primera compra", "primera compra", "fecha alta"],
    },
}
OBLIGATORIAS = {"ventas": ["articulo", "fecha", "unidades", "total"], "clientes": ["nombre", "telefono"]}


def _sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").lower().strip()


def leer_texto(contenido: bytes) -> str:
    """El CRM exporta en Latin-1 (Windows); Excel a veces guarda en UTF-8 con BOM."""
    for cod in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return contenido.decode(cod)
        except UnicodeDecodeError:
            continue
    raise ValueError("No se pudo leer el archivo")


def leer_filas(contenido: bytes) -> tuple[list[str], list[dict[str, str]]]:
    texto = leer_texto(contenido)
    primera = texto.split("\n", 1)[0]
    sep = ";" if primera.count(";") >= primera.count(",") else ","
    lector = csv.DictReader(io.StringIO(texto), delimiter=sep)
    filas = list(lector)
    return list(lector.fieldnames or []), filas


def detectar_tipo(encabezados: list[str]) -> str | None:
    norm = {_sin_tildes(h) for h in encabezados}
    if "articulo" in norm or "detalle venta" in norm:
        return "ventas"
    if "nombre cliente" in norm or ("telefono" in norm and "direccion" in norm):
        return "clientes"
    return None


def mapear_columnas(tipo: str, encabezados: list[str]) -> tuple[dict[str, str], list[str]]:
    """Devuelve (campo interno -> encabezado del archivo, obligatorias que faltan)."""
    por_norm = {_sin_tildes(h): h for h in encabezados}
    mapa = {}
    for campo, alias in COLUMNAS[tipo].items():
        for a in alias:
            if a in por_norm:
                mapa[campo] = por_norm[a]
                break
    faltan = [c for c in OBLIGATORIAS[tipo] if c not in mapa]
    return mapa, faltan


def _numero(texto: str | None) -> float:
    """'1.234,50' -> 1234.5 (formato colombiano)."""
    t = (texto or "").strip().replace("$", "").replace(" ", "")
    if not t:
        return 0.0
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") >= 1 and len(t.rsplit(".", 1)[1]) == 3:
        t = t.replace(".", "")
    return float(t)


def _fecha(texto: str | None) -> date | None:
    t = (texto or "").strip()
    if not t:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"fecha no válida: {t!r}")


def _limpiar(texto: str | None) -> str:
    return re.sub(r"\s+", " ", (texto or "")).strip()


def normalizar_telefono(texto: str | None) -> str | None:
    digitos = re.sub(r"\D", "", texto or "")
    if len(digitos) == 12 and digitos.startswith("57"):
        digitos = digitos[2:]
    return digitos or None


def telefono_valido(tel: str | None) -> bool:
    """Celular colombiano (3XXXXXXXXX) o fijo con indicativo (60XXXXXXXX)."""
    return bool(tel) and bool(re.fullmatch(r"(3\d{9}|60\d{8})", tel))


def limpiar_nombre(texto: str | None) -> str:
    return _limpiar(texto).lstrip("-:.,;* ").strip()


def limpiar_direccion(texto: str | None) -> str | None:
    partes = [p.strip().lstrip("-:").strip() for p in (texto or "").splitlines()]
    d = ", ".join(p for p in partes if p)
    return d or None


# ----------------------------------------------------------------------------- resultado
@dataclass
class Analisis:
    tipo: str
    columnas: dict[str, str]
    faltan: list[str]
    filas_leidas: int = 0
    nuevas: int = 0
    actualizadas: int = 0
    duplicadas: int = 0
    errores: list[str] = field(default_factory=list)
    avisos: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    muestra: list[dict] = field(default_factory=list)
    resumen: dict = field(default_factory=dict)
    registros: list[dict] = field(default_factory=list)  # filas ya limpias, listas para guardar

    @property
    def valido(self) -> bool:
        return not self.faltan

    def como_markdown(self) -> str:
        l = [f"# Importación de {TIPOS[self.tipo].lower()}", "",
             f"- Filas leídas: {self.filas_leidas}", f"- Nuevas: {self.nuevas}",
             f"- Actualizadas: {self.actualizadas}", f"- Duplicadas dentro del archivo: {self.duplicadas}",
             f"- Errores: {len(self.errores)}"]
        for k, v in self.resumen.items():
            l.append(f"- {k}: {v}")
        if self.errores:
            l += ["", "## Errores (filas no importadas)", ""] + [f"- {e}" for e in self.errores]
        for tema, items in self.avisos.items():
            l += ["", f"## {tema} ({len(items)})", ""] + [f"- {i}" for i in items]
        return "\n".join(l) + "\n"


def analizar(sesion: Session, contenido: bytes, tipo: str | None = None) -> Analisis:
    encabezados, filas = leer_filas(contenido)
    tipo = tipo or detectar_tipo(encabezados)
    if tipo not in TIPOS:
        raise ValueError("No reconozco el archivo: debe ser el export de ventas por artículo o de clientes")
    columnas, faltan = mapear_columnas(tipo, encabezados)
    a = Analisis(tipo=tipo, columnas=columnas, faltan=faltan, filas_leidas=len(filas))
    if faltan:
        return a
    (_analizar_ventas if tipo == "ventas" else _analizar_clientes)(sesion, filas, a)
    a.muestra = a.registros[:15]
    return a


def _valor(fila: dict, columnas: dict, campo: str) -> str:
    col = columnas.get(campo)
    return fila.get(col) or "" if col else ""


# ----------------------------------------------------------------------------- ventas
def _analizar_ventas(sesion: Session, filas: list[dict], a: Analisis) -> None:
    existentes = {(v.fecha, v.articulo, v.detalle): v for v in sesion.exec(select(VentaProductoDia))}
    vistos: set = set()
    for n, fila in enumerate(filas, start=2):  # fila 1 = encabezados
        try:
            articulo = _limpiar(_valor(fila, a.columnas, "articulo"))
            fecha = _fecha(_valor(fila, a.columnas, "fecha"))
            if not articulo or fecha is None:
                raise ValueError("falta el artículo o la fecha")
            unidades = _numero(_valor(fila, a.columnas, "unidades"))
            total = round(_numero(_valor(fila, a.columnas, "total")))
            con_desc = _valor(fila, a.columnas, "total_con_descuento")
            neto = round(_numero(con_desc)) if con_desc.strip() else total
        except ValueError as e:
            a.errores.append(f"Fila {n}: {e}")
            continue
        detalle = _limpiar(_valor(fila, a.columnas, "detalle"))
        if detalle == articulo:
            detalle = ""
        clave = (fecha, articulo, detalle)
        if clave in vistos:
            a.duplicadas += 1
            continue
        vistos.add(clave)
        if unidades <= 0 or total < 0:
            a.avisos["Filas con unidades o total en cero o negativos"].append(f"Fila {n}: {articulo} {fecha}")
        if clave in existentes:
            a.actualizadas += 1
        else:
            a.nuevas += 1
        a.registros.append({"fecha": fecha, "articulo": articulo, "detalle": detalle, "unidades": unidades,
                            "total": total, "total_con_descuento": neto})

    if not a.registros:
        return
    articulos = {r["articulo"] for r in a.registros}
    conocidos = set(sesion.exec(select(Producto.codigo_crm).where(Producto.codigo_crm.is_not(None))).all())
    fechas = [r["fecha"] for r in a.registros]
    a.resumen = {
        "Periodo": f"{min(fechas)} a {max(fechas)} ({len(set(fechas))} días)",
        "Artículos distintos": len(articulos),
        "Artículos nuevos para el catálogo": len(articulos - conocidos),
        "Venta total (con descuento)": f"${sum(r['total_con_descuento'] for r in a.registros):,}".replace(",", "."),
        "Descuentos": f"${sum(r['total'] - r['total_con_descuento'] for r in a.registros):,}".replace(",", "."),
    }
    _comparar_con_cierres(sesion, a)


def _comparar_con_cierres(sesion: Session, a: Analisis) -> None:
    """Compara la venta diaria del CRM con la venta bruta de los cierres (Airtable)."""
    crm: Counter = Counter()
    for r in a.registros:
        crm[r["fecha"]] += r["total_con_descuento"]
    cierres = {c.fecha: c.venta_bruta for c in sesion.exec(
        select(CierreDiario).where(CierreDiario.fecha >= min(crm), CierreDiario.fecha <= max(crm)))}
    if not cierres:
        return
    por_mes: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for d in sorted(set(crm) | set(cierres)):
        por_mes[d.strftime("%Y-%m")][0] += crm.get(d, 0)
        por_mes[d.strftime("%Y-%m")][1] += cierres.get(d, 0)
        if d not in cierres:
            a.avisos["Días con ventas en el CRM y sin cierre diario"].append(
                f"{d}: ${crm[d]:,}".replace(",", "."))
        elif d not in crm:
            a.avisos["Días con cierre diario y sin ventas en el CRM"].append(f"{d}")
    for mes, (c, ci) in sorted(por_mes.items()):
        dif = c - ci
        pct = f" ({dif / ci * 100:+.1f} %)" if ci else ""
        a.avisos["Comparación por mes: CRM vs cierres diarios"].append(
            f"{mes}: CRM ${c:,} · cierres ${ci:,} · diferencia ${dif:,}{pct}".replace(",", "."))


def _aplicar_ventas(sesion: Session, a: Analisis) -> dict:
    productos = {p.codigo_crm: p for p in sesion.exec(select(Producto).where(Producto.codigo_crm.is_not(None)))}
    # Precio de referencia de cada artículo: el precio unitario más frecuente en su último mes de ventas
    por_articulo: dict[str, list] = defaultdict(list)
    for r in a.registros:
        if r["unidades"] > 0 and r["total"] > 0:
            por_articulo[r["articulo"]].append((r["fecha"], r["total"] / r["unidades"]))
    creados = 0
    for articulo in sorted({r["articulo"] for r in a.registros}):
        if articulo in productos:
            continue
        precios = sorted(por_articulo.get(articulo, []))
        ultimo_mes = [p for f, p in precios if precios and (precios[-1][0] - f).days <= 31]
        precio = round(statistics.mode(round(p) for p in ultimo_mes)) if ultimo_mes else 0
        p = Producto(nombre=articulo.title(), precio=precio, codigo_crm=articulo, activo=False)
        sesion.add(p)
        productos[articulo] = p
        creados += 1
    sesion.flush()
    existentes = {(v.fecha, v.articulo, v.detalle): v for v in sesion.exec(select(VentaProductoDia))}
    for r in a.registros:
        v = existentes.get((r["fecha"], r["articulo"], r["detalle"]))
        if v is None:
            v = VentaProductoDia(**r)
        else:
            for k, val in r.items():
                setattr(v, k, val)
        v.producto_id = productos[r["articulo"]].id
        sesion.add(v)
    return {"productos_creados": creados}


# ----------------------------------------------------------------------------- clientes
def _analizar_clientes(sesion: Session, filas: list[dict], a: Analisis) -> None:
    existentes = {c.telefono for c in sesion.exec(select(Cliente).where(Cliente.telefono.is_not(None)))}
    vistos: dict[str, int] = {}
    for n, fila in enumerate(filas, start=2):
        nombre = limpiar_nombre(_valor(fila, a.columnas, "nombre"))
        tel = normalizar_telefono(_valor(fila, a.columnas, "telefono"))
        if not re.search(r"[A-Za-zÀ-ÿ]", nombre):
            a.errores.append(f"Fila {n}: nombre no válido ({_valor(fila, a.columnas, 'nombre')!r})")
            continue
        if not tel:
            a.errores.append(f"Fila {n}: {nombre} no tiene teléfono")
            continue
        if not telefono_valido(tel):
            a.avisos["Teléfonos que no parecen colombianos (se importan igual, revísalos)"].append(
                f"Fila {n}: {nombre} · {tel}")
        try:
            primera = _fecha(_valor(fila, a.columnas, "primera_compra"))
            cumple = _fecha(_valor(fila, a.columnas, "cumpleanos"))
        except ValueError as e:
            a.errores.append(f"Fila {n}: {e}")
            continue
        registro = {"nombre": nombre, "telefono": tel,
                    "direccion": limpiar_direccion(_valor(fila, a.columnas, "direccion")),
                    "email": _limpiar(_valor(fila, a.columnas, "email")) or None,
                    "cumpleanos": cumple, "fecha_alta": primera,
                    "codigo_crm": _limpiar(_valor(fila, a.columnas, "codigo")) or None}
        if tel in vistos:
            # Mismo teléfono dos veces: se conserva el primero, completando lo que le falte
            previo = a.registros[vistos[tel]]
            for k, v in registro.items():
                if not previo.get(k) and v:
                    previo[k] = v
            if registro["fecha_alta"] and previo["fecha_alta"] and registro["fecha_alta"] < previo["fecha_alta"]:
                previo["fecha_alta"] = registro["fecha_alta"]
            a.duplicadas += 1
            a.avisos["Teléfonos repetidos en el archivo (se unieron)"].append(f"Fila {n}: {nombre} · {tel}")
            continue
        vistos[tel] = len(a.registros)
        a.registros.append(registro)
        if tel in existentes:
            a.actualizadas += 1
        else:
            a.nuevas += 1
    a.resumen = {"Clientes con dirección": sum(1 for r in a.registros if r["direccion"])}


def _aplicar_clientes(sesion: Session, a: Analisis) -> dict:
    por_tel = {c.telefono: c for c in sesion.exec(select(Cliente).where(Cliente.telefono.is_not(None)))}
    usados_crm = {c.codigo_crm for c in por_tel.values() if c.codigo_crm}
    for r in a.registros:
        c = por_tel.get(r["telefono"])
        if r["codigo_crm"] in usados_crm and (c is None or c.codigo_crm != r["codigo_crm"]):
            r = {**r, "codigo_crm": None}
        if c is None:
            c = Cliente(**r, consentimiento_datos=False)
        else:
            # Lo que ya se corrigió a mano en la app no se pisa
            for k, v in r.items():
                if v and not getattr(c, k):
                    setattr(c, k, v)
        sesion.add(c)
        if r["codigo_crm"]:
            usados_crm.add(r["codigo_crm"])
    return {}


def aplicar(sesion: Session, a: Analisis, archivo: str | None = None) -> Importacion:
    if not a.valido:
        raise ValueError("Faltan columnas obligatorias: " + ", ".join(a.faltan))
    extra = _aplicar_ventas(sesion, a) if a.tipo == "ventas" else _aplicar_clientes(sesion, a)
    detalle = a.como_markdown()
    if extra.get("productos_creados"):
        detalle += f"\nSe crearon {extra['productos_creados']} productos en el catálogo, inactivos: revisa nombre, precio y categoría antes de activarlos.\n"
    imp = Importacion(origen=f"crm_{a.tipo}", archivo=archivo, filas_leidas=a.filas_leidas, insertadas=a.nuevas,
                      actualizadas=a.actualizadas, duplicadas=a.duplicadas, errores=len(a.errores), detalle=detalle)
    sesion.add(imp)
    sesion.commit()
    return imp
