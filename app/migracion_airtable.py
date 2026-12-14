"""Migración repetible desde la base "Panel Furtivo" de Airtable (solo lectura).

Se puede correr las veces que haga falta antes del corte: cada registro guarda su
id de Airtable, así que una segunda corrida actualiza en vez de duplicar, y lo que
se haya borrado en Airtable se borra aquí.

Las decisiones que Daniel toma a mano viven en la carpeta ajustes/:
- proveedores_equivalencias.csv: nombre en Airtable -> nombre final (unifica duplicados)
- omitir.csv: registros de Airtable que no se migran (ej. cierres duplicados)
- correcciones.csv: valores corregidos (ej. la venta del 26-mar-2025)
"""
from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from sqlmodel import Session, select

from app.finanzas import mes_de, resumen_periodo
from app.models import (
    CategoriaGasto, CierreDiario, Colaborador, Gasto, Importacion, Participacion,
    Periodo, Proveedor, Reparto, Socio,
)

BASE_ID = "appL0KJUpDuCVG5FZ"

# Tablas y campos por id (no por nombre: un cambio de nombre en Airtable no rompe nada)
T = {
    "periodos": "tbl78zyO7uDf4FKHj",
    "cierres": "tblTSTYPtz3868EB1",
    "gastos": "tblHGj4qh4WhXZjv0",
    "repartos": "tblPqIuuD78kr9Whn",
    "proveedores": "tblzMdaphbp8cyX2U",
    "socios": "tbl7gmEUSl60wxc4B",
    "colaboradores": "tblWVK5QvY6WCrg1n",
    "historial": "tbl3wZdttaY9P4hP9",
}
F = {
    # Periodos
    "per_nombre": "fldXu9AXL1cNw9EDO", "per_inicio": "fldeZGUc9rOyevkRr",
    "per_reserva": "fldlfrlsvdZf8X6yJ", "per_ventas": "fldg4413ZkXXDu2yD",
    "per_gastos": "fldMWnysevL2KpCPf",
    # Cierres diario
    "cie_fecha": "fldTND9fwV6CNVjwQ", "cie_venta": "fldEa8OIBR3uWSTJH",
    "cie_rappi": "fldfbKrnwTeYgBkh2", "cie_nomaad": "fldVUtoAz73iuSNzc",
    "cie_desemb_rappi": "fldynKmJVblXBo8Zi", "cie_ordenes": "fldXH9Z9eUoK0DoVY",
    "cie_pdf": "fldn4MdRa1BNCHI4g",
    # Gastos
    "gas_fecha": "fldCrhV7O3y8udMx8", "gas_fecha_factura": "fldYzqFoSoqeUyFJ4",
    "gas_periodo": "fldPMXGI5lYJpPPZX", "gas_categoria": "fldDsFWpn5dnD9MYS",
    "gas_subcategoria": "flddzD6Kpfc2D9FtA", "gas_descripcion": "fld7nnUydB2YGYP92",
    "gas_proveedor": "fldsi3uGsCKE6ZONF", "gas_proveedor_ia": "fldNBoRqCiXLxu9uR",
    "gas_manual": "fldhKpi0vDPobQ1Ax", "gas_ocr": "fld6YZzS6zQfHEZRb",
    "gas_factura": "fldCLV7aLnkfeJAoy", "gas_operacion": "fldiz84s3TtBoH9mq",
    "gas_creado_por": "fldmSEaXo4rLf2VEn",
    # Distribucion Ganancias
    "rep_periodo": "fldWmieJXju0oVcqI", "rep_socio": "fldN3Z3oqFWiH4JFD",
    "rep_pct": "fldJ9OeLnKRvY3vbe", "rep_regalias": "fldhjKuHVYQ6tpSkh",
    "rep_desembolsado": "fldThCGZaTLwxNLIh",
    # Proveedores
    "pro_nombre": "fldOq5lVQ4If2caPO", "pro_descripcion": "fldGImuw5e50U8up8",
    "pro_tipo": "fldXZzd3b3j5ke1zO",
    # Socios
    "soc_nombre": "fldqsUImycdJAKjiB", "soc_banco": "fldHQXVGlJAblCkMP",
    "soc_cuenta": "fld4GEgpkkVM1fbRH", "soc_activo": "fld7QTaPLioMmh8cu",
    # Historial de participación
    "his_fecha": "fldflwSHPWG5B43MF", "his_socio": "flddQXpcAkj3ZKlOY",
    "his_pct": "fldeLybrlI2xY0lUn", "his_nota": "flds5jzuzpZRZh69o",
    # Colaboradores
    "col_nombre": "fldXLUOit5JlRZZI1", "col_cedula": "fldIZxsfvvbFcJMIW",
    "col_email": "fldLNUxxNKdLiTOlD", "col_celular": "fldQVEsJy1Bs3Amml",
    "col_ingreso": "flde7lgS7cQDbyIQv", "col_salida": "fldlXvBXrFuzC9ugH",
    "col_banco": "fld7HxtTtp7oTzD8R", "col_cuenta": "fldBb1rtWDiWCzhZC",
}

