import io
import json
import sqlite3
from hashlib import sha256
from uuid import uuid4
from zipfile import ZipFile

import pytest
from PIL import Image

import app as modulo
import laboratorio as lab
import laboratorio_archivos as archivos


@pytest.fixture
def api(tmp_path, monkeypatch):
    base = tmp_path / "laboratorio.sqlite3"
    monkeypatch.setitem(modulo.app.config, "DATABASE", str(base))
    monkeypatch.setitem(modulo.app.config, "LAB_ARCHIVOS", str(tmp_path / "almacen"))
    modulo.inicializar()
    with modulo.conexion() as db:
        lab.inicializar_laboratorio(db)
    with modulo.app.test_client() as cliente:
        yield cliente, base, tmp_path / "almacen"


def foto():
    imagen = io.BytesIO()
    Image.new("RGB", (1300, 900), "green").save(imagen, "JPEG")
    return imagen.getvalue()


def crear(cliente, **datos):
    return cliente.post("/api/laboratorio/expedientes", json={"titulo": "Banco de prueba", **datos}).get_json()


def adjuntos(item):
    return f"/api/laboratorio/expedientes/{item['id']}/archivos"


def subir(cliente, item, nombre, contenido, **datos):
    return cliente.post(adjuntos(item), data={"archivo": (io.BytesIO(contenido), nombre), **datos})


def paquete(datos, adjunto=None):
    salida = io.BytesIO()
    inventario = []
    with ZipFile(salida, "w") as comprimido:
        if adjunto:
            ruta, contenido = adjunto
            comprimido.writestr(ruta, contenido)
            inventario.append({"ruta": ruta, "titulo": "Fotografía de ensayo", "categoria": "Mediciones"})
        comprimido.writestr("manifest.json", json.dumps({
            "esquema": "electrograu.lab.zip.v1", "expediente": datos, "archivos": inventario,
        }))
    return salida.getvalue()


def importar(cliente, accion, contenido, **datos):
    return cliente.post(f"/api/laboratorio/importar/{accion}",
                        data={"archivo": (io.BytesIO(contenido), "prueba.zip"), **datos})


def test_foto_original_miniatura_metadatos_y_busqueda(api):
    cliente, _, almacen = api
    item = crear(cliente)
    original = foto()
    subida = subir(cliente, item, "ensayo.jpg", original, categoria="Conector y pinout", titulo="Conexión")
    assert subida.status_code == 200
    archivo = subida.json["id"]
    assert subir(cliente, item, "otra.jpg", original, categoria="Mediciones").json["id"] == archivo
    url = adjuntos(item) + f"/{archivo}"
    assert cliente.get(url + "/original").data == original
    miniatura = cliente.get(url + "/miniatura")
    assert miniatura.mimetype == "image/webp"
    with Image.open(io.BytesIO(miniatura.data)) as imagen:
        assert imagen.width == 480
    assert len(list(almacen.glob("*/*"))) == 2
    assert cliente.put(url, json={"descripcion": "Señal osciloscópica"}).status_code == 200
    for frase in ["conexion", "pinout", "osciloscopica"]:
        assert [e["id"] for e in cliente.get("/api/laboratorio/expedientes", query_string={"q": frase}).json] == [item["id"]]
    ajeno = crear(cliente)
    assert cliente.get(adjuntos(ajeno) + f"/{archivo}/original").status_code == 404


def test_documentos_limites_y_tipos(api, monkeypatch):
    cliente, _, _ = api
    item = crear(cliente)
    # Carga sintética para comprobar el límite HTTP, sin usar documentos del taller.
    pdf = b"%PDF-1.7\n" + b" " * 11_400_000 + b"\n%%EOF"
    assert subir(cliente, item, "laguna-sintetico.pdf", pdf).status_code == 200
    lectura = subir(cliente, item, "lectura.bin", b"\0\1\2")
    assert lectura.status_code == 200
    respuesta = cliente.get(adjuntos(item) + f"/{lectura.json['id']}/original")
    assert respuesta.headers["Content-Disposition"].startswith("attachment")
    assert respuesta.data == b"\0\1\2"
    assert subir(cliente, item, "falso.jpg", b"html", categoria="Mediciones").status_code == 400
    assert subir(cliente, item, "falso.pdf", b"html").status_code == 400
    monkeypatch.setitem(modulo.app.config, "LAB_MAX_ARCHIVO", 1024)
    assert subir(cliente, item, "grande.pdf", pdf).status_code == 413


