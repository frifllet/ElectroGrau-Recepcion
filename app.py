"""ElectroGrau Recepción V0.13.1 · SQLite local de demostración."""
from datetime import datetime, date
from contextlib import closing, contextmanager
from pathlib import Path
from hashlib import sha256
from io import BytesIO
from decimal import Decimal, InvalidOperation
from uuid import NAMESPACE_URL, uuid4, uuid5
from zipfile import BadZipFile, ZipFile
import base64
import json
import os
import sqlite3
import unicodedata
import click
from flask import Blueprint, Flask, render_template, request, jsonify, send_from_directory, abort, render_template_string
from werkzeug.exceptions import RequestEntityTooLarge

import laboratorio as lab
import laboratorio_archivos as lab_archivos
import respaldos
import seguridad
import administracion
import catalogo
import compras
import direccion
import copias_cifradas
import economia
import facturacion_pruebas

app = Flask(__name__)
app.config["VERSION"] = "V0.23.4"
app.json.ensure_ascii = False
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
app.config.setdefault("DATABASE", str(Path(__file__).resolve().parent / "instance" / "electrograu_demo.sqlite3"))
app.config["DATABASE"] = os.environ.get("ELECTROGRAU_DATABASE", app.config["DATABASE"])
app.config["LAB_ARCHIVOS"] = os.environ.get("ELECTROGRAU_LAB_ARCHIVOS")
app.config["LAB_MAX_ARCHIVO"] = int(os.environ.get("ELECTROGRAU_LAB_MAX_ARCHIVO", 32 * 1024**2))
app.config["LAB_MAX_ZIP"] = int(os.environ.get("ELECTROGRAU_LAB_MAX_ZIP", 64 * 1024**2))
app.config["LAB_MAX_EXPANDIDO"] = int(os.environ.get("ELECTROGRAU_LAB_MAX_EXPANDIDO", 128 * 1024**2))
app.config["LAB_MAX_ENTRADAS"] = int(os.environ.get("ELECTROGRAU_LAB_MAX_ENTRADAS", 100))
TIPOS_CLIENTE = {"particular", "taller", "empresa"}
TIPOS_ORDEN = {"vehiculo": "Vehículo", "modulo": "Módulo electrónico"}
ESTADOS_ORDEN = {"Recibido", "En proceso", "Finalizado", "Archivado"}
SUBESTADOS_PROCESO = (
    "En diagnosis", "Pendiente de presupuesto", "Pendiente de autorización del cliente",
    "Pendiente de material", "En reparación o programación", "En comprobación final",
)


