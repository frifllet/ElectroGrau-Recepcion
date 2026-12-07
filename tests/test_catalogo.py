import csv
import io
from contextlib import closing
from datetime import date

from openpyxl import load_workbook
from pypdf import PdfReader

import app as modulo
from conftest import autenticar


RAIZ = "/api/catalogo/"
ECO = "/api/economia/"


def crear_servicio(cliente, **cambios):
    categoria = cliente.get(RAIZ+"categorias").json["categorias"][0]["id"]
    datos = dict(codigo="PRB-019",nombre="Medición de referencia",categoria_id=categoria,
                 descripcion="Prueba de señal y comprobación",unidad="hora",palabras="osciloscopio, sensórica",
                 precio_publico="31,25",precio_taller="20",iva="21")
    r = cliente.post(RAIZ+"servicios",json=datos | cambios)
    assert r.status_code == 201
    return r.json


def test_catalogo_inicial_busqueda_revision_auditoria_y_exportaciones(cliente_api):
    iniciales = cliente_api.get(RAIZ+"servicios").json
    assert len({x["categoria_id"] for x in iniciales}) == 17
    assert len(iniciales) == 51 and {x["activo"] for x in iniciales} == {0,1}
    assert all(x["precio_publico"] is None and x["total_taller"] is None for x in iniciales)
    categoria = cliente_api.post(RAIZ+"categorias",json={"nombre":"Óptica de ensayo"}).json
    sub = cliente_api.post(RAIZ+"categorias",json={"nombre":"Análisis térmico","categoria_id":categoria["id"]}).json
    s = crear_servicio(cliente_api,categoria_id=categoria["id"],subcategoria_id=sub["id"])
    ruta = RAIZ+f"servicios/{s['id']}"
    assert s["total_publico"] == 3781 and s["total_taller"] == 2420
    for q in ["prb019","prb-019","sensorica","medicion referencia","optica termico"]:
        assert [x["id"] for x in cliente_api.get(RAIZ+"servicios",query_string={"q":q}).json] == [s["id"]]
    repetido = dict(codigo="PRB019",nombre="Otro servicio",categoria_id=categoria["id"],unidad="hora")
    assert cliente_api.post(RAIZ+"servicios",json=repetido).status_code == 409
    assert cliente_api.put(ruta,json={"revision":0,"categoria_id":iniciales[0]["categoria_id"]}).status_code == 400
    actual = cliente_api.put(ruta,json={"revision":0,"precio_publico":None,"precio_taller":"0","nombre":"Medición actualizada"}).json
    assert actual["id"] == s["id"] and actual["precio_publico"] is None and actual["total_taller"] == 0
    assert actual["revision"] == 1
    assert cliente_api.put(ruta,json={"revision":0,"precio_publico":"1"}).status_code == 409
    assert cliente_api.get(ruta,query_string={"tipo_cliente":"taller"}).json["precio"] == 0
    publico = cliente_api.get(RAIZ+"servicios?pendiente=1&tarifa=publico&orden=precio").json
    assert s["id"] in {x["id"] for x in publico}
    taller = cliente_api.get(RAIZ+"servicios?pendiente=1&tarifa=taller").json
    assert s["id"] not in {x["id"] for x in taller}
    historial = cliente_api.get(ruta+"/historial").json
    assert {(f["campo"],f["anterior"],f["nuevo"],f["usuario"]) for f in historial[:2]} == {
        ("precio_publico",3125,None,"administrador"),("precio_taller",2000,0,"administrador")}
    assert all(f["fecha"] for f in historial)
    for formato in ["pdf","csv","xlsx"]:
        salida = cliente_api.get(RAIZ+f"tarifas.{formato}?q=prb019&tarifa=taller")
        assert salida.status_code == 200 and f"precios-taller.{formato}" in salida.headers["Content-Disposition"]
        if formato == "pdf":
            assert "PRB-019" in PdfReader(io.BytesIO(salida.data)).pages[0].extract_text()
        elif formato == "csv":
            assert list(csv.reader(io.StringIO(salida.data.decode("utf-8-sig")),delimiter=";"))[-1][4:7] == ["0.00","21.00","0.00"]
        else:
            hoja = load_workbook(io.BytesIO(salida.data),read_only=True).active
            assert [c.value for c in hoja[4]][4:7] == [0,21,0]
    modulo.inicializar()
    assert cliente_api.get(ruta).json["revision"] == 1
    assert len(cliente_api.get(RAIZ+"servicios").json) == 52


