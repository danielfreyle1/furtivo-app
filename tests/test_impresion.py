import json

from sqlmodel import select

from app import impresion as imp
from app import ventas as v
from app.models import ColaImpresion, Producto


def test_generar_documentos():
    comanda = imp.generar("comanda", {"numero": 7, "hora": "19:30", "tipo": "mesa", "mesa": "4", "items": [
        {"cantidad": 2, "producto": "Salchipapa costeñita", "modificadores": "Sin piña", "notas": "bien tostada"}]})
    assert b"#7" in comanda and b"coste\xa4ita" in comanda and b"Sin pi\xa4a" in comanda
    assert b"$" not in comanda  # la comanda no lleva precios
    assert comanda.endswith(b"\x1dV\x00")  # corte de papel
    comp = imp.generar("comprobante", {"numero": 7, "fecha": "2026-12-17 19:30", "total": 46000,
                                       "items": [{"cantidad": 2, "producto": "Perro", "modificadores": None, "subtotal": 46000}],
                                       "pagos": [{"medio": "efectivo", "valor": 46000}]}, ancho=32)
    assert b"$46.000" in comp and b"no es factura" in comp


def test_sin_configurar_queda_pendiente(sesion):
    imp.encolar(sesion, "prueba", {"hora": "x"})
    sesion.commit()
    assert imp.procesar_cola(sesion, config={}) == 0
    t = sesion.exec(select(ColaImpresion)).one()
    assert t.estado == "error" and "sin configurar" in t.error and t.intentos == 1


def test_100_pedidos_sin_perder_comandas(sesion):
    """Entregable 1D: 100 pedidos seguidos, apagando la impresora a mitad."""
    p = Producto(nombre="Gaseosa", precio=4000)
    sesion.add(p)
    sesion.commit()
    turno = v.abrir_turno(sesion, 0, None)
    impresos: list[int] = []
    encendida = {"si": True}

    def enviar_falso(_impresora, datos):
        if not encendida["si"]:
            raise OSError("La impresora no responde")
        impresos.append(int(datos.split(b"#", 1)[1].split(b"\n", 1)[0]))

    config = {"principal": {"tipo": "archivo"}}
    for i in range(1, 101):
        v.crear_pedido(sesion, turno, [v.ItemSolicitado(p.id)], "llevar", [v.PagoSolicitado("efectivo", 4000)])
        if i == 40:
            encendida["si"] = False  # se apaga
        if i == 70:
            encendida["si"] = True   # se vuelve a prender
        if i % 3 == 0:
            imp.procesar_cola(sesion, config, enviar_falso)
    imp.procesar_cola(sesion, config, enviar_falso)
    assert impresos == list(range(1, 101))  # todas, una vez y en orden
    assert all(t.estado == "impreso" for t in sesion.exec(select(ColaImpresion)))


def test_enrutamiento_con_respaldo_a_principal():
    config = {"principal": {"tipo": "archivo", "destino": "a"}}
    assert imp.impresora_para(config, "cocina") == config["principal"]
    config["cocina"] = {"tipo": "red", "destino": "192.168.1.60"}
    assert imp.impresora_para(config, "cocina")["tipo"] == "red"


def test_falla_una_impresora_no_frena_la_otra(sesion):
    imp.encolar(sesion, "prueba", {"hora": "1"}, impresora="cocina")
    imp.encolar(sesion, "prueba", {"hora": "2"}, impresora="principal")
    imp.encolar(sesion, "prueba", {"hora": "3"}, impresora="cocina")
    sesion.commit()
    config = {"principal": {"tipo": "archivo", "destino": "p"}, "cocina": {"tipo": "red", "destino": "c"}}

    def enviar(imp_conf, _datos):
        if imp_conf["tipo"] == "red":
            raise OSError("apagada")

    assert imp.procesar_cola(sesion, config, enviar) == 1
    estados = [(t.impresora, t.estado, t.intentos) for t in sesion.exec(select(ColaImpresion).order_by(ColaImpresion.id))]
    # El 3 no se intentó para no imprimir comandas de cocina en desorden
    assert estados == [("cocina", "error", 1), ("principal", "impreso", 0), ("cocina", "pendiente", 0)]


def test_cierre_de_turno_se_imprime(sesion):
    t = v.abrir_turno(sesion, 50_000, None)
    v.cerrar_turno(sesion, t)
    trabajo = sesion.exec(select(ColaImpresion)).one()
    assert trabajo.documento == "cierre_caja"
    assert json.loads(trabajo.contenido_json)["efectivo_esperado"] == 50_000
