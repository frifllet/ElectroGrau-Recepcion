import io
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from secrets import token_bytes

from openpyxl import load_workbook

import app as modulo
import copias_cifradas
import direccion
from conftest import CLAVE_PRUEBA, autenticar
from test_economia import liquidar, preparar_orden, valorar
from test_catalogo import crear_servicio


RAIZ="/api/direccion/"


def crear_orden(c):
    cliente=c.post("/api/clientes",json={"nombre":"Titular ficticio","tipo":"taller"}).json
    return preparar_orden(c,cliente["id"])


def iso(dt):
    return dt.isoformat()


def test_tiempo_registro_solapes_correccion_y_roles(cliente_api,monkeypatch):
    c=cliente_api
    orden=crear_orden(c)
    ruta=RAIZ+f"ordenes/{orden['id']}/tiempos"
    reloj=datetime.now(timezone.utc).replace(microsecond=0)-timedelta(minutes=30)

    class Reloj(datetime):
        @classmethod
        def now(cls,tz=None):
            return reloj.astimezone(tz) if tz else reloj.replace(tzinfo=None)

    monkeypatch.setattr(direccion,"datetime",Reloj)
    inicio=c.post(ruta,json={"accion":"iniciar"})
    assert inicio.status_code==200
    id_=inicio.json["id"]
    assert c.post(ruta,json={"accion":"iniciar"}).json["id"]==id_
    reloj+=timedelta(minutes=10)
    assert c.post(ruta,json={"accion":"pausar","sesion_id":id_}).status_code==200
    reloj+=timedelta(minutes=5)
    assert c.post(ruta,json={"accion":"reanudar","sesion_id":id_}).status_code==200
    reloj+=timedelta(minutes=8)
    assert c.post(ruta,json={"accion":"finalizar","sesion_id":id_}).status_code==200
    tiempos=c.get(ruta).json
    primero,segundo=tiempos["tramos"]
    assert sum(t["fin"]-t["inicio"] for t in tiempos["tramos"])==18*60
    i=iso(datetime.fromtimestamp(primero["inicio"],timezone.utc))
    f=iso(datetime.fromtimestamp(primero["fin"],timezone.utc))
    assert c.post(ruta,json={"accion":"manual","inicio":i,"fin":f}).status_code==409
    lab=modulo.app.test_client();autenticar(lab,"laboratorio")
    corregir={"accion":"corregir","tramo_id":primero["id"],"inicio":i,
              "fin":iso(datetime.fromtimestamp(primero["fin"]-60,timezone.utc)),"motivo":"Ajuste ficticio"}
    assert lab.get(ruta).status_code==200 and lab.get(RAIZ+"informe").status_code==403
    assert lab.post(ruta,json=corregir).status_code==403
    assert c.post(ruta,json=corregir).status_code==200
    assert sum(t["fin"]-t["inicio"] for t in c.get(ruta).json["tramos"])==17*60
    assert c.get("/api/seguridad/actividad?operacion=tiempo_corregir").json
    assert c.get(f"/ordenes/{orden['id']}/tiempos").status_code==200


def test_indicadores_margen_factura_parcial_e_inversion(cliente_api):
    c=cliente_api
    hoy=date.today()
    orden=crear_orden(c)
    ruta=RAIZ+f"ordenes/{orden['id']}"
    valorar(c,orden)
    liq,_=liquidar(c,[orden])
    pref=f"/api/economia/liquidaciones/{liq}"
    assert c.post(pref+"/factura",data={"factura":"FAC-PRUEBA","fecha":hoy.isoformat(),"vence":hoy.isoformat()}).status_code==200
    assert c.post(pref+"/cobros",headers={"Idempotency-Key":"dir-prueba"},json={"fecha":hoy.isoformat(),
                  "importe":"20","forma":"Efectivo"}).status_code==201
    fuente=c.post("/api/economia/gastos",data={"fecha":hoy.isoformat(),"proveedor":"Proveedor ficticio","factura":"G-TEST",
          "concepto":"Servicio externo","categoria":"Otros","base":"30","iva":"6.30"})
    assert fuente.status_code==201
    gasto=fuente.json["id"]
    payload={"tipo":"Servicios subcontratados","concepto":"Parte imputada","importe":"10","fecha":hoy.isoformat(),"gasto_id":gasto}
    assert c.post(ruta+"/costes",json=payload).status_code==201
    assert c.post(ruta+"/costes",json=payload).status_code==409
    assert c.put(RAIZ+f"gastos/{gasto}",json={"categoria":"Servicios externos","naturaleza":"Variable"}).status_code==200
    equipo=c.post("/api/compras/equipos",json={"nombre":"Equipo ficticio","categoria":"Osciloscopios",
        "compra":hoy.isoformat(),"coste":"200","moneda":"EUR"}).json["id"]
    assert c.post(RAIZ+f"equipos/{equipo}/vinculos",json={"orden_id":orden["id"]}).status_code==201
    q=dict(periodo="personalizado",desde=hoy.isoformat(),hasta=(hoy+timedelta(days=1)).isoformat())
    d=c.get(RAIZ+"informe",query_string=q)
    assert d.status_code==200,d.text
    r=d.json["resumen"]
    assert (r["base"],r["total"],r["cobros"],r["pendiente"],r["vencido"])==(6763,8182,2000,6182,6182)
    assert (r["directos"],r["gastos"],r["margen"],r["caja"])==(1000,2000,3763,2000)
    assert r["inversion"]=={"EUR":20000} and r["provisional"]
    assert r["margen_con_datos_completos"] is None
    assert d.json["comparacion"]["base"]==0 and d.json["trabajos"][0]["por_hora"] is None
    assert d.json["equipos"][0]["recuperacion"] is None
    for ext in ("pdf","csv","xlsx"):
        archivo=c.get(RAIZ+f"informe.{ext}",query_string=q)
        assert archivo.status_code==200,archivo.text
        if ext=="pdf":
            assert archivo.data.startswith(b"%PDF")
        elif ext=="csv":
            assert "Facturación" in archivo.data.decode("utf-8-sig")
        else:
            assert load_workbook(io.BytesIO(archivo.data)).active.max_row>8


