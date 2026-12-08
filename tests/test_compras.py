import csv
import io
from contextlib import closing
from datetime import date, timedelta
from secrets import token_bytes

from PIL import Image
from openpyxl import load_workbook

import app as modulo
import copias_cifradas
from conftest import CLAVE_PRUEBA, autenticar


RAIZ="/api/compras/"
HOY=date.today().isoformat()


def crear(cliente, area, datos):
    r=cliente.post(RAIZ+area,json=datos)
    assert r.status_code==201,r.text
    return r.json["id"]


def prueba_pedido(cliente, proveedor):
    return crear(cliente,"pedidos",dict(proveedor_id=proveedor,numero="P-100",fecha=HOY,moneda="EUR",
        transporte="5",estado="Pedido realizado",lineas=[dict(concepto="Componentes",cantidad="3",
        precio="12.50",descuento="10",tasa="21")]))


def test_fichas_pedidos_recepcion_movimientos_y_coste_historico(cliente_api):
    c=cliente_api
    proveedor=crear(c,"proveedores",{"nombre":"Electrónica Única","razon":"Proveedor Ficticio","fiscal":"A01"})
    assert c.post(RAIZ+"proveedores",json={"nombre":"electronica unica"}).status_code==409
    assert c.post(RAIZ+"proveedores",json={"nombre":"Otro","fiscal":"a-01"}).status_code==409
    assert c.put(RAIZ+f"proveedores/{proveedor}",json={"nombre":"Electrónica Editada","fiscal":"A01"}).status_code==200
    assert c.get(RAIZ+"proveedores?q=electronica%20editada").json[0]["id"]==proveedor
    material=crear(c,"materiales",dict(codigo="MAT-01",nombre="Conector ficticio",proveedor_id=proveedor,
                                      categoria="Conectores y terminales",unidad="unidad",minimo="2"))
    pedido=prueba_pedido(c,proveedor)
    ruta=RAIZ+f"pedidos/{pedido}"
    linea,=c.get(ruta).json["lineas"]
    primera=dict(linea_id=linea["id"],cantidad="2",destino="Inventario",material_id=material,intento="r1")
    r=c.post(ruta+"/recepciones",json=primera)
    assert r.status_code==201 and r.json["estado"]=="Recibido parcialmente"
    assert c.post(ruta+"/recepciones",json=primera).json["id"]==r.json["id"]
    assert c.post(ruta+"/recepciones",json=primera|{"cantidad":"1"}).status_code==409
    r=c.post(ruta+"/recepciones",json=primera|{"intento":"r2","cantidad":"1","destino":"Equipamiento",
        "equipo":{"nombre":"Equipo ficticio","categoria":"Osciloscopios","serie":"PRUEBA-001"}})
    assert r.status_code==201 and r.json["estado"]=="Recibido"
    assert c.get(RAIZ+f"equipos/{r.json['equipo_id']}").json["registro"]["coste"]==1125
    assert c.get(RAIZ+f"materiales/{material}").json["registro"]["stock"]==2000
    cliente=c.post("/api/clientes",json={"nombre":"Titular ficticio"}).json
    orden=c.post("/api/ordenes",json={"cliente_id":cliente["id"],"tipo":"modulo","descripcion":"Prueba"}).json
    mov=RAIZ+f"materiales/{material}/movimientos"
    salida=dict(tipo="Salida",cantidad="1",motivo="Prueba",orden_id=orden["id"],intento="m1")
    m=c.post(mov,json=salida)
    assert m.status_code==201 and m.json["stock"]==1000
    assert c.post(mov,json=salida).json["id"]==m.json["id"]
    assert c.post(mov,json=salida|{"cantidad":"2","intento":"m2"}).status_code==409
    assert c.post(mov,json=salida|{"cantidad":"2","intento":"m3","autorizar_negativo":True}).status_code==201
    detalle=c.get(RAIZ+f"materiales/{material}").json
    assert detalle["movimientos"][0]["negativo"]==1
    valor=f"/api/economia/ordenes/{orden['id']}"
    consumo=c.get(valor).json["materiales"][0]
    assert consumo["precio"]=="11.25"
    assert c.put(valor,json={"lineas":[dict(tipo="material",concepto="Conector",cantidad="1",precio="15",
                 tasa="21",movimiento_id=consumo["id"])]}).status_code==200
    ficha=dict(codigo="MAT-01",nombre="Conector ficticio",categoria="Conectores y terminales",unidad="unidad",coste="99")
    assert c.put(RAIZ+f"materiales/{material}",json=ficha).status_code==200
    assert c.get(valor).json["lineas"][0]["material"]["precio"]=="11.25"
    assert c.get(RAIZ+"panel").json["stock_bajo"]
    assert c.get("/api/seguridad/actividad?operacion=movimiento_negativo_autorizado").json


