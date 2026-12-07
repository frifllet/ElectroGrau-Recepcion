from contextlib import closing

import pytest

import app as modulo
from catalogo_lotes import aplicar_lote


RAIZ = "/api/catalogo/"


def lote():
    base = dict(unidad="hora",precio_taller="53.50",precio_publico="93.75",
                categoria="Categoría ficticia",condiciones="Condición de prueba")
    return {"lote":"prueba","origen":"Cotización ficticia", "referencias":[
        base | {"codigo":"TEST-001","equivalente":"DIA-001","nombre":"Entrada ficticia existente"},
        base | {"codigo":"TEST-002","nombre":"Entrada ficticia nueva","modalidad":"desde"},
        base | {"codigo":"TEST-003","nombre":"Entrada ficticia por presupuesto","modalidad":"presupuesto",
                "precio_publico":None,"precio_taller":None},
    ]}


def importar(datos,huella="huella"):
    with closing(modulo.conexion()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        return aplicar_lote(db,datos,huella)


def test_lote_conserva_importes_manuales_y_estados(cliente_api):
    existente, = cliente_api.get(RAIZ+"servicios?q=DIA-001").json
    ruta = RAIZ+f"servicios/{existente['id']}"
    assert cliente_api.put(ruta,json={"revision":0,"precio_taller":"81.13","precio_publico":"1","iva":"16"}).status_code==200
    assert cliente_api.put(ruta,json={"revision":1,"precio_publico":None}).status_code==200
    assert "3 referencias" in importar(lote())
    conservado = cliente_api.get(ruta).json
    assert conservado["precio_taller"]==8113 and conservado["precio_publico"] is None
    assert conservado["activo"]==existente["activo"] and conservado["iva"]==1600
    assert conservado["codigo"]==existente["codigo"] and conservado["origen_tarifa"]=="Cotización ficticia"
    assert conservado["fecha_tarifa"]
    nuevo, = cliente_api.get(RAIZ+"servicios?q=TEST002").json
    assert (nuevo["precio_taller"],nuevo["precio_publico"],nuevo["iva"],nuevo["activo"]) == (5350,9375,2100,0)
    assert nuevo["modalidad"]=="desde" and nuevo["total_taller"]==6474
    pdf = cliente_api.get(RAIZ+"tarifas.pdf?q=TEST002&tarifa=taller")
    assert pdf.status_code==200
    assert "Lote ya incorporado" in importar(lote())
    assert cliente_api.get(ruta).json==conservado
    with pytest.raises(ValueError,match="otro contenido"):
        importar(lote(),"diferente")
    with closing(modulo.conexion()) as db:
        assert db.execute("SELECT COUNT(*) FROM tarifa_condiciones WHERE lote='prueba'").fetchone()[0]==3
        assert db.execute("SELECT COUNT(*) FROM tarifa_servicios").fetchone()[0]==53


def test_lote_rechaza_ambiguedad_sin_dejar_cambios(cliente_api):
    datos=lote()
    datos["referencias"][1]["equivalente"]="CAN-001"
    datos["referencias"][1]["nombre"]="Diagnosis de centralita de motor"
    with pytest.raises(ValueError,match="ambiguas"):
        importar(datos)
    with closing(modulo.conexion()) as db:
        assert db.execute("SELECT COUNT(*) FROM tarifa_lotes").fetchone()[0]==0
        assert db.execute("SELECT COUNT(*) FROM tarifa_servicios WHERE precio_publico IS NOT NULL").fetchone()[0]==0


def test_presupuesto_obliga_a_precio_manual_y_conserva_historico(cliente_api):
    importar(lote())
    servicio, = cliente_api.get(RAIZ+"servicios?q=TEST003").json
    assert cliente_api.put(RAIZ+f"servicios/{servicio['id']}",json={
        "revision":0,"activo":True,"precio_taller":"24"}).status_code==200
    cliente = cliente_api.post("/api/clientes",json={"nombre":"Taller ficticio presupuesto","tipo":"taller"}).json
    orden = cliente_api.post("/api/ordenes",json={"cliente_id":cliente["id"],"tipo":"modulo","descripcion":"Prueba"}).json
    ruta=f"/api/economia/ordenes/{orden['id']}"
    linea=dict(tipo="servicio",cantidad="1",servicio_id=servicio["id"],catalogo_revision=1)
    assert cliente_api.put(ruta,json={"lineas":[linea]}).status_code==400
    assert cliente_api.put(ruta,json={"lineas":[linea | {"precio":"40"}]}).json["total"]==4840
    guardada=cliente_api.get(ruta).json["lineas"][0]
    assert cliente_api.put(RAIZ+f"servicios/{servicio['id']}",json={"revision":1,"precio_taller":"86"}).status_code==200
    assert cliente_api.get(ruta).json["lineas"][0]==guardada