def test_zip_actualiza_preserva_y_reimporta(api):
    cliente, base, _ = api
    item = crear(cliente, estado="verificado", procedimiento="Procedimiento original")
    assert subir(cliente, item, "lectura.bin", b"lectura anterior").status_code == 200
    zip_bytes = paquete({"uuid": item["uuid"], "resultado": "Medición nueva"}, ("fotos/ensayo.jpg", foto()))
    vista = importar(cliente, "previsualizar", zip_bytes)
    assert vista.json["expediente"] == item["numero"]
    assert set(vista.json["cambios"]) == {"resultado"}
    assert len(cliente.get(adjuntos(item)).json) == 1
    aplicado = importar(cliente, "aplicar", zip_bytes, token=vista.json["token"])
    assert aplicado.json["archivos_anadidos"] == 1
    assert aplicado.json["expediente"]["procedimiento"] == "Procedimiento original"
    assert aplicado.json["expediente"]["estado"] == "verificado"
    repetido = importar(cliente, "previsualizar", zip_bytes).json
    assert repetido["cambios"] == {}
    assert repetido["repetidos"] == 1
    assert importar(cliente, "aplicar", zip_bytes, token=repetido["token"]).json["archivos_anadidos"] == 0
    with sqlite3.connect(base) as db:
        assert db.execute("SELECT COUNT(*) FROM lab_expedientes").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM lab_revisiones").fetchone()[0] == 2
    assert len(cliente.get(adjuntos(item)).json) == 2


def test_zip_rechaza_cambios_concurrentes_y_rutas(api):
    cliente, _, _ = api
    item = crear(cliente)
    zip_bytes = paquete({"uuid": item["uuid"], "resultado": "Propuesta"})
    vista = importar(cliente, "previsualizar", zip_bytes).json
    assert cliente.put(adjuntos(item).rsplit("/", 1)[0], json={"resultado": "Editado en paralelo"}).status_code == 200
    assert importar(cliente, "aplicar", zip_bytes, token=vista["token"]).status_code == 409
    assert importar(cliente, "previsualizar", paquete({"titulo": "Prueba"}, ("../fuga.jpg", foto())), alta="1").status_code == 400
    assert importar(cliente, "previsualizar", paquete({"uuid": str(uuid4()), "titulo": "Otro"}),
                    destino=str(item["id"])).status_code == 400


def test_zip_alta_sin_uuid_explicita_y_repetible(api):
    cliente, _, _ = api
    zip_bytes = paquete({"titulo": "Caso sin UUID"})
    assert importar(cliente, "previsualizar", zip_bytes).status_code == 400
    vista = importar(cliente, "previsualizar", zip_bytes, alta="1").json
    item = importar(cliente, "aplicar", zip_bytes, alta="1", token=vista["token"]).json["expediente"]
    vista = importar(cliente, "previsualizar", zip_bytes, alta="1").json
    assert vista["expediente"] == item["numero"]
    assert importar(cliente, "aplicar", zip_bytes, alta="1", token=vista["token"]).json["expediente"]["id"] == item["id"]


def test_zip_solo_adjuntos_sin_destino_exige_titulo_y_lo_vincula_al_token(api):
    cliente, _, _ = api
    uuid = str(uuid4())
    zip_bytes = paquete({"uuid": uuid}, ("ensayo.jpg", foto()))
    sin_titulo = importar(cliente, "previsualizar", zip_bytes)
    assert sin_titulo.status_code == 422 and sin_titulo.json["codigo"] == "falta_titulo_alta"
    assert importar(cliente, "previsualizar", zip_bytes, titulo_nuevo=" ").status_code == 422
    assert importar(cliente, "previsualizar", zip_bytes, titulo_nuevo="x" * 201).status_code == 400
    vista = importar(cliente, "previsualizar", zip_bytes, titulo_nuevo="Prueba explícita").json
    assert vista["expediente"] is None and vista["titulo"] == "Prueba explícita"
    assert importar(cliente, "aplicar", zip_bytes, titulo_nuevo="Otro", token=vista["token"]).status_code == 409
    aplicado = importar(cliente, "aplicar", zip_bytes, titulo_nuevo="Prueba explícita", token=vista["token"]).json
    assert aplicado["expediente"]["uuid"] == uuid and aplicado["archivos_anadidos"] == 1
    repetido = importar(cliente, "previsualizar", zip_bytes, titulo_nuevo="Ignorar en una ficha existente").json
    assert repetido["titulo"] == "Prueba explícita" and repetido["repetidos"] == 1
    assert repetido["cambios"] == {}
    invalido = paquete({"uuid": str(uuid4()), "titulo": ""})
    assert importar(cliente, "previsualizar", invalido, titulo_nuevo="Sin sustituir el título del JSON").status_code == 400