def conexion():
    archivo = Path(app.config["DATABASE"])
    archivo.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(archivo, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=10000")
    db.create_function("seg_actor", 0, seguridad.actor_actual)
    return db


def inicializar():
    with closing(conexion()) as db, db:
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
            concepto TEXT NOT NULL,
            vehiculo TEXT NOT NULL DEFAULT '',
            observaciones TEXT NOT NULL DEFAULT '',
            estado TEXT NOT NULL DEFAULT 'Programada',
            revision INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_citas_fecha ON citas(fecha, hora);
        CREATE TABLE IF NOT EXISTS citas_creaciones(
            clave TEXT PRIMARY KEY,
            huella TEXT NOT NULL,
            cita_id INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS objetos(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cliente_id INTEGER NOT NULL REFERENCES clientes(id),
            tipo TEXT NOT NULL CHECK(tipo IN ('vehiculo','modulo')),
            identificador TEXT NOT NULL DEFAULT '',
            identificador_norm TEXT NOT NULL DEFAULT '',
            marca TEXT NOT NULL DEFAULT '',
            modelo TEXT NOT NULL DEFAULT '',
            vin TEXT NOT NULL DEFAULT '',
            kilometros TEXT NOT NULL DEFAULT '',
            clase TEXT NOT NULL DEFAULT '',
            referencia_oem TEXT NOT NULL DEFAULT '',
            serie TEXT NOT NULL DEFAULT '',
            observaciones TEXT NOT NULL DEFAULT '',
            creado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_objetos_cliente ON objetos(cliente_id,tipo);
        CREATE INDEX IF NOT EXISTS idx_objetos_identificador ON objetos(identificador_norm);
        CREATE TABLE IF NOT EXISTS historial_ordenes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            orden_id INTEGER NOT NULL REFERENCES ordenes(id),
            fecha TEXT NOT NULL,
            accion TEXT NOT NULL,
            detalle TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_historial_orden ON historial_ordenes(orden_id,id);
        CREATE TABLE IF NOT EXISTS recepciones_firmadas(
            orden_id INTEGER PRIMARY KEY REFERENCES ordenes(id),
            fecha TEXT NOT NULL,
            firmante TEXT NOT NULL,
            informacion_entregada INTEGER NOT NULL,
            modo_presupuesto TEXT NOT NULL,
            importe_presupuesto TEXT NOT NULL DEFAULT '',
            aceptacion_presupuesto INTEGER NOT NULL DEFAULT 0,
            texto_version TEXT NOT NULL,
            instantanea_json TEXT NOT NULL,
            firma_png_base64 TEXT NOT NULL,
            huella_sha256 TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS intervenciones(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            orden_id INTEGER NOT NULL REFERENCES ordenes(id),
            fecha TEXT NOT NULL,
            concepto TEXT NOT NULL,
            detalle TEXT NOT NULL DEFAULT '',
            minutos INTEGER NOT NULL DEFAULT 0 CHECK(minutos >= 0),
            categoria TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_intervenciones_orden ON intervenciones(orden_id,id);
        CREATE TABLE IF NOT EXISTS adjuntos(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            orden_id INTEGER NOT NULL REFERENCES ordenes(id),
            fecha TEXT NOT NULL,
            nombre TEXT NOT NULL,
            archivo TEXT NOT NULL UNIQUE,
            tamano INTEGER NOT NULL,
            descripcion TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS entregas(
            orden_id INTEGER PRIMARY KEY REFERENCES ordenes(id),
            fecha TEXT NOT NULL,
            receptor TEXT NOT NULL,
            observaciones TEXT NOT NULL DEFAULT ''
        );



        """)
        columnas = {fila["name"] for fila in db.execute("PRAGMA table_info(ordenes)")}
        if "objeto_id" not in columnas:
            db.execute("ALTER TABLE ordenes ADD COLUMN objeto_id INTEGER REFERENCES objetos(id)")
        if "subestado" not in columnas:
            db.execute("ALTER TABLE ordenes ADD COLUMN subestado TEXT NOT NULL DEFAULT ''")
        columnas_historial = {fila["name"] for fila in db.execute("PRAGMA table_info(historial_ordenes)")}
        if "usuario" not in columnas_historial:
            db.execute("ALTER TABLE historial_ordenes ADD COLUMN usuario TEXT")
        columnas_adjuntos = {fila["name"] for fila in db.execute("PRAGMA table_info(adjuntos)")}
        if "descripcion" not in columnas_adjuntos:
            db.execute("ALTER TABLE adjuntos ADD COLUMN descripcion TEXT NOT NULL DEFAULT ''")
        columnas_citas = {fila["name"] for fila in db.execute("PRAGMA table_info(citas)")}
        if "vehiculo" not in columnas_citas:
            db.execute("ALTER TABLE citas ADD COLUMN vehiculo TEXT NOT NULL DEFAULT ''")
        if "observaciones" not in columnas_citas:
            db.execute("ALTER TABLE citas ADD COLUMN observaciones TEXT NOT NULL DEFAULT ''")
        if "estado" not in columnas_citas:
            db.execute("ALTER TABLE citas ADD COLUMN estado TEXT NOT NULL DEFAULT 'Programada'")
        if "revision" not in columnas_citas:
            db.execute("ALTER TABLE citas ADD COLUMN revision INTEGER NOT NULL DEFAULT 0")
        for campo,tabla in (("cliente_id","clientes"),("objeto_id","objetos"),("orden_id","ordenes")):
            if campo not in columnas_citas:
                db.execute(f"ALTER TABLE citas ADD COLUMN {campo} INTEGER REFERENCES {tabla}(id)")
        lab.inicializar_laboratorio(db)
        seguridad.inicializar(db)
        economia.inicializar(db)
        catalogo.inicializar(db)
        compras.inicializar(db)
        direccion.inicializar(db)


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


def permisos_portada():
    usuario=seguridad.usuario_actual()
    with closing(conexion()) as db:
        economicos=economia.acceso(db,usuario)
        compras_=compras.acceso(db,usuario)
        direccion_=direccion.acceso(db,usuario)
        bloqueos={r[0] for r in db.execute("SELECT alcance FROM eco_permisos WHERE usuario_id=?",(usuario["id"],))}
        bloqueos.intersection_update(seguridad.BLOQUEOS_PERFIL.get(usuario["perfil"],()))
    modulos=(
        (usuario["perfil"]=="administrador","seguridad","administracion.panel","Administración y","seguridad","Usuarios · Permisos · Copias"),
        (bool(economicos),"economia","economia.portada","Gestión","económica","Facturación · Cobros · Gastos"),
        (usuario["perfil"] in ("administrador","recepcion"),"precios","catalogo.portada","Precios","unitarios","Tarifas público y talleres"),
        (bool(compras_),"compras","compras.portada","Compras e","inventario","Proveedores · Equipos · Licencias"),
        (direccion_,"direccion","direccion.portada","Dirección y","estadísticas","Rentabilidad · Objetivos · Informes"),
    )
    return dict(permisos_economicos=economicos,permisos_compras=compras_,bloqueos=bloqueos,
                modulos_empresa=[modulo[1:] for modulo in modulos if modulo[0]])


def accesos_navegacion(usuario, permisos):
    recepcion = usuario["perfil"] in ("administrador", "recepcion")
    bloqueos = permisos["bloqueos"]
    return {
        "inicio": True,
        "agenda": recepcion and "bloquear_agenda" not in bloqueos,
        "recepcion": recepcion and not {"bloquear_recepcion", "bloquear_clientes"} & bloqueos,
        "gestion": True,
        "clientes": recepcion and "bloquear_clientes" not in bloqueos,
        "laboratorio": usuario["perfil"] in ("administrador", "laboratorio") and "bloquear_expedientes" not in bloqueos,
        "empresa": bool(permisos["modulos_empresa"]),
    }


@app.after_request
def registrar_error_tecnico(respuesta):
    if respuesta.status_code >= 500:
        app.logger.warning("Fallo HTTP %s %s [%s]", request.method,
                           request.endpoint or "sin_endpoint", respuesta.status_code)
    return respuesta


@app.get("/")
def inicio():
    permisos = permisos_portada()
    vista = request.args.get("vista", "inicio")
    if not accesos_navegacion(seguridad.usuario_actual(), permisos).get(vista, False):
        vista = "inicio"
    return render_template("index.html", subestados_proceso=SUBESTADOS_PROCESO,
                           formas_pago=economia.FORMAS, vista_global=vista, **permisos)


@app.get("/control-empresa")
def control_empresa():
    permisos=permisos_portada()
    if not permisos["modulos_empresa"]:
        return render_template("acceso.html",error="Tu perfil no autoriza el acceso a Control de empresa."),403
    turnos = None
    if seguridad.usuario_actual()["perfil"] == "administrador":
        with closing(conexion()) as db:
            turnos = leer_turnos_agenda(db)
    return render_template("empresa.html", turnos_agenda=turnos, **permisos)


TURNOS_AGENDA = {"manana_desde":480, "manana_hasta":840, "tarde_desde":930, "tarde_hasta":1200}


def leer_turnos_agenda(db):
    guardados = dict(db.execute("SELECT clave,valor FROM seg_config WHERE clave LIKE 'agenda_turno_%'").fetchall())
    return {campo: "{:02d}:{:02d}".format(*divmod(guardados.get("agenda_turno_" + campo, defecto), 60))
            for campo, defecto in TURNOS_AGENDA.items()}


@app.put("/api/agenda/turnos")
def guardar_turnos_agenda():
    datos = request.get_json(silent=True)
    try:
        if not isinstance(datos, dict):
            raise ValueError
        horas = [datetime.strptime(datos[campo], "%H:%M") for campo in TURNOS_AGENDA]
    except (ValueError, KeyError, TypeError):
        return jsonify(error="Introduce las cuatro horas en formato de 24 horas."), 400
    if not horas[0] < horas[1] <= horas[2] < horas[3]:
        return jsonify(error="Cada turno debe terminar después de empezar y los turnos no pueden solaparse."), 400
    with closing(conexion()) as db, db:
        db.executemany("INSERT INTO seg_config(clave,valor) VALUES(?,?) ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor",
                       [("agenda_turno_" + campo, hora.hour * 60 + hora.minute)
                        for campo, hora in zip(TURNOS_AGENDA, horas)])
        db.execute("INSERT INTO seg_auditoria(usuario_id,operacion,recurso) VALUES(?,'modificacion','turnos_agenda')",
                   (seguridad.actor_actual(),))
        return jsonify(leer_turnos_agenda(db))


@app.get("/api/resumen")
def resumen():
    with conexion() as db:
        clientes = db.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
        ordenes = db.execute("SELECT COUNT(*) FROM ordenes").fetchone()[0]
        activos = db.execute("SELECT COUNT(*) FROM ordenes WHERE estado IN ('Recibido','En proceso')").fetchone()[0]
        ultimas = db.execute("SELECT * FROM ordenes ORDER BY id DESC LIMIT 5").fetchall()
    return jsonify({"clientes": clientes, "ordenes": ordenes, "ordenes_en_curso": activos,
                    "ordenes_recientes": [orden_publica(x) for x in ultimas]})


@app.get("/api/clientes")
def listar_clientes():
    with conexion() as db:
        filas = db.execute("SELECT * FROM clientes ORDER BY id").fetchall()
    return jsonify([cliente_publico(x) for x in filas])


@app.get("/api/ordenes")
def listar_ordenes():
    with conexion() as db:
        filas = db.execute("""
            SELECT o.*, CASE
              WHEN o.estado!='Finalizado' THEN NULL
              WHEN e.orden_id IS NULL THEN 'Pendiente de entrega'
              WHEN NULLIF(TRIM(l.factura),'') IS NULL THEN 'Entregado pendiente de facturar'
              WHEN COALESCE(c.importe,0)>=l.total THEN 'Facturado y cobrado'
              WHEN c.importe>0 THEN 'Facturado parcialmente cobrado'
              ELSE 'Facturado pendiente de cobro'
            END AS situacion_final
            FROM ordenes o LEFT JOIN entregas e ON e.orden_id=o.id
            LEFT JOIN eco_liquidacion_orden lo ON lo.orden_id=o.id
            LEFT JOIN eco_liquidaciones l ON l.id=lo.liquidacion_id
            LEFT JOIN (SELECT liquidacion_id, SUM(importe) importe FROM eco_cobros GROUP BY liquidacion_id) c
                ON c.liquidacion_id=l.id
            ORDER BY o.id
        """).fetchall()
    return jsonify([orden_publica(x) for x in filas])



@app.get("/api/ordenes/<int:orden_id>")
def detalle_orden(orden_id):
    with conexion() as db:
        orden = db.execute("SELECT * FROM ordenes WHERE id=?", (orden_id,)).fetchone()
        if orden is None:
            return jsonify({"error": "Orden no encontrada."}), 404
        historial = db.execute(
            "SELECT id,fecha,accion,detalle,usuario FROM historial_ordenes "
            "WHERE orden_id=? ORDER BY id DESC", (orden_id,)).fetchall()
        recepcion = db.execute("SELECT fecha,firmante,informacion_entregada,"
            "modo_presupuesto,importe_presupuesto,aceptacion_presupuesto,huella_sha256 "
            "FROM recepciones_firmadas WHERE orden_id=?", (orden_id,)).fetchone()
        intervenciones = db.execute("SELECT * FROM intervenciones WHERE orden_id=? ORDER BY id DESC",
                                   (orden_id,)).fetchall()
        adjuntos = db.execute("SELECT * FROM adjuntos WHERE orden_id=? ORDER BY id DESC",
                             (orden_id,)).fetchall()
        entrega = db.execute("SELECT * FROM entregas WHERE orden_id=?", (orden_id,)).fetchone()
    return jsonify({"orden": orden_publica(orden),
                    "historial": [dict(x) for x in historial],
                    "recepcion": dict(recepcion) if recepcion else None,
                    "intervenciones": [dict(x) for x in intervenciones],
                    "adjuntos": [dict(x) for x in adjuntos],
                    "entrega": dict(entrega) if entrega else None,
                    "minutos_totales": sum(x["minutos"] for x in intervenciones)})


@app.put("/api/ordenes/<int:orden_id>")
def actualizar_orden(orden_id):
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        return jsonify({"error": "Datos de orden no válidos."}), 400
    obligatorios = ("descripcion", "referencia", "estado")
    if any(k not in datos for k in obligatorios):
        return jsonify({"error": "Faltan datos de la orden."}), 400
    descripcion = limpio(datos["descripcion"], 500)
    referencia = limpio(datos["referencia"], 70)
    estado = limpio(datos["estado"], 30)
    if not descripcion:
        return jsonify({"error": "La descripción de la avería no puede quedar vacía."}), 400
    if estado not in ESTADOS_ORDEN:
        return jsonify({"error": "Estado de trabajo no válido."}), 400
    ahora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    with conexion() as db:
        db.execute("BEGIN IMMEDIATE")
        anterior = db.execute("SELECT * FROM ordenes WHERE id=?", (orden_id,)).fetchone()
        if anterior is None:
            return jsonify({"error": "Orden no encontrada."}), 404
        cambios = []
        subestado = datos.get("subestado", anterior["subestado"]) if estado == "En proceso" else ""
        if subestado != "" and subestado not in SUBESTADOS_PROCESO:
            return jsonify({"error": "Subestado de trabajo no válido."}), 400
        if anterior["estado"] != estado:
            cambios.append(("Estado", anterior["estado"], estado))
        if anterior["subestado"] != subestado:
            cambios.append(("Subestado técnico", anterior["subestado"], subestado))
        if anterior["descripcion"] != descripcion:
            cambios.append(("Trabajo solicitado", anterior["descripcion"], descripcion))
        if anterior["referencia"] != referencia:
            cambios.append(("Referencia", anterior["referencia"], referencia))
        if cambios:
            db.execute("UPDATE ordenes SET referencia=?, descripcion=?, estado=?, subestado=? WHERE id=?",
                       (referencia, descripcion, estado, subestado, orden_id))
            for campo, antes, despues in cambios:
                detalle = f"{campo}: {antes or '(vacío)'} → {despues or '(vacío)'}"
                db.execute(
                    "INSERT INTO historial_ordenes(orden_id,fecha,accion,detalle,usuario) "
                    "VALUES (?,?,?,?,?)", (orden_id, ahora, campo, detalle, seguridad.usuario_actual()["nombre"]))
        orden = db.execute("SELECT * FROM ordenes WHERE id=?", (orden_id,)).fetchone()
    return jsonify({"orden": orden_publica(orden), "cambios": len(cambios)})


@app.get("/api/buscar")
def buscar():
    termino = normalizar(request.args.get("q", "")[:100])
    if not termino:
        return jsonify([])
    tipo = request.args.get("tipo", "")
    with closing(conexion()) as db:
        db.create_function("normalizar", 1, normalizar, deterministic=True)
        filas = db.execute("""
            WITH campos(cliente_id, valor, prioridad, pista) AS (
                SELECT id,nombre,0,'' FROM clientes
                UNION ALL SELECT id,nif,1,'' FROM clientes
                UNION ALL SELECT id,telefono,2,'' FROM clientes
                UNION ALL SELECT id,id,1,'' FROM clientes
                UNION ALL SELECT id,'CL-' || id,1,'' FROM clientes
                UNION ALL SELECT id,contacto,3,'' FROM clientes
                UNION ALL SELECT id,email,3,'' FROM clientes
                UNION ALL SELECT cliente_id,identificador,2,identificador FROM objetos WHERE tipo='vehiculo'
                UNION ALL SELECT cliente_id,vin,2,identificador FROM objetos WHERE tipo='vehiculo'
                UNION ALL SELECT cliente_id,referencia,4,referencia FROM ordenes
            ), normalizados AS MATERIALIZED (
                SELECT cliente_id,normalizar(valor) AS clave,prioridad,pista FROM campos
            ), ordenados AS (
                SELECT cliente_id,pista,10 * CASE WHEN clave=:q THEN 0
                    WHEN instr(clave,:q)=1 THEN 1 ELSE 2 END + prioridad AS relevancia
                FROM normalizados WHERE instr(clave,:q)>0
            ), mejores AS (
                SELECT *,ROW_NUMBER() OVER (PARTITION BY cliente_id ORDER BY relevancia,pista) AS puesto FROM ordenados
            )
            SELECT c.id,c.nombre,c.tipo,c.telefono,c.nif,m.pista
            FROM mejores m JOIN clientes c ON c.id=m.cliente_id
            WHERE m.puesto=1 AND (:tipo='' OR c.tipo=:tipo)
            ORDER BY m.relevancia,normalizar(c.nombre),c.id LIMIT 15
        """, {"q": termino, "tipo": tipo}).fetchall()
    return jsonify([dict(fila) for fila in filas])


@app.post("/api/clientes")
def alta_cliente():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Datos de cliente no válidos."),400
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
        with closing(conexion()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for existente in clientes_con_nombre(db, nombre):
                if not nif_normalizado or not existente["nif_normalizado"] or existente["nif_normalizado"] == nif_normalizado:
                    return jsonify(error="Ya existe un cliente con ese nombre. Revisa las coincidencias y utiliza su ficha para completar los datos.",
                                   codigo="cliente_duplicado", campo="nombre"),409
            cols = ", ".join(campos)
            vars_ = ", ".join("?" for _ in campos)
            cursor = db.execute(f"INSERT INTO clientes ({cols}) VALUES ({vars_})", tuple(campos.values()))
            fila = db.execute("SELECT * FROM clientes WHERE id=?", (cursor.lastrowid,)).fetchone()
    except sqlite3.IntegrityError:
        return jsonify(error="Ya existe un cliente con ese NIF.", codigo="cliente_duplicado", campo="nif"), 409
    return jsonify(cliente_publico(fila)), 201


def clientes_con_nombre(db, nombre):
    clave = normalizar(nombre)
    if not clave:
        return []
    db.create_function("normalizar", 1, normalizar, deterministic=True)
    return db.execute("SELECT * FROM clientes WHERE normalizar(nombre)=?", (clave,)).fetchall()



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



# V0.8 · Vehículos y módulos vinculados a cada cliente.
CAMPOS_OBJETO = {"identificador": 70, "marca": 70, "modelo": 70,
                 "vin": 30, "kilometros": 20, "clase": 50,
                 "referencia_oem": 90, "serie": 90, "observaciones": 500}


def datos_objeto(datos):
    if not isinstance(datos, dict):
        return {k: "" for k in CAMPOS_OBJETO}
    return {k: limpio(datos.get(k), limite) for k, limite in CAMPOS_OBJETO.items()}


def insertar_objeto(db, cliente_id, tipo, campos):
    if tipo not in TIPOS_ORDEN:
        raise ValueError("Tipo de objeto no válido.")
    if not campos["identificador"] and not campos["vin"] and not campos["serie"]:
        raise ValueError("Indica matrícula, VIN, referencia o número de serie.")
    if tipo == "vehiculo":
        existentes = db.execute(
            "SELECT cliente_id,identificador,vin FROM objetos WHERE tipo='vehiculo'")
        for existente in existentes:
            if campos["vin"] and normalizar(existente["vin"]) == normalizar(campos["vin"]):
                raise ValueError("Ya existe un vehículo con ese VIN. Revisa la ficha antes de registrar otro.")
            if (existente["cliente_id"] == cliente_id and campos["identificador"] and
                    normalizar(existente["identificador"]) == normalizar(campos["identificador"])):
                raise ValueError("Este cliente ya tiene un vehículo con esa matrícula. Selecciónalo.")
    campos = dict(campos)
    campos["cliente_id"] = cliente_id
    campos["tipo"] = tipo
    campos["identificador_norm"] = normalizar(campos["identificador"])
    campos_nombres = ", ".join(campos)
    signos = ", ".join("?" for _ in campos)
    cur = db.execute(f"INSERT INTO objetos({campos_nombres}) VALUES ({signos})",
                     tuple(campos.values()))
    return cur.lastrowid


@app.get("/api/clientes/<int:cliente_id>/objetos")
def objetos_cliente(cliente_id):
    with conexion() as db:
        cliente = db.execute("SELECT id FROM clientes WHERE id=?", (cliente_id,)).fetchone()
        if not cliente:
            return jsonify({"error": "Cliente no encontrado."}), 404
        filas = db.execute("SELECT * FROM objetos WHERE cliente_id=? ORDER BY id DESC",
                           (cliente_id,)).fetchall()
    return jsonify([dict(x) for x in filas])


@app.post("/api/clientes/<int:cliente_id>/objetos")
def crear_objeto_cliente(cliente_id):
    data = request.get_json(silent=True) or {}
    tipo = limpio(data.get("tipo"), 12)
    campos = datos_objeto(data)
    if tipo not in TIPOS_ORDEN:
        return jsonify({"error": "Tipo de objeto no válido."}), 400
    with conexion() as db:
        if not db.execute("SELECT id FROM clientes WHERE id=?", (cliente_id,)).fetchone():
            return jsonify({"error": "Cliente no encontrado."}), 404
        try:
            oid = insertar_objeto(db, cliente_id, tipo, campos)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        fila = db.execute("SELECT * FROM objetos WHERE id=?", (oid,)).fetchone()
    return jsonify(dict(fila)), 201


@app.get("/api/objetos/<int:objeto_id>")
def detalle_objeto(objeto_id):
    with conexion() as db:
        item = db.execute("SELECT * FROM objetos WHERE id=?", (objeto_id,)).fetchone()
        if not item:
            return jsonify({"error": "Vehículo o módulo no encontrado."}), 404
        ordenes = db.execute(
            "SELECT * FROM ordenes WHERE objeto_id=? ORDER BY id DESC",
            (objeto_id,)).fetchall()
    return jsonify({"objeto": dict(item), "ordenes": [orden_publica(x) for x in ordenes]})


@app.post("/api/ordenes")
def alta_orden():
    data = request.get_json(silent=True) or {}
    if not isinstance(data,dict):
        return jsonify(error="Datos de recepción no válidos."),400
    cita_id=data.get("cita_id")
    if cita_id is not None and (type(cita_id) is not int or not 0<cita_id<2**63 or
                                type(data.get("cita_revision")) is not int):
        return jsonify(error="Vuelve a abrir la cita antes de recibirla."),400
    try:
        cliente_id = int(data.get("cliente_id"))
    except (ValueError, TypeError):
        return jsonify({"error": "Selecciona un cliente."}), 400
    tipo = limpio(data.get("tipo"), 12)
    descripcion = limpio(data.get("descripcion"), 500)
    referencia = limpio(data.get("referencia"), 70)
    if tipo not in TIPOS_ORDEN or not descripcion:
        return jsonify({"error": "Indica el tipo y la descripción de la avería."}), 400
    objeto_id = data.get("objeto_id")
    nuevo = data.get("objeto_nuevo")
    if objeto_id and nuevo:
        return jsonify({"error": "Elige un objeto existente o crea uno nuevo, no ambos."}), 400
    if objeto_id:
        try:
            objeto_id = int(objeto_id)
        except (ValueError, TypeError):
            return jsonify({"error": "Vehículo o módulo no válido."}), 400
    with conexion() as db:
        db.execute("BEGIN IMMEDIATE")
        if cita_id is not None:
            cita=db.execute("SELECT * FROM citas WHERE id=?",(cita_id,)).fetchone()
            if not cita:
                return jsonify(error="Cita no encontrada."),404
            if cita["orden_id"]:
                previa=db.execute("SELECT * FROM ordenes WHERE id=?",(cita["orden_id"],)).fetchone()
                return jsonify(orden_publica(previa))
            if cita["revision"]!=data["cita_revision"] or cita["estado"] not in ESTADOS_CITA_ACTIVA:
                return jsonify(error="La cita ha cambiado o ya no está activa. Vuelve a abrirla desde Agenda."),409
        cliente = db.execute("SELECT * FROM clientes WHERE id=?", (cliente_id,)).fetchone()
        if not cliente:
            return jsonify({"error": "Cliente no encontrado."}), 404
        if cita_id is None and data.get("comprobar_duplicado") is True and data.get("confirmar_duplicado") is not True:
            similar = db.execute("""SELECT numero,referencia,objeto_id,descripcion FROM ordenes
                                    WHERE cliente_id=? AND tipo=? AND estado IN ('Recibido','En proceso')
                                    ORDER BY id DESC""",(cliente_id,tipo))
            candidato = next((fila for fila in similar if
                              (not objeto_id or fila["objeto_id"]==objeto_id) and
                              (not referencia or normalizar(fila["referencia"])==normalizar(referencia)) and
                              normalizar(fila["descripcion"])==normalizar(descripcion)),None)
            if candidato:
                return jsonify(error=f"Ya existe una orden abierta similar ({candidato['numero']}).",
                               codigo="orden_posiblemente_duplicada"),409
        if objeto_id:
            item = db.execute(
                "SELECT * FROM objetos WHERE id=? AND cliente_id=? AND tipo=?",
                (objeto_id, cliente_id, tipo)).fetchone()
            if not item:
                return jsonify({"error": "El vehículo o módulo no pertenece a este cliente."}), 400
            # La referencia de una orden vinculada se toma del elemento,
            # evitando que un texto manual anterior guarde otra matrícula.
            referencia = item["identificador"] or item["vin"] or item["serie"]
        elif nuevo:
            if not isinstance(nuevo, dict):
                return jsonify(error="Vehículo o módulo no válido."),400
            campos = datos_objeto(nuevo)
            try:
                item=equipo_recepcion(db,cliente_id,tipo,campos) if cita_id is not None else None
                objeto_id = item["id"] if item else insertar_objeto(db, cliente_id, tipo, campos)
            except ValueError as e:
                return jsonify({"error": str(e)}), 400
            fuente=item or campos
            referencia = fuente["identificador"] or fuente["vin"] or fuente["serie"]
        elif cita_id is not None and referencia:
            try:
                item=equipo_recepcion(db,cliente_id,tipo,{"identificador":referencia})
            except ValueError as e:
                return jsonify(error=str(e)),400
            if item:
                objeto_id=item["id"]
                referencia=item["identificador"] or item["vin"] or item["serie"]
        orden = insertar_orden(db,cliente,tipo,referencia,descripcion,objeto_id)
        if cita_id is not None:
            vincular_recepcion(db,cita_id,orden)
    return jsonify(orden_publica(orden)), 201


def insertar_orden(db, cliente, tipo, referencia, descripcion, objeto_id):
    ahora = datetime.now()
    prefijo = f"OT-{ahora.year}-"
    num = db.execute("SELECT COALESCE(MAX(CAST(SUBSTR(numero,9) AS INTEGER)),0)+1 FROM ordenes WHERE numero LIKE ?",
                     (prefijo+"%",)).fetchone()[0]
    cur = db.execute("""INSERT INTO ordenes
        (numero,cliente_id,cliente_nombre,cliente_nif,tipo,referencia,descripcion,estado,fecha,objeto_id)
        VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (prefijo+f"{num:04d}",cliente["id"],cliente["nombre"],cliente["nif"],tipo,referencia,
         descripcion,"Recibido",ahora.strftime("%d/%m/%Y %H:%M"),objeto_id))
    db.execute("INSERT INTO historial_ordenes(orden_id,fecha,accion,detalle) VALUES(?,?,?,?)",
               (cur.lastrowid,ahora.strftime("%d/%m/%Y %H:%M:%S"),"Creación","Orden recibida"))
    return db.execute("SELECT * FROM ordenes WHERE id=?",(cur.lastrowid,)).fetchone()


def equipo_recepcion(db,cliente_id,tipo,campos):
    criterio=("vin" if tipo=="vehiculo" else "serie")
    identificacion=normalizar(campos.get(criterio))
    referencia=normalizar(campos.get("identificador"))
    equipos=db.execute("SELECT * FROM objetos WHERE cliente_id=? AND tipo=?",(cliente_id,tipo))
    coincidencias=[o for o in equipos if (
        identificacion==normalizar(o[criterio]) if identificacion else referencia and
        any(referencia==normalizar(o[k]) for k in ("identificador","vin","serie"))
    )]
    if len(coincidencias)>1:
        raise ValueError("Hay varios elementos con esa referencia. Selecciona el vehículo o módulo existente.")
    return coincidencias[0] if coincidencias else None


def vincular_recepcion(db,cita_id,orden):
    db.execute("""UPDATE citas SET cliente_id=?,objeto_id=?,orden_id=?,estado='Recepcionada',
                                  revision=revision+1 WHERE id=?""",
               (orden["cliente_id"],orden["objeto_id"],orden["id"],cita_id))



# V0.12: prototipo de recogida de firma, aceptación y diario técnico.
# Estos registros NO constituyen por sí mismos firma electrónica certificada
# ni resguardo de depósito legalmente homologado.
TEXTO_LEGAL_VERSION = "PROTOTIPO-2026-12-03"
TIPOS_PRESUPUESTO = {"pendiente", "cerrado"}


@app.post("/api/ordenes/<int:orden_id>/recepcion")
def firmar_recepcion_demo(orden_id):
    datos = request.get_json(silent=True) or {}
    firmante = limpio(datos.get("firmante"), 120)
    firma = str(datos.get("firma") or "")
    modo = limpio(datos.get("modo_presupuesto"), 12)
    importe = limpio(datos.get("importe_presupuesto"), 30).replace(",", ".")
    aceptado = datos.get("aceptacion_presupuesto") is True
    informado = datos.get("informacion_entregada") is True
    if not firmante or not informado or not firma.startswith("data:image/png;base64,"):
        return jsonify({"error": "Indica firmante, confirma recepción de información y dibuja la firma."}), 400
    if modo not in TIPOS_PRESUPUESTO:
        return jsonify({"error": "Indica si el presupuesto está pendiente o es de precio cerrado."}), 400
    if modo == "cerrado":
        try:
            importe_decimal = Decimal(importe)
            if not importe_decimal.is_finite() or importe_decimal <= 0 or importe_decimal.as_tuple().exponent < -2:
                raise ValueError()
        except (ValueError, InvalidOperation):
            return jsonify({"error": "Introduce un importe válido con hasta dos decimales."}), 400
        if not aceptado:
            return jsonify({"error": "El presupuesto cerrado necesita una aceptación expresa separada."}), 400
    else:
        if aceptado or importe:
            return jsonify({"error": "Sin presupuesto cerrado no debe registrarse aceptación de un precio."}), 400
    try:
        bruto = base64.b64decode(firma.split(",", 1)[1], validate=True)
    except (ValueError, base64.binascii.Error):
        return jsonify({"error": "Firma PNG no válida."}), 400
    if not (80 <= len(bruto) <= 200000 and bruto[:8] == b"\x89PNG\r\n\x1a\n"):
        return jsonify({"error": "La firma debe ser una imagen PNG válida y pequeña."}), 400
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with conexion() as db:
        db.execute("BEGIN IMMEDIATE")
        orden = db.execute("SELECT * FROM ordenes WHERE id=?", (orden_id,)).fetchone()
        if orden is None:
            return jsonify({"error": "Orden no encontrada."}), 404
        if db.execute("SELECT 1 FROM recepciones_firmadas WHERE orden_id=?", (orden_id,)).fetchone():
            return jsonify({"error": "Esta recepción ya está firmada. No se puede sobrescribir."}), 409
        objeto = db.execute("SELECT * FROM objetos WHERE id=?", (orden["objeto_id"],)).fetchone() if orden["objeto_id"] else None
        cliente = db.execute("SELECT * FROM clientes WHERE id=?", (orden["cliente_id"],)).fetchone()
        instantanea = {
            "numero": orden["numero"], "fecha": orden["fecha"],
            "cliente": dict(cliente) if cliente else {"nombre": orden["cliente_nombre"]},
            "tipo": orden["tipo"], "referencia": orden["referencia"],
            "descripcion": orden["descripcion"],
            "objeto": dict(objeto) if objeto else None,
            "firmante": firmante, "firmado_en": ahora,
            "modo_presupuesto": modo, "importe_presupuesto": importe if modo == "cerrado" else "",
            "aceptacion_presupuesto": aceptado, "informacion_entregada": informado,
            "texto_version": TEXTO_LEGAL_VERSION,
        }
        canon = json.dumps(instantanea, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        huella = sha256((canon + firma).encode("utf-8")).hexdigest()
        db.execute("""INSERT INTO recepciones_firmadas(
            orden_id, fecha, firmante, informacion_entregada, modo_presupuesto,
            importe_presupuesto, aceptacion_presupuesto, texto_version,
            instantanea_json, firma_png_base64, huella_sha256
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (orden_id, ahora, firmante, 1, modo, importe if modo == "cerrado" else "",
             int(aceptado), TEXTO_LEGAL_VERSION, canon, firma, huella))
        db.execute("INSERT INTO historial_ordenes(orden_id,fecha,accion,detalle) VALUES(?,?,?,?)",
                   (orden_id, ahora, "Recepción firmada (demo)",
                    "Presupuesto cerrado aceptado" if modo == "cerrado" else "Presupuesto pendiente; sin autorización de reparación"))
    return jsonify({"firmado": True, "fecha": ahora, "huella_sha256": huella}), 201


@app.get("/api/ordenes/<int:orden_id>/resguardo")
def resguardo_demo(orden_id):
    with conexion() as db:
        f = db.execute("SELECT instantanea_json,firma_png_base64,huella_sha256 "
                       "FROM recepciones_firmadas WHERE orden_id=?", (orden_id,)).fetchone()
    if not f:
        return jsonify({"error": "La orden todavía no tiene una recepción firmada."}), 404
    datos = json.loads(f["instantanea_json"])
    html = """<!doctype html><html lang="es"><meta charset="utf-8">
    <title>Resguardo de demostración</title>
    <style>body{font:15px Arial;max-width:760px;margin:40px auto;line-height:1.55}
    h1{color:#344900}section{border-bottom:1px solid #ccc;padding:12px 0}
    img{max-width:320px;max-height:140px;border:1px solid #ddd}
    .aviso{color:#a22;border:2px solid #a22;padding:12px}
    @media print{.noprint{display:none}}</style>
    <p class="aviso"><b>PROTOTIPO — NO VÁLIDO COMO RESGUARDO OFICIAL</b><br>
    Faltan condiciones y datos obligatorios del taller pendientes de validación.</p>
    <h1>ElectroGrau · Recepción de prueba</h1>
    <section><b>Orden:</b> {{ d.numero }}<br><b>Entrada:</b> {{ d.fecha }}<br>
    <b>Cliente:</b> {{ d.cliente.nombre }}<br>
    <b>Elemento:</b> {{ d.referencia }}<br>
    <b>Avería declarada:</b> {{ d.descripcion }}</section>
    <section><b>Presupuesto:</b> {% if d.modo_presupuesto == 'cerrado' %}
    Precio cerrado de {{ d.importe_presupuesto }} € (IVA incluido, según demo),
    aceptación registrada: {{ 'Sí' if d.aceptacion_presupuesto else 'No' }}
    {% else %}Pendiente de elaborar. La recepción no autoriza la reparación.{% endif %}</section>
    <section><b>Firmante:</b> {{ d.firmante }} · {{ d.firmado_en }}<br>
    <img alt="Firma manuscrita de demostración" src="{{ firma }}"><br>
    <small>Huella técnica SHA-256: {{ huella }}</small></section>
    <p>Texto informativo legal provisional, sin validez de documentación definitiva.</p>
    <button class="noprint" id="imprimir-resguardo" type="button">Imprimir / Guardar como PDF</button>
    <script defer src="{{ url_for('static', filename='js/resguardo.js') }}"></script>
    </html>"""
    return render_template_string(html, d=datos, firma=f["firma_png_base64"], huella=f["huella_sha256"])


@app.post("/api/ordenes/<int:orden_id>/intervenciones")
def crear_intervencion(orden_id):
    datos = request.get_json(silent=True) or {}
    concepto = limpio(datos.get("concepto"), 140)
    detalle = limpio(datos.get("detalle"), 2500)
    categoria = limpio(datos.get("categoria"), 80)
    try:
        minutos = int(datos.get("minutos", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "Indica minutos enteros."}), 400
    if not concepto or minutos < 0 or minutos > 1440:
        return jsonify({"error": "Indica operación y tiempo entre 0 y 1440 minutos."}), 400
    with conexion() as db:
        if not db.execute("SELECT id FROM ordenes WHERE id=?", (orden_id,)).fetchone():
            return jsonify({"error": "Orden no encontrada."}), 404
        cur = db.execute("INSERT INTO intervenciones(orden_id,fecha,concepto,detalle,minutos,categoria) "
                         "VALUES (?,?,?,?,?,?)",
                         (orden_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                          concepto, detalle, minutos, categoria))
        fila = db.execute("SELECT * FROM intervenciones WHERE id=?", (cur.lastrowid,)).fetchone()
    return jsonify(dict(fila)), 201


@app.get("/api/intervenciones/buscar")
def buscar_experiencia():
    terminos = [normalizar(p) for p in request.args.get("q", "")[:90].split()]
    terminos = [p for p in terminos if p]
    if not terminos:
        return jsonify([])
    with conexion() as db:
        filas = db.execute("""SELECT i.*, o.numero, o.referencia, o.tipo, o.cliente_nombre
                           FROM intervenciones i JOIN ordenes o ON o.id=i.orden_id
                           ORDER BY i.id DESC LIMIT 2000""").fetchall()
    filtradas = [dict(x) for x in filas if all(p in normalizar(
        " ".join(str(x[k] or "") for k in (
            "concepto", "detalle", "categoria", "referencia", "tipo", "cliente_nombre")))
        for p in terminos)]
    return jsonify(filtradas[:40])


FIRMAS_ADJUNTO = {
    ".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff",
    ".gif": b"GIF8", ".pdf": b"%PDF-", ".rtf": b"{\\rtf",
}
DOCUMENTOS_ADJUNTO = {
    ".docx": "word/document.xml", ".xlsx": "xl/workbook.xml", ".pptx": "ppt/presentation.xml",
    ".odt": "application/vnd.oasis.opendocument.text", ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".odp": "application/vnd.oasis.opendocument.presentation",
}
MAX_ADJUNTO = 8 * 1024**2


def formato_adjunto_valido(extension, contenido):
    if extension in FIRMAS_ADJUNTO:
        return contenido.startswith(FIRMAS_ADJUNTO[extension])
    if extension == ".webp":
        return contenido.startswith(b"RIFF") and contenido[8:12] == b"WEBP"
    if extension in {".heic", ".heif", ".avif"}:
        marcas = {".heic": {b"heic", b"heix", b"hevc", b"hevx"},
                  ".heif": {b"mif1", b"msf1", b"heic", b"heix"}, ".avif": {b"avif", b"avis"}}
        fin = int.from_bytes(contenido[:4], "big")
        if contenido[4:8] != b"ftyp" or not 16 <= fin <= min(1024, len(contenido)):
            return False
        marcas_archivo = {contenido[8:12], *(contenido[i:i+4] for i in range(16, fin, 4))}
        return bool(marcas[extension] & marcas_archivo)
    if extension in {".txt", ".csv"}:
        return b"\x00" not in contenido or contenido.startswith((b"\xff\xfe", b"\xfe\xff"))
    if extension in DOCUMENTOS_ADJUNTO:
        try:
            with ZipFile(BytesIO(contenido)) as paquete:
                requisito = DOCUMENTOS_ADJUNTO[extension]
                if extension.startswith(".od"):
                    tipo = paquete.getinfo("mimetype")
                    return tipo.file_size == len(requisito) and paquete.read(tipo) == requisito.encode("ascii")
                return "[Content_Types].xml" in paquete.namelist() and requisito in paquete.namelist()
        except (BadZipFile, KeyError, RuntimeError, NotImplementedError):
            return False
    return False


@app.post("/api/ordenes/<int:orden_id>/adjuntos")
def subir_adjunto(orden_id):
    request.max_content_length = MAX_ADJUNTO + 64 * 1024
    try:
        f = request.files.get("archivo")
    except RequestEntityTooLarge:
        return jsonify(error="El archivo supera el límite de 8 MiB."), 413
    if not f or not f.filename:
        return jsonify({"error": "Selecciona un archivo."}), 400
    ruta_nombre = Path(f.filename.replace("\\", "/"))
    sufijo = ruta_nombre.suffix
    nombre = ruta_nombre.stem[:max(0, 120 - len(sufijo))] + sufijo
    extension = sufijo.lower()
    descripcion = request.form.get("descripcion", "").strip()
    if len(descripcion) > 1000:
        return jsonify(error="La descripción admite hasta 1000 caracteres."), 400
    contenido = f.read(MAX_ADJUNTO + 1)
    if len(contenido) > MAX_ADJUNTO:
        return jsonify(error="El archivo supera el límite de 8 MiB."), 413
    if not contenido or not formato_adjunto_valido(extension, contenido):
        return jsonify(error="El archivo está vacío o su formato no es compatible."), 400
    destino = None
    try:
        with conexion() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT id FROM ordenes WHERE id=?", (orden_id,)).fetchone():
                return jsonify({"error": "Orden no encontrada."}), 404
            ruta = Path(app.config["DATABASE"]).parent / "adjuntos_demo"
            ruta.mkdir(parents=True, exist_ok=True)
            archivo = uuid4().hex + extension
            destino = ruta / archivo
            destino.write_bytes(contenido)
            cur = db.execute(
                "INSERT INTO adjuntos(orden_id,fecha,nombre,archivo,tamano,descripcion) VALUES(?,?,?,?,?,?)",
                (orden_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), nombre, archivo, len(contenido), descripcion),
            )
            item = db.execute("SELECT * FROM adjuntos WHERE id=?", (cur.lastrowid,)).fetchone()
    except Exception:
        if destino is not None:
            destino.unlink(missing_ok=True)
        raise
    return jsonify(dict(item)), 201


@app.get("/api/ordenes/<int:orden_id>/adjuntos/<int:adjunto_id>")
def descargar_adjunto(orden_id, adjunto_id):
    with conexion() as db:
        fila = db.execute("SELECT * FROM adjuntos WHERE orden_id=? AND id=?",
                          (orden_id, adjunto_id)).fetchone()
    if not fila:
        abort(404)
    ruta = Path(app.config["DATABASE"]).parent / "adjuntos_demo"
    respuesta = send_from_directory(ruta, fila["archivo"], as_attachment=True, download_name=fila["nombre"])
    respuesta.headers["X-Content-Type-Options"] = "nosniff"
    return respuesta


@app.post("/api/ordenes/<int:orden_id>/entrega")
def registrar_entrega(orden_id):
    datos = request.get_json(silent=True) or {}
    receptor = limpio(datos.get("receptor"), 120)
    notas = limpio(datos.get("observaciones"), 700)
    if not receptor:
        return jsonify({"error": "Indica quién recoge el vehículo o módulo."}), 400
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with conexion() as db:
        db.execute("BEGIN IMMEDIATE")
        orden = db.execute("SELECT estado FROM ordenes WHERE id=?", (orden_id,)).fetchone()
        if not orden:
            return jsonify({"error": "Orden no encontrada."}), 404
        if orden["estado"] not in ("Finalizado", "Archivado"):
            return jsonify({"error": "Finaliza antes el trabajo técnico para registrar su entrega."}), 400
        if db.execute("SELECT 1 FROM entregas WHERE orden_id=?", (orden_id,)).fetchone():
            return jsonify({"error": "Esta entrega ya está registrada."}), 409
        db.execute("INSERT INTO entregas VALUES (?,?,?,?)", (orden_id, ahora, receptor, notas))
        db.execute("INSERT INTO historial_ordenes(orden_id,fecha,accion,detalle) VALUES(?,?,?,?)",
                   (orden_id, ahora, "Entrega registrada", "Recoge: " + receptor))
    return jsonify({"entregado": True, "fecha": ahora, "receptor": receptor}), 201


@app.get("/api/agenda")
def listar_citas():
    fecha = request.args.get("fecha")
    try:
        if fecha is not None:
            inicio = fin = date.fromisoformat(fecha)
        else:
            inicio = date.fromisoformat(request.args.get("desde", ""))
            fin = date.fromisoformat(request.args.get("hasta", ""))
    except ValueError:
        return jsonify({"error": "Fecha no válida."}), 400
    if not 0 <= (fin - inicio).days <= 41:
        return jsonify(error="Selecciona un intervalo de hasta 42 días."), 400
    with closing(conexion()) as db:
        filas = db.execute("""SELECT c.*, (SELECT numero FROM ordenes WHERE id=c.orden_id) AS orden_numero
                              FROM citas c WHERE fecha BETWEEN ? AND ?
                              ORDER BY fecha, CAST(hora AS INTEGER),
                              CAST(substr(hora,instr(hora,':')+1) AS INTEGER), id""",
                           (inicio.isoformat(), fin.isoformat())).fetchall()
        citas = [{k:x[k] for k in x.keys() if k!="orden_numero" or x[k]} for x in filas]
        respuesta = jsonify(citas=citas, turnos=leer_turnos_agenda(db)) if request.args.get("turnos") == "1" else jsonify(citas)
    respuesta.headers["Cache-Control"] = "no-store"
    return respuesta


ESTADOS_CITA = {"Programada", "Confirmada", "Completada", "Cancelada", "Recepcionada"}
ESTADOS_CITA_ACTIVA = {"Programada", "Confirmada"}
_CAMPOS_CITA = ("fecha", "hora", "nombre", "concepto", "vehiculo", "observaciones", "estado",
                "cliente_id","objeto_id","orden_id")


def vinculos_cita(db, datos):
    ids = []
    for campo in _CAMPOS_CITA[-3:]:
        identificador = datos.get(campo)
        if identificador in ("",None):
            ids.append(None)
        elif type(identificador) is int and 0<identificador<2**63:
            ids.append(identificador)
        else:
            raise ValueError("Identificador de cita no válido.")
    cliente,objeto,orden = ids
    for tabla,id_ in (("clientes",cliente),("objetos",objeto),("ordenes",orden)):
        if id_ is None:
            continue
        fila=db.execute(f"SELECT * FROM {tabla} WHERE id=?",(id_,)).fetchone()
        if fila is None or tabla!="clientes" and fila["cliente_id"]!=cliente:
            raise ValueError("El cliente, el vehículo o módulo y la orden deben corresponder entre sí.")
        if tabla=="ordenes" and objeto is not None and fila["objeto_id"]!=objeto:
            raise ValueError("La orden no corresponde al vehículo o módulo seleccionado.")
    return tuple(ids)


@app.get("/api/agenda/vinculos")
def vinculos_agenda():
    cliente = request.args.get("cliente_id",type=int)
    with conexion() as db:
        if cliente is None:
            return jsonify(clientes=[dict(x) for x in db.execute("SELECT id,nombre FROM clientes ORDER BY nombre,id")])
        return jsonify(objetos=[dict(x) for x in db.execute(
            "SELECT id,tipo,marca,modelo,identificador,serie FROM objetos WHERE cliente_id=? ORDER BY id",(cliente,))],
            ordenes=[dict(x) for x in db.execute(
            "SELECT id,numero,objeto_id FROM ordenes WHERE cliente_id=? ORDER BY id DESC",(cliente,))])


@app.post("/api/agenda/<int:cita_id>/orden")
def convertir_cita(cita_id):
    datos=request.get_json(silent=True) or {}
    with conexion() as db:
        db.execute("BEGIN IMMEDIATE")
        cita=db.execute("SELECT * FROM citas WHERE id=?",(cita_id,)).fetchone()
        if not cita:
            return jsonify(error="Cita no encontrada."),404
        if cita["orden_id"]:
            existente=db.execute("SELECT * FROM ordenes WHERE id=?",(cita["orden_id"],)).fetchone()
            return jsonify(orden_publica(existente))
        if not isinstance(datos,dict) or type(datos.get("revision")) is not int or datos["revision"]!=cita["revision"]:
            return jsonify(error="Vuelve a abrir la cita actual antes de convertirla."),409
        if cita["estado"] not in ESTADOS_CITA_ACTIVA or not cita["cliente_id"] or not cita["objeto_id"]:
            return jsonify(error="La cita debe estar activa y tener un cliente y un vehículo o módulo vinculados."),400
        cliente=db.execute("SELECT * FROM clientes WHERE id=?",(cita["cliente_id"],)).fetchone()
        objeto=db.execute("SELECT * FROM objetos WHERE id=? AND cliente_id=?",
                          (cita["objeto_id"],cliente["id"])).fetchone()
        orden=insertar_orden(db,cliente,objeto["tipo"],objeto["identificador"] or objeto["vin"] or objeto["serie"],
                             cita["concepto"],objeto["id"])
        vincular_recepcion(db,cita_id,orden)
        return jsonify(orden_publica(orden)),201


@app.get("/api/agenda/<int:cita_id>/recepcion")
def datos_recepcion_cita(cita_id):
    with conexion() as db:
        fila=db.execute("SELECT * FROM citas WHERE id=?",(cita_id,)).fetchone()
        if not fila:
            return jsonify(error="Cita no encontrada."),404
        if fila["orden_id"]:
            return jsonify(cita=dict(fila),cliente=None)
        if fila["estado"] not in ESTADOS_CITA_ACTIVA:
            return jsonify(error="La cita ya no está activa."),409
        cliente=None
        if fila["cliente_id"]:
            cliente=db.execute("SELECT * FROM clientes WHERE id=?",(fila["cliente_id"],)).fetchone()
        else:
            coincidencias=clientes_con_nombre(db, fila["nombre"])
            if len(coincidencias)==1:
                cliente=coincidencias[0]
    return jsonify(cita=dict(fila),cliente=cliente_publico(cliente) if cliente else None)


def validar_cita(datos):
    fecha = str(datos.get("fecha") or "").strip()
    hora = str(datos.get("hora") or "").strip()
    nombre = limpio(datos.get("nombre"), 120)
    concepto = limpio(datos.get("concepto"), 180)
    try:
        fecha = date.fromisoformat(fecha).isoformat()
        hora = datetime.strptime(hora, "%H:%M").strftime("%H:%M")
    except ValueError as exc:
        raise ValueError("Introduce fecha y hora válidas.") from exc
    if not nombre or not concepto:
        raise ValueError("Indica el nombre y el trabajo previsto.")
    estado = datos.get("estado", "Programada")
    if not isinstance(estado, str) or estado not in ESTADOS_CITA:
        raise ValueError("Estado de cita no válido.")
    return (fecha, hora, nombre, concepto, limpio(datos.get("vehiculo"), 180),
            limpio(datos.get("observaciones"), 2000), estado)


@app.post("/api/agenda")
@app.put("/api/agenda/<int:cita_id>")
def guardar_cita(cita_id=None):
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        return jsonify(error="Datos de cita no válidos."), 400
    revision = datos.get("revision")
    if cita_id is not None and "revision" not in datos:
        return jsonify(error="Recarga la Agenda antes de guardar una cita existente."), 428
    if "revision" in datos and (type(revision) is not int or revision < 0):
        return jsonify(error="Revisión de cita no válida."), 400
    clave = request.headers.get("Idempotency-Key") if cita_id is None else None
    if clave is not None and (not clave or len(clave) > 80):
        return jsonify(error="Identificador de guardado no válido."), 400
    try:
        with conexion() as db:
            db.execute("BEGIN IMMEDIATE")
            actual = db.execute("SELECT * FROM citas WHERE id=?", (cita_id,)).fetchone()
            if cita_id is not None and actual is None:
                return jsonify(error="La cita ya no está disponible.", codigo="cita_cambiada"), 404
            propuesta=(dict(actual) if actual else {}) | datos
            if propuesta.get("estado")=="Recepcionada" and (not actual or actual["estado"]!="Recepcionada"):
                return jsonify(error="El estado Recepcionada se establece al confirmar la recepción."),400
            if actual and actual["orden_id"] and any(propuesta[k]!=actual[k] for k in _CAMPOS_CITA[-3:]):
                return jsonify(error="Los vínculos de una cita con orden existente se conservan."),409
            valores = validar_cita(propuesta) + vinculos_cita(db,propuesta)
            if clave is not None:
                huella = sha256(json.dumps(valores if any(valores[-3:]) else valores[:-3]).encode()).hexdigest()
                intento = db.execute("SELECT * FROM citas_creaciones WHERE clave=?", (clave,)).fetchone()
                if intento:
                    anterior = db.execute("SELECT * FROM citas WHERE id=?", (intento["cita_id"],)).fetchone()
                    if intento["huella"] == huella and anterior:
                        return jsonify(dict(anterior)), 200
                    return jsonify(error="Este intento de guardado ya se utilizó.", codigo="cita_cambiada"), 409
            if actual and tuple(actual[campo] for campo in _CAMPOS_CITA) == valores:
                return jsonify(dict(actual)), 200
            if actual and revision is not None and revision != actual["revision"]:
                return jsonify(error="Otro dispositivo ha cambiado esta cita. Revisa la versión actual antes de volver a editar.",
                               codigo="cita_cambiada"), 409
            fecha, hora = valores[:2]
            estado = valores[6]
            cambia_horario = not actual or (fecha, hora) != (actual["fecha"], actual["hora"]) or actual["estado"] not in ESTADOS_CITA_ACTIVA
            if estado in ESTADOS_CITA_ACTIVA and cambia_horario and datos.get("confirmar_horario") is not True:
                ocupada = db.execute("""SELECT 1 FROM citas WHERE fecha=? AND (id IS NOT ?)
                    AND estado IN ('Programada','Confirmada')
                    AND printf('%02d:%02d', CAST(hora AS INTEGER), CAST(substr(hora,instr(hora,':')+1) AS INTEGER))=?
                    LIMIT 1""", (fecha, cita_id, hora)).fetchone()
                if ocupada:
                    return jsonify(error=f"Ya hay otra cita programada a las {hora}.", codigo="horario_ocupado"), 409
            if actual:
                db.execute("""UPDATE citas SET fecha=?,hora=?,nombre=?,concepto=?,vehiculo=?,observaciones=?,estado=?,
                              cliente_id=?,objeto_id=?,orden_id=?,
                              revision=revision+1 WHERE id=?""", (*valores, cita_id))
            else:
                cita_id = db.execute("""INSERT INTO citas(fecha,hora,nombre,concepto,vehiculo,observaciones,estado,
                                        cliente_id,objeto_id,orden_id) VALUES (?,?,?,?,?,?,?,?,?,?)""", valores).lastrowid
                if clave is not None:
                    db.execute("INSERT INTO citas_creaciones VALUES (?,?,?)", (clave,huella,cita_id))
            fila = db.execute("SELECT * FROM citas WHERE id=?", (cita_id,)).fetchone()
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(dict(fila)), 201 if request.method == "POST" else 200


@app.delete("/api/agenda/<int:cita_id>")
def eliminar_cita(cita_id):
    revision = request.args.get("revision")
    if revision is None:
        return jsonify(error="Recarga la Agenda antes de eliminar una cita."), 428
    if not revision.isascii() or not revision.isdecimal() or len(revision)>18:
        return jsonify(error="Revisión de cita no válida."), 400
    with conexion() as db:
        db.execute("BEGIN IMMEDIATE")
        actual = db.execute("SELECT revision FROM citas WHERE id=?", (cita_id,)).fetchone()
        if actual is None:
            return jsonify(error="La cita ya no está disponible.", codigo="cita_cambiada"), 404
        if revision is not None and int(revision) != actual["revision"]:
            return jsonify(error="Otro dispositivo ha cambiado esta cita. Revisa la versión actual antes de eliminarla.",
                           codigo="cita_cambiada"), 409
        db.execute("DELETE FROM citas WHERE id=?", (cita_id,))
    return jsonify(id=cita_id)


@app.get("/api/laboratorio/expedientes")
def lab_listar():
    with conexion() as db:
        return jsonify(lab.buscar(db, request.args.get("q", "")[:300]))


@app.post("/api/laboratorio/expedientes")
def lab_crear():
    try:
        with conexion() as db:
            return jsonify(lab.guardar(db, request.get_json(silent=True))), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.put("/api/laboratorio/expedientes/<int:expediente_id>")
def lab_editar(expediente_id):
    try:
        with conexion() as db:
            return jsonify(lab.guardar(db, request.get_json(silent=True), expediente_id))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404


adjuntos_lab = Blueprint("adjuntos_lab", __name__, url_prefix="/api/laboratorio")


def raiz_lab():
    return Path(app.config["LAB_ARCHIVOS"] or Path(app.config["DATABASE"]).parent / "laboratorio_archivos").resolve()


@contextmanager
def escritura_lab():
    db = conexion()
    escritos = []
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db, escritos
    except BaseException:
        for ruta in escritos:
            ruta.unlink(missing_ok=True)
        raise
    finally:
        db.close()


def subida_lab(limite):
    request.max_content_length = limite + 64 * 1024
    archivo = request.files.get("archivo")
    if not archivo:
        raise ValueError("Selecciona un archivo.")
    contenido = archivo.stream.read(limite + 1)
    if len(contenido) > limite:
        raise RequestEntityTooLarge()
    return archivo.filename, contenido


@adjuntos_lab.get("/configuracion")
def lab_configuracion():
    return jsonify(categorias=lab_archivos.CATEGORIAS, max_archivo=app.config["LAB_MAX_ARCHIVO"],
                   max_zip=app.config["LAB_MAX_ZIP"])


@adjuntos_lab.route("/expedientes/<int:expediente_id>/archivos", methods=["GET", "POST"])
def lab_adjuntos(expediente_id):
    if request.method == "GET":
        with conexion() as db:
            lab.obtener(db, expediente_id)
            return jsonify(lab_archivos.listar(db, expediente_id))
    nombre, contenido = subida_lab(app.config["LAB_MAX_ARCHIVO"])
    archivo = lab_archivos.preparar(nombre, contenido, request.form)
    with escritura_lab() as (db, escritos):
        expediente = lab.obtener(db, expediente_id)
        archivo_id = lab_archivos.insertar(db, raiz_lab(), expediente, archivo, escritos)
    return jsonify(id=archivo_id)


@adjuntos_lab.put("/expedientes/<int:expediente_id>/archivos/<int:archivo_id>")
def lab_editar_adjunto(expediente_id, archivo_id):
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        raise ValueError("Metadatos no válidos.")
    with escritura_lab() as (db, _):
        fila = lab_archivos.obtener(db, expediente_id, archivo_id)
        campos = lab_archivos.metadatos(dict(fila) | datos, bool(fila["miniatura"]), fila["nombre"])
        db.execute("UPDATE lab_archivos SET titulo=?,categoria=?,descripcion=? WHERE id=?",
                   (*campos.values(), archivo_id))
    return jsonify(id=archivo_id)


@adjuntos_lab.delete("/expedientes/<int:expediente_id>")
@adjuntos_lab.delete("/expedientes/<int:expediente_id>/archivos/<int:archivo_id>")
def lab_eliminar(expediente_id, archivo_id=None):
    base = Path(app.config["DATABASE"]).resolve()
    respaldo = base.parent / "backups_laboratorio"
    db = conexion()
    try:
        nombre = lab_archivos.borrar(db, base, raiz_lab(), respaldo, expediente_id,
                                    request.get_json(silent=True), archivo_id)
    except OSError:
        app.logger.exception("No se pudo completar el borrado en el laboratorio")
        return jsonify(error="No se pudo completar la eliminación con respaldo. Comprueba el almacenamiento."), 500
    finally:
        db.close()
    return jsonify(respaldo=nombre)


@adjuntos_lab.get("/expedientes/<int:expediente_id>/archivos/<int:archivo_id>/<tipo>")
def lab_descargar_adjunto(expediente_id, archivo_id, tipo):
    with conexion() as db:
        fila = lab_archivos.obtener(db, expediente_id, archivo_id)
    if tipo == "miniatura" and fila["miniatura"]:
        respuesta = send_from_directory(raiz_lab(), fila["miniatura"], mimetype="image/webp")
    elif tipo == "original":
        respuesta = send_from_directory(raiz_lab(), fila["ruta"], mimetype=fila["mime"],
                                        download_name=fila["nombre"],
                                        as_attachment=fila["mime"] == "application/octet-stream")
    else:
        abort(404)
    respuesta.headers["X-Content-Type-Options"] = "nosniff"
    respuesta.headers["Cache-Control"] = "private, no-store"
    return respuesta


@adjuntos_lab.post("/importar/<accion>")
def lab_importar_zip(accion):
    if accion not in {"previsualizar", "aplicar"}:
        abort(404)
    _, contenido = subida_lab(app.config["LAB_MAX_ZIP"])
    uuid, datos, archivos = lab_archivos.leer_zip(
        contenido, app.config["LAB_MAX_ARCHIVO"], app.config["LAB_MAX_EXPANDIDO"], app.config["LAB_MAX_ENTRADAS"],
    )
    destino = request.form.get("destino")
    destino = int(destino) if destino else None
    alta = request.form.get("alta") == "1"
    huella = sha256(contenido).hexdigest()
    if uuid is None and destino is None and alta:
        uuid = str(uuid5(NAMESPACE_URL, "electrograu:lab:zip:" + huella))
    plan = (uuid, datos, archivos, destino, alta, huella, request.form.get("titulo_nuevo"))
    if accion == "previsualizar":
        with conexion() as db:
            return jsonify(lab_archivos.planificar(db, *plan)[3])
    with escritura_lab() as (db, escritos):
        actual, nuevos, pendientes, vista = lab_archivos.planificar(db, *plan)
        if vista["token"] != request.form.get("token"):
            raise lab_archivos.Conflicto("El expediente ha cambiado. Genera una nueva vista previa.")
        if actual is None or vista["cambios"]:
            actual = lab.guardar(db, nuevos, actual["id"] if actual else None, uuid=uuid)
        for archivo in pendientes:
            lab_archivos.insertar(db, raiz_lab(), actual, archivo, escritos)
    return jsonify(expediente=actual, archivos_anadidos=len(pendientes))


@adjuntos_lab.errorhandler(RequestEntityTooLarge)
def carga_demasiado_grande(error):
    return jsonify(error="La subida supera el límite configurado."), 413


@adjuntos_lab.errorhandler(ValueError)
@adjuntos_lab.errorhandler(LookupError)
def error_lab(error):
    if isinstance(error, lab_archivos.FaltaTituloAlta):
        return jsonify(error=str(error), codigo="falta_titulo_alta"), 422
    codigo = 409 if isinstance(error, lab_archivos.Conflicto) else 404 if isinstance(error, LookupError) else 400
    return jsonify(error=str(error)), codigo


app.register_blueprint(adjuntos_lab)
seguridad.configurar(app, conexion)


def destino_copias():
    return Path(os.environ.get("ELECTROGRAU_COPIAS", str(Path(app.config["DATABASE"]).parent / "copias")))


def ruta_clave_copias():
    return os.environ.get("ELECTROGRAU_CLAVE_COPIAS")


administracion.configurar(app,conexion,destino_copias,raiz_lab,ruta_clave_copias)
economia.configurar(app,conexion)
catalogo.configurar(app,conexion)
compras.configurar(app,conexion)
direccion.configurar(app,conexion)
facturacion_pruebas.configurar(app,conexion)


@app.cli.command("seguridad-preparar")
def preparar_seguridad():
    """Respalda la base existente y prepara el esquema de esta versión."""
    if len(app.secret_key or "") < 32:
        raise click.ClickException("Configura ELECTROGRAU_SECRET_KEY antes de preparar la aplicación.")
    base = Path(app.config["DATABASE"])
    if base.exists():
        if ruta_clave_copias():
            clave = copias_cifradas.cargar_clave(ruta_clave_copias(),destino_copias())
            click.echo(copias_cifradas.copiar(base,raiz_lab(),destino_copias(),clave,"antes-de-migrar"))
        else:
            click.echo(respaldos.copiar(base,raiz_lab(),base.parent / "copias_previas","antes-de-migrar"))
    inicializar()
    click.echo("Base preparada. Configura los usuarios antes de iniciar el servidor.")


@app.cli.command("copia-seguridad")
def copia_seguridad():
    """Crea y verifica una copia cifrada de SQLite y archivos."""
    base = app.config["DATABASE"]
    try:
        clave = copias_cifradas.cargar_clave(ruta_clave_copias(),destino_copias())
        ruta = copias_cifradas.copiar(base,raiz_lab(),destino_copias(),clave)
    except (ValueError,OSError,sqlite3.Error) as exc:
        if Path(base).is_file():
            administracion.registrar_copia(base,None,"crear","error")
        raise click.ClickException(str(exc)) from exc
    administracion.registrar_copia(base,ruta.name,"crear","correcta")
    click.echo(ruta)


@app.cli.command("crear-clave-copias")
@click.argument("ruta", type=click.Path(path_type=Path))
def crear_clave_copias(ruta):
    """Genera una clave en una ruta privada nueva y externa."""
    copias_cifradas.generar_clave(ruta,destino_copias())
    click.echo("Clave generada. Guárdala también en un lugar seguro separado de las copias.")


@app.cli.command("verificar-copia")
@click.argument("copia", type=click.Path(exists=True, path_type=Path))
def verificar_copia(copia):
    base = Path(app.config["DATABASE"]).resolve()
    clave = copias_cifradas.cargar_clave(ruta_clave_copias(),destino_copias()) if copia.is_file() else None
    copias_cifradas.verificar(copia,clave,base.parent)
    if base.is_file():
        administracion.registrar_copia(base,copia.name,"verificar","correcta")
    click.echo("Copia verificada.")


@app.cli.command("restaurar-copia")
@click.argument("copia", type=click.Path(exists=True, path_type=Path))
@click.argument("destino", type=click.Path(file_okay=False, path_type=Path))
def restaurar_copia(copia, destino):
    clave = copias_cifradas.cargar_clave(ruta_clave_copias(),destino_copias()) if copia.is_file() else None
    click.echo(copias_cifradas.restaurar(copia,destino,clave,Path(app.config["DATABASE"]).resolve().parent))

if __name__ == "__main__":
    # Solo desarrollo local. Para HTTPS, usar Waitress detrás del proxy privado.
    app.run(host="127.0.0.1", port=5000, debug=False)
