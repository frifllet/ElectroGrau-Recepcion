import base64
import os
import sqlite3
from io import BytesIO

import pytest
from PIL import Image

import app as modulo
import copias_cifradas as copias
from conftest import CLAVE_PRUEBA, autenticar


def test_nombre_visible_y_restricciones_individuales(cliente_api):
    recepcion=modulo.app.test_client()
    autenticar(recepcion,"recepcion")
    cuentas=cliente_api.get("/api/admin/usuarios?permisos=1").json
    cuenta=next(u for u in cuentas if u["nombre"]=="recepcion")
    id_=cuenta["id"]
    def agenda():
        return recepcion.get("/api/agenda?fecha=2026-12-08").status_code
    assert agenda()==200
    assert cliente_api.post(f"/api/admin/usuarios/{id_}",json={
        "accion":"perfil","perfil":"recepcion","nombre_visible":"Recepción de prueba","clave_admin":CLAVE_PRUEBA
    }).status_code==200
    visible=next(u for u in cliente_api.get("/api/admin/usuarios?permisos=1").json if u["id"]==id_)
    assert visible["nombre_visible"]=="Recepción de prueba" and visible["nombre"]=="recepcion"
    autenticar(recepcion,"recepcion")
    datos={"usuario":id_,"clave_admin":CLAVE_PRUEBA,"permisos":["bloquear_agenda"]}
    assert cliente_api.put("/api/economia/permisos",json=datos).status_code==200
    assert agenda()==403
    assert 'id="btn-agenda" class="gran-boton agenda-tarjeta oculto"' in recepcion.get("/").text
    assert recepcion.get("/api/clientes").status_code==200
    assert cliente_api.put("/api/economia/permisos",json=datos|{"permisos":[]}).status_code==200
    assert agenda()==200


def test_panel_y_api_exclusivos_para_admin(preparar_app, cliente_api):
    assert 'href="/administracion"' in cliente_api.get("/control-empresa").text
    assert cliente_api.get("/administracion").status_code == 200
    for perfil in ("recepcion","laboratorio"):
        dispositivo = modulo.app.test_client()
        autenticar(dispositivo,perfil)
        assert 'href="/administracion"' not in dispositivo.get("/control-empresa").text
        for ruta in ("/administracion","/api/admin/usuarios","/api/admin/copias","/api/admin/estado",
                     "/api/admin/seguridad","/api/seguridad/actividad"):
            assert dispositivo.get(ruta).status_code == 403
        assert dispositivo.post("/api/admin/usuarios",json={"clave_admin":CLAVE_PRUEBA}).status_code == 403


def test_usuarios_revalidacion_ultimo_admin_y_revocacion(cliente_api):
    usuarios = "/api/admin/usuarios"
    cuentas = cliente_api.get(usuarios).json
    admin = next(c["id"] for c in cuentas if c["perfil"]=="administrador")
    assert all(set(c)=={"id","nombre","perfil","activo","ultimo_acceso"} for c in cuentas)
    assert next(c for c in cuentas if c["id"]==admin)["ultimo_acceso"].endswith("Z")
    assert cliente_api.post(usuarios,json={"clave_admin":"incorrecta"}).status_code == 403
    admin_url = f"{usuarios}/{admin}"
    assert cliente_api.post(admin_url,json={"accion":"cuenta","activo":False,"clave_admin":CLAVE_PRUEBA}).status_code == 409
    assert cliente_api.post(admin_url,json={"accion":"perfil","perfil":"recepcion","clave_admin":CLAVE_PRUEBA}).status_code == 409
    nueva = {"nombre":"cuenta-nueva","perfil":"recepcion","clave":CLAVE_PRUEBA,"clave_admin":CLAVE_PRUEBA}
    assert cliente_api.post(usuarios,json=nueva).status_code == 201
    cuenta = next(c for c in cliente_api.get(usuarios).json if c["nombre"]==nueva["nombre"])
    segundo = modulo.app.test_client()
    autenticar(segundo,nueva["nombre"])
    url = f"{usuarios}/{cuenta['id']}"
    assert cliente_api.post(url,json={"accion":"revocar","clave_admin":CLAVE_PRUEBA}).status_code == 200
    assert segundo.get("/api/agenda?fecha=2027-02-05").status_code == 401
    for accion in ({"accion":"perfil","perfil":"laboratorio"},{"accion":"clave","clave":CLAVE_PRUEBA},
                   {"accion":"cuenta","activo":False},{"accion":"cuenta","activo":True}):
        assert cliente_api.post(url,json={**accion,"clave_admin":CLAVE_PRUEBA}).status_code == 200
    autenticar(segundo,nueva["nombre"])
    assert segundo.get("/api/laboratorio/expedientes").status_code == 200
    assert segundo.get("/api/agenda?fecha=2027-02-05").status_code == 403
    historial = cliente_api.get("/api/seguridad/actividad?usuario=administrador&operacion=revocar_sesiones&recurso=usuarios").json
    assert len(historial)==5 and all(f["recurso_id"]==cuenta["id"] for f in historial)


