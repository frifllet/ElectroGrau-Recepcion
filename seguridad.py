"""Autenticación, autorización, sesiones y auditoría de ElectroGrau."""
import hmac
import os
import re
import sqlite3
import time
from contextlib import closing
from hashlib import sha256
from secrets import token_urlsafe

import click
from flask import abort, g, has_request_context, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix


PERFILES = ("administrador", "recepcion", "laboratorio")
ORDENES = {"listar_ordenes", "detalle_orden", "actualizar_orden", "resguardo_demo",
           "crear_intervencion", "buscar_experiencia", "subir_adjunto", "descargar_adjunto"}
RECEPCION = {"listar_clientes", "buscar", "alta_cliente", "detalle_cliente", "modificar_cliente",
             "objetos_cliente", "crear_objeto_cliente", "detalle_objeto", "alta_orden", "firmar_recepcion_demo",
             "registrar_entrega", "listar_citas", "guardar_cita", "eliminar_cita", "vinculos_agenda",
             "convertir_cita", "datos_recepcion_cita"}
LABORATORIO = {"lab_listar", "lab_crear", "lab_editar", "adjuntos_lab.lab_configuracion",
               "adjuntos_lab.lab_adjuntos", "adjuntos_lab.lab_editar_adjunto", "adjuntos_lab.lab_eliminar",
               "adjuntos_lab.lab_descargar_adjunto", "adjuntos_lab.lab_importar_zip"}
COMUNES = {"inicio", "control_empresa", "resumen", "cerrar_sesion", "bloquear_sesion", "actividad_sesion"}
BLOQUEOS = {
    "bloquear_clientes": {"listar_clientes","buscar","alta_cliente","detalle_cliente","modificar_cliente",
                          "objetos_cliente","crear_objeto_cliente","detalle_objeto"},
    "bloquear_agenda": {"listar_citas","guardar_cita","eliminar_cita","vinculos_agenda","convertir_cita","datos_recepcion_cita"},
    "bloquear_recepcion": {"alta_orden","firmar_recepcion_demo","registrar_entrega","convertir_cita","datos_recepcion_cita"},
    "bloquear_edicion_ordenes": {"actualizar_orden","crear_intervencion","subir_adjunto"},
    "bloquear_expedientes": LABORATORIO,
}
BLOQUEOS_PERFIL = {
    "recepcion": tuple(k for k in BLOQUEOS if k!="bloquear_expedientes"),
    "laboratorio": ("bloquear_edicion_ordenes","bloquear_expedientes"),
}
OPERACIONES = {"INSERT": "alta", "UPDATE": "modificacion", "DELETE": "eliminacion"}
HASH_FICTICIO = generate_password_hash(token_urlsafe())


def usuario_actual():
    return g.get("usuario") if has_request_context() else None


def actor_actual():
    usuario = usuario_actual()
    return usuario["id"] if usuario else None