def test_escenarios_permiso_y_restauracion(cliente_api,preparar_app,tmp_path):
    c=cliente_api
    d={"fijos":"3000","variable_pct":"25","remuneracion":"1500","facturacion":"5000",
       "ticket":"100","dias":"20","horas":"120"}
    r=c.post(RAIZ+"simulacion",json=d)
    assert r.json=={"equilibrio":400000,"necesario":600000,"trabajos":60,"diarios":"3.00","hora":5000}
    assert c.get(RAIZ+"escenarios").json=={}
    assert c.put(RAIZ+"escenarios/Previsto",json=d).status_code==200
    assert c.post(RAIZ+"simulacion",json=d|{"variable_pct":"100"}).status_code==400
    recepcion=modulo.app.test_client();autenticar(recepcion,"recepcion")
    assert recepcion.get(RAIZ+"informe").status_code==403
    p="/api/economia/permisos"
    id_=next(x["id"] for x in c.get(p).json["cuentas"] if x["perfil"]=="recepcion")
    assert c.put(p,json={"usuario":id_,"clave_admin":CLAVE_PRUEBA,"permisos":["direccion_lectura"]}).status_code==200
    assert recepcion.get(RAIZ+"informe").status_code==200
    assert recepcion.put(RAIZ+"escenarios/Previsto",json=d).status_code==403
    base,almacen=preparar_app
    key=token_bytes(32)
    copia=copias_cifradas.copiar(base,almacen,tmp_path/"copias",key,"dir")
    resto=tmp_path/"resto"
    copias_cifradas.restaurar(copia,resto,key,tmp_path)
    import sqlite3
    with closing(sqlite3.connect(resto/"electrograu.sqlite3")) as db:
        assert db.execute("SELECT COUNT(*) FROM dir_escenarios").fetchone()==(1,)


def test_coste_historico_y_atribucion_por_servicio(cliente_api):
    c=cliente_api
    orden=crear_orden(c)
    hoy=date.today().isoformat()
    catalogo=crear_servicio(c,precio_taller="80",iva="21")
    material={"codigo":"DIR-MAT","nombre":"Componente ficticio","categoria":"Otros materiales","unidad":"unidad","coste":"3"}
    id_=c.post("/api/compras/materiales",json=material).json["id"]
    mov=f"/api/compras/materiales/{id_}/movimientos"
    assert c.post(mov,json={"tipo":"Entrada","cantidad":"2","motivo":"Prueba","intento":"dir-entrada"}).status_code==201
    assert c.post(mov,json={"tipo":"Salida","cantidad":"1","motivo":"Consumo de prueba","orden_id":orden["id"],
                         "intento":"dir-salida"}).status_code==201
    c.put(f"/api/compras/materiales/{id_}",json=material|{"coste":"99"})
    assert c.put(f"/api/economia/ordenes/{orden['id']}",json={"lineas":[{"tipo":"servicio","cantidad":"1",
        "servicio_id":catalogo["id"],"catalogo_revision":0}]}).status_code==200
    ruta=RAIZ+f"ordenes/{orden['id']}"
    ahora=datetime.now(timezone.utc)
    assert c.post(ruta+"/tiempos",json={"accion":"manual","inicio":iso(ahora-timedelta(hours=2)),
                  "fin":iso(ahora-timedelta(hours=1))}).status_code==200
    assert c.put(ruta+"/revision",json={"costes":True}).status_code==200
    liq,_=liquidar(c,[orden])
    assert c.post(f"/api/economia/liquidaciones/{liq}/factura",data={"factura":"FAC-SERVICIO","fecha":hoy}).status_code==200
    informe=c.get(RAIZ+"informe?periodo=hoy").json
    s,=informe["servicios"]
    assert (s["id"],s["base"],s["coste_medio"],s["margen_hora"])==(catalogo["id"],8000,300,7700)
    assert informe["resumen"]["directos"]==300 and not informe["resumen"]["provisional"]
    assert informe["trabajos"][0]["margen_con_datos_completos"]==7700
    assert informe["trabajos"][0]["materiales"][0]["coste"]==300
