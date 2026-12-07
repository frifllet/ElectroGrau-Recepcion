import re
from contextlib import closing

import app as modulo
from conftest import autenticar


MODULOS = ["/administracion", "/economia", "/precios-unitarios", "/compras-inventario", "/direccion"]


def destinos(html):
    return re.findall(rb'class="gran-boton modulo-empresa [^"]+" href="([^"]+)"',html)


def test_portada_menu_y_vuelta(cliente_api):
    portada=cliente_api.get("/").data
    assert all(f'id="{x}"'.encode() in portada for x in
               ("btn-vehiculo","btn-modulo","btn-estado","btn-clientes","btn-agenda","btn-empresa","btn-laboratorio",
                "reloj","hora-actual","abrir-agenda"))
    seccion=portada.split(b'id="inicio-panel"',1)[1].split(b"</section>",1)[0]
    assert all(f'href="{ruta}"'.encode() not in seccion for ruta in MODULOS)
    assert b'href="/control-empresa"' in portada and b'id="empresa-panel"' not in portada
    menu=cliente_api.get("/control-empresa")
    assert menu.status_code==200 and destinos(menu.data)==[x.encode() for x in MODULOS]
    for ruta in MODULOS:
        pagina=cliente_api.get(ruta)
        assert pagina.status_code==200
        assert b'href="/control-empresa"' in pagina.data and b'href="/"' in pagina.data


def test_control_empresa_respeta_permisos(cliente_api):
    recepcion=modulo.app.test_client()
    lab=modulo.app.test_client()
    anonimo=modulo.app.test_client()
    assert anonimo.get("/control-empresa").status_code==302
    autenticar(recepcion,"recepcion")
    autenticar(lab,"laboratorio")
    assert destinos(recepcion.get("/control-empresa").data)==[b"/precios-unitarios"]
    assert destinos(lab.get("/control-empresa").data)==[b"/compras-inventario"]
    assert recepcion.get("/direccion").status_code==403
    assert lab.get("/api/compras/facturas").status_code==403
    with closing(modulo.conexion()) as db,db:
        id_=db.execute("SELECT id FROM seg_usuarios WHERE perfil='recepcion'").fetchone()[0]
        db.executemany("INSERT INTO eco_permisos VALUES (?,?)",[(id_,p) for p in ("informes","direccion_lectura")])
    assert destinos(recepcion.get("/control-empresa").data)==[b"/economia",b"/precios-unitarios",b"/direccion"]
    assert recepcion.get("/administracion").status_code==403