def test_valoracion_por_tipo_historicos_y_permisos(cliente_api):
    servicio = crear_servicio(cliente_api,precio_publico="40",precio_taller="30",iva="10")
    pendiente = crear_servicio(cliente_api,codigo="PRB-020",precio_publico=None,precio_taller=None)
    recepcion = modulo.app.test_client()
    laboratorio = modulo.app.test_client()
    autenticar(recepcion,"recepcion")
    autenticar(laboratorio,"laboratorio")
    assert recepcion.get("/precios-unitarios").status_code == 200
    assert recepcion.put(RAIZ+f"servicios/{servicio['id']}",json={"revision":0,"precio_taller":"1"}).status_code == 403
    assert laboratorio.get(RAIZ+"servicios").status_code == 403
    assert laboratorio.post(RAIZ+"servicios",json={}).status_code == 403
    for tipo in ("particular","taller"):
        cliente = cliente_api.post("/api/clientes",json={"nombre":"Ficha "+tipo,"tipo":tipo}).json
        orden = cliente_api.post("/api/ordenes",json={"cliente_id":cliente["id"],"tipo":"vehiculo","descripcion":"Prueba"}).json
        ruta = ECO+f"ordenes/{orden['id']}"
        if tipo == "particular":
            assert recepcion.get(ruta+"/servicios?q=prb019").status_code == 403
            with closing(modulo.conexion()) as db, db:
                db.execute("INSERT INTO eco_permisos SELECT id,'valoracion' FROM seg_usuarios WHERE perfil='recepcion'")
        cotizacion, = recepcion.get(ruta+"/servicios?q=prb019").json["servicios"]
        assert (cotizacion["tarifa"],cotizacion["precio"]) == (("taller","30.00") if tipo=="taller" else ("publico","40.00"))
        base = dict(tipo="mano de obra",cantidad="2",descuento="0",servicio_id=servicio["id"],catalogo_revision=0)
        assert recepcion.put(ruta,json={"lineas":[base | {"precio":"1"}]}).status_code == 403
        falta = base | {"servicio_id":pendiente["id"]}
        assert recepcion.put(ruta,json={"lineas":[falta]}).status_code == 400
        assert recepcion.put(ruta,json={"lineas":[falta | {"precio":"18"}]}).status_code == 200
        normal = recepcion.put(ruta,json={"lineas":[base | {"concepto":"no guardado","tasa":"99"}]}).json
        assert normal["total"] == (6600 if tipo=="taller" else 8800)
        assert normal["lineas"][0]["concepto"] == servicio["descripcion"]
    original = recepcion.get(ruta).json["lineas"][0]
    assert cliente_api.put(RAIZ+f"servicios/{servicio['id']}",json={"revision":0,"precio_taller":"99","iva":"21",
                                                                 "descripcion":"Otro texto","activo":False}).status_code == 200
    assert recepcion.get(ruta).json["lineas"][0] == original
    anterior = base | {"catalogo_linea":original["catalogo"]["linea"],"cantidad":"3"}
    guardada = recepcion.put(ruta,json={"lineas":[anterior]}).json
    assert guardada["total"] == 9900
    assert guardada["lineas"][0]["catalogo"] == original["catalogo"]
    assert cliente_api.put(ruta,json={"lineas":[anterior | {"precio":"25"}]}).json["total"] == 8250
    assert recepcion.get(ruta+"/servicios?q=prb019").json["servicios"] == []
    assert cliente_api.put(f"/api/ordenes/{orden['id']}",json={
        "estado":"Finalizado","referencia":"ECU","descripcion":"Prueba"}).status_code == 200
    datos = {"ordenes":[orden["id"]],"periodo":date.today().strftime("%Y-%m")}
    vista = cliente_api.post(ECO+"liquidaciones/previsualizar",json=datos).json
    liquidacion = cliente_api.post(ECO+"liquidaciones",json=datos | {"token":vista["token"]}).json["id"]
    previa = cliente_api.get(ECO+f"liquidaciones/{liquidacion}.csv").data
    assert b"25" in previa and b"82.50" in previa
    cliente_api.put(RAIZ+f"servicios/{servicio['id']}",json={"revision":1,"precio_taller":"110","iva":"5"})
    assert cliente_api.get(ECO+f"liquidaciones/{liquidacion}.csv").data == previa
    assert cliente_api.put(ruta,json={"lineas":[anterior]}).status_code == 409
