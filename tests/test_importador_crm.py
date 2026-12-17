from datetime import date

from sqlmodel import select

from app import importador_crm as ic
from app.models import CierreDiario, Cliente, Producto, VentaProductoDia

VENTAS = (
    "Articulo;Detalle Venta;Fecha;Unidades;Total;Total con descuento;Marca\r\n"
    "SALCHIPAPA COSTEÑITA;SALCHIPAPA COSTEÑITA   SIN PIÑA;30/12/2025;6,00;155.400;155.400;\r\n"
    "PERRO FURTIVO;PERRO FURTIVO;30/12/2025;2,00;49.440;37.080;\r\n"
    "PERRO FURTIVO;PERRO FURTIVO;31/12/2025;1,00;24.720;24.720;\r\n"
    "PERRO FURTIVO;PERRO FURTIVO;31/12/2025;1,00;24.720;24.720;\r\n"
    "MALO;MALO;32/13/2025;1,00;1.000;1.000;\r\n"
).encode("latin-1")

CLIENTES = (
    "Código;Nombre Cliente;Teléfono;Dirección;E-Mail;Cumpleaños;Fecha Primera Compra\r\n"
    ';- Sara acevedo;3004740274;"- Carrera 41D#74-95 apto 1039\n- barrio Betania \n";;;3/03/2024\r\n'
    ";23435;453256347;sfgdsfghsf;;;31/03/2024\r\n"
    ";Sara A.;573004740274;;sara@correo.co;2/05/1990;1/02/2024\r\n"
    ";Juan;12345;Calle 1;;;5/01/2025\r\n"
    ";rappi;;;;;5/01/2025\r\n"
).encode("latin-1")


def test_detecta_tipo_y_columnas(sesion):
    a = ic.analizar(sesion, VENTAS)
    assert a.tipo == "ventas" and a.valido
    assert ic.analizar(sesion, CLIENTES).tipo == "clientes"
    falta = ic.analizar(sesion, b"Articulo;Fecha\r\nX;1/1/2025\r\n")
    assert not falta.valido and "unidades" in falta.faltan


def test_importa_ventas(sesion):
    sesion.add(CierreDiario(fecha=date(2025, 12, 30), venta_bruta=150_000))
    sesion.commit()
    a = ic.analizar(sesion, VENTAS)
    assert (a.nuevas, a.duplicadas, len(a.errores)) == (3, 1, 1)
    r = a.registros[0]
    assert r["articulo"] == "SALCHIPAPA COSTEÑITA" and r["detalle"] == "SALCHIPAPA COSTEÑITA SIN PIÑA"
    assert a.registros[1]["detalle"] == "" and a.registros[1]["total_con_descuento"] == 37_080
    comparacion = "\n".join(a.avisos["Comparación por mes: CRM vs cierres diarios"])
    assert "CRM $217.200" in comparacion and "cierres $150.000" in comparacion
    assert any("2025-12-31" in x for x in a.avisos["Días con ventas en el CRM y sin cierre diario"])

    ic.aplicar(sesion, a, "ventas.csv")
    assert len(sesion.exec(select(VentaProductoDia)).all()) == 3
    perro = sesion.exec(select(Producto).where(Producto.codigo_crm == "PERRO FURTIVO")).one()
    assert perro.precio == 24_720 and not perro.activo  # se crea inactivo para revisarlo

    # Segunda vez: no duplica ni crea productos de nuevo
    a2 = ic.analizar(sesion, VENTAS)
    assert (a2.nuevas, a2.actualizadas) == (0, 3)
    ic.aplicar(sesion, a2)
    assert len(sesion.exec(select(VentaProductoDia)).all()) == 3
    assert len(sesion.exec(select(Producto)).all()) == 2


def test_importa_clientes(sesion):
    a = ic.analizar(sesion, CLIENTES)
    assert (a.nuevas, a.duplicadas, len(a.errores)) == (2, 1, 2)
    ic.aplicar(sesion, a)
    sara = sesion.exec(select(Cliente).where(Cliente.telefono == "3004740274")).one()
    assert sara.nombre == "Sara acevedo"
    assert sara.direccion == "Carrera 41D#74-95 apto 1039, barrio Betania"
    assert sara.email == "sara@correo.co" and sara.cumpleanos == date(1990, 5, 2)
    assert sara.fecha_alta == date(2024, 2, 1)  # la primera compra más antigua
    assert not sara.consentimiento_datos
    assert any("12345" in x for x in a.avisos["Teléfonos que no parecen colombianos (se importan igual, revísalos)"])
    # Un cambio hecho a mano en la app no se pisa al reimportar
    sara.nombre = "Sara Acevedo"
    sesion.add(sara)
    sesion.commit()
    ic.aplicar(sesion, ic.analizar(sesion, CLIENTES))
    assert len(sesion.exec(select(Cliente)).all()) == 2
    sesion.refresh(sara)
    assert sara.nombre == "Sara Acevedo"


def test_numeros_colombianos():
    assert ic._numero("1.234,50") == 1234.5
    assert ic._numero("155.400") == 155400
    assert ic._numero("6,00") == 6
    assert ic.normalizar_telefono("+57 300 474 0274") == "3004740274"
