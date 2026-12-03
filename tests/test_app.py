"""Pruebas funcionales del prototipo V0.6 con BD temporal independiente."""
import sqlite3

import pytest
import app as modulo


@pytest.fixture
def cliente_api(tmp_path, monkeypatch):
    # Evita escribir en la base de datos normal durante los tests.
    monkeypatch.setitem(modulo.app.config, "DATABASE", str(tmp_path / "demo-test.sqlite3"))
    modulo.inicializar()
    modulo.app.config["TESTING"] = True
    with modulo.app.test_client() as client:
        yield client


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


def test_agenda_persistente(cliente_api):
    r = cliente_api.post("/api/agenda", json={"fecha": "2027-02-05", "hora": "09:00",
                         "nombre": "Persona Ficticia", "concepto": "Revisión"})
    assert r.status_code == 201
    modulo.inicializar()
    citas = cliente_api.get("/api/agenda?fecha=2027-02-05").get_json()
    assert len(citas) == 1
    assert citas[0]["hora"] == "09:00"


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