# Opciones de relleno que en Airtable significan "sin categoría"
CATEGORIAS_VACIAS = {"categoria", "subcategoria", ""}
EQUIVALENCIAS_CATEGORIA = {"Domicilio": "Domicilios"}

# Una venta diaria por debajo de esto casi seguro es un error de digitación
VENTA_DIARIA_SOSPECHOSA = 50_000

Registro = dict[str, Any]  # {"id": "rec...", "createdTime": "...", "fields": {fld...: valor}}


# ----------------------------------------------------------------------------- ajustes
@dataclass
class Ajustes:
    proveedores: dict[str, str] = field(default_factory=dict)  # nombre Airtable -> final
    omitir: set[str] = field(default_factory=set)
    correcciones: dict[str, dict[str, str]] = field(default_factory=lambda: defaultdict(dict))

    @classmethod
    def leer(cls, carpeta: Path) -> "Ajustes":
        a = cls()
        for fila in _leer_csv(carpeta / "proveedores_equivalencias.csv"):
            origen = (fila.get("nombre_airtable") or "").strip()
            if origen:
                a.proveedores[origen] = (fila.get("nombre_final") or "").strip()
        for fila in _leer_csv(carpeta / "omitir.csv"):
            if (fila.get("airtable_id") or "").strip():
                a.omitir.add(fila["airtable_id"].strip())
        for fila in _leer_csv(carpeta / "correcciones.csv"):
            rid, campo = (fila.get("airtable_id") or "").strip(), (fila.get("campo") or "").strip()
            if rid and campo:
                a.correcciones[rid][campo] = (fila.get("valor") or "").strip()
        return a


def _leer_csv(ruta: Path) -> list[dict[str, str]]:
    if not ruta.exists():
        return []
    # utf-8-sig: acepta archivos guardados desde Excel
    with ruta.open(encoding="utf-8-sig", newline="") as fh:
        muestra = fh.read(2048)
        fh.seek(0)
        sep = ";" if muestra.count(";") > muestra.count(",") else ","
        return list(csv.DictReader(fh, delimiter=sep))


# ----------------------------------------------------------------------------- utilidades
def _f(reg: Registro, clave: str) -> Any:
    return reg.get("fields", {}).get(F[clave])


def _texto(valor: Any) -> str | None:
    if valor is None:
        return None
    if isinstance(valor, dict):  # singleSelect / colaborador
        valor = valor.get("name")
    valor = str(valor).strip()
    return valor or None


def _fecha(valor: Any) -> date | None:
    return date.fromisoformat(valor[:10]) if valor else None


def _pesos(valor: Any) -> int | None:
    return None if valor is None else round(float(valor))


