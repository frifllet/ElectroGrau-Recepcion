import re
from secrets import token_urlsafe

import pytest
from flask.testing import FlaskClient
from werkzeug.security import generate_password_hash

import app as modulo


CLAVE_PRUEBA = token_urlsafe(24)
HASH_PRUEBA = generate_password_hash(CLAVE_PRUEBA)


class ClienteConSesion(FlaskClient):
    """Cliente para regresiones funcionales con el mismo CSRF que el navegador."""

    def open(self, *args, **kwargs):
        if self._cookies and kwargs.get("method", "GET") not in {"GET", "HEAD"}:
            with self.session_transaction() as sesion:
                token = sesion.get("csrf")
            headers = dict(kwargs.get("headers") or {})
            if token:
                headers.setdefault("X-CSRF-Token", token)
            kwargs["headers"] = headers
        return super().open(*args, **kwargs)


@pytest.fixture
def preparar_app(tmp_path, monkeypatch):
    base = tmp_path / "demo-test.sqlite3"
    monkeypatch.setitem(modulo.app.config, "DATABASE", str(base))
    monkeypatch.setitem(modulo.app.config, "LAB_ARCHIVOS", str(tmp_path / "almacen"))
    monkeypatch.setitem(modulo.app.config, "SECRET_KEY", token_urlsafe(48))
    monkeypatch.setitem(modulo.app.config, "PREFERRED_URL_SCHEME", "https")
    monkeypatch.setitem(modulo.app.config, "TESTING", True)
    modulo.inicializar()
    with modulo.conexion() as db:
        db.executemany("INSERT INTO seg_usuarios(nombre,clave,perfil) VALUES (?,?,?)",
                       [(perfil, HASH_PRUEBA, perfil) for perfil in ("administrador", "recepcion", "laboratorio")])
    return base, tmp_path / "almacen"


def autenticar(cliente, perfil="administrador"):
    acceso = cliente.get("/acceso")
    token = re.search(rb'name="csrf" value="([^"]+)"', acceso.data)[1].decode()
    respuesta = cliente.post("/acceso", data={"usuario":perfil, "clave":CLAVE_PRUEBA, "csrf":token})
    assert respuesta.status_code == 302
    with cliente.session_transaction() as datos:
        return datos["csrf"]


@pytest.fixture
def cliente_api(preparar_app, monkeypatch):
    monkeypatch.setattr(modulo.app, "test_client_class", ClienteConSesion)
    cliente = modulo.app.test_client()
    autenticar(cliente)
    return cliente
