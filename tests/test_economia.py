import os
from datetime import date, timedelta
from io import BytesIO

from openpyxl import load_workbook
from pypdf import PdfReader

import app as modulo
import copias_cifradas
import economia
from conftest import CLAVE_PRUEBA, autenticar


RAIZ="/api/economia/"


def preparar_orden(cliente, id_cliente):
    orden=cliente.post("/api/ordenes",json={
        "cliente_id":id_cliente,"tipo":"modulo","descripcion":"Prueba",
    }).json
    assert cliente.put(f"/api/ordenes/{orden['id']}",json={
        "estado":"Finalizado","referencia":"ECU","descripcion":"Prueba",
    }).status_code==200
    return orden


def valorar(cliente,orden,concepto="Diagnosis"):
    r=cliente.put(RAIZ+f"ordenes/{orden['id']}",json={"lineas":[
        {"tipo":"mano de obra","concepto":concepto,"cantidad":"1.5","precio":"50.025","descuento":"10","tasa":"21"},
        {"tipo":"material","concepto":"Material ficticio","cantidad":"2","precio":"0.05","tasa":"10"},
    ]})
    assert r.status_code==200,r.text
    return r.json


def liquidar(cliente,ordenes):
    cuerpo={"ordenes":[o["id"] for o in ordenes],"periodo":date.today().strftime("%Y-%m")}
    vista=cliente.post(RAIZ+"liquidaciones/previsualizar",json=cuerpo)
    assert vista.status_code==200,vista.text
    r=cliente.post(RAIZ+"liquidaciones",json={**cuerpo,"token":vista.json["token"]})
    assert r.status_code==201,r.text
    assert cliente.post(RAIZ+"liquidaciones",json={**cuerpo,"token":vista.json["token"]}).status_code==409
    return r.json["id"],vista.json["propuesta"]


def test_economia_importes_agrupacion_y_exportaciones(cliente_api):
    titular=cliente_api.post("/api/clientes",json={"nombre":"Taller ficticio","tipo":"taller",
                             "domicilio":"Calle de prueba","localidad":"Localidad ficticia"}).json
    ordenes=[preparar_orden(cliente_api,titular["id"]) for _ in range(2)]
    totales=valorar(cliente_api,ordenes[0],"=Texto ficticio")
    assert totales=={"base":6763,"iva":1419,"total":8182}
    valorar(cliente_api,ordenes[1])
    filtro=cliente_api.get(RAIZ+"pendientes?tipo=taller&importe=80").json
    assert len(filtro)==2
    assert cliente_api.post(RAIZ+"liquidaciones/previsualizar",json={
        "ordenes":[o["id"] for o in ordenes],"periodo":date.today().strftime("%Y-%m"),
    }).status_code==400
    assert cliente_api.put(RAIZ+f"clientes/{titular['id']}",json={"modo":"mensual","forma":"Transferencia","plazo":30}).status_code==200
    liq,vista=liquidar(cliente_api,ordenes)
    assert vista["total"]==16364
    assert cliente_api.get(RAIZ+"pendientes").json==[]
    assert cliente_api.put(RAIZ+f"ordenes/{ordenes[0]['id']}",json={"lineas":[]}).status_code==409
    csv=cliente_api.get(RAIZ+f"liquidaciones/{liq}.csv")
    assert "NO ES UNA FACTURA FISCAL" in csv.data.decode("utf-8-sig")
    assert "'=Texto ficticio" in csv.data.decode("utf-8-sig")
    xlsx=cliente_api.get(RAIZ+f"liquidaciones/{liq}.xlsx")
    hoja=load_workbook(BytesIO(xlsx.data)).active
    assert any(c.value=="=Texto ficticio" and c.data_type=="s" for fila in hoja for c in fila)
    pdf=cliente_api.get(RAIZ+f"liquidaciones/{liq}.pdf")
    assert "NO ES UNA FACTURA FISCAL" in PdfReader(BytesIO(pdf.data)).pages[0].extract_text()
    ruta = RAIZ + f"liquidaciones/{liq}"
    hoy = date.today().isoformat()
    for orden in ordenes:
        assert cliente_api.post(f"/api/ordenes/{orden['id']}/entrega", json={"receptor": "Prueba"}).status_code == 201

    def comprobar_situacion(esperada):
        assert [o["situacion_final"] for o in cliente_api.get("/api/ordenes").json] == [esperada, esperada]

    comprobar_situacion("Entregado pendiente de facturar")
    anticipo = {"fecha": hoy, "importe": "20.00", "forma": "Transferencia", "anticipo": True}
    cabecera = {"Idempotency-Key": "anticipo-agrupado"}
    registro = cliente_api.post(ruta + "/cobros", headers=cabecera, json=anticipo)
    assert registro.status_code == 201
    assert cliente_api.post(ruta + "/cobros", headers=cabecera, json=anticipo).json == registro.json
    comprobar_situacion("Entregado pendiente de facturar")
    assert cliente_api.post(ruta + "/factura", data={"factura": "AGRUPADA-FICTICIA", "fecha": hoy}).status_code == 200
    comprobar_situacion("Facturado parcialmente cobrado")
    assert cliente_api.post(ruta + "/cobros", headers={"Idempotency-Key": "saldo-agrupado"}, json={
        "fecha": hoy, "importe": "143.64", "forma": "Transferencia"
    }).status_code == 201
    comprobar_situacion("Facturado y cobrado")
    informe = RAIZ + "informe"
    filtros = {"cliente":titular["id"], "desde":hoy, "hasta":hoy}
    datos_informe = cliente_api.get(informe, query_string=filtros).json
    assert [f["id"] for f in datos_informe["emitidas"]]==[liq]
    assert cliente_api.get(informe,query_string={**filtros,"estado_cobro":"pendiente"}).json["emitidas"]==[]
    assert [f["id"] for f in cliente_api.get(informe,query_string={**filtros,"estado_cobro":"cobrado"}).json["emitidas"]]==[liq]
    for extension in ("pdf","csv","xlsx"):
        respuesta=cliente_api.get(informe+"."+extension,query_string={**filtros,"seccion":"emitidas"})
        assert respuesta.status_code==200
        assert "emitidas" in respuesta.headers["Content-Disposition"]
    assert cliente_api.get(informe+".csv",query_string={**filtros,"seccion":"desconocido"}).status_code==400