def inicializar(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS seg_usuarios(
        id INTEGER PRIMARY KEY, nombre TEXT NOT NULL UNIQUE,
        clave TEXT NOT NULL, perfil TEXT NOT NULL CHECK(perfil IN ('administrador','recepcion','laboratorio')),
        activo INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS seg_sesiones(
        huella TEXT PRIMARY KEY, usuario_id INTEGER NOT NULL REFERENCES seg_usuarios(id),
        actividad INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS seg_intentos(clave TEXT PRIMARY KEY, inicio INTEGER NOT NULL, fallos INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS seg_auditoria(
        id INTEGER PRIMARY KEY, usuario_id INTEGER REFERENCES seg_usuarios(id),
        fecha_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        operacion TEXT NOT NULL, recurso TEXT NOT NULL, recurso_id INTEGER
    );
    CREATE TABLE IF NOT EXISTS seg_config(clave TEXT PRIMARY KEY, valor INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS seg_copias(
        id INTEGER PRIMARY KEY, fecha_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        archivo TEXT, operacion TEXT NOT NULL, resultado TEXT NOT NULL
    );
    CREATE TRIGGER IF NOT EXISTS seg_auditoria_inmutable_up BEFORE UPDATE ON seg_auditoria
    BEGIN SELECT RAISE(ABORT,'Historial de solo lectura'); END;
    CREATE TRIGGER IF NOT EXISTS seg_auditoria_inmutable_del BEFORE DELETE ON seg_auditoria
    BEGIN SELECT RAISE(ABORT,'Historial de solo lectura'); END;
    CREATE TRIGGER IF NOT EXISTS seg_auditoria_sin_reemplazo BEFORE INSERT ON seg_auditoria
    WHEN EXISTS(SELECT 1 FROM seg_auditoria WHERE id=NEW.id)
    BEGIN SELECT RAISE(ABORT,'Historial de solo lectura'); END;
    """)
    if "nombre_visible" not in {fila[1] for fila in db.execute("PRAGMA table_info(seg_usuarios)")}:
        db.execute("ALTER TABLE seg_usuarios ADD COLUMN nombre_visible TEXT")
    tablas = {"clientes":"id", "objetos":"id", "ordenes":"id", "citas":"id", "intervenciones":"id",
              "adjuntos":"id", "entregas":"orden_id", "recepciones_firmadas":"orden_id",
              "lab_expedientes":"id", "lab_archivos":"id", "seg_usuarios":"id"}
    for tabla, clave in tablas.items():
        for evento, accion in OPERACIONES.items():
            fila = "OLD" if evento == "DELETE" else "NEW"
            operacion = f"'{accion}'"
            if evento == "UPDATE" and tabla == "citas":
                db.execute("DROP TRIGGER IF EXISTS seg_auditar_citas_UPDATE")
                operacion = """CASE WHEN OLD.estado!='Cancelada' AND NEW.estado='Cancelada' THEN 'cancelacion'
                               WHEN OLD.estado!='Recepcionada' AND NEW.estado='Recepcionada' THEN 'recepcion'
                               WHEN OLD.estado='Cancelada' AND NEW.estado!='Cancelada' THEN 'reactivacion'
                               ELSE 'modificacion' END"""
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS seg_auditar_{tabla}_{evento} AFTER {evento} ON {tabla}
            BEGIN INSERT INTO seg_auditoria(usuario_id,operacion,recurso,recurso_id)
            VALUES (seg_actor(),{operacion},'{tabla}',{fila}.{clave}); END""")


def inactividad(db, app):
    fila = db.execute("SELECT valor FROM seg_config WHERE clave='inactividad'").fetchone()
    return fila[0] if fila else app.config["SEG_INACTIVIDAD"]


def proteger_ultimo_admin(db, usuario_id, perfil, activo):
    if perfil == "administrador" and activo:
        return
    actual = db.execute("SELECT perfil,activo FROM seg_usuarios WHERE id=?",(usuario_id,)).fetchone()
    if actual and actual["perfil"] == "administrador" and actual["activo"] and not db.execute(
        "SELECT 1 FROM seg_usuarios WHERE perfil='administrador' AND activo=1 AND id<>?",(usuario_id,)
    ).fetchone():
        raise ValueError("Debe quedar al menos un administrador activo.")


def configurar(app, conexion):
    app.config.update(
        SECRET_KEY=os.environ.get("ELECTROGRAU_SECRET_KEY"),
        SESSION_COOKIE_NAME="electrograu_sesion",
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SEG_INACTIVIDAD=min(7200, max(300, int(os.environ.get("ELECTROGRAU_INACTIVIDAD_SEG", "1800")))),
        SEG_VENTANA=max(60, int(os.environ.get("ELECTROGRAU_INTENTOS_VENTANA_SEG", "900"))),
        SEG_INTENTOS=max(1, int(os.environ.get("ELECTROGRAU_INTENTOS_MAX", "5"))),
    )
    hosts = os.environ.get("ELECTROGRAU_HOSTS", "")
    if hosts:
        app.config["TRUSTED_HOSTS"] = [host.strip() for host in hosts.split(",") if host.strip()]
    if os.environ.get("ELECTROGRAU_PROXY_HTTPS") == "1":
        app.wsgi_app = ProxyFix(app.wsgi_app,x_for=0,x_proto=1,x_host=0,x_port=0,x_prefix=0)

    def permiso():
        endpoint = request.endpoint
        perfil = g.usuario["perfil"]
        permitido = (perfil == "administrador" or endpoint in COMUNES | ORDENES or (endpoint or "").startswith(("compras.","direccion."))
                or perfil == "recepcion" and (endpoint in RECEPCION or (endpoint or "").startswith(("economia.","catalogo.")))
                or perfil == "laboratorio" and endpoint in LABORATORIO)
        if not permitido or perfil=="administrador":
            return permitido
        restricciones = {k for k in BLOQUEOS_PERFIL.get(perfil,()) if endpoint in BLOQUEOS[k]}
        if not restricciones:
            return True
        with closing(conexion()) as db:
            asignados={r[0] for r in db.execute("SELECT alcance FROM eco_permisos WHERE usuario_id=?",(g.usuario["id"],))}
        return not restricciones.intersection(asignados)

    def error(mensaje, codigo):
        if request.path.startswith("/api/") or request.endpoint == "actividad_sesion":
            return jsonify(error=mensaje), codigo
        return render_template("acceso.html", error=mensaje), codigo

    def csrf_valido():
        esperado = session.get("csrf")
        recibido = request.headers.get("X-CSRF-Token")
        if not recibido and request.endpoint in {"acceso", "cerrar_sesion", "bloquear_sesion"}:
            recibido = request.form.get("csrf")
        return bool(esperado and recibido and recibido.isascii() and hmac.compare_digest(esperado,recibido))

    @app.context_processor
    def contexto_seguridad():
        return {"usuario": usuario_actual(), "csrf": session.get("csrf"),
                "plazo_sesion": g.get("plazo_sesion",app.config["SEG_INACTIVIDAD"])}

    @app.before_request
    def proteger():
        if request.endpoint == "static":
            return
        if len(app.secret_key or "") < 32 or not os.path.isfile(app.config["DATABASE"]):
            return error("ElectroGrau requiere una configuración de seguridad inicial.",503)
        if request.endpoint == "acceso":
            request.max_content_length = 8192
            if request.method == "POST" and not csrf_valido():
                return error("La página de acceso caducó. Vuelve a abrirla.",403)
            return
        token = session.get("token")
        ahora = int(time.time())
        g.usuario = None
        if token:
            huella = sha256(token.encode()).hexdigest()
            try:
                with closing(conexion()) as db, db:
                    g.plazo_sesion = inactividad(db,app)
                    g.usuario = db.execute("""SELECT u.id,u.nombre,u.perfil,s.actividad
                        FROM seg_sesiones s JOIN seg_usuarios u ON u.id=s.usuario_id
                        WHERE s.huella=? AND u.activo=1 AND s.actividad>?""",
                        (huella,ahora-g.plazo_sesion)).fetchone()
            except sqlite3.OperationalError as exc:
                if "no such table" not in str(exc):
                    raise
                return error("Completa la preparación de seguridad antes de iniciar la aplicación.",503)
        if not g.usuario:
            session.clear()
            if request.path.startswith("/api/") or request.endpoint == "actividad_sesion":
                return error("La sesión ha caducado o no se ha iniciado.",401)
            return redirect(url_for("acceso"))
        if not permiso():
            return error("Tu perfil no tiene permiso para esta operación.",403)
        if request.method not in {"GET","HEAD","OPTIONS"} and not csrf_valido():
            return error("La validación de seguridad falló. Vuelve a abrir la aplicación.",403)
        if ahora-g.usuario["actividad"] >= 5 and not (
            request.method in {"GET","HEAD"} and request.endpoint in {"listar_citas", "resumen"}
        ):
            with closing(conexion()) as db, db:
                db.execute("UPDATE seg_sesiones SET actividad=MAX(actividad,?) WHERE huella=?", (ahora,huella))

    @app.after_request
    def cabeceras(respuesta):
        if request.endpoint != "static":
            respuesta.headers["Cache-Control"] = "no-store"
        respuesta.headers["X-Content-Type-Options"] = "nosniff"
        respuesta.headers["X-Frame-Options"] = "DENY"
        respuesta.headers["Referrer-Policy"] = "no-referrer"
        respuesta.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; "
            "script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'"
        )
        return respuesta

    @app.route("/acceso", methods=["GET","POST"])
    def acceso():
        if request.method == "GET":
            session.setdefault("csrf",token_urlsafe())
            return render_template("acceso.html")
        request.max_content_length = 8192
        nombre = request.form.get("usuario","").strip().lower()[:64]
        clave = request.form.get("clave","")
        ahora = int(time.time())
        ventana, maximo = app.config["SEG_VENTANA"], app.config["SEG_INTENTOS"]
        llaves = (("cuenta:"+nombre,maximo), ("origen:"+(request.remote_addr or ""),maximo*10))
        try:
            with closing(conexion()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("DELETE FROM seg_intentos WHERE inicio<=?",(ahora-ventana,))
                db.execute("DELETE FROM seg_sesiones WHERE actividad<=?", (ahora-inactividad(db,app),))
                for identificador, limite in llaves:
                    estado = db.execute("SELECT inicio,fallos FROM seg_intentos WHERE clave=?",(identificador,)).fetchone()
                    if estado and estado["fallos"] >= limite:
                        respuesta = app.make_response(error("Demasiados intentos. Espera antes de volver a probar.",429))
                        respuesta.headers["Retry-After"] = str(estado["inicio"]+ventana-ahora)
                        return respuesta
                usuario = db.execute("SELECT * FROM seg_usuarios WHERE nombre=?",(nombre,)).fetchone()
                valido = len(clave) <= 256 and check_password_hash(usuario["clave"] if usuario else HASH_FICTICIO,clave)
                if not valido or not usuario or not usuario["activo"]:
                    for identificador, _ in llaves:
                        db.execute("""INSERT INTO seg_intentos VALUES (?,?,1)
                            ON CONFLICT(clave) DO UPDATE SET fallos=fallos+1""",(identificador,ahora))
                    db.execute("INSERT INTO seg_auditoria(operacion,recurso) VALUES ('acceso_fallido','sesion')")
                    return error("Usuario o contraseña incorrectos.",401)
                previo = session.get("token")
                if previo:
                    db.execute("DELETE FROM seg_sesiones WHERE huella=?",(sha256(previo.encode()).hexdigest(),))
                token = token_urlsafe()
                db.execute("INSERT INTO seg_sesiones VALUES (?,?,?)",(sha256(token.encode()).hexdigest(),usuario["id"],ahora))
                db.execute("DELETE FROM seg_intentos WHERE clave=?",(llaves[0][0],))
                db.execute("""INSERT INTO seg_auditoria(usuario_id,operacion,recurso,recurso_id)
                    VALUES (?,'inicio_sesion','usuario',?)""",(usuario["id"],usuario["id"]))
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc):
                raise
            return error("Completa la preparación de seguridad antes de iniciar la aplicación.",503)
        session.clear()
        session.update(token=token,csrf=token_urlsafe())
        return redirect(url_for("inicio"))

    @app.post("/salir")
    def cerrar_sesion():
        return terminar_sesion("cierre_sesion")

    @app.post("/bloquear")
    def bloquear_sesion():
        return terminar_sesion("bloqueo_manual")

    def terminar_sesion(operacion):
        with closing(conexion()) as db, db:
            db.execute("DELETE FROM seg_sesiones WHERE huella=?",(sha256(session["token"].encode()).hexdigest(),))
            db.execute("""INSERT INTO seg_auditoria(usuario_id,operacion,recurso,recurso_id)
                VALUES (?,?,'usuario',?)""",(g.usuario["id"],operacion,g.usuario["id"]))
        session.clear()
        return redirect(url_for("acceso"))

    @app.post("/sesion/actividad")
    def actividad_sesion():
        return "", 204

    @app.get("/api/seguridad/actividad")
    def auditoria():
        filtros = []
        valores = []
        for parametro,columna in (("usuario","u.nombre"),("operacion","a.operacion"),("recurso","a.recurso")):
            valor = request.args.get(parametro,"")[:80]
            if valor:
                filtros.append(f"{columna}=?")
                valores.append(valor)
        fecha = request.args.get("fecha","")
        if fecha or request.args.get("desde") or request.args.get("hasta"):
            from datetime import date, datetime, time, timedelta, timezone
            try:
                if fecha:
                    filtros.append("substr(a.fecha_utc,1,10)=?")
                    valores.append(date.fromisoformat(fecha).isoformat())
                desde = request.args.get("desde")
                hasta = request.args.get("hasta")
                if desde and hasta and date.fromisoformat(desde) > date.fromisoformat(hasta):
                    return jsonify(error="La fecha inicial debe preceder a la final."),400
                for valor, operador, dias in ((desde,">=",0),(hasta,"<",1)):
                    if valor:
                        dia = date.fromisoformat(valor) + timedelta(days=dias)
                        utc = datetime.combine(dia,time.min).astimezone(timezone.utc)
                        filtros.append(f"a.fecha_utc{operador}?")
                        valores.append(utc.strftime("%Y-%m-%dT%H:%M:%SZ"))
            except (ValueError, OverflowError, OSError):
                return jsonify(error="Fecha no válida."),400
        elemento = request.args.get("elemento","")
        if elemento:
            if not elemento.isascii() or not elemento.isdecimal() or len(elemento)>18:
                return jsonify(error="El identificador del elemento no es válido."),400
            filtros.append("a.recurso_id=?")
            valores.append(int(elemento))
        donde = " WHERE " + " AND ".join(filtros) if filtros else ""
        with closing(conexion()) as db:
            filas = db.execute("""SELECT a.id,a.fecha_utc,u.nombre AS usuario,a.operacion,a.recurso,a.recurso_id
                FROM seg_auditoria a LEFT JOIN seg_usuarios u ON u.id=a.usuario_id""" +
                donde + " ORDER BY a.id DESC LIMIT 200",valores)
            return jsonify([dict(fila) for fila in filas])

    @app.cli.command("usuario")
    @click.argument("nombre")
    @click.option("--perfil", type=click.Choice(PERFILES))
    @click.option("--desactivar", is_flag=True)
    def gestionar_usuario(nombre, perfil, desactivar):
        """Crea un usuario, renueva su contraseña o desactiva su cuenta."""
        nombre = nombre.strip().lower()
        if not re.fullmatch(r"[a-z0-9._-]{3,64}",nombre):
            raise click.ClickException("Nombre no válido.")
        if desactivar and perfil:
            raise click.ClickException("Elige desactivar o asignar un perfil.")
        with closing(conexion()) as db:
            existente = db.execute("SELECT id,perfil FROM seg_usuarios WHERE nombre=?",(nombre,)).fetchone()
        if desactivar and not existente:
            raise click.ClickException("El usuario no existe.")
        if not existente and not perfil:
            raise click.ClickException("Indica el perfil para el usuario nuevo.")
        if not desactivar:
            clave = click.prompt("Contraseña",hide_input=True,confirmation_prompt=True)
            if not 12 <= len(clave) <= 256:
                raise click.ClickException("La contraseña debe tener entre 12 y 256 caracteres.")
            hash_clave = generate_password_hash(clave)
        with closing(conexion()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if existente:
                try:
                    proteger_ultimo_admin(db,existente["id"],perfil or existente["perfil"],not desactivar)
                except ValueError as exc:
                    raise click.ClickException(str(exc)) from exc
            if desactivar:
                db.execute("UPDATE seg_usuarios SET activo=0 WHERE id=?",(existente["id"],))
            elif existente:
                db.execute("UPDATE seg_usuarios SET clave=?,perfil=?,activo=1 WHERE id=?",
                           (hash_clave,perfil or existente["perfil"],existente["id"]))
            else:
                db.execute("INSERT INTO seg_usuarios(nombre,clave,perfil) VALUES (?,?,?)",(nombre,hash_clave,perfil))
            if existente:
                db.execute("DELETE FROM seg_sesiones WHERE usuario_id=?",(existente["id"],))
        click.echo("Cuenta actualizada.")