def test_factura_compartida_pagos_avisos_permisos_y_restauracion(cliente_api, preparar_app, tmp_path):
    c=cliente_api
    p=crear(c,"proveedores",{"nombre":"Proveedor Ficticio","razon":"Distribución Ficticia","fiscal":"NO-REAL"})
    pedido=prueba_pedido(c,p)
    anterior=c.post("/api/economia/gastos",data=dict(proveedor="Distribución Ficticia",factura="F-101",fecha=HOY,
                   concepto="Gasto inicial",categoria="Material",base="25",iva="5"))
    assert anterior.status_code==201,anterior.text
    datos=dict(proveedor_id=p,pedido_id=pedido,factura="F-101",fecha=HOY,concepto="Gasto inicial",
               categoria="Material",base="25",iva="5",origen="Importación")
    assert c.post(RAIZ+"facturas",json=datos).json["gasto_id"]==anterior.json["id"]
    factura=anterior.json["id"]
    r=c.put(RAIZ+f"facturas/{factura}",json=datos)
    assert r.status_code==200,r.text
    assert len(c.get("/api/economia/gastos").json)==1
    assert c.post("/api/economia/gastos",data=dict(proveedor="NO-REAL",factura="F101",fecha=HOY,
                  concepto="Duplicado",categoria="Material",base="25",iva="5")).status_code==409
    assert c.post(RAIZ+f"facturas/{factura}/pagos",json={"importe":"30","forma":"Efectivo","fecha":HOY}).status_code==201
    assert c.get("/api/economia/gastos").json[0]["pagado"]==1
    img=io.BytesIO()
    Image.new("RGB",(12,12),"black").save(img,format="PNG")
    img.seek(0)
    doc=c.post(RAIZ+f"facturas/{factura}/documentos",data={"tipo":"Factura","archivo":(img,"ficticia.png")})
    assert doc.status_code==201,doc.text
    assert c.get(RAIZ+f"documentos/{doc.json['id']}").mimetype=="image/png"
    vence=(date.today()+timedelta(days=12)).isoformat()
    eq=crear(c,"equipos",dict(nombre="Osciloscopio ficticio",categoria="Osciloscopios",vence=vence,
                              factura_id=factura,compra=HOY,coste="15"))
    datos_licencia=dict(nombre="Software ficticio",tipo="Acceso temporal",equipo_id=eq,vence=vence,estado="Activa")
    licencia=crear(c,"licencias",datos_licencia)
    assert c.get(RAIZ+f"licencias/{licencia}").json["registro"]["avisos"]=="7,15,30"
    panel=c.get(RAIZ+"panel").json
    assert panel["garantias"][0]["aviso"]["umbral"]==panel["licencias"][0]["aviso"]["umbral"]==15
    ruta=RAIZ+f"licencias/{licencia}"
    assert c.put(ruta,json=datos_licencia|{"avisos":"365, 4, 12"}).status_code==200
    assert c.get(ruta).json["registro"]["avisos"]=="4,12,365"
    assert c.put(ruta,json=datos_licencia|{"avisos":"0,30"}).status_code==400
    assert panel["gastos_corrientes"]==0 and panel["inversion"]=={"EUR":1500}
    for ext in ("pdf","csv","xlsx"):
        r=c.get(RAIZ+f"facturas.{ext}")
        assert r.status_code==200,r.text
        if ext=="pdf": assert r.data.startswith(b"%PDF")
        if ext=="csv": assert list(csv.reader(io.StringIO(r.data.decode("utf-8-sig")),delimiter=";"))[-1][2]=="F-101"
        if ext=="xlsx": assert load_workbook(io.BytesIO(r.data)).active["C4"].value=="F-101"
    lab=modulo.app.test_client();autenticar(lab,"laboratorio")
    assert lab.get(RAIZ+"equipos").status_code==200 and "coste" not in lab.get(RAIZ+"equipos").json[0]
    assert lab.get(RAIZ+"licencias").status_code==403
    assert lab.get(RAIZ+f"documentos/{doc.json['id']}").status_code==403
    recepcion=modulo.app.test_client();autenticar(recepcion,"recepcion")
    assert recepcion.get(RAIZ+"proveedores").status_code==403
    permisos="/api/economia/permisos"
    cuentas={u["perfil"]:u["id"] for u in c.get(permisos).json["cuentas"]}
    asignar=lambda perfil,alcances:c.put(permisos,json={"usuario":cuentas[perfil],"permisos":alcances,
                                                        "clave_admin":CLAVE_PRUEBA})
    assert asignar("recepcion",["compras_gestion"]).status_code==200
    assert recepcion.get(RAIZ+"proveedores").status_code==200
    assert recepcion.get("/economia").status_code==403
    assert asignar("laboratorio",["compras_gestion"]).status_code==400
    assert asignar("laboratorio",["inventario_movimientos"]).status_code==200
    m=crear(c,"materiales",dict(codigo="MAT-PERM",nombre="Material ficticio",categoria="Otros materiales",unidad="unidad"))
    assert lab.post(RAIZ+f"materiales/{m}/movimientos",json={"tipo":"Entrada","cantidad":"1","motivo":"Prueba",
                    "intento":"lab-1"}).status_code==201
    assert lab.post(RAIZ+f"materiales/{m}/movimientos",json={"tipo":"Salida","cantidad":"2","motivo":"Prueba",
                    "intento":"lab-2","autorizar_negativo":True}).status_code==409
    assert "coste" not in lab.get(RAIZ+f"materiales/{m}").json["movimientos"][0]
    base,almacen=preparar_app
    clave=token_bytes(32)
    copia=copias_cifradas.copiar(base,almacen,tmp_path/"copias",clave,"cmp")
    copias_cifradas.verificar(copia,clave,tmp_path)
    resto=tmp_path/"resto"
    copias_cifradas.restaurar(copia,resto,clave,tmp_path)
    import sqlite3
    with closing(sqlite3.connect(resto/"electrograu.sqlite3")) as db:
        assert db.execute("SELECT COUNT(*) FROM cmp_facturas").fetchone()==(1,)
        archivo=db.execute("SELECT archivo FROM cmp_documentos").fetchone()[0]
        assert (resto/"economia_archivos"/archivo).is_file()
    modulo.inicializar()
    assert c.get(RAIZ+"facturas").json[0]["id"]==factura
