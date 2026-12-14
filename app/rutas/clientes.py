"""Clientes: búsqueda en vivo, alta y edición (admin y caja)."""
from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import or_
from sqlmodel import Session, select

from app.db import obtener_sesion
from app.models import Cliente
from app.seguridad import requiere
from app.web import render

router = APIRouter(prefix="/clientes", dependencies=[Depends(requiere("caja"))])


def _buscar(sesion: Session, q: str) -> list[Cliente]:
    consulta = select(Cliente).order_by(Cliente.nombre).limit(100)
    if q.strip():
        patron = f"%{q.strip()}%"
        consulta = consulta.where(or_(Cliente.nombre.ilike(patron), Cliente.telefono.ilike(patron),
                                      Cliente.documento.ilike(patron)))
    return sesion.exec(consulta).all()


@router.get("")
def lista(request: Request, q: str = "", sesion: Session = Depends(obtener_sesion)):
    clientes = _buscar(sesion, q)
    if request.headers.get("HX-Request"):  # búsqueda en vivo: solo las filas
        return render(request, "_clientes_filas.html", clientes=clientes)
    return render(request, "clientes.html", clientes=clientes, q=q)


@router.post("")
def crear(nombre: str = Form(...), telefono: str = Form(""), direccion: str = Form(""),
          documento: str = Form(""), consentimiento: str = Form(""),
          sesion: Session = Depends(obtener_sesion)):
    c = Cliente(nombre=nombre.strip(), telefono=telefono.strip() or None, direccion=direccion.strip() or None,
                documento=documento.strip() or None, fecha_alta=date.today(),
                consentimiento_datos=consentimiento == "si")
    sesion.add(c)
    sesion.commit()
    return RedirectResponse("/clientes", 303)


@router.get("/{cliente_id}")
def ver(cliente_id: int, request: Request, sesion: Session = Depends(obtener_sesion)):
    c = sesion.get(Cliente, cliente_id)
    if c is None:
        raise HTTPException(404, "Cliente no encontrado")
    return render(request, "cliente.html", c=c)


@router.post("/{cliente_id}")
def editar(cliente_id: int, nombre: str = Form(...), telefono: str = Form(""), direccion: str = Form(""),
           documento: str = Form(""), consentimiento: str = Form(""),
           sesion: Session = Depends(obtener_sesion)):
    c = sesion.get(Cliente, cliente_id)
    if c is None:
        raise HTTPException(404)
    c.nombre, c.telefono = nombre.strip(), telefono.strip() or None
    c.direccion, c.documento = direccion.strip() or None, documento.strip() or None
    c.consentimiento_datos = consentimiento == "si"
    sesion.add(c)
    sesion.commit()
    return RedirectResponse("/clientes", 303)