def test_plazo_y_bloqueo_manual(cliente_api):
    ruta="/api/admin/seguridad"
    assert cliente_api.get(ruta).json["inactividad"]==1800
    assert cliente_api.put(ruta,json={"inactividad":60,"clave_admin":CLAVE_PRUEBA}).status_code==400
    assert cliente_api.put(ruta,json={"inactividad":900,"clave_admin":CLAVE_PRUEBA}).status_code==200
    segundo=modulo.app.test_client()
    csrf=autenticar(segundo)
    assert 'data-inactividad="900"' in segundo.get("/").text
    assert segundo.post("/bloquear",data={"csrf":csrf}).status_code==302
    assert segundo.get("/api/agenda?fecha=2027-02-05").status_code==401
    assert cliente_api.get("/api/admin/estado").json["version"]==modulo.app.config["VERSION"]


def test_copia_cifrada_panel_restaura_y_rechaza_manipulacion(cliente_api, preparar_app, tmp_path, monkeypatch):
    base,lab=preparar_app
    clave=os.urandom(32)
    monkeypatch.setattr(copias,"cargar_clave",lambda ruta,destino: clave)
    destino=tmp_path / "c"
    monkeypatch.setenv("ELECTROGRAU_COPIAS",str(destino))
    cliente = cliente_api.post("/api/clientes",json={"nombre":"Taller ficticio"}).json
    orden = cliente_api.post("/api/ordenes",json={"cliente_id":cliente["id"],"tipo":"modulo","descripcion":"Prueba"}).json
    firma = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x"*150).decode()
    assert cliente_api.post(f"/api/ordenes/{orden['id']}/recepcion",json={
        "firmante":"Persona ficticia","firma":firma,"informacion_entregada":True,"modo_presupuesto":"pendiente",
    }).status_code == 201
    pdf=b"%PDF-1.4\n"+b"p"*1048700
    adj = cliente_api.post(f"/api/ordenes/{orden['id']}/adjuntos",data={"archivo":(BytesIO(pdf),"ensayo.pdf")}).json
    expediente = cliente_api.post("/api/laboratorio/expedientes",json={"titulo":"Ensayo"}).json
    foto=BytesIO()
    Image.new("RGB",(20,20),"green").save(foto,"PNG")
    assert cliente_api.post(f"/api/laboratorio/expedientes/{expediente['id']}/archivos",
                            data={"archivo":(BytesIO(foto.getvalue()),"foto.png"),"categoria":"Mediciones"}).status_code==200
    respuesta = cliente_api.post("/api/admin/copias",json={"clave_admin":CLAVE_PRUEBA})
    assert respuesta.status_code==200, respuesta.text
    archivo=destino / respuesta.json["archivo"]
    assert archivo.suffix==".egbak"
    assert list(destino.iterdir())==[archivo]
    contenido=archivo.read_bytes()
    assert b"SQLite format 3" not in contenido and b"manifest.json" not in contenido
    verificar=f"/api/admin/copias/{archivo.name}/verificar"
    assert cliente_api.post(verificar,json={"clave_admin":CLAVE_PRUEBA}).status_code==200
    restaurar=f"/api/admin/copias/{archivo.name}/restaurar-prueba"
    ensayo=cliente_api.post(restaurar,json={"clave_admin":CLAVE_PRUEBA})
    assert ensayo.status_code==200 and ensayo.json["restauracion_aislada"]
    assert cliente_api.get("/api/ordenes").json[0]["id"]==orden["id"]
    listado=cliente_api.get("/api/admin/copias").json
    assert listado["archivos"][0]["bytes"]==len(contenido) and listado["sincronizacion"]=="No comprobada"
    recuperada=copias.restaurar(archivo,tmp_path / "r",clave,tmp_path)
    assert (recuperada / "adjuntos_demo" / adj["archivo"]).read_bytes()==pdf
    with sqlite3.connect(recuperada / "electrograu.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM ordenes").fetchone()==(1,)
        assert db.execute("SELECT COUNT(*) FROM recepciones_firmadas").fetchone()==(1,)
        assert db.execute("SELECT COUNT(*) FROM seg_sesiones").fetchone()==(0,)
        original, miniatura=db.execute("SELECT ruta,miniatura FROM lab_archivos").fetchone()
    assert (recuperada / "laboratorio_archivos" / original).read_bytes()==foto.getvalue()
    assert (recuperada / "laboratorio_archivos" / miniatura).is_file()
    with pytest.raises(ValueError):
        copias.verificar(archivo,os.urandom(32),tmp_path)
    archivo.write_bytes(contenido[:-1]+bytes([contenido[-1]^1]))
    assert cliente_api.post(verificar,json={"clave_admin":CLAVE_PRUEBA}).status_code==422
    assert cliente_api.get("/api/admin/estado").json["errores"][0]["archivo"]==archivo.name
    with pytest.raises(ValueError):
        copias.restaurar(archivo,tmp_path / "invalida",clave,tmp_path)
    assert not (tmp_path / "invalida").exists()
