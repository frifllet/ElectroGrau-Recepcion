"""Pruebas funcionales del prototipo V0.6 con BD temporal independiente."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import app as modulo
from conftest import autenticar


def test_pagina_inicio(cliente_api):
    r = cliente_api.get("/")
    assert r.status_code == 200
    assert b"ElectroGrau" in r.data


def test_cliente_y_orden_persistentes(cliente_api):
    r = cliente_api.post("/api/clientes", json={"nombre": "Taller Prueba", "tipo": "taller",
                       "telefono": "600000001", "email": "prueba@example.test"})
    assert r.status_code == 201
    c = r.get_json()
    assert c["id"] == 1
    r = cliente_api.post("/api/ordenes", json={"cliente_id": c["id"], "tipo": "modulo",
                         "referencia": "EDC17C10", "descripcion": "No comunica"})
    assert r.status_code == 201
    numero = r.get_json()["numero"]
    assert numero.endswith("-0001")
    assert cliente_api.get("/api/resumen").get_json()["ordenes"] == 1
    # Verifica persistencia tras cerrar y reabrir conexiones, sin reinicializar datos.
    modulo.inicializar()
    assert cliente_api.get("/api/clientes").get_json()[0]["nombre"] == "Taller Prueba"
    assert cliente_api.get("/api/ordenes").get_json()[0]["numero"] == numero
    r = cliente_api.post("/api/ordenes", json={"cliente_id": c["id"], "tipo": "vehiculo",
                        "referencia": "1234ABC", "descripcion": "Diagnosis"})
    assert r.get_json()["numero"].endswith("-0002")


def test_sin_cliente_y_duplicado(cliente_api):
    r = cliente_api.post("/api/ordenes", json={"cliente_id": 25, "tipo": "vehiculo",
                         "descripcion": "Prueba"})
    assert r.status_code == 404
    assert cliente_api.post("/api/clientes", json={"nombre": "A", "nif": "X-TEST"}).status_code == 201
    assert cliente_api.post("/api/clientes", json={"nombre": "B", "nif": "x test"}).status_code == 409


def test_busqueda_sin_acentos_y_por_referencia(cliente_api):
    cliente = cliente_api.post("/api/clientes", json={"nombre": "Electrónica Pérez",
                           "telefono": "600 123 456", "tipo": "empresa"}).get_json()
    assert len(cliente_api.get("/api/buscar?q=electronica").get_json()) == 1
    assert len(cliente_api.get("/api/buscar?q=600123456").get_json()) == 1
    cliente_api.post("/api/ordenes", json={"cliente_id": cliente["id"], "tipo": "vehiculo",
                     "referencia": "1234 ABC", "descripcion": "Revisar"})
    assert len(cliente_api.get("/api/buscar?q=1234abc").get_json()) == 1


def test_busqueda_ordenada_por_nombre_codigo_y_varios_vehiculos(cliente_api):
    clientes = [
        cliente_api.post("/api/clientes", json={"nombre": nombre, "tipo": "taller", "nif": nif}).json
        for nombre, nif in [("Red Talleres Martínez","B001"),("Talleres Mólina","B002"),("Talleres Masa","B003")]
    ]
    masa = clientes[2]["id"]
    for matricula, vin in [("1234 ABC","VINPRUEBA1"),("5678 XYZ","VINPRUEBA2")]:
        r = cliente_api.post(f"/api/clientes/{masa}/objetos",
                             json={"tipo":"vehiculo", "identificador":matricula, "vin":vin})
        assert r.status_code == 201

    def buscar(q, **filtros):
        return cliente_api.get("/api/buscar", query_string={"q": q, **filtros}).json

    assert [c["id"] for c in buscar("  TALLERES M ")] == [masa, clientes[1]["id"], clientes[0]["id"]]
    assert [c["id"] for c in buscar("martinez")] == [clientes[0]["id"]]
    assert buscar("maliba") == buscar("masa", tipo="particular") == []
    for q in ["CL-"+str(masa), "b 003", "1234 abc", "5678XYZ", "VIN PRUEBA 2"]:
        assert [c["id"] for c in buscar(q)] == [masa]
    assert buscar("vinprueba")[0]["pista"] in {"1234 ABC", "5678 XYZ"}


def test_alta_simultanea_y_reconocimiento_de_cita_provisional(cliente_api):
    cita = cliente_api.post("/api/agenda", json={
        "fecha":"2027-07-01", "hora":"09:00", "nombre":"Taller Provisional", "concepto":"Revisión",
    }).json
    ruta = f"/api/agenda/{cita['id']}/recepcion"
    assert cliente_api.get(ruta).json["cliente"] is None
    sesiones = [modulo.app.test_client() for _ in range(2)]
    for sesion in sesiones:
        autenticar(sesion, "recepcion")
    barrera = Barrier(2)

    def registrar(datos):
        sesion, nombre = datos
        barrera.wait(timeout=10)
        return sesion.post("/api/clientes", json={"nombre": nombre}).status_code

    with ThreadPoolExecutor(max_workers=2) as trabajo:
        assert sorted(trabajo.map(registrar, zip(sesiones, ["Taller Próvisional"," TALLER provisional "]))) == [201,409]
    clientes = cliente_api.get("/api/clientes").json
    assert len(clientes) == 1
    assert cliente_api.get(ruta).json["cliente"]["id"] == clientes[0]["id"]
    assert cliente_api.get(ruta).json["cita"]["cliente_id"] is None
    assert cliente_api.post("/api/clientes", json={"nombre":"Taller Provisional","nif":"B111"}).status_code == 409


def test_cita_provisional_no_elige_entre_homonimos(cliente_api):
    for nif in ["B001","B002"]:
        assert cliente_api.post("/api/clientes",json={"nombre":"Taller García","nif":nif}).status_code == 201
    cita = cliente_api.post("/api/agenda",json={
        "fecha":"2027-07-02","hora":"10:00","nombre":"Taller Garcia","concepto":"Diagnosis",
    }).json
    assert cliente_api.get(f"/api/agenda/{cita['id']}/recepcion").json["cliente"] is None


def test_recepcion_avisa_orden_similar_y_evitar_vin_duplicado(cliente_api):
    a = cliente_api.post("/api/clientes", json={"nombre": "Cliente ficticio A"}).json
    b = cliente_api.post("/api/clientes", json={"nombre": "Cliente ficticio B"}).json
    elemento = {"tipo": "vehiculo", "identificador": "0000-AAA", "vin": "WVWZZZ1JZXW000001"}
    assert cliente_api.post(f"/api/clientes/{a['id']}/objetos", json=elemento).status_code == 201
    repetido = cliente_api.post(f"/api/clientes/{b['id']}/objetos", json=elemento | {"identificador":"0001-AAA"})
    assert repetido.status_code == 400
    assert "VIN" in repetido.json["error"]
    orden = {"cliente_id":a["id"], "tipo":"modulo", "referencia":"Bosch",
             "descripcion":"Revisión fuente", "comprobar_duplicado":True}
    assert cliente_api.post("/api/ordenes", json=orden).status_code == 201
    similar = cliente_api.post("/api/ordenes", json=orden | {"descripcion":"revision fuente"})
    assert similar.status_code == 409 and similar.json["codigo"]=="orden_posiblemente_duplicada"
    assert len(cliente_api.get("/api/ordenes").json) == 1
    assert cliente_api.post("/api/ordenes", json=orden | {"confirmar_duplicado":True}).status_code == 201


def test_agenda_persistente(cliente_api):
    r = cliente_api.post("/api/agenda", json={"fecha": "2027-02-05", "hora": "09:00",
                         "nombre": "Persona Ficticia", "concepto": "Revisión"})
    assert r.status_code == 201
    modulo.inicializar()
    citas = cliente_api.get("/api/agenda?fecha=2027-02-05").get_json()
    assert len(citas) == 1
    assert citas[0]["hora"] == "09:00"


def test_agenda_editar_mover_cancelar_y_eliminar(cliente_api):
    coleccion = "/api/agenda"
    original = cliente_api.post(coleccion, json={
        "fecha": "2027-02-05", "hora": "09:00", "nombre": "Taller ficticio", "concepto": "Revisión",
    }).json
    ruta = f"{coleccion}/{original['id']}"
    assert original["estado"] == "Programada"
    cambios = {"fecha": "2027-02-06", "hora": "16:30", "nombre": "Otro taller ficticio",
               "concepto": "Inspección", "vehiculo": "Vehículo de prueba", "observaciones": "Usar la entrada lateral",
               "estado": "Confirmada"}
    for _ in range(2):
        guardada = cliente_api.put(ruta, json={**cambios,"revision":0})
        assert guardada.status_code == 200 and guardada.json == {"id": original["id"], **cambios, "revision": 1,
                                                              "cliente_id":None,"objeto_id":None,"orden_id":None}
    assert cliente_api.get(coleccion, query_string={"fecha": original["fecha"]}).json == []
    assert cliente_api.get(coleccion, query_string={"fecha": cambios["fecha"]}).json == [guardada.json]
    for invalido in ({"estado": "Inventada"}, {"hora": "16:30xyz"}, {"fecha": "2027-02-31"}, {"nombre": " "}):
        assert cliente_api.put(ruta, json={**invalido,"revision":1}).status_code == 400
    cancelada = cliente_api.put(ruta, json={"estado": "Cancelada","revision":1}).json
    assert cancelada == {**guardada.json, "estado": "Cancelada", "revision": 2}
    vecina = cliente_api.post(coleccion, json={**cambios, "nombre": "Otra cita"}).json
    assert cliente_api.delete(ruta+"?revision=2").status_code == 200
    assert cliente_api.get(coleccion, query_string={"fecha": cambios["fecha"]}).json == [vecina]
    assert cliente_api.delete(ruta+"?revision=2").status_code == 404
    assert cliente_api.put(ruta, json={**cambios,"revision":2}).status_code == 404


def test_agenda_migra_citas_de_version_anterior(cliente_api):
    with modulo.conexion() as db:
        db.execute("DROP TABLE citas")
        db.execute("DROP TABLE citas_creaciones")
        db.execute("""CREATE TABLE citas (id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL,
                                         hora TEXT NOT NULL, nombre TEXT NOT NULL, concepto TEXT NOT NULL)""")
        db.execute("INSERT INTO citas VALUES (7,'2027-02-05','9:00','Taller antiguo','Trabajo original')")
    modulo.inicializar()
    modulo.inicializar()
    cita, = cliente_api.get("/api/agenda?fecha=2027-02-05").json
    assert cita == {"id": 7, "fecha": "2027-02-05", "hora": "9:00", "nombre": "Taller antiguo",
                    "concepto": "Trabajo original", "vehiculo": "", "observaciones": "", "estado": "Programada",
                    "revision": 0,"cliente_id":None,"objeto_id":None,"orden_id":None}
    guardada = cliente_api.put("/api/agenda/7", json={"observaciones": "Nueva nota","revision":0}).json
    assert guardada == {**cita, "hora": "09:00", "observaciones": "Nueva nota", "revision": 1}


def test_agenda_reintentos_paralelos_y_coincidencia_confirmada(cliente_api):
    from concurrent.futures import ThreadPoolExecutor
    ruta = "/api/agenda"
    datos = {"fecha": "2027-03-19", "hora": "16:30", "nombre": "Taller ficticio", "concepto": "Revisión"}
    def crear(_):
        with modulo.app.test_client() as dispositivo:
            autenticar(dispositivo)
            return dispositivo.post(ruta, json=datos, headers={"Idempotency-Key": "misma-pulsacion"})
    with ThreadPoolExecutor(max_workers=2) as grupo:
        primero, reintento = grupo.map(crear, range(2))
    assert sorted([primero.status_code, reintento.status_code]) == [200, 201]
    assert primero.json == reintento.json
    otros = {"Idempotency-Key": "otra-pulsacion"}
    assert cliente_api.post(ruta, json=datos, headers=otros).json["codigo"] == "horario_ocupado"
    aprobado = cliente_api.post(ruta, json={**datos,"confirmar_horario":True}, headers=otros)
    assert aprobado.status_code == 201 and aprobado.json["id"] != primero.json["id"]
    assert cliente_api.post(ruta, json=datos, headers=otros).json == aprobado.json
    assert cliente_api.delete(f"{ruta}/{aprobado.json['id']}?revision=0").status_code == 200
    assert cliente_api.post(ruta, json=datos, headers=otros).status_code == 409
    assert cliente_api.get(ruta, query_string={"fecha":datos["fecha"]}).headers["Cache-Control"] == "no-store"
    assert cliente_api.get(ruta, query_string={"fecha":datos["fecha"]}).json == [primero.json]


def test_agenda_rechaza_edicion_y_borrado_con_revision_antigua(cliente_api):
    original = cliente_api.post("/api/agenda", json={
        "fecha":"2027-03-19","hora":"16:30","nombre":"Taller ficticio","concepto":"Revisión",
    }).json
    ruta = f"/api/agenda/{original['id']}"
    assert cliente_api.put(ruta, json={"estado":"Confirmada"}).status_code == 428
    assert cliente_api.delete(ruta).status_code == 428
    with modulo.app.test_client() as segundo:
        autenticar(segundo)
        actual = segundo.put(ruta, json={"revision":0,"estado":"Confirmada"})
    assert actual.status_code == 200 and actual.json["revision"] == 1
    conflicto = cliente_api.put(ruta, json={"revision":0,"observaciones":"Edición antigua"})
    assert conflicto.status_code == 409 and conflicto.json["codigo"] == "cita_cambiada"
    assert cliente_api.delete(ruta+"?revision=0").status_code == 409
    assert cliente_api.put(ruta, json={"revision":0,"estado":"Confirmada"}).json == actual.json
    assert cliente_api.get("/api/agenda?fecha=2027-03-19").json == [actual.json]


def test_agenda_intervalo_inclusivo_cronologico(cliente_api):
    with modulo.conexion() as db:
        db.executemany("INSERT INTO citas(fecha,hora,nombre,concepto) VALUES (?,?,?,?)", [
            ("2027-01-31", "14:00", "Domingo", "Fuera"),
            ("2027-02-01", "10:00", "Segunda", "Prueba"),
            ("2027-02-01", "9:9", "Primera", "Prueba"),
            ("2027-02-07", "08:00", "Última", "Prueba"),
            ("2027-02-08", "08:00", "Lunes", "Fuera"),
        ])
    r = cliente_api.get("/api/agenda", query_string={"desde": "2027-02-01", "hasta": "2027-02-07"})
    assert r.status_code == 200
    assert [c["nombre"] for c in r.json] == ["Primera", "Segunda", "Última"]
    assert [c["nombre"] for c in cliente_api.get("/api/agenda?fecha=2027-02-01").json] == ["Primera", "Segunda"]
    assert cliente_api.get("/api/agenda?desde=2027-02-01&hasta=2027-03-14").status_code == 200
    assert cliente_api.get("/api/agenda?desde=2027-02-01&hasta=2027-03-15").status_code == 400
    assert cliente_api.get("/api/agenda?desde=2027-02-08&hasta=2027-02-01").status_code == 400


def test_agenda_vincula_modulo_y_convierte_una_sola_vez(cliente_api):
    clientes=[cliente_api.post("/api/clientes",json={"nombre":f"Taller ficticio {n}"}).json for n in range(2)]
    primero, otro=clientes
    modulo=cliente_api.post(f"/api/clientes/{primero['id']}/objetos",
                            json={"tipo":"modulo","identificador":"ECU-PRUEBA"}).json
    datos={"fecha":"2027-07-14","hora":"09:00","nombre":"Taller ficticio","concepto":"Diagnosis",
           "cliente_id":primero["id"],"objeto_id":modulo["id"]}
    assert cliente_api.post("/api/agenda",json={**datos,"cliente_id":otro["id"]}).status_code==400
    cita=cliente_api.post("/api/agenda",json=datos).json
    url=f"/api/agenda/{cita['id']}/orden"
    creada=cliente_api.post(url,json={"revision":0})
    assert creada.status_code==201
    orden=creada.json
    assert orden["objeto_id"]==modulo["id"] and orden["cliente_id"]==primero["id"]
    assert cliente_api.post(url,json={"revision":0}).json["id"]==orden["id"]
    assert len(cliente_api.get("/api/ordenes").json)==1
    assert cliente_api.get("/api/agenda?fecha=2027-07-14").json[0]["orden_id"]==orden["id"]
    assert cliente_api.put(f"/api/agenda/{cita['id']}",json={"revision":1,"orden_id":None}).status_code==409


def test_recepciones_agenda_confirman_una_vez_y_conservan_datos(cliente_api):
    titular=cliente_api.post("/api/clientes",json={"nombre":"Taller ficticio"}).json
    for paso,tipo in enumerate(("vehiculo","modulo"),1):
        identificador="PRUEBA-"+tipo
        objeto=cliente_api.post(f"/api/clientes/{titular['id']}/objetos",
                                json={"tipo":tipo,"identificador":identificador}).json
        cita=cliente_api.post("/api/agenda",json={"fecha":f"2027-07-{paso:02d}","hora":"09:00","nombre":titular["nombre"],
             "concepto":"Motivo de prueba","cliente_id":titular["id"],"objeto_id":objeto["id"]}).json
        ficha=f"/api/agenda/{cita['id']}/recepcion"
        assert cliente_api.get(ficha).json["cliente"]["id"]==titular["id"]
        assert cliente_api.get(ficha).json["cita"]==cita
        assert len(cliente_api.get("/api/ordenes").json)==paso-1
        datos={"cita_id":cita["id"],"cita_revision":0,"cliente_id":titular["id"],"tipo":tipo,
               "objeto_nuevo":{"identificador":identificador},"descripcion":"Motivo de prueba ampliado"}
        assert cliente_api.post("/api/ordenes",json=datos|{"cita_revision":1}).status_code==409
        orden=cliente_api.post("/api/ordenes",json=datos)
        assert orden.status_code==201
        assert orden.json["objeto_id"]==objeto["id"]
        assert orden.json["descripcion"]=="Motivo de prueba ampliado"
        assert cliente_api.post("/api/ordenes",json=datos).json["id"]==orden.json["id"]
        actual,=cliente_api.get("/api/agenda",query_string={"fecha":cita["fecha"]}).json
        assert (actual["estado"],actual["orden_id"],actual["orden_numero"],actual["revision"])==(
               "Recepcionada",orden.json["id"],orden.json["numero"],1)
    assert len(cliente_api.get("/api/clientes").json)==1
    assert len(cliente_api.get(f"/api/clientes/{titular['id']}/objetos").json)==2
    assert len(cliente_api.get("/api/ordenes").json)==2
    assert len(cliente_api.get("/api/seguridad/actividad?operacion=recepcion&recurso=citas").json)==2


def test_rechazar_entradas_invalidas(cliente_api):
    assert cliente_api.post("/api/clientes", json={"nombre": ""}).status_code == 400
    assert cliente_api.post("/api/ordenes", json={"cliente_id": "abc"}).status_code == 400
    assert cliente_api.get("/api/agenda?fecha=xxx").status_code == 400


def test_ficha_cliente_edicion_e_historial(cliente_api):
    c = cliente_api.post("/api/clientes", json={"nombre": "Taller Ficticio",
                       "tipo": "taller", "nif": "X-TEST-1", "telefono": "600 000 000"}).get_json()
    cliente_api.post("/api/ordenes", json={"cliente_id": c["id"], "tipo": "modulo",
                     "referencia": "Bosch EDC17C10", "descripcion": "Sin comunicación"})
    detalle = cliente_api.get(f"/api/clientes/{c['id']}")
    assert detalle.status_code == 200
    assert detalle.get_json()["total_ordenes"] == 1
    assert detalle.get_json()["ordenes"][0]["referencia"] == "Bosch EDC17C10"
    nuevo = {"tipo": "taller", "nombre": "Taller Ficticio Actualizado",
             "nif": "X-TEST-1", "telefono": "611 111 111", "email": "demo@example.test",
             "contacto": "Persona Ficticia", "domicilio": "Calle de prueba 1",
             "cp": "00000", "localidad": "Ciudad de prueba", "provincia": "Provincia prueba"}
    r = cliente_api.put(f"/api/clientes/{c['id']}", json=nuevo)
    assert r.status_code == 200
    assert r.get_json()["telefono"] == "611 111 111"
    detalle = cliente_api.get(f"/api/clientes/{c['id']}").get_json()
    assert detalle["cliente"]["nombre"] == nuevo["nombre"]
    # Mantener snapshot de nombre fiscal de la orden previa.
    assert detalle["ordenes"][0]["cliente_nombre"] == "Taller Ficticio"


def test_ficha_inexistente_y_duplicado_entre_clientes(cliente_api):
    assert cliente_api.get("/api/clientes/999").status_code == 404
    assert cliente_api.put("/api/clientes/999", json={}).status_code == 400
    a = cliente_api.post("/api/clientes", json={"nombre": "A", "nif": "A111"}).get_json()
    b = cliente_api.post("/api/clientes", json={"nombre": "B", "nif": "B222"}).get_json()
    cambios = {"tipo": "particular", "nombre": "B", "nif": "A-111", "telefono": "",
               "email": "", "contacto": "", "domicilio": "", "cp": "",
               "localidad": "", "provincia": ""}
    assert cliente_api.put(f"/api/clientes/{b['id']}", json=cambios).status_code == 409


def test_v08_objetos_vinculados_y_migracion(cliente_api):
    c=cliente_api.post("/api/clientes",json={"nombre":"Taller Ficticio","tipo":"taller"}).get_json()
    # Orden heredada de versiones anteriores sigue disponible sin objeto.
    vieja=cliente_api.post("/api/ordenes",json={"cliente_id":c["id"],"tipo":"vehiculo",
                      "referencia":"0000 TEST","descripcion":"Orden anterior"}).get_json()
    assert vieja["objeto_id"] is None
    r=cliente_api.post(f"/api/clientes/{c['id']}/objetos",json={
        "tipo":"vehiculo","identificador":"1234 ABC","marca":"BMW","modelo":"525d",
        "vin":"WBAFICTICIO000001","kilometros":"123456"})
    assert r.status_code==201
    objeto=r.get_json()
    assert objeto["cliente_id"]==c["id"]
    detalle=cliente_api.get(f"/api/clientes/{c['id']}/objetos").get_json()
    assert len(detalle)==1
    r=cliente_api.post("/api/ordenes",json={"cliente_id":c["id"],"tipo":"vehiculo",
                      "objeto_id":objeto["id"],"descripcion":"Fallo CAN"})
    assert r.status_code==201
    assert r.get_json()["referencia"]=="1234 ABC"
    ficha=cliente_api.get(f"/api/objetos/{objeto['id']}").get_json()
    assert len(ficha["ordenes"])==1
    assert ficha["ordenes"][0]["objeto_id"]==objeto["id"]
    assert cliente_api.get(f"/api/clientes/{c['id']}").get_json()["total_ordenes"]==2
    modulo.inicializar()
    assert len(cliente_api.get(f"/api/clientes/{c['id']}/objetos").get_json())==1


def test_v08_nuevo_modulo_creado_con_orden(cliente_api):
    c=cliente_api.post("/api/clientes",json={"nombre":"Prueba ECU"}).get_json()
    r=cliente_api.post("/api/ordenes",json={"cliente_id":c["id"],"tipo":"modulo",
         "descripcion":"Revisar alimentación","objeto_nuevo":{
             "identificador":"EDC17C10","marca":"Bosch","clase":"ECU",
             "referencia_oem":"0281012345","serie":"SERIE-TEST-1"}})
    assert r.status_code==201
    orden=r.get_json()
    assert orden["objeto_id"] is not None
    assert orden["referencia"]=="EDC17C10"
    modulo.inicializar()
    ficha=cliente_api.get(f"/api/objetos/{orden['objeto_id']}").get_json()
    assert ficha["objeto"]["serie"]=="SERIE-TEST-1"
    assert ficha["ordenes"][0]["numero"]==orden["numero"]


def test_v08_evitar_vincular_objeto_de_otro_cliente_o_tipo(cliente_api):
    a=cliente_api.post("/api/clientes",json={"nombre":"A"}).get_json()
    b=cliente_api.post("/api/clientes",json={"nombre":"B"}).get_json()
    obj=cliente_api.post(f"/api/clientes/{a['id']}/objetos",json={
        "tipo":"vehiculo","identificador":"1111TEST"}).get_json()
    r=cliente_api.post("/api/ordenes",json={"cliente_id":b["id"],"tipo":"vehiculo",
         "objeto_id":obj["id"],"descripcion":"Prueba"})
    assert r.status_code==400
    r=cliente_api.post("/api/ordenes",json={"cliente_id":a["id"],"tipo":"modulo",
         "objeto_id":obj["id"],"descripcion":"Prueba"})
    assert r.status_code==400
    assert cliente_api.get("/api/resumen").get_json()["ordenes"]==0


def test_v08_no_duplicar_matricula_en_mismo_cliente(cliente_api):
    c=cliente_api.post("/api/clientes",json={"nombre":"Taller A"}).get_json()
    r=cliente_api.post(f"/api/clientes/{c['id']}/objetos",json={
        "tipo":"vehiculo","identificador":"1234-ABC"})
    assert r.status_code==201
    r=cliente_api.post(f"/api/clientes/{c['id']}/objetos",json={
        "tipo":"vehiculo","identificador":"1234 ABC"})
    assert r.status_code==400
    assert len(cliente_api.get(f"/api/clientes/{c['id']}/objetos").get_json())==1


def test_v09_abrir_editar_estado_e_historial(cliente_api):
    c = cliente_api.post("/api/clientes", json={"nombre": "Taller Ficticio"}).get_json()
    creada = cliente_api.post("/api/ordenes", json={
        "cliente_id": c["id"], "tipo": "modulo",
        "referencia": "Bosch EDC17C10", "descripcion": "No comunica"
    }).get_json()
    oid = creada["id"]
    detalle = cliente_api.get(f"/api/ordenes/{oid}")
    assert detalle.status_code == 200
    assert detalle.get_json()["orden"]["estado"] == "Recibido"
    assert detalle.get_json()["historial"][0]["accion"] == "Creación"
    actualizado = cliente_api.put(f"/api/ordenes/{oid}", json={
        "referencia": "Bosch EDC17C10", "descripcion": "Falla CAN al arrancar",
        "estado": "En proceso"
    })
    assert actualizado.status_code == 200
    assert actualizado.get_json()["cambios"] == 2
    detalle = cliente_api.get(f"/api/ordenes/{oid}").get_json()
    assert detalle["orden"]["descripcion"] == "Falla CAN al arrancar"
    assert detalle["orden"]["estado"] == "En proceso"
    assert len(detalle["historial"]) == 3
    # Guardar lo mismo no añade movimientos duplicados.
    r = cliente_api.put(f"/api/ordenes/{oid}", json={
        "referencia": "Bosch EDC17C10", "descripcion": "Falla CAN al arrancar",
        "estado": "En proceso"
    })
    assert r.get_json()["cambios"] == 0
    assert len(cliente_api.get(f"/api/ordenes/{oid}").get_json()["historial"]) == 3
    modulo.inicializar()
    assert cliente_api.get(f"/api/ordenes/{oid}").get_json()["orden"]["estado"] == "En proceso"


def test_subestado_tecnico_y_autor_persisten(cliente_api):
    cliente = cliente_api.post("/api/clientes", json={"nombre": "Taller de prueba"}).json
    orden = cliente_api.post("/api/ordenes", json={
        "cliente_id": cliente["id"], "tipo": "modulo", "descripcion": "Diagnosis"
    }).json
    ruta = f"/api/ordenes/{orden['id']}"
    with modulo.conexion() as db:
        db.execute("ALTER TABLE ordenes DROP COLUMN subestado")
        db.execute("ALTER TABLE historial_ordenes DROP COLUMN usuario")
    modulo.inicializar()
    inicial = cliente_api.get(ruta).json
    assert inicial["orden"]["subestado"] == ""
    assert inicial["historial"][0]["usuario"] is None
    datos = {"estado": "En proceso", "referencia": "", "descripcion": "Diagnosis"}
    assert cliente_api.put(ruta, json={**datos, "subestado": "No permitido"}).status_code == 400
    espera = "Pendiente de material"
    assert cliente_api.put(ruta, json={**datos, "subestado": espera}).status_code == 200
    modulo.inicializar()
    assert cliente_api.get("/api/ordenes").json[0]["subestado"] == espera
    evento = next(e for e in cliente_api.get(ruta).json["historial"] if e["accion"] == "Subestado técnico")
    assert evento["usuario"] and evento["fecha"] and espera in evento["detalle"]


def test_v09_finalizar_archivar_y_reabrir(cliente_api):
    c = cliente_api.post("/api/clientes", json={"nombre": "Cliente ficticio"}).get_json()
    creada = cliente_api.post("/api/ordenes", json={
        "cliente_id": c["id"], "tipo": "vehiculo", "referencia": "1234-ABC",
        "descripcion": "Prueba de diagnosis"
    }).get_json()
    oid = creada["id"]
    def cambiar(estado):
        return cliente_api.put(f"/api/ordenes/{oid}", json={
            "referencia": "1234-ABC", "descripcion": "Prueba de diagnosis", "estado": estado
        })
    assert cliente_api.get("/api/resumen").get_json()["ordenes_en_curso"] == 1
    assert cambiar("Finalizado").status_code == 200
    assert cliente_api.get("/api/ordenes").json[0]["situacion_final"] == "Pendiente de entrega"
    assert cliente_api.post(f"/api/ordenes/{oid}/entrega", json={"receptor": "Prueba"}).status_code == 201
    assert cliente_api.get("/api/ordenes").json[0]["situacion_final"] == "Entregado pendiente de facturar"
    assert cliente_api.get("/api/resumen").get_json()["ordenes_en_curso"] == 0
    assert cambiar("Archivado").status_code == 200
    assert cliente_api.get("/api/ordenes").get_json()[0]["estado"] == "Archivado"
    assert cliente_api.get("/api/clientes/%d" % c["id"]).get_json()["total_ordenes"] == 1
    # Si un trabajo archivado se reabre, recupera su estado operativo.
    assert cambiar("En proceso").status_code == 200
    assert cliente_api.get("/api/resumen").get_json()["ordenes_en_curso"] == 1
    assert cliente_api.get("/api/ordenes").get_json()[0]["numero"] == creada["numero"]


def test_v09_no_permite_edicion_invalida(cliente_api):
    c = cliente_api.post("/api/clientes", json={"nombre": "A"}).get_json()
    oid = cliente_api.post("/api/ordenes", json={
        "cliente_id": c["id"], "tipo": "vehiculo", "descripcion": "Prueba"
    }).get_json()["id"]
    for valores in [
        {"referencia": "", "descripcion": "Prueba", "estado": "Facturado"},
        {"referencia": "", "descripcion": "", "estado": "Recibido"},
        {"referencia": "", "estado": "Recibido"},
    ]:
        assert cliente_api.put(f"/api/ordenes/{oid}", json=valores).status_code == 400
    assert cliente_api.get("/api/ordenes/99999").status_code == 404
    assert cliente_api.put("/api/ordenes/99999", json={
        "referencia": "", "descripcion": "Prueba", "estado": "Recibido"
    }).status_code == 404
    assert cliente_api.get(f"/api/ordenes/{oid}").get_json()["orden"]["estado"] == "Recibido"


def test_v091_matricula_solo_una_vez_al_crear_vehiculo(cliente_api):
    cliente = cliente_api.post("/api/clientes", json={"nombre": "Taller de Prueba"}).get_json()
    r = cliente_api.post("/api/ordenes", json={
        "cliente_id": cliente["id"], "tipo": "vehiculo",
        "referencia": "MATRICULA ANTIGUA NO DEBE USARSE",
        "descripcion": "Prueba de comunicación",
        "objeto_nuevo": {"identificador": "1234-ABC", "marca": "BMW"}
    })
    assert r.status_code == 201
    assert r.get_json()["referencia"] == "1234-ABC"
    assert cliente_api.get(f"/api/objetos/{r.get_json()['objeto_id']}").get_json()["objeto"]["identificador"] == "1234-ABC"


def test_v091_matricula_de_vehiculo_existente(cliente_api):
    cliente = cliente_api.post("/api/clientes", json={"nombre": "Prueba"}).get_json()
    objeto = cliente_api.post(f"/api/clientes/{cliente['id']}/objetos", json={
        "tipo": "vehiculo", "identificador": "5678-DEF"
    }).get_json()
    r = cliente_api.post("/api/ordenes", json={
        "cliente_id": cliente["id"], "tipo": "vehiculo", "objeto_id": objeto["id"],
        "referencia": "TEXTO SOBRANTE", "descripcion": "Otra intervención"
    })
    assert r.status_code == 201
    assert r.get_json()["referencia"] == "5678-DEF"


def test_v010_interfaz_compacta_y_busqueda_de_elementos(cliente_api):
    html = cliente_api.get("/").get_data(as_text=True)
    assert 'id="busqueda-cliente-panel"' in html
    assert 'id="cliente-seleccionado-panel"' in html
    assert 'id="filtro-objetos"' in html
    assert 'id="objetos-lista"' in html
    assert 'id="objeto-elegido-panel"' in html
    assert 'id="ficha-ordenes" class="historial-scroll"' in html


def test_v010_listado_de_elementos_solo_del_cliente(cliente_api):
    a = cliente_api.post("/api/clientes", json={"nombre": "Taller A"}).get_json()
    b = cliente_api.post("/api/clientes", json={"nombre": "Taller B"}).get_json()
    for nombre in ["Bosch EDC17C10", "TRUMAN ED4567", "Siemens SRS"]:
        r = cliente_api.post(f"/api/clientes/{a['id']}/objetos", json={
            "tipo": "modulo", "identificador": nombre
        })
        assert r.status_code == 201
    cliente_api.post(f"/api/clientes/{b['id']}/objetos", json={
        "tipo": "modulo", "identificador": "Bosch ajena"
    })
    propios = cliente_api.get(f"/api/clientes/{a['id']}/objetos").get_json()
    assert len(propios) == 3
    assert all(x["cliente_id"] == a["id"] for x in propios)
    assert {x["identificador"] for x in propios} == {
        "Bosch EDC17C10", "TRUMAN ED4567", "Siemens SRS"
    }


def test_v012_recepcion_pendiente_firma_e_inmutabilidad(cliente_api):
    import base64
    firma = "data:image/png;base64," + base64.b64encode(
        b"\x89PNG\r\n\x1a\n" + b"x" * 150
    ).decode()
    c = cliente_api.post("/api/clientes", json={"nombre": "Taller Ficticio"}).get_json()
    o = cliente_api.post("/api/ordenes", json={"cliente_id": c["id"],
        "tipo": "modulo", "referencia": "Bosch DEMO", "descripcion": "No comunica"}).get_json()
    url = f"/api/ordenes/{o['id']}"
    assert cliente_api.get(url).get_json()["recepcion"] is None
    r = cliente_api.post(url + "/recepcion", json={
        "firmante": "Responsable Demo", "firma": firma,
        "informacion_entregada": True, "modo_presupuesto": "pendiente",
        "importe_presupuesto": "", "aceptacion_presupuesto": False
    })
    assert r.status_code == 201
    assert len(r.get_json()["huella_sha256"]) == 64
    assert cliente_api.post(url + "/recepcion", json={
        "firmante": "Otra persona", "firma": firma,
        "informacion_entregada": True, "modo_presupuesto": "pendiente"
    }).status_code == 409
    detalle = cliente_api.get(url).get_json()
    assert detalle["recepcion"]["modo_presupuesto"] == "pendiente"
    assert detalle["recepcion"]["aceptacion_presupuesto"] == 0
    assert cliente_api.get(url + "/resguardo").status_code == 200
    assert "PROTOTIPO" in cliente_api.get(url + "/resguardo").get_data(as_text=True)


def test_v012_presupuesto_cerrado_solo_tras_aceptacion_separada(cliente_api):
    import base64
    firma = "data:image/png;base64," + base64.b64encode(
        b"\x89PNG\r\n\x1a\n" + b"x" * 150
    ).decode()
    c = cliente_api.post("/api/clientes", json={"nombre": "Prueba"}).get_json()
    o = cliente_api.post("/api/ordenes", json={"cliente_id": c["id"],
        "tipo": "vehiculo", "referencia": "0000-TEST", "descripcion": "Trabajo fijo"}).get_json()
    base = {"firmante": "Prueba", "firma": firma, "informacion_entregada": True,
        "modo_presupuesto": "cerrado", "importe_presupuesto": "120.00"}
    url = f"/api/ordenes/{o['id']}/recepcion"
    assert cliente_api.post(url, json={**base, "aceptacion_presupuesto": False}).status_code == 400
    assert cliente_api.post(url, json={**base, "aceptacion_presupuesto": True}).status_code == 201
    recibida = cliente_api.get(f"/api/ordenes/{o['id']}").get_json()["recepcion"]
    assert recibida["importe_presupuesto"] == "120.00"
    assert recibida["aceptacion_presupuesto"] == 1


def test_v012_notas_y_busqueda_de_experiencia(cliente_api):
    c = cliente_api.post("/api/clientes", json={"nombre": "Taller Demo"}).get_json()
    o = cliente_api.post("/api/ordenes", json={"cliente_id": c["id"],
        "tipo": "vehiculo", "referencia": "Fiat Punto", "descripcion": "Airbag"}).get_json()
    u = f"/api/ordenes/{o['id']}/intervenciones"
    r = cliente_api.post(u, json={"concepto": "Desmontar airbag lateral",
        "detalle": "Extracción del guarnecido", "minutos": 58, "categoria": "SRS"})
    assert r.status_code == 201
    assert cliente_api.get(f"/api/ordenes/{o['id']}").get_json()["minutos_totales"] == 58
    busqueda = cliente_api.get("/api/intervenciones/buscar?q=fiat").get_json()
    assert len(busqueda) == 1
    assert busqueda[0]["minutos"] == 58
    assert cliente_api.post(u,json={"concepto":"", "minutos": -1}).status_code == 400


def test_v012_adjuntos_y_entrega(cliente_api):
    from io import BytesIO
    c = cliente_api.post("/api/clientes", json={"nombre": "Taller"}).get_json()
    o = cliente_api.post("/api/ordenes", json={"cliente_id": c["id"],
        "tipo": "modulo", "referencia": "ECU", "descripcion": "Reparar"}).get_json()
    url = f"/api/ordenes/{o['id']}"
    img = b"\x89PNG\r\n\x1a\n" + b"x" * 100
    r = cliente_api.post(url + "/adjuntos",
        data={"archivo": (BytesIO(img), "placa.png"), "descripcion": "Vista del conector"},
        content_type="multipart/form-data")
    assert r.status_code == 201
    adj = r.get_json()
    assert adj["descripcion"] == "Vista del conector"
    assert cliente_api.get(url + f"/adjuntos/{adj['id']}").data == img
    doc = cliente_api.post(url + "/adjuntos", data={"archivo": (BytesIO(b"medicion,valor\n"), "mediciones.csv")})
    assert doc.status_code == 201 and doc.json["descripcion"] == ""
    heic = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic"
    foto_apple = cliente_api.post(url + "/adjuntos", data={"archivo": (BytesIO(heic), "captura.HEIC")})
    assert foto_apple.status_code == 201
    assert cliente_api.get(url + f"/adjuntos/{foto_apple.json['id']}").data == heic
    assert cliente_api.post(url + "/adjuntos",
        data={"archivo": (BytesIO(b"MZ"), "ejecutable.exe")}).status_code == 400
    adjuntos = cliente_api.get(url).json["adjuntos"]
    assert [a["nombre"] for a in adjuntos] == ["captura.HEIC", "mediciones.csv", "placa.png"]
    assert adjuntos[-1]["descripcion"] == "Vista del conector"
    assert cliente_api.post(url+"/entrega", json={"receptor":"Persona"}).status_code == 400
    assert cliente_api.put(url,json={"estado":"Finalizado","referencia":"ECU",
        "descripcion":"Reparar"}).status_code == 200
    assert cliente_api.post(url+"/entrega", json={"receptor":"Persona"}).status_code == 201
    assert cliente_api.post(url+"/entrega", json={"receptor":"Persona"}).status_code == 409
    assert cliente_api.get(url).get_json()["entrega"]["receptor"] == "Persona"