def _numero_como_texto(valor: Any) -> tuple[str | None, bool]:
    """Cuentas y cédulas: texto. Devuelve (texto, tenía_decimales)."""
    if valor is None:
        return None, False
    if isinstance(valor, float) and not valor.is_integer():
        return repr(valor), True
    return str(int(valor)), False


def _ids_vinculo(valor: Any) -> list[str]:
    if not valor:
        return []
    return [v["id"] if isinstance(v, dict) else v for v in valor]


def _adjunto(valor: Any) -> dict | None:
    return valor[0] if valor else None


@dataclass
class Reporte:
    contadores: Counter = field(default_factory=Counter)
    avisos: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    adjuntos: list[tuple[str, str, str]] = field(default_factory=list)  # (url, carpeta, nombre)

    def aviso(self, tema: str, texto: str) -> None:
        self.avisos[tema].append(texto)

    def como_markdown(self) -> str:
        lineas = ["# Reporte de migración desde Airtable", ""]
        lineas += ["## Registros migrados", ""]
        lineas += [f"- {k}: {v}" for k, v in sorted(self.contadores.items())]
        for tema, items in self.avisos.items():
            lineas += ["", f"## {tema} ({len(items)})", ""]
            lineas += [f"- {t}" for t in items]
        return "\n".join(lineas) + "\n"


def _upsert(sesion: Session, modelo, airtable_id: str, **valores):
    obj = sesion.exec(select(modelo).where(modelo.airtable_id == airtable_id)).first()
    nuevo = obj is None
    if nuevo:
        obj = modelo(airtable_id=airtable_id, **valores)
    else:
        for k, v in valores.items():
            setattr(obj, k, v)
    sesion.add(obj)
    return obj, nuevo


def _borrar_ausentes(sesion: Session, modelo, vigentes: set[str], rep: Reporte, nombre: str) -> None:
    for obj in sesion.exec(select(modelo).where(modelo.airtable_id.is_not(None))):
        if obj.airtable_id not in vigentes:
            sesion.delete(obj)
            rep.contadores[f"{nombre} borrados (ya no están en Airtable u omitidos)"] += 1


def _aplicar_correcciones(reg: Registro, valores: dict, ajustes: Ajustes, rep: Reporte, tipos: dict) -> dict:
    for campo, texto in ajustes.correcciones.get(reg["id"], {}).items():
        if campo not in tipos:
            rep.aviso("Correcciones no aplicadas", f"{reg['id']}: el campo '{campo}' no existe")
            continue
        convertir = tipos[campo]
        valores[campo] = convertir(texto) if texto != "" else None
        rep.contadores["correcciones aplicadas"] += 1
    return valores


def _entero(texto: str) -> int:
    """Pesos escritos a mano: "$421.010", "421010" o "421,010" -> 421010."""
    digitos = re.sub(r"[^\d-]", "", texto)
    if not digitos:
        raise ValueError(f"Monto no válido: {texto!r}")
    return int(digitos)


# ----------------------------------------------------------------------------- migración
def migrar(sesion: Session, datos: dict[str, list[Registro]], ajustes: Ajustes) -> Reporte:
    """`datos` trae los registros crudos de cada tabla de Airtable (clave = nombre en T)."""
    rep = Reporte()
    proveedores = _migrar_proveedores(sesion, datos["proveedores"], ajustes, rep)
    periodos = _migrar_periodos(sesion, datos["periodos"], ajustes, rep)
    socios = _migrar_socios(sesion, datos["socios"], datos["historial"], ajustes, rep)
    _migrar_cierres(sesion, datos["cierres"], ajustes, rep)
    _migrar_gastos(sesion, datos["gastos"], proveedores, ajustes, rep)
    _migrar_repartos(sesion, datos["repartos"], periodos, socios, ajustes, rep)
    _migrar_colaboradores(sesion, datos["colaboradores"], ajustes, rep)
    sesion.flush()
    _comparar_con_airtable(sesion, datos["periodos"], rep)
    sesion.add(Importacion(
        origen="airtable",
        filas_leidas=sum(len(v) for v in datos.values()),
        insertadas=sum(v for k, v in rep.contadores.items() if k.endswith("nuevos")),
        actualizadas=sum(v for k, v in rep.contadores.items() if k.endswith("actualizados")),
        errores=sum(len(v) for v in rep.avisos.values()),
        detalle=rep.como_markdown(),
    ))
    sesion.commit()
    return rep


