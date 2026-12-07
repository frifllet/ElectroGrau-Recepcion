import re
import base64
import sqlite3
import time
from io import BytesIO

import pytest
from PIL import Image

import app as modulo
import respaldos
from conftest import CLAVE_PRUEBA, autenticar


def cita():
    return {"fecha":"2027-02-05","hora":"09:00","nombre":"Taller ficticio","concepto":"Revisión"}


def test_login_cookies_csrf_logout_y_limite(preparar_app, monkeypatch):
    cliente = modulo.app.test_client()
    assert cliente.get("/").status_code == 302
    assert cliente.get("/api/agenda?fecha=2027-02-05").status_code == 401
    assert cliente.get("/static/electrograu.webmanifest").status_code == 200
    assert cliente.post("/acceso", data={"usuario":"administrador","clave":CLAVE_PRUEBA}).status_code == 403
    pagina = cliente.get("/acceso")
    assert pagina.headers["Cache-Control"] == "no-store"
    assert {"Secure","HttpOnly","SameSite=Lax"} <= {x.strip() for x in pagina.headers["Set-Cookie"].split(";")}
    token = re.search(rb'name="csrf" value="([^"]+)"',pagina.data)[1].decode()
    monkeypatch.setitem(modulo.app.config, "SEG_INTENTOS", 2)
    for _ in range(2):
        assert cliente.post("/acceso",data={"usuario":"administrador","clave":"incorrecta","csrf":token}).status_code == 401
    bloqueado = cliente.post("/acceso",data={"usuario":"administrador","clave":CLAVE_PRUEBA,"csrf":token})
    assert bloqueado.status_code == 429 and int(bloqueado.headers["Retry-After"]) > 0
    with modulo.conexion() as db:
        db.execute("UPDATE seg_intentos SET inicio=0")
    csrf = autenticar(cliente)
    assert csrf != token
    assert cliente.post("/api/agenda",json=cita(),headers={"X-CSRF-Token":token}).status_code == 403
    assert cliente.post("/api/agenda",json=cita(),headers={"X-CSRF-Token":csrf}).status_code == 201
    copia_cookie = cliente.get_cookie("electrograu_sesion")
    assert cliente.post("/salir",data={"csrf":csrf}).status_code == 302
    cliente.set_cookie("electrograu_sesion",copia_cookie.value)
    assert cliente.get("/api/agenda?fecha=2027-02-05").status_code == 401


def test_perfiles_y_actividad_no_se_extiende_por_sondeo(preparar_app):
    recepcion, lab = modulo.app.test_client(), modulo.app.test_client()
    csrf_recepcion = autenticar(recepcion,"recepcion")
    csrf_lab = autenticar(lab,"laboratorio")
    assert recepcion.get("/api/laboratorio/expedientes").status_code == 403
    assert recepcion.post("/api/laboratorio/expedientes",json={"titulo":"Caso"},
                          headers={"X-CSRF-Token":csrf_recepcion}).status_code == 403
    for ruta in ("/api/clientes","/api/agenda?fecha=2027-02-05","/api/buscar?q=Prueba","/api/seguridad/actividad"):
        assert lab.get(ruta).status_code == 403
    assert lab.get("/api/ordenes").status_code == 200
    assert lab.post("/api/laboratorio/expedientes", json={"titulo":"Caso"},
                    headers={"X-CSRF-Token":csrf_lab}).status_code == 201
    antes = int(time.time()) - 30
    with modulo.conexion() as db:
        db.execute("UPDATE seg_sesiones SET actividad=? WHERE usuario_id=(SELECT id FROM seg_usuarios WHERE nombre='recepcion')",(antes,))
    assert recepcion.get("/api/agenda?fecha=2027-02-05").status_code == 200
    with modulo.conexion() as db:
        assert db.execute("""SELECT actividad FROM seg_sesiones s JOIN seg_usuarios u ON u.id=s.usuario_id
                            WHERE u.nombre='recepcion'""").fetchone()[0] == antes
    assert recepcion.post("/sesion/actividad",headers={"X-CSRF-Token":csrf_recepcion}).status_code == 204
    with modulo.conexion() as db:
        db.execute("UPDATE seg_sesiones SET actividad=0")
    assert recepcion.get("/api/agenda?fecha=2027-02-05").status_code == 401


