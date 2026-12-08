"""Operaciones administrativas con autorización y revalidación de contraseña."""
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from tempfile import TemporaryDirectory

from flask import Blueprint, current_app, g, jsonify, render_template, request
from werkzeug.security import check_password_hash, generate_password_hash

import copias_cifradas as copias
import seguridad


_copia_en_curso = Lock()


def _registrar(db, operacion, recurso, recurso_id=None):
    db.execute("INSERT INTO seg_auditoria(usuario_id,operacion,recurso,recurso_id) VALUES (?,?,?,?)",
               (seguridad.actor_actual(),operacion,recurso,recurso_id))


def registrar_copia(base, archivo, operacion, resultado):
    with closing(sqlite3.connect(base,timeout=60)) as db, db:
        tabla = db.execute("SELECT 1 FROM sqlite_master WHERE name='seg_copias'").fetchone()
        if tabla:
            db.execute("INSERT INTO seg_copias(archivo,operacion,resultado) VALUES (?,?,?)",
                       (archivo,operacion,resultado))


def _estado_tarea():
    if sys.platform != "win32":
        return {"estado":"No aplicable","registrada":None}
    comando = r"""
    try {
      $t=Get-ScheduledTask -TaskName 'ElectroGrau - copia diaria' -ErrorAction Stop
      $i=Get-ScheduledTaskInfo -InputObject $t -ErrorAction Stop
      @{
        registrada=$true; estado=[string]$t.State; resultado=$i.LastTaskResult;
        proxima=if($i.NextRunTime.Year -gt 2000){$i.NextRunTime.ToString('o')};
        ultima=if($i.LastRunTime.Year -gt 2000){$i.LastRunTime.ToString('o')}
      } | ConvertTo-Json -Compress
    } catch {
      if($_.FullyQualifiedErrorId -like '*CmdletizationQuery_NotFound*') {
        '{"registrada":false,"estado":"Sin registrar"}'
      } else {
        '{"registrada":null,"estado":"No se pudo consultar"}'
      }
    }
    """
    try:
        consulta = subprocess.run(["schtasks.exe","/Query","/TN","ElectroGrau - copia diaria","/XML"],
                                  capture_output=True,text=True,errors="replace",timeout=3,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
        if consulta.returncode and any(texto in consulta.stderr.lower() for texto in (
            "no puede encontrar la ruta especificada", "cannot find the path specified",
        )):
            return {"estado":"Sin registrar","registrada":False,"operativa":False}
        resultado = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",comando],
                                   capture_output=True,text=True,timeout=5,check=True,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        estado = json.loads(resultado.stdout)
        estado["operativa"] = (estado["registrada"] is True and estado["estado"] in {"Ready","Running"}
                               and estado["resultado"] == 0 and bool(estado.get("ultima")))
        return estado
    except (OSError,ValueError,subprocess.SubprocessError):
        return {"estado":"No se pudo consultar","registrada":None}


def revalidar(db, datos):
    clave = datos.get("clave_admin")
    if not isinstance(clave,str) or not clave or len(clave)>256:
        return jsonify(error="Introduce tu contraseña de administrador."),400
    usuario = db.execute("SELECT clave FROM seg_usuarios WHERE id=? AND activo=1 AND perfil='administrador'",
                         (g.usuario["id"],)).fetchone()
    ahora = int(time.time())
    llave = f"revalidar:{g.usuario['id']}"
    db.execute("DELETE FROM seg_intentos WHERE clave=? AND inicio<=?",(llave,ahora-current_app.config["SEG_VENTANA"]))
    intentos = db.execute("SELECT fallos FROM seg_intentos WHERE clave=?",(llave,)).fetchone()
    if intentos and intentos[0]>=current_app.config["SEG_INTENTOS"]:
        return jsonify(error="Demasiados intentos de confirmación. Inténtalo más tarde."),429
    if not usuario or not check_password_hash(usuario["clave"],clave):
        db.execute("""INSERT INTO seg_intentos VALUES (?,?,1)
                    ON CONFLICT(clave) DO UPDATE SET fallos=fallos+1""",(llave,ahora))
        _registrar(db,"revalidacion_fallida","usuarios",g.usuario["id"])
        return jsonify(error="La contraseña de administrador no es correcta."),403
    db.execute("DELETE FROM seg_intentos WHERE clave=?",(llave,))

def configurar(app, conexion, destino_copias, raiz_lab, ruta_clave):
    admin = Blueprint("administracion",__name__)

    @admin.before_request
    def solo_admin():
        if g.usuario["perfil"] != "administrador":
            return jsonify(error="Acceso reservado a administradores."),403

    def base():
        return Path(app.config["DATABASE"]).resolve()

    def obtener_clave(destino):
        return copias.cargar_clave(ruta_clave(),destino)

    @admin.get("/administracion")
    def panel():
        return render_template("administracion.html")

    @admin.get("/api/admin/usuarios")
    def usuarios():
        with closing(conexion()) as db:
            filas = db.execute("""SELECT u.id,u.nombre,u.perfil,u.activo,
                (SELECT MAX(a.fecha_utc) FROM seg_auditoria a WHERE a.usuario_id=u.id AND a.operacion='inicio_sesion') AS ultimo_acceso
                FROM seg_usuarios u ORDER BY u.nombre""")
            cuentas = list(map(dict,filas))
            if request.args.get("permisos") == "1":
                nombres = dict(db.execute("SELECT id,nombre_visible FROM seg_usuarios"))
                for cuenta in cuentas:
                    cuenta["nombre_visible"] = nombres[cuenta["id"]]
                    cuenta["permisos"] = [f[0] for f in db.execute(
                        "SELECT alcance FROM eco_permisos WHERE usuario_id=? ORDER BY alcance", (cuenta["id"],))]
            return jsonify(cuentas)

    @admin.post("/api/admin/usuarios")
    @admin.post("/api/admin/usuarios/<int:usuario_id>")
    def modificar_usuario(usuario_id=None):
        datos = request.get_json(silent=True)
        if not isinstance(datos,dict):
            return jsonify(error="Datos de usuario no válidos."),400
        with closing(conexion()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            error = revalidar(db,datos)
            if error:
                return error
            accion = datos.get("accion")
            visible=datos.get("nombre_visible")
            if visible is not None and (not isinstance(visible,str) or len(visible)>120):
                return jsonify(error="El nombre visible admite hasta 120 caracteres."),400
            visible=visible.strip() or None if visible is not None else None
            if usuario_id is None:
                nombre, perfil, clave = (datos.get(k) for k in ("nombre","perfil","clave"))
                if not isinstance(nombre,str) or not re.fullmatch(r"[a-z0-9._-]{3,64}",nombre.strip().lower()):
                    return jsonify(error="Nombre de usuario no válido."),400
                if perfil not in seguridad.PERFILES or not isinstance(clave,str) or not 12<=len(clave)<=256:
                    return jsonify(error="Selecciona un perfil e introduce una contraseña de 12 a 256 caracteres."),400
                if db.execute("SELECT 1 FROM seg_usuarios WHERE nombre=?",(nombre.strip().lower(),)).fetchone():
                    return jsonify(error="El nombre de usuario ya existe."),409
                db.execute("INSERT INTO seg_usuarios(nombre,clave,perfil,nombre_visible) VALUES (?,?,?,?)",
                           (nombre.strip().lower(),generate_password_hash(clave),perfil,visible))
                return jsonify(ok=True),201
            usuario = db.execute("SELECT perfil,activo FROM seg_usuarios WHERE id=?",(usuario_id,)).fetchone()
            if not usuario:
                return jsonify(error="Usuario no encontrado."),404
            if accion == "perfil":
                perfil=datos.get("perfil")
                if perfil not in seguridad.PERFILES:
                    return jsonify(error="Perfil no válido."),400
                try:
                    seguridad.proteger_ultimo_admin(db,usuario_id,perfil,usuario["activo"])
                except ValueError as exc:
                    return jsonify(error=str(exc)),409
                db.execute("UPDATE seg_usuarios SET perfil=? WHERE id=?",(perfil,usuario_id))
                if "nombre_visible" in datos:
                    db.execute("UPDATE seg_usuarios SET nombre_visible=? WHERE id=?",(visible,usuario_id))
            elif accion == "cuenta":
                activo=datos.get("activo")
                if type(activo) is not bool:
                    return jsonify(error="Estado de cuenta no válido."),400
                try:
                    seguridad.proteger_ultimo_admin(db,usuario_id,usuario["perfil"],activo)
                except ValueError as exc:
                    return jsonify(error=str(exc)),409
                db.execute("UPDATE seg_usuarios SET activo=? WHERE id=?",(activo,usuario_id))
            elif accion == "clave":
                clave=datos.get("clave")
                if not isinstance(clave,str) or not 12<=len(clave)<=256:
                    return jsonify(error="Introduce una contraseña de 12 a 256 caracteres."),400
                db.execute("UPDATE seg_usuarios SET clave=? WHERE id=?",(generate_password_hash(clave),usuario_id))
            elif accion != "revocar":
                return jsonify(error="Operación no válida."),400
            db.execute("DELETE FROM seg_sesiones WHERE usuario_id=?",(usuario_id,))
            _registrar(db,"revocar_sesiones","usuarios",usuario_id)
        return jsonify(ok=True)

    @admin.route("/api/admin/seguridad",methods=["GET","PUT"])
    def ajustes():
        with closing(conexion()) as db, db:
            if request.method == "GET":
                return jsonify(inactividad=seguridad.inactividad(db,app),minimo=300,maximo=7200)
            datos = request.get_json(silent=True)
            plazo = datos.get("inactividad") if isinstance(datos,dict) else None
            if type(plazo) is not int or not 300<=plazo<=7200:
                return jsonify(error="El tiempo debe estar entre 5 y 120 minutos."),400
            db.execute("BEGIN IMMEDIATE")
            error = revalidar(db,datos)
            if error:
                return error
            db.execute("""INSERT INTO seg_config VALUES ('inactividad',?)
                        ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor""",(plazo,))
            _registrar(db,"cambiar_inactividad","seguridad")
            return jsonify(inactividad=plazo)

    def historial(db):
        return [dict(fila) for fila in db.execute("SELECT * FROM seg_copias ORDER BY id DESC LIMIT 100")]

    @admin.get("/api/admin/copias")
    def listar_copias():
        destino = destino_copias().resolve()
        archivos=[]
        if destino.is_dir():
            for ruta in sorted(destino.iterdir(),reverse=True):
                if not copias.NOMBRE_COPIA.fullmatch(ruta.name) or ruta.is_symlink() or ruta.is_junction():
                    continue
                if not ruta.is_file() and not ruta.is_dir():
                    continue
                tamano = ruta.stat().st_size if ruta.is_file() else sum(f.stat().st_size for f in ruta.rglob("*")
                                                                      if f.is_file() and not f.is_symlink())
                archivos.append({"id":ruta.name,"cifrada":ruta.is_file(),"bytes":tamano,
                                 "fecha":datetime.fromtimestamp(ruta.stat().st_mtime,timezone.utc).isoformat()})
        with closing(conexion()) as db:
            eventos=historial(db)
        return jsonify(destino=str(destino),archivos=archivos,actividad=eventos,tarea=_estado_tarea(),
                       sincronizacion="No comprobada")

    @admin.post("/api/admin/copias")
    @admin.post("/api/admin/copias/<nombre>/verificar")
    @admin.post("/api/admin/copias/<nombre>/restaurar-prueba", defaults={"restaurar": True})
    def operar_copia(nombre=None, restaurar=False):
        datos=request.get_json(silent=True)
        if not isinstance(datos,dict):
            return jsonify(error="Confirma la operación con tu contraseña."),400
        with closing(conexion()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            error=revalidar(db,datos)
            if error:
                return error
        destino=destino_copias().resolve()
        operacion="restaurar_prueba" if restaurar else "verificar" if nombre else "crear"
        if nombre:
            if not copias.NOMBRE_COPIA.fullmatch(nombre):
                return jsonify(error="Copia no encontrada."),404
            ruta=destino / nombre
            if not ruta.exists() or ruta.is_symlink() or ruta.is_junction():
                return jsonify(error="Copia no encontrada."),404
        if not _copia_en_curso.acquire(blocking=False):
            return jsonify(error="Hay otra operación de copia en curso."),409
        try:
            if restaurar:
                # El ensayo nunca deja una base descifrada persistente ni sustituye datos activos.
                with TemporaryDirectory(dir=base().parent.parent,prefix=".ensayo-") as temporal:
                    copias.restaurar(ruta,Path(temporal)/"datos",
                                     obtener_clave(destino) if ruta.is_file() else None,Path(temporal))
            elif nombre:
                copias.verificar(ruta,obtener_clave(destino) if ruta.is_file() else None,base().parent)
            else:
                ruta=copias.copiar(base(),raiz_lab(),destino,obtener_clave(destino))
            registrar_copia(base(),ruta.name,operacion,"correcta")
            with closing(conexion()) as db, db:
                _registrar(db,operacion+"_copia","copias")
            return jsonify(archivo=ruta.name,verificada=True,restauracion_aislada=restaurar)
        except (ValueError,OSError,sqlite3.Error) as exc:
            current_app.logger.warning("La operación de copia falló (%s)",type(exc).__name__)
            registrar_copia(base(),nombre,operacion,"error")
            return jsonify(error="La operación no pudo completarse. Comprueba la clave, el espacio y los permisos."),422
        finally:
            _copia_en_curso.release()

    @admin.get("/api/admin/estado")
    def estado():
        with closing(conexion()) as db:
            sqlite_ok=db.execute("PRAGMA quick_check(1)").fetchone()[0]=="ok"
            ultima=db.execute("SELECT fecha_utc,archivo FROM seg_copias WHERE resultado='correcta' ORDER BY id DESC LIMIT 1").fetchone()
            errores=[dict(fila) for fila in db.execute("""SELECT fecha_utc,operacion,archivo FROM seg_copias
                       WHERE resultado='error' ORDER BY id DESC LIMIT 10""")]
        destino=destino_copias().resolve()
        comprobable=next((ruta for ruta in (destino,*destino.parents) if ruta.is_dir()),base().parent)
        try:
            obtener_clave(destino)
            clave_configurada=True
        except (ValueError,OSError):
            clave_configurada=False
        volumen = shutil.disk_usage(comprobable)
        almacenes = []
        for titulo,ruta in (("Base de datos",base()),("Adjuntos técnicos",raiz_lab()),
                            ("Fotografías y documentos",base().parent/"adjuntos_demo"),
                            ("Documentación económica",base().parent/"economia_archivos"),("Copias de seguridad",destino)):
            ruta = Path(ruta).resolve()
            ficheros = [ruta] if ruta.is_file() else ruta.rglob("*")
            tamano = 0
            for fichero in ficheros:
                try:
                    if not fichero.is_symlink() and fichero.is_file():
                        tamano += fichero.stat().st_size
                except FileNotFoundError:
                    continue
            almacenes.append(dict(titulo=titulo,ruta=str(ruta),bytes=tamano))
        return jsonify(version=app.config["VERSION"],sqlite="Correcto" if sqlite_ok else "Requiere revisión",
                       https=request.is_secure,espacio=volumen.free,volumen=volumen.total,almacenes=almacenes,
                       ultima=dict(ultima) if ultima else None,errores=errores,
                       clave_configurada=clave_configurada,almacen_lab=str(raiz_lab()),destino=str(destino),
                       tarea=_estado_tarea(),sincronizacion="No comprobada")

    app.register_blueprint(admin)