def _contar(rep: Reporte, nombre: str, nuevo: bool) -> None:
    rep.contadores[f"{nombre} {'nuevos' if nuevo else 'actualizados'}"] += 1


def _migrar_proveedores(sesion, registros, ajustes, rep) -> dict[str, int | None]:
    """Devuelve id de Airtable -> id local (None si el proveedor se descarta)."""
    mapa: dict[str, int | None] = {}
    for reg in registros:
        nombre = _texto(_f(reg, "pro_nombre"))
        if not nombre:
            rep.aviso("Proveedores sin nombre (no se migran)", reg["id"])
            mapa[reg["id"]] = None
            continue
        final = ajustes.proveedores.get(nombre, nombre) or nombre
        if final == "-":  # ej. "Gasolina" no es un proveedor
            mapa[reg["id"]] = None
            rep.contadores["proveedores descartados por equivalencias"] += 1
            continue
        prov = sesion.exec(select(Proveedor).where(Proveedor.razon_social == final)).first()
        if prov is None:
            prov = Proveedor(razon_social=final)
            rep.contadores["proveedores nuevos"] += 1
        if final != nombre:
            rep.contadores["proveedores unificados"] += 1
        prov.tipo = prov.tipo or _texto(_f(reg, "pro_tipo"))
        prov.descripcion = prov.descripcion or _texto(_f(reg, "pro_descripcion"))
        sesion.add(prov)
        sesion.flush()
        mapa[reg["id"]] = prov.id
    return mapa


def _migrar_periodos(sesion, registros, ajustes, rep) -> dict[str, int]:
    mapa: dict[str, int] = {}
    for reg in registros:
        inicio = _fecha(_f(reg, "per_inicio"))
        if reg["id"] in ajustes.omitir:
            continue
        if inicio is None:
            rep.contadores["periodos vacíos descartados"] += 1
            continue
        mes = mes_de(inicio)
        pct = _f(reg, "per_reserva")
        if pct is None:
            rep.aviso("Periodos sin % de reserva (se usa 10 %)", f"{mes} ({reg['id']})")
            pct = 0.10
        # El mes es único: se busca por mes, no por id de Airtable
        obj = sesion.exec(select(Periodo).where(Periodo.mes == mes)).first()
        if obj and obj.airtable_id not in (None, reg["id"]):
            rep.aviso("Periodos repetidos en Airtable (se usa el primero)", f"{mes}: {reg['id']}")
            mapa[reg["id"]] = obj.id
            continue
        nuevo = obj is None
        if nuevo:
            obj = Periodo(mes=mes)
        obj.airtable_id = reg["id"]
        if not obj.cerrado:
            obj.porcentaje_reserva = float(pct)
        sesion.add(obj)
        sesion.flush()
        _contar(rep, "periodos", nuevo)
        mapa[reg["id"]] = obj.id
    return mapa