def test_factura_cobros_gastos_y_restauracion(cliente_api,preparar_app,tmp_path):
    cliente=cliente_api.post("/api/clientes",json={"nombre":"Cliente ficticio"}).json
    orden=preparar_orden(cliente_api,cliente["id"])
    valorar(cliente_api,orden)
    liq,_=liquidar(cliente_api,[orden])
    pref=RAIZ+f"liquidaciones/{liq}"
    hoy=date.today().isoformat()
    pdf=b"%PDF-1.4\n%%EOF"
    assert cliente_api.post(pref+"/cobros",headers={"Idempotency-Key":"sin-factura"},json={
        "fecha":hoy,"importe":"10.00","forma":"Efectivo"
    }).status_code==400
    assert cliente_api.post(pref+"/factura",data={
        "factura":"GEST-FICTICIA","fecha":(date.today()-timedelta(days=2)).isoformat(),
        "documento":(BytesIO(pdf),"factura.pdf"),
    }).status_code==200
    assert cliente_api.get(RAIZ+"cobros").json[0]["estado"]=="Vencido"
    datos={"fecha":hoy,"importe":"10.00","forma":"Transferencia","referencia":"Ensayo"}
    clave={"Idempotency-Key":"cobro-parcial"}
    parcial=cliente_api.post(pref+"/cobros",headers=clave,json=datos)
    assert parcial.status_code==201
    assert cliente_api.post(pref+"/cobros",headers=clave,json=datos).json==parcial.json
    assert cliente_api.get(RAIZ+"cobros").json[0]["saldo"]==7182
    assert cliente_api.post(pref+"/cobros",headers={"Idempotency-Key":"resto"},
                            json={**datos,"importe":"71.82"}).status_code==201
    assert cliente_api.get(RAIZ+"cobros").json[0]["estado"]=="Cobrado"
    gasto={"proveedor":"Proveedor Ficticio","factura":"PF-100","fecha":hoy,"concepto":"Material",
           "categoria":"Recambios","base":"100.00","iva":"21.00"}
    alta=cliente_api.post(RAIZ+"gastos",data=gasto|{"documento":(BytesIO(pdf),"gasto.pdf")})
    assert alta.status_code==201
    assert cliente_api.post(RAIZ+"gastos",data=gasto|{"proveedor":" proveedor  ficticio "}).status_code==409
    assert cliente_api.put(RAIZ+f"gastos/{alta.json['id']}",json={"pagado":True,"gestoria":False}).status_code==200
    informe=cliente_api.get(RAIZ+"informe").json
    assert informe["cobrado"]==8182 and informe["total_gastos"]["total"]==12100 and len(informe["gastos_gestoria"])==1
    assert cliente_api.get(RAIZ+"informe.xlsx").status_code==200
    base,lab=preparar_app
    clave_backup=os.urandom(32)
    respaldo=copias_cifradas.copiar(base,lab,tmp_path / "c",clave_backup)
    restaurada=copias_cifradas.restaurar(respaldo,tmp_path / "r",clave_backup,tmp_path)
    assert len(list((restaurada/"economia_archivos").glob("*.pdf")))==2


