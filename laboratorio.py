"""Persistencia independiente de expedientes técnicos (esquema v1)."""
import sqlite3
import unicodedata
import json
from datetime import datetime, timezone
from uuid import uuid4

CAMPOS = {"titulo":200,"marca":80,"modelo":100,"plataforma":80,"motor":100,
          "modulo":100,"referencia":150,"fabricante":100,"dtc":300,
          "sintomas":4000,"herramientas":2000,"procedimiento":12000,
          "mediciones":8000,"resultado":8000,"etiquetas":1000,"fuente":500,"documentacion_pendiente":4000}
ESTADOS = {"pendiente","en investigación","resuelto","verificado"}

def normalizar(texto):
    texto = unicodedata.normalize("NFKD", str(texto).casefold())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = "".join(c if c.isalnum() else " " for c in texto)
    return " ".join(texto.replace("diesel", "d").split())

def inicializar_laboratorio(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS lab_expedientes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uuid TEXT NOT NULL UNIQUE,
        creado TEXT NOT NULL,
        actualizado TEXT NOT NULL,
        estado TEXT NOT NULL,
        datos_json TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS lab_revisiones (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        expediente_id INTEGER NOT NULL REFERENCES lab_expedientes(id),
        fecha TEXT NOT NULL,
        estado TEXT NOT NULL,
        datos_json TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_lab_revision ON lab_revisiones(expediente_id,id);
    CREATE TABLE IF NOT EXISTS lab_archivos (
        id INTEGER PRIMARY KEY,
        expediente_id INTEGER NOT NULL REFERENCES lab_expedientes(id),
        huella TEXT NOT NULL,
        nombre TEXT NOT NULL,
        ruta TEXT NOT NULL,
        miniatura TEXT,
        mime TEXT NOT NULL,
        tamano INTEGER NOT NULL,
        titulo TEXT NOT NULL,
        categoria TEXT NOT NULL,
        descripcion TEXT NOT NULL,
        UNIQUE(expediente_id, huella)
    );
    """)

def validar(datos):
    if not isinstance(datos, dict):
        raise ValueError("Expediente no válido.")
    campos = {}
    for clave, limite in CAMPOS.items():
        valor = datos.get(clave, "")
        if not isinstance(valor, str) or len(valor) > limite:
            raise ValueError("Campo no válido: " + clave)
        campos[clave] = valor.strip()
    if not campos["titulo"]:
        raise ValueError("El título es obligatorio.")
    estado = datos.get("estado", "pendiente")
    if estado not in ESTADOS:
        raise ValueError("Estado no válido.")
    return campos, estado

def guardar(db, datos, expediente_id=None, uuid=None):
    previos = {}
    if expediente_id is not None:
        fila = db.execute("SELECT datos_json,estado FROM lab_expedientes WHERE id=?", (expediente_id,)).fetchone()
        if fila is None:
            raise LookupError("Expediente no encontrado.")
        previos = json.loads(fila["datos_json"])
        if isinstance(datos, dict):
            datos = {**previos, "estado": fila["estado"], **datos}
    campos, estado = validar(datos)
    ahora = datetime.now(timezone.utc).isoformat()
    serializado = json.dumps({**previos, **campos}, ensure_ascii=False)
    if expediente_id is None:
        cur = db.execute("INSERT INTO lab_expedientes(uuid,creado,actualizado,estado,datos_json) VALUES(?,?,?,?,?)",
                         (uuid or str(uuid4()), ahora, ahora, estado, serializado))
        expediente_id = cur.lastrowid
    else:
        cur = db.execute("UPDATE lab_expedientes SET actualizado=?,estado=?,datos_json=? WHERE id=?",
                         (ahora, estado, serializado, expediente_id))
        if not cur.rowcount:
            raise LookupError("Expediente no encontrado.")
    db.execute("INSERT INTO lab_revisiones(expediente_id,fecha,estado,datos_json) VALUES(?,?,?,?)",
               (expediente_id, ahora, estado, serializado))
    return obtener(db, expediente_id)

def publico(fila):
    item = dict(fila)
    item.update(json.loads(item.pop("datos_json")))
    item.setdefault("documentacion_pendiente", "")
    item["numero"] = f"LAB-{item['id']:06d}"
    return item

def obtener(db, expediente_id):
    fila = db.execute("SELECT * FROM lab_expedientes WHERE id=?", (expediente_id,)).fetchone()
    if fila is None:
        raise LookupError("Expediente no encontrado.")
    return publico(fila)

def buscar(db, consulta=""):
    palabras = normalizar(consulta).split()
    resultados = []
    adjuntos = {}
    if palabras:
        for archivo in db.execute("SELECT expediente_id,titulo,categoria,descripcion FROM lab_archivos"):
            adjuntos.setdefault(archivo["expediente_id"], []).extend(tuple(archivo)[1:])
    for fila in db.execute("SELECT * FROM lab_expedientes ORDER BY id DESC"):
        item = publico(fila)
        valores = [*item.values(), *adjuntos.get(item["id"], ())]
        texto = normalizar(" ".join(str(v) for v in valores))
        compacto = texto.replace(" ", "")
        if all(p in compacto for p in palabras):
            resultados.append(item)
    return resultados[:200]