def _migrar_socios(sesion, registros, historial, ajustes, rep) -> dict[str, int]:
    mapa: dict[str, int] = {}
    for reg in registros:
        cuenta, decimales = _numero_como_texto(_f(reg, "soc_cuenta"))
        if decimales:
            rep.aviso("Números de cuenta con decimales (revisar a mano)", f"Socio {_texto(_f(reg, 'soc_nombre'))}")
        obj, nuevo = _upsert(
            sesion, Socio, reg["id"], nombre=_texto(_f(reg, "soc_nombre")) or reg["id"],
            banco=_texto(_f(reg, "soc_banco")), numero_cuenta=cuenta,
            activo=bool(_f(reg, "soc_activo")),
        )
        sesion.flush()
        _contar(rep, "socios", nuevo)
        mapa[reg["id"]] = obj.id
    for reg in historial:
        socio_ids = _ids_vinculo(_f(reg, "his_socio"))
        fecha, pct = _fecha(_f(reg, "his_fecha")), _f(reg, "his_pct")
        if not socio_ids or socio_ids[0] not in mapa or fecha is None or pct is None:
            rep.aviso("Participaciones incompletas (no se migran)", reg["id"])
            continue
        _, nuevo = _upsert(
            sesion, Participacion, reg["id"], socio_id=mapa[socio_ids[0]], porcentaje=float(pct),
            vigente_desde=fecha, nota=_texto(_f(reg, "his_nota")),
        )
        _contar(rep, "participaciones", nuevo)
    return mapa


def _migrar_cierres(sesion, registros, ajustes, rep) -> None:
    vigentes: set[str] = set()
    por_fecha: dict[date, str] = {}
    tipos = {"fecha": date.fromisoformat, "venta_bruta": _entero, "venta_rappi": _entero,
             "numero_ordenes": int, "desembolso_nomaad": _entero, "desembolso_rappi": _entero}
    for reg in sorted(registros, key=lambda r: r.get("createdTime", "")):
        if reg["id"] in ajustes.omitir:
            rep.contadores["cierres omitidos por ajustes"] += 1
            continue
        valores = dict(
            fecha=_fecha(_f(reg, "cie_fecha")),
            venta_bruta=_pesos(_f(reg, "cie_venta")) or 0,
            venta_rappi=_pesos(_f(reg, "cie_rappi")),
            desembolso_nomaad=_pesos(_f(reg, "cie_nomaad")),
            desembolso_rappi=_pesos(_f(reg, "cie_desemb_rappi")),
            numero_ordenes=_f(reg, "cie_ordenes"),
        )
        valores = _aplicar_correcciones(reg, valores, ajustes, rep, tipos)
        fecha = valores["fecha"]
        if fecha is None:
            rep.aviso("Cierres sin fecha (no se migran)", reg["id"])
            continue
        if fecha in por_fecha:
            rep.aviso(
                "Cierres repetidos: se conserva el primero; agrega el que sobra a ajustes/omitir.csv",
                f"{fecha}: se conservó {por_fecha[fecha]}, se omitió {reg['id']} (venta ${valores['venta_bruta']:,})",
            )
            continue
        if 0 < valores["venta_bruta"] < VENTA_DIARIA_SOSPECHOSA:
            rep.aviso("Ventas diarias sospechosamente bajas (corregir en ajustes/correcciones.csv)",
                      f"{fecha}: ${valores['venta_bruta']:,} ({reg['id']})")
        if valores["venta_rappi"] and valores["venta_rappi"] > valores["venta_bruta"]:
            rep.aviso("Venta Rappi mayor que la venta bruta", f"{fecha} ({reg['id']})")
        if valores["numero_ordenes"] == 0:
            rep.aviso("Cierres con 0 órdenes", f"{fecha} ({reg['id']})")
        adj = _adjunto(_f(reg, "cie_pdf"))
        if adj:
            nombre = f"{fecha}_{reg['id']}_{adj.get('filename', 'cierre.pdf')}"
            valores["archivo_pdf"] = f"cierres/{nombre}"
            rep.adjuntos.append((adj["url"], "cierres", nombre))
        # Si la fecha ya la tiene otro registro local (ej. tras corregir), se libera
        otro = sesion.exec(select(CierreDiario).where(CierreDiario.fecha == fecha)).first()
        if otro and otro.airtable_id != reg["id"]:
            sesion.delete(otro)
            sesion.flush()
        _, nuevo = _upsert(sesion, CierreDiario, reg["id"], **valores)
        sesion.flush()
        _contar(rep, "cierres", nuevo)
        por_fecha[fecha] = reg["id"]
        vigentes.add(reg["id"])
    _borrar_ausentes(sesion, CierreDiario, vigentes, rep, "cierres")