def test_zip_revierte_expediente_y_ficheros_si_falla(api, monkeypatch):
    cliente, base, almacen = api
    item = crear(cliente)
    zip_bytes = paquete({"uuid": item["uuid"], "resultado": "Cambio a revertir"}, ("ensayo.jpg", foto()))
    vista = importar(cliente, "previsualizar", zip_bytes).json
    guardar = archivos.insertar
    fallo_simulado = []

    def insertar_con_fallo(*args):
        guardar(*args)
        fallo_simulado.append(True)
        raise OSError("Fallo de almacenamiento simulado")

    monkeypatch.setattr(archivos, "insertar", insertar_con_fallo)
    monkeypatch.setitem(modulo.app.config, "PROPAGATE_EXCEPTIONS", False)
    assert importar(cliente, "aplicar", zip_bytes, token=vista["token"]).status_code == 500
    assert fallo_simulado
    assert cliente.get(adjuntos(item)).json == []
    assert not any(path.is_file() for path in almacen.rglob("*"))
    with sqlite3.connect(base) as db:
        assert db.execute("SELECT COUNT(*) FROM lab_revisiones").fetchone()[0] == 1


def test_borrados_separados_con_respaldo_verificado(api):
    cliente, base, almacen = api
    renault = crear(cliente, titulo="Renault de ensayo")
    bmw = crear(cliente, titulo="BMW ficticio")
    imagen = foto()
    foto_id = subir(cliente, renault, "ensayo.jpg", imagen, categoria="Mediciones").json["id"]
    bmw_id = subir(cliente, bmw, "lectura.bin", b"BMW").json["id"]
    documento = subir(cliente, renault, "lectura.bin", b"Renault").json["id"]
    url = adjuntos(renault) + f"/{foto_id}"
    assert cliente.delete(url, json={"numero": renault["numero"], "titulo": "incorrecto"}).status_code == 409
    assert cliente.delete(adjuntos(renault) + f"/{bmw_id}",
                          json={"numero": renault["numero"], "titulo": "lectura.bin"}).status_code == 404
    respaldo = base.parent / "backups_laboratorio"
    assert not respaldo.exists()
    assert cliente.delete(url, json={"numero": renault["numero"], "titulo": "ensayo.jpg", "huella": "anterior"}).status_code == 409
    respuesta = cliente.delete(url, json={"numero": renault["numero"], "titulo": "ensayo.jpg", "huella": sha256(imagen).hexdigest()})
    assert respuesta.status_code == 200
    copia = respaldo / respuesta.json["respaldo"]
    with sqlite3.connect(copia / "electrograu.sqlite3") as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        original, miniatura = db.execute("SELECT ruta,miniatura FROM lab_archivos WHERE id=?", (foto_id,)).fetchone()
    assert (copia / "adjuntos" / original).read_bytes() == imagen
    assert (copia / "adjuntos" / miniatura).is_file()
    assert not (almacen / original).exists() and not (almacen / miniatura).exists()
    respuesta = cliente.delete(adjuntos(bmw).rsplit("/", 1)[0], json={"numero": bmw["numero"], "titulo": bmw["titulo"]})
    assert respuesta.status_code == 200
    with sqlite3.connect(respaldo / respuesta.json["respaldo"] / "electrograu.sqlite3") as db:
        assert db.execute("SELECT count(*) FROM lab_revisiones WHERE expediente_id=?", (bmw["id"],)).fetchone() == (1,)
        ruta, = db.execute("SELECT ruta FROM lab_archivos WHERE id=?", (bmw_id,)).fetchone()
    assert not (almacen / ruta).exists()
    assert get_archivo(cliente, renault, documento) == b"Renault"
    with sqlite3.connect(base) as db:
        assert db.execute("SELECT id FROM lab_expedientes").fetchall() == [(renault["id"],)]
        assert db.execute("SELECT expediente_id FROM lab_revisiones").fetchall() == [(renault["id"],)]
        assert db.execute("SELECT id FROM lab_archivos").fetchall() == [(documento,)]


def get_archivo(cliente, expediente, archivo_id):
    return cliente.get(adjuntos(expediente) + f"/{archivo_id}/original").data


def test_borrado_se_detiene_si_falla_el_respaldo(api, monkeypatch):
    cliente, base, _ = api
    item = crear(cliente)
    archivo = subir(cliente, item, "lectura.bin", b"datos").json["id"]

    def fallo(*args):
        raise OSError("Respaldo simulado fallido")

    monkeypatch.setattr(archivos, "respaldo_borrado", fallo)
    assert cliente.delete(adjuntos(item).rsplit("/", 1)[0],
                          json={"numero": item["numero"], "titulo": item["titulo"]}).status_code == 500
    assert get_archivo(cliente, item, archivo) == b"datos"
    with sqlite3.connect(base) as db:
        assert db.execute("SELECT expediente_id FROM lab_revisiones").fetchall() == [(item["id"],)]
