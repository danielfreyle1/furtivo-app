"""Catálogo: categorías, productos y modificadores (solo admin)."""
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlmodel import Session, select

from app.db import obtener_sesion
from app.models import Categoria, Modificador, Producto
from app.seguridad import solo_admin
from app.web import a_entero_pesos, render

router = APIRouter(prefix="/catalogo", dependencies=[Depends(solo_admin)])


@router.get("")
def catalogo(request: Request, sesion: Session = Depends(obtener_sesion)):
    categorias = sesion.exec(select(Categoria).order_by(Categoria.orden, Categoria.nombre)).all()
    productos = sesion.exec(select(Producto).order_by(Producto.nombre)).all()
    por_categoria: dict[int | None, list[Producto]] = {}
    for p in productos:
        por_categoria.setdefault(p.categoria_id, []).append(p)
    return render(request, "catalogo.html", categorias=categorias, por_categoria=por_categoria)


@router.post("/categorias")
def crear_categoria(nombre: str = Form(...), impresora_destino: str = Form(""),
                    sesion: Session = Depends(obtener_sesion)):
    nombre = nombre.strip()
    if nombre and not sesion.exec(select(Categoria).where(Categoria.nombre == nombre)).first():
        orden = len(sesion.exec(select(Categoria.id)).all())
        sesion.add(Categoria(nombre=nombre, orden=orden, impresora_destino=impresora_destino.strip() or None))
        sesion.commit()
    return RedirectResponse("/catalogo", 303)


@router.post("/productos")
def crear_producto(nombre: str = Form(...), precio: str = Form("0"), categoria_id: str = Form(""),
                   sesion: Session = Depends(obtener_sesion)):
    p = Producto(nombre=nombre.strip(), precio=a_entero_pesos(precio),
                 categoria_id=int(categoria_id) if categoria_id else None)
    sesion.add(p)
    sesion.commit()
    return RedirectResponse(f"/catalogo/productos/{p.id}", 303)


def _producto(sesion: Session, producto_id: int) -> Producto:
    p = sesion.get(Producto, producto_id)
    if p is None:
        raise HTTPException(404, "Producto no encontrado")
    return p


@router.get("/productos/{producto_id}")
def ver_producto(producto_id: int, request: Request, sesion: Session = Depends(obtener_sesion)):
    p = _producto(sesion, producto_id)
    mods = sesion.exec(select(Modificador).where(Modificador.producto_id == p.id).order_by(Modificador.nombre)).all()
    categorias = sesion.exec(select(Categoria).order_by(Categoria.orden)).all()
    return render(request, "producto.html", p=p, modificadores=mods, categorias=categorias)


@router.post("/productos/{producto_id}")
def editar_producto(producto_id: int, nombre: str = Form(...), precio: str = Form("0"),
                    categoria_id: str = Form(""), activo: str = Form(""),
                    sesion: Session = Depends(obtener_sesion)):
    p = _producto(sesion, producto_id)
    p.nombre, p.precio = nombre.strip(), a_entero_pesos(precio)
    p.categoria_id = int(categoria_id) if categoria_id else None
    p.activo = activo == "si"
    sesion.add(p)
    sesion.commit()
    return RedirectResponse("/catalogo", 303)


@router.post("/productos/{producto_id}/modificadores")
def agregar_modificador(producto_id: int, nombre: str = Form(...), ajuste_precio: str = Form("0"),
                        sesion: Session = Depends(obtener_sesion)):
    p = _producto(sesion, producto_id)
    if nombre.strip():
        sesion.add(Modificador(producto_id=p.id, nombre=nombre.strip(), ajuste_precio=a_entero_pesos(ajuste_precio)))
        sesion.commit()
    return RedirectResponse(f"/catalogo/productos/{p.id}", 303)


@router.post("/modificadores/{mod_id}/borrar")
def borrar_modificador(mod_id: int, sesion: Session = Depends(obtener_sesion)):
    m = sesion.get(Modificador, mod_id)
    if m is None:
        raise HTTPException(404)
    pid = m.producto_id
    sesion.delete(m)
    sesion.commit()
    return RedirectResponse(f"/catalogo/productos/{pid}", 303)