def test_permisos_bancos_y_propuesta_sepa(cliente_api,monkeypatch):
    recepcion=modulo.app.test_client()
    autenticar(recepcion,"recepcion")
    lab=modulo.app.test_client()
    autenticar(lab,"laboratorio")
    assert recepcion.get("/economia").status_code==403
    assert lab.get(RAIZ+"informe").status_code==403
    id_recepcion=next(x["id"] for x in cliente_api.get(RAIZ+"permisos").json["cuentas"] if x["nombre"]=="recepcion")
    assert cliente_api.put(RAIZ+"permisos",json={"usuario":id_recepcion,"clave_admin":CLAVE_PRUEBA,
                          "permisos":["valoracion"]}).status_code==200
    assert recepcion.get("/economia").status_code==200
    assert recepcion.get(RAIZ+"informe").status_code==403
    assert recepcion.get(RAIZ+"mandatos").status_code==403
    assert recepcion.get(RAIZ+"remesas/candidatas").status_code==403
    cliente=cliente_api.post("/api/clientes",json={"nombre":"Cliente SEPA de ensayo"}).json
    o=preparar_orden(cliente_api,cliente["id"])
    valorar(cliente_api,o)
    cliente_api.put(RAIZ+f"clientes/{cliente['id']}",json={"modo":"individual","forma":"Domiciliación bancaria","plazo":0})
    liquidacion,_=liquidar(cliente_api,[o])
    hoy=date.today().isoformat()
    assert cliente_api.post(RAIZ+f"liquidaciones/{liquidacion}/factura",data={"factura":"DEMO-SEPA","fecha":hoy}).status_code==200
    monkeypatch.setenv("ELECTROGRAU_CLAVE_BANCARIA","ruta-de-prueba")
    monkeypatch.delenv("ELECTROGRAU_CLAVE_COPIAS",raising=False)
    clave_banco=os.urandom(32)
    monkeypatch.setattr(copias_cifradas,"cargar_clave",lambda *args:clave_banco)
    cuenta="0"*20
    iban="ES"+str(98-int(cuenta+"142800")%97).zfill(2)+cuenta
    mandato=cliente_api.post(RAIZ+"mandatos",json={"cliente_id":cliente["id"],"referencia":"MANDATO-DEMO",
                     "firma":hoy,"esquema":"CORE","iban":iban})
    assert mandato.status_code==201,mandato.text
    assert iban not in cliente_api.get(RAIZ+"mandatos").text
    with modulo.conexion() as db:
        protegido=db.execute("SELECT protegido FROM eco_mandatos").fetchone()[0]
        assert iban.encode() not in protegido
    propuesta={"fecha":hoy,"lineas":[{"liquidacion":liquidacion,"mandato":mandato.json["id"]}]}
    candidatas=cliente_api.get(RAIZ+"remesas/candidatas",query_string={"fecha":hoy})
    assert candidatas.json[0]["id"]==liquidacion and candidatas.json[0]["mandatos"][0]["id"]==mandato.json["id"]
    assert iban not in candidatas.text
    assert cliente_api.post(RAIZ+"remesas",json=propuesta).status_code==201
    assert cliente_api.get(RAIZ+"remesas/candidatas").json==[]
    assert cliente_api.post(RAIZ+"remesas",json=propuesta).status_code==409
    assert cliente_api.get(RAIZ+"cobros").json[0]["cobrado"]==0