def _categoria(sesion, nombre: str | None, padre_id: int | None) -> int | None:
    if nombre is None or nombre.strip().lower() in CATEGORIAS_VACIAS:
        return None
    nombre = EQUIVALENCIAS_CATEGORIA.get(nombre.strip(), nombre.strip())
    cat = sesion.exec(
        select(CategoriaGasto).where(CategoriaGasto.nombre == nombre, CategoriaGasto.padre_id == padre_id)
    ).first()
    if cat is None:
        cat = CategoriaGasto(nombre=nombre, padre_id=padre_id)
        sesion.add(cat)
        sesion.flush()
    return cat.id


def _migrar_gastos(sesion, registros, proveedores, ajustes, rep) -> None:
    vigentes: set[str] = set()
    tipos = {"fecha": date.fromisoformat, "monto": _entero, "descripcion": str}
    for reg in registros:
        if reg["id"] in ajustes.omitir:
            rep.contadores["gastos omitidos por ajustes"] += 1
            continue
        manual, ocr = _pesos(_f(reg, "gas_manual")), _pesos(_f(reg, "gas_ocr"))
        if manual is not None:
            monto, origen = manual, "manual"
            if ocr:  # con OCR en $0 no había doble conteo
                rep.aviso("Gastos con monto manual y OCR (Airtable los sumaba; aquí se usa el manual)",
                          f"{reg['id']}: manual ${manual:,}, OCR ${ocr:,}")
        elif ocr is not None:
            monto, origen = ocr, "ocr"
        else:
            monto, origen = 0, "manual"
            rep.aviso("Gastos sin monto (quedan en $0)", reg["id"])

        fecha = _fecha(_f(reg, "gas_fecha")) or _fecha(_f(reg, "gas_fecha_factura")) or _fecha(reg.get("createdTime"))

        prov_principal = _ids_vinculo(_f(reg, "gas_proveedor"))
        prov_ia = _ids_vinculo(_f(reg, "gas_proveedor_ia"))
        a_id = (prov_principal or prov_ia or [None])[0]
        if prov_principal and prov_ia and proveedores.get(prov_principal[0]) != proveedores.get(prov_ia[0]):
            rep.contadores["gastos con dos proveedores distintos (se usa el vínculo 'Proveedor')"] += 1
        proveedor_id = proveedores.get(a_id) if a_id else None
        if proveedor_id is None:
            rep.contadores["gastos sin proveedor"] += 1

        cat_id = _categoria(sesion, _texto(_f(reg, "gas_categoria")), None)
        sub_id = _categoria(sesion, _texto(_f(reg, "gas_subcategoria")), cat_id)
        if cat_id is None:
            rep.contadores["gastos sin categoría"] += 1

        mes_airtable = [p.get("name") if isinstance(p, dict) else p for p in (_f(reg, "gas_periodo") or [])]
        if not mes_airtable:
            rep.contadores["gastos que en Airtable no tenían periodo (ahora sí cuentan)"] += 1

        adj = _adjunto(_f(reg, "gas_factura"))
        archivo = None
        if adj:
            nombre = f"{fecha}_{reg['id']}_{adj.get('filename', 'factura')}"
            archivo = f"facturas/{nombre}"
            rep.adjuntos.append((adj["url"], "facturas", nombre))

        creado_por = _f(reg, "gas_creado_por")
        valores = dict(
            fecha=fecha, fecha_factura=_fecha(_f(reg, "gas_fecha_factura")), categoria_id=cat_id,
            subcategoria_id=sub_id, proveedor_id=proveedor_id, descripcion=_texto(_f(reg, "gas_descripcion")),
            monto=monto, origen_monto=origen, operacion=_texto(_f(reg, "gas_operacion")),
            archivo_factura=archivo,
            registrado_por=creado_por.get("name") if isinstance(creado_por, dict) else None,
        )
        valores = _aplicar_correcciones(reg, valores, ajustes, rep, tipos)
        _, nuevo = _upsert(sesion, Gasto, reg["id"], **valores)
        _contar(rep, "gastos", nuevo)
        vigentes.add(reg["id"])
    _borrar_ausentes(sesion, Gasto, vigentes, rep, "gastos")


