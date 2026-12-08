import sqlite3
from datetime import date
from io import BytesIO
from zipfile import ZipFile

from pypdf import PdfReader

import app as modulo
from conftest import autenticar


RAIZ = "/api/facturacion-pruebas"


def test_facturacion_aislada_revision_emision_y_rectificacion(cliente_api, preparar_app):
    base,_ = preparar_app
    c=cliente_api
    assert c.get("/facturacion-pruebas").status_code==200
    doc={"fecha":date.today().isoformat(),"emisor":{"nombre":"Emisor ficticio","nif":"PRUEBA",
         "domicilio":"Domicilio de prueba"},"cliente":{"nombre":"Cliente ficticio","nif":"PRUEBA",
         "domicilio":"Domicilio de prueba"},"forma":"Transferencia","plazo":30,
         "lineas":[{"tipo":"servicio","concepto":"Diagnosis","cantidad":"1","precio":"50","tasa":"21"}]}
    respuesta=c.post(RAIZ,json=doc)
    assert respuesta.status_code==201
    borrador=respuesta.json
    assert c.get(RAIZ+"?desde=&hasta=").json[0]["id"]==borrador["id"]
    ruta=f"{RAIZ}/{borrador['id']}"
    assert c.put(ruta,json=doc|{"revision":-1}).status_code==409
    editado=c.put(ruta,json=doc|{"revision":0,"plazo":60}).json
    assert editado["revision"]==1
    datos={"cobrar":True,"revision":editado["revision"]}
    factura=c.post(ruta+"/emitir",json=datos).json
    assert factura["numero"]==1 and factura["cobrado"]==6050 and factura["saldo"]==0
    filtros={"ejercicio":str(date.today().year),"cliente":"ficticio","estado":"cobrada","serie":"PRUEBA","numero":"00001"}
    assert [d["id"] for d in c.get(RAIZ,query_string=filtros).json]==[factura["id"]]
    assert c.get(RAIZ,query_string=filtros|{"estado":"pendiente"}).json==[]
    assert c.post(ruta+"/emitir",json=datos).json==factura
    assert c.put(ruta,json=doc|{"revision":factura["revision"]}).status_code==409
    pdf=c.get(ruta+".pdf")
    assert pdf.status_code==200 and "SIN VALIDEZ FISCAL" in PdfReader(BytesIO(pdf.data)).pages[0].extract_text()
    rectificacion=c.post(ruta+"/rectificar",json={"motivo":"Anulación de prueba"}).json
    assert rectificacion["total"]==-6050
    rect=c.post(f"{RAIZ}/{rectificacion['id']}/emitir",json={"revision":0}).json
    assert rect["serie"]=="RECT-PRUEBA" and rect["numero"]==1
    with ZipFile(BytesIO(c.get(RAIZ+"/historico.zip").data)) as paquete:
        assert paquete.read(factura["referencia"]+".pdf")==pdf.data
        assert "facturacion-pruebas.csv" in paquete.namelist()
    with sqlite3.connect(base) as db:
        assert db.execute("SELECT COUNT(*) FROM eco_liquidaciones").fetchone()==(0,)
        assert db.execute("SELECT COUNT(*) FROM eco_cobros").fetchone()==(0,)
    recepcion=modulo.app.test_client()
    autenticar(recepcion,"recepcion")
    assert recepcion.get(RAIZ).status_code==403


def test_ordenes_agrupadas_solo_se_emiten_una_vez_en_pruebas(cliente_api):
    c=cliente_api
    cliente=c.post("/api/clientes",json={"nombre":"Taller ficticio","nif":"PRUEBA","domicilio":"Calle de prueba"}).json
    ordenes=[]
    concepto={"tipo":"servicio","concepto":"Diagnosis","cantidad":"1","precio":"50","tasa":"21"}
    for _ in range(2):
        orden=c.post("/api/ordenes",json={"cliente_id":cliente["id"],"tipo":"modulo","descripcion":"Prueba"}).json
        ordenes.append(orden["id"])
        assert c.put(f"/api/economia/ordenes/{orden['id']}",json={"lineas":[concepto]}).status_code==200
    datos={"fecha":date.today().isoformat(),"emisor":{"nombre":"Emisor ficticio","nif":"PRUEBA",
           "domicilio":"Calle de prueba"},"forma":"Transferencia","ordenes":ordenes}
    anterior=c.post(RAIZ,json=datos).json
    reintento=c.post(RAIZ,json=datos).json
    assert anterior["cliente"]["nombre"]==cliente["nombre"] and anterior["total"]==12100
    assert c.post(f"{RAIZ}/{anterior['id']}/emitir",json={"revision":0}).status_code==200
    assert c.post(f"{RAIZ}/{reintento['id']}/emitir",json={"revision":0}).status_code==409
    assert c.get("/api/economia/liquidaciones").json==[]