def test_auditoria_transaccional_y_restauracion(cliente_api, preparar_app, tmp_path, monkeypatch):
    base, almacen = preparar_app
    cita_id = cliente_api.post("/api/agenda",json=cita()).json["id"]
    assert cliente_api.put(f"/api/agenda/{cita_id}",json={"revision":0,"estado":"Cancelada"}).status_code == 200
    assert cliente_api.delete(f"/api/agenda/{cita_id}?revision=1").status_code == 200
    cliente = cliente_api.post("/api/clientes",json={"nombre":"Taller de ensayo"}).json
    orden = cliente_api.post("/api/ordenes",json={"cliente_id":cliente["id"],"tipo":"modulo","descripcion":"Prueba"}).json
    firma = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x"*150).decode()
    assert cliente_api.post(f"/api/ordenes/{orden['id']}/recepcion",json={
        "firmante":"Persona ficticia","firma":firma,"informacion_entregada":True,"modo_presupuesto":"pendiente",
    }).status_code == 201
    pdf = b"%PDF-1.4\n%%EOF"
    adj = cliente_api.post(f"/api/ordenes/{orden['id']}/adjuntos",data={"archivo":(BytesIO(pdf),"informe.pdf")}).json
    expediente = cliente_api.post("/api/laboratorio/expedientes",json={"titulo":"Ensayo"}).json
    foto = BytesIO()
    Image.new("RGB",(20,20),"green").save(foto,"PNG")
    assert cliente_api.post(f"/api/laboratorio/expedientes/{expediente['id']}/archivos",
                            data={"archivo":(BytesIO(foto.getvalue()),"ensayo.png"),"categoria":"Mediciones"}).status_code == 200
    eventos = [f for f in cliente_api.get("/api/seguridad/actividad").json if f["recurso"]=="citas"]
    assert [f["operacion"] for f in eventos] == ["eliminacion","cancelacion","alta"]
    assert {f["usuario"] for f in eventos} == {"administrador"}
    assert all(f["fecha_utc"].endswith("Z") and "concepto" not in f for f in eventos)
    with modulo.conexion() as db, pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM seg_auditoria")
    copia = respaldos.copiar(base,almacen,tmp_path / "c")
    respaldos.verificar(copia)
    assert (copia / "adjuntos_demo" / adj["archivo"]).read_bytes() == pdf
    destino = respaldos.restaurar(copia,tmp_path / "restaurada")
    with sqlite3.connect(destino / respaldos.NOMBRE_SQLITE) as db:
        assert db.execute("SELECT COUNT(*) FROM ordenes").fetchone() == (1,)
        assert db.execute("SELECT COUNT(*) FROM recepciones_firmadas").fetchone() == (1,)
        assert db.execute("SELECT COUNT(*) FROM seg_sesiones").fetchone() == (0,)
        ruta, miniatura = db.execute("SELECT ruta,miniatura FROM lab_archivos").fetchone()
    assert (destino / "laboratorio_archivos" / ruta).read_bytes() == foto.getvalue()
    assert (destino / "laboratorio_archivos" / miniatura).is_file()
    monkeypatch.setitem(modulo.app.config,"DATABASE",str(destino / respaldos.NOMBRE_SQLITE))
    monkeypatch.setitem(modulo.app.config,"LAB_ARCHIVOS",str(destino / "laboratorio_archivos"))
    restaurada = modulo.app.test_client()
    autenticar(restaurada)
    assert restaurada.get(f"/api/ordenes/{orden['id']}/resguardo").status_code == 200
    assert restaurada.get(f"/api/ordenes/{orden['id']}/adjuntos/{adj['id']}").data == pdf
    with pytest.raises(ValueError):
        respaldos.restaurar(copia,destino)
    (copia / "adjuntos_demo" / adj["archivo"]).write_bytes(b"corrupto")
    with pytest.raises(ValueError):
        respaldos.verificar(copia)


def test_preparar_copia_antes_de_migrar_una_base_antigua(preparar_app, tmp_path, monkeypatch):
    legado = tmp_path / "legado.db"
    with sqlite3.connect(legado) as db:
        db.executescript("""CREATE TABLE citas(id INTEGER PRIMARY KEY,fecha TEXT,hora TEXT,nombre TEXT,concepto TEXT);
                           INSERT INTO citas VALUES(1,'2027-02-05','09:00','Taller antiguo','Prueba');""")
    monkeypatch.setitem(modulo.app.config,"DATABASE",str(legado))
    monkeypatch.delenv("ELECTROGRAU_CLAVE_COPIAS",raising=False)
    ejecucion = modulo.app.test_cli_runner().invoke(args=["seguridad-preparar"])
    assert ejecucion.exit_code == 0, ejecucion.output
    copia, = (tmp_path / "copias_previas").glob("antes-de-migrar-*")
    respaldos.verificar(copia)
    with sqlite3.connect(copia / respaldos.NOMBRE_SQLITE) as db:
        assert db.execute("SELECT * FROM citas").fetchall() == [(1,"2027-02-05","09:00","Taller antiguo","Prueba")]
        assert not db.execute("SELECT name FROM sqlite_master WHERE name='seg_usuarios'").fetchone()
    with sqlite3.connect(legado) as db:
        assert db.execute("SELECT nombre,estado,revision FROM citas").fetchone() == ("Taller antiguo","Programada",0)