def _migrar_repartos(sesion, registros, periodos, socios, ajustes, rep) -> None:
    for reg in registros:
        per = _ids_vinculo(_f(reg, "rep_periodo"))
        soc = _ids_vinculo(_f(reg, "rep_socio"))
        if reg["id"] in ajustes.omitir:
            continue
        if not per or not soc or per[0] not in periodos or soc[0] not in socios:
            rep.aviso("Repartos sin periodo o socio válido (no se migran)", reg["id"])
            continue
        desembolsado = bool(_f(reg, "rep_desembolsado"))
        regalias = _pesos(_f(reg, "rep_regalias"))
        _, nuevo = _upsert(
            sesion, Reparto, reg["id"], periodo_id=periodos[per[0]], socio_id=socios[soc[0]],
            porcentaje_aplicado=float(_f(reg, "rep_pct") or 0), desembolsado=desembolsado,
            # Lo que ya se pagó queda fijo; lo demás se recalcula con los datos depurados
            monto_fijado=regalias if desembolsado else None,
        )
        _contar(rep, "repartos", nuevo)


def _migrar_colaboradores(sesion, registros, ajustes, rep) -> None:
    for reg in registros:
        cedula, _ = _numero_como_texto(_f(reg, "col_cedula"))
        cuenta, _ = _numero_como_texto(_f(reg, "col_cuenta"))
        _, nuevo = _upsert(
            sesion, Colaborador, reg["id"], nombre=_texto(_f(reg, "col_nombre")) or reg["id"],
            cedula=cedula, email=_texto(_f(reg, "col_email")), celular=_texto(_f(reg, "col_celular")),
            fecha_ingreso=_fecha(_f(reg, "col_ingreso")), fecha_salida=_fecha(_f(reg, "col_salida")),
            banco=_texto(_f(reg, "col_banco")), numero_cuenta=cuenta,
        )
        _contar(rep, "colaboradores", nuevo)


def _comparar_con_airtable(sesion, periodos, rep) -> None:
    """Compara ventas y gastos por mes contra lo que muestra Airtable."""
    for reg in sorted(periodos, key=lambda r: _f(r, "per_inicio") or ""):
        inicio = _fecha(_f(reg, "per_inicio"))
        if inicio is None:
            continue
        mes = mes_de(inicio)
        r = resumen_periodo(sesion, mes)
        for etiqueta, local, airtable in (
            ("ventas", r.ventas, _pesos(_f(reg, "per_ventas")) or 0),
            ("gastos", r.gastos, _pesos(_f(reg, "per_gastos")) or 0),
        ):
            if abs(local - airtable) > 1:
                rep.aviso(
                    "Diferencias por mes contra Airtable (esperadas cuando hay correcciones)",
                    f"{mes} {etiqueta}: app ${local:,} vs Airtable ${airtable:,} (dif. ${local - airtable:,})",
                )


def plantilla_proveedores(registros: list[Registro], ruta: Path) -> None:
    """Crea ajustes/proveedores_equivalencias.csv con todos los nombres, para que Daniel lo complete."""
    nombres = sorted({_texto(_f(r, "pro_nombre")) for r in registros} - {None}, key=str.lower)
    with ruta.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["nombre_airtable", "nombre_final"])
        for n in nombres:
            w.writerow([n, n])
