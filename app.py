"""ElectroGrau Recepción V0.7 · SQLite local de demostración.

ATENCIÓN: todavía NO apta para datos personales reales:
faltan autenticación, permisos, copias de seguridad verificadas y revisión RGPD.
"""
from datetime import datetime, date
from pathlib import Path
import re
import sqlite3
import unicodedata
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
app.json.ensure_ascii = False
app.config.setdefault("DATABASE", str(Path(__file__).resolve().parent / "instance" / "electrograu_demo.sqlite3"))
TIPOS_CLIENTE = {"particular", "taller", "empresa"}
TIPOS_ORDEN = {"vehiculo": "Vehículo", "modulo": "Módulo electrónico"}


def conexion():
    archivo = Path(app.config["DATABASE"])
    archivo.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(archivo, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=10000")
    return db


def inicializar():
    with conexion() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS clientes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tipo TEXT NOT NULL CHECK(tipo IN ('particular','taller','empresa')),
            nombre TEXT NOT NULL,
            nif TEXT NOT NULL DEFAULT '',
            nif_normalizado TEXT UNIQUE,
            telefono TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '',
            domicilio TEXT NOT NULL DEFAULT '',
            cp TEXT NOT NULL DEFAULT '',
            localidad TEXT NOT NULL DEFAULT '',
            provincia TEXT NOT NULL DEFAULT '',
            contacto TEXT NOT NULL DEFAULT '',
            creado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS ordenes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            numero TEXT NOT NULL UNIQUE,
            cliente_id INTEGER NOT NULL REFERENCES clientes(id),
            cliente_nombre TEXT NOT NULL,
            cliente_nif TEXT NOT NULL,
            tipo TEXT NOT NULL CHECK(tipo IN ('vehiculo','modulo')),
            referencia TEXT NOT NULL DEFAULT '',
            descripcion TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'Recibido',
            fecha TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_orden_cliente ON ordenes(cliente_id);
        CREATE TABLE IF NOT EXISTS citas(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL,
            hora TEXT NOT NULL,
            nombre TEXT NOT NULL,
            concepto TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_citas_fecha ON citas(fecha, hora);
        """)


def limpio(valor, limite):
    return str(valor or "").strip()[:limite]


def normalizar(valor):
    texto = unicodedata.normalize("NFKD", str(valor or "").casefold())
    return "".join(c for c in texto if not unicodedata.combining(c) and c.isalnum())


def cliente_publico(row):
    return dict(row)


def orden_publica(row):
    objeto = dict(row)
    objeto["tipo"] = TIPOS_ORDEN.get(objeto["tipo"], objeto["tipo"])
    return objeto


@app.get("/")
def inicio():
    return render_template("index.html")


@app.get("/api/resumen")
def resumen():
    with conexion() as db:
        clientes = db.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
        ordenes = db.execute("SELECT COUNT(*) FROM ordenes").fetchone()[0]
        ultimas = db.execute("SELECT * FROM ordenes ORDER BY id DESC LIMIT 5").fetchall()
    return jsonify({"clientes": clientes, "ordenes": ordenes,
                    "ordenes_recientes": [orden_publica(x) for x in ultimas]})


@app.get("/api/clientes")
def listar_clientes():
    with conexion() as db:
        filas = db.execute("SELECT * FROM clientes ORDER BY id").fetchall()
    return jsonify([cliente_publico(x) for x in filas])


@app.get("/api/ordenes")
def listar_ordenes():
    with conexion() as db:
        filas = db.execute("SELECT * FROM ordenes ORDER BY id").fetchall()
    return jsonify([orden_publica(x) for x in filas])


@app.get("/api/buscar")
def buscar():
    termino = normalizar(request.args.get("q", "")[:100])
    if not termino:
        return jsonify([])
    with conexion() as db:
        clientes = db.execute("SELECT * FROM clientes ORDER BY id DESC").fetchall()
        ordenes = db.execute("SELECT cliente_id, referencia FROM ordenes").fetchall()
    ids = {x["cliente_id"] for x in ordenes if termino in normalizar(x["referencia"])}
    coincidencias = [cliente_publico(c) for c in clientes
                      if c["id"] in ids or any(termino in normalizar(c[k])
                      for k in ("nombre", "nif", "telefono", "contacto", "email"))]
    return jsonify(coincidencias[:15])


@app.post("/api/clientes")
def alta_cliente():
    data = request.get_json(silent=True) or {}
    nombre = limpio(data.get("nombre"), 120)
    tipo = limpio(data.get("tipo", "particular"), 15)
    nif = limpio(data.get("nif"), 20).upper()
    nif_normalizado = normalizar(nif) or None
    if not nombre:
        return jsonify({"error": "Introduce el nombre del cliente."}), 400
    if tipo not in TIPOS_CLIENTE:
        return jsonify({"error": "Tipo de cliente no válido."}), 400
    campos = {
        "tipo": tipo, "nombre": nombre, "nif": nif, "nif_normalizado": nif_normalizado,
        "telefono": limpio(data.get("telefono"), 30),
        "email": limpio(data.get("email"), 150),
        "domicilio": limpio(data.get("domicilio"), 200),
        "cp": limpio(data.get("cp"), 12),
        "localidad": limpio(data.get("localidad"), 100),
        "provincia": limpio(data.get("provincia"), 100),
        "contacto": limpio(data.get("contacto"), 100)
    }
    try:
        with conexion() as db:
            cols = ", ".join(campos)
            vars_ = ", ".join("?" for _ in campos)
            cursor = db.execute(f"INSERT INTO clientes ({cols}) VALUES ({vars_})", tuple(campos.values()))
            fila = db.execute("SELECT * FROM clientes WHERE id=?", (cursor.lastrowid,)).fetchone()
    except sqlite3.IntegrityError:
        return jsonify({"error": "Ya existe un cliente con ese NIF."}), 409
    return jsonify(cliente_publico(fila)), 201



# V0.7 · Ficha individual y edición de clientes ficticios.
CAMPOS_EDITABLES = {
    "tipo": 15, "nombre": 120, "nif": 20, "telefono": 30,
    "email": 150, "contacto": 100, "domicilio": 200,
    "cp": 12, "localidad": 100, "provincia": 100
}


@app.get("/api/clientes/<int:cliente_id>")
def detalle_cliente(cliente_id):
    with conexion() as db:
        cliente = db.execute("SELECT * FROM clientes WHERE id=?", (cliente_id,)).fetchone()
        if cliente is None:
            return jsonify({"error": "Cliente no encontrado."}), 404
        ordenes_cliente = db.execute(
            "SELECT * FROM ordenes WHERE cliente_id=? ORDER BY id DESC", (cliente_id,)
        ).fetchall()
    return jsonify({"cliente": cliente_publico(cliente),
                    "ordenes": [orden_publica(x) for x in ordenes_cliente],
                    "total_ordenes": len(ordenes_cliente)})


@app.put("/api/clientes/<int:cliente_id>")
def modificar_cliente(cliente_id):
    datos = request.get_json(silent=True) or {}
    # Requerimos una ficha completa para no borrar involuntariamente otros campos.
    if not isinstance(datos, dict) or not all(k in datos for k in CAMPOS_EDITABLES):
        return jsonify({"error": "Faltan campos de la ficha."}), 400
    campos = {k: limpio(datos[k], limite) for k, limite in CAMPOS_EDITABLES.items()}
    campos["nif"] = campos["nif"].upper()
    if not campos["nombre"]:
        return jsonify({"error": "El nombre del cliente es obligatorio."}), 400
    if campos["tipo"] not in TIPOS_CLIENTE:
        return jsonify({"error": "Tipo de cliente no válido."}), 400
    campos["nif_normalizado"] = normalizar(campos["nif"]) or None
    with conexion() as db:
        existe = db.execute("SELECT id FROM clientes WHERE id=?", (cliente_id,)).fetchone()
        if existe is None:
            return jsonify({"error": "Cliente no encontrado."}), 404
        try:
            db.execute("UPDATE clientes SET " +
                       ", ".join(f"{campo}=?" for campo in campos) +
                       " WHERE id=?", tuple(campos.values()) + (cliente_id,))
            actualizado = db.execute("SELECT * FROM clientes WHERE id=?", (cliente_id,)).fetchone()
        except sqlite3.IntegrityError:
            return jsonify({"error": "Ya existe otro cliente con ese NIF."}), 409
    # Los datos fiscales de órdenes previas se conservan como instantáneas.
    return jsonify(cliente_publico(actualizado))


@app.post("/api/ordenes")
def alta_orden():
    data = request.get_json(silent=True) or {}
    try:
        cliente_id = int(data.get("cliente_id"))
    except (ValueError, TypeError):
        return jsonify({"error": "Selecciona un cliente."}), 400
    tipo = limpio(data.get("tipo"), 12)
    descripcion = limpio(data.get("descripcion"), 500)
    referencia = limpio(data.get("referencia"), 70)
    if tipo not in TIPOS_ORDEN or not descripcion:
        return jsonify({"error": "Indica el tipo y la descripción de la avería."}), 400
    with conexion() as db:
        cliente = db.execute("SELECT * FROM clientes WHERE id=?", (cliente_id,)).fetchone()
        if not cliente:
            return jsonify({"error": "Cliente no encontrado."}), 404
        fecha = datetime.now().strftime("%d/%m/%Y %H:%M")
        anio = datetime.now().year
        # INSERT y contador en transacción exclusiva: evita duplicar números.
        db.execute("BEGIN IMMEDIATE")
        num = db.execute("SELECT COALESCE(MAX(CAST(SUBSTR(numero, 9) AS INTEGER)),0)+1 FROM ordenes WHERE numero LIKE ?",
                         (f"OT-{anio}-%",)).fetchone()[0]
        numero = f"OT-{anio}-{num:04d}"
        cur = db.execute("""INSERT INTO ordenes
            (numero,cliente_id,cliente_nombre,cliente_nif,tipo,referencia,descripcion,estado,fecha)
            VALUES (?,?,?,?,?,?,?,?,?)""",
            (numero, cliente_id, cliente["nombre"], cliente["nif"],
             tipo, referencia, descripcion, "Recibido", fecha))
        orden = db.execute("SELECT * FROM ordenes WHERE id=?", (cur.lastrowid,)).fetchone()
    return jsonify(orden_publica(orden)), 201


@app.get("/api/agenda")
def listar_citas():
    fecha = request.args.get("fecha", "")
    try:
        date.fromisoformat(fecha)
    except ValueError:
        return jsonify({"error": "Fecha no válida."}), 400
    with conexion() as db:
        filas = db.execute("SELECT * FROM citas WHERE fecha=? ORDER BY hora,id", (fecha,)).fetchall()
    return jsonify([dict(x) for x in filas])


@app.post("/api/agenda")
def crear_cita():
    data = request.get_json(silent=True) or {}
    fecha = limpio(data.get("fecha"), 10)
    hora = limpio(data.get("hora"), 5)
    nombre = limpio(data.get("nombre"), 120)
    concepto = limpio(data.get("concepto"), 180)
    try:
        date.fromisoformat(fecha)
        datetime.strptime(hora, "%H:%M")
    except ValueError:
        return jsonify({"error": "Introduce fecha y hora válidas."}), 400
    if not nombre or not concepto:
        return jsonify({"error": "Indica el nombre y el trabajo previsto."}), 400
    with conexion() as db:
        cur = db.execute("INSERT INTO citas(fecha,hora,nombre,concepto) VALUES (?,?,?,?)",
                         (fecha,hora,nombre,concepto))
        fila = db.execute("SELECT * FROM citas WHERE id=?", (cur.lastrowid,)).fetchone()
    return jsonify(dict(fila)), 201


# La creación inicial es idempotente y nunca sobrescribe tablas existentes.
inicializar()

if __name__ == "__main__":
    # V0.6: solo en el propio PC; todavía sin autenticación para iPad.
    app.run(host="127.0.0.1", port=5000, debug=False)
