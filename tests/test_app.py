import pytest
from app import app, clientes, ordenes, numerador
import app as modulo


@pytest.fixture(autouse=True)
def reset_datos():
    clientes.clear()
    ordenes.clear()
    modulo.numerador = __import__("itertools").count(1)
    app.config["TESTING"] = True


def test_pagina_inicio():
    r = app.test_client().get("/")
    assert r.status_code == 200
    assert b"ElectroGrau" in r.data


def test_alta_y_orden():
    cliente = app.test_client()
    r = cliente.post("/api/clientes", json={"nombre": "Taller Prueba", "tipo": "taller"})
    assert r.status_code == 201
    c = r.get_json()
    assert c["id"] == 1
    r = cliente.post("/api/ordenes", json={
        "cliente_id": c["id"], "tipo": "modulo",
        "referencia": "EDC17C10", "descripcion": "No comunica"
    })
    assert r.status_code == 201
    assert r.get_json()["numero"].endswith("-0001")


def test_sin_cliente_y_duplicado():
    cliente = app.test_client()
    r = cliente.post("/api/ordenes", json={"cliente_id": 25, "tipo": "vehiculo", "descripcion": "Prueba"})
    assert r.status_code == 404
    cliente.post("/api/clientes", json={"nombre": "A", "nif": "X-TEST"})
    r = cliente.post("/api/clientes", json={"nombre": "B", "nif": "X-TEST"})
    assert r.status_code == 409
