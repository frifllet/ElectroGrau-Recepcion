"""Catálogo único de servicios y tarifas comerciales."""
import re
import sqlite3
import unicodedata
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import click
from flask import Blueprint, g, jsonify, render_template, request

import economia
from catalogo_inicial import INICIAL


TARIFAS = {"publico": "Venta al público", "taller": "Venta a talleres"}
MODALIDADES = {"fijo":"Precio fijo","desde":"Precio desde","presupuesto":"Sujeto a presupuesto"}
CAMPOS = ("codigo", "nombre", "categoria_id", "subcategoria_id", "descripcion",
          "palabras", "unidad", "precio_publico", "precio_taller", "iva", "activo", "observaciones")


def clave(texto):
    forma = unicodedata.normalize("NFKD", texto.casefold())
    return " ".join(re.sub(r"[^\w]+|_", " ", "".join(c for c in forma if not unicodedata.combining(c))).split())


def tokenizar(texto):
    tokens = set(clave(texto).split())
    tokens.update(clave(codigo).replace(" ", "") for codigo in re.findall(r"\w+(?:[-./]\w+)+", texto))
    return sorted(tokens)


def indexar(db, servicio):
    fila = db.execute("""SELECT s.codigo,s.nombre,s.palabras,c.nombre AS categoria,
                         coalesce(sc.nombre,'') AS subcategoria,coalesce(t.referencia,'') FROM tarifa_servicios s
                         JOIN tarifa_categorias c ON c.id=s.categoria_id
                         LEFT JOIN tarifa_subcategorias sc ON sc.id=s.subcategoria_id
                         LEFT JOIN tarifa_condiciones t ON t.servicio_id=s.id WHERE s.id=?""",
                      (servicio,)).fetchone()
    db.execute("DELETE FROM tarifa_busqueda WHERE servicio_id=?", (servicio,))
    db.executemany("INSERT INTO tarifa_busqueda VALUES (?,?)",
                   ((servicio, token) for token in tokenizar(" ".join(fila))))


def inicializar(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS tarifa_categorias(
        id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, clave TEXT NOT NULL UNIQUE);
    CREATE TABLE IF NOT EXISTS tarifa_subcategorias(
        id INTEGER PRIMARY KEY, categoria_id INTEGER NOT NULL REFERENCES tarifa_categorias(id),
        nombre TEXT NOT NULL, clave TEXT NOT NULL, UNIQUE(categoria_id,clave), UNIQUE(id,categoria_id));
    CREATE TABLE IF NOT EXISTS tarifa_servicios(
        id INTEGER PRIMARY KEY AUTOINCREMENT, codigo TEXT NOT NULL, codigo_clave TEXT NOT NULL UNIQUE,
        nombre TEXT NOT NULL, nombre_clave TEXT NOT NULL,
        categoria_id INTEGER NOT NULL REFERENCES tarifa_categorias(id), subcategoria_id INTEGER,
        descripcion TEXT NOT NULL, palabras TEXT NOT NULL, unidad TEXT NOT NULL,
        precio_publico INTEGER CHECK(precio_publico>=0), precio_taller INTEGER CHECK(precio_taller>=0),
        iva INTEGER NOT NULL CHECK(iva BETWEEN 0 AND 10000), activo INTEGER NOT NULL CHECK(activo IN (0,1)),
        observaciones TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
        creado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, modificado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(subcategoria_id,categoria_id) REFERENCES tarifa_subcategorias(id,categoria_id));
    CREATE INDEX IF NOT EXISTS tarifa_por_categoria ON tarifa_servicios(categoria_id,subcategoria_id,nombre_clave);
    CREATE INDEX IF NOT EXISTS tarifa_por_estado ON tarifa_servicios(activo,nombre_clave);
    CREATE INDEX IF NOT EXISTS tarifa_por_nombre ON tarifa_servicios(nombre_clave);
    CREATE TABLE IF NOT EXISTS tarifa_busqueda(
        servicio_id INTEGER NOT NULL REFERENCES tarifa_servicios(id), token TEXT NOT NULL, PRIMARY KEY(servicio_id,token));
    CREATE INDEX IF NOT EXISTS tarifa_por_token ON tarifa_busqueda(token,servicio_id);
    CREATE TABLE IF NOT EXISTS tarifa_historial(
        auditoria_id INTEGER NOT NULL REFERENCES seg_auditoria(id),
        servicio_id INTEGER NOT NULL REFERENCES tarifa_servicios(id), campo TEXT NOT NULL,
        anterior INTEGER, nuevo INTEGER, PRIMARY KEY(auditoria_id,campo));
    CREATE INDEX IF NOT EXISTS tarifa_historial_servicio ON tarifa_historial(servicio_id,auditoria_id);
    CREATE TRIGGER IF NOT EXISTS tarifa_historial_no_editar BEFORE UPDATE ON tarifa_historial
      BEGIN SELECT RAISE(ABORT,'Historial de tarifas inmutable'); END;
    CREATE TRIGGER IF NOT EXISTS tarifa_historial_no_borrar BEFORE DELETE ON tarifa_historial
      BEGIN SELECT RAISE(ABORT,'Historial de tarifas inmutable'); END;
    CREATE TRIGGER IF NOT EXISTS tarifa_historial_no_reemplazar BEFORE INSERT ON tarifa_historial
      WHEN EXISTS(SELECT 1 FROM tarifa_historial WHERE auditoria_id=NEW.auditoria_id AND campo=NEW.campo)
      BEGIN SELECT RAISE(ABORT,'Historial de tarifas inmutable'); END;
    CREATE TABLE IF NOT EXISTS tarifa_valoracion_lineas(
        id TEXT PRIMARY KEY, orden_id INTEGER NOT NULL REFERENCES eco_valoraciones(orden_id),
        servicio_id INTEGER NOT NULL REFERENCES tarifa_servicios(id));
    CREATE INDEX IF NOT EXISTS tarifa_lineas_orden ON tarifa_valoracion_lineas(orden_id);
    CREATE INDEX IF NOT EXISTS tarifa_lineas_servicio ON tarifa_valoracion_lineas(servicio_id);
    CREATE TABLE IF NOT EXISTS tarifa_lotes(
        lote TEXT PRIMARY KEY, huella TEXT NOT NULL, origen TEXT NOT NULL,
        importado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS tarifa_condiciones(
        servicio_id INTEGER PRIMARY KEY REFERENCES tarifa_servicios(id),
        modalidad TEXT NOT NULL CHECK(modalidad IN ('fijo','desde','presupuesto')),
        referencia TEXT NOT NULL DEFAULT '', condiciones TEXT NOT NULL DEFAULT '', unidad TEXT NOT NULL DEFAULT '',
        lote TEXT REFERENCES tarifa_lotes(lote));
    """)
    db.execute("BEGIN IMMEDIATE")
    if db.execute("SELECT 1 FROM tarifa_servicios LIMIT 1").fetchone():
        return
    for prefijo, categoria, unidad, servicios in INICIAL:
        categoria_id = db.execute("INSERT INTO tarifa_categorias(nombre,clave) VALUES (?,?)",
                                  (categoria, clave(categoria))).lastrowid
        for i, (nombre, palabras, *nota) in enumerate(servicios, 1):
            guardar(db, dict(codigo=f"{prefijo}-{i:03d}", nombre=nombre, categoria_id=categoria_id,
                             descripcion=nombre, palabras=palabras, unidad=unidad,
                             iva=2100, activo=not nota, observaciones=nota[0] if nota else "",
                             subcategoria_id=None, precio_publico=None, precio_taller=None))


CONSULTA = """SELECT s.*, c.nombre AS categoria, sub.nombre AS subcategoria,
             coalesce(t.modalidad,'fijo') AS modalidad,coalesce(t.referencia,'') AS referencia_comercial,
             coalesce(t.condiciones,'') AS condiciones_comerciales,coalesce(nullif(t.unidad,''),s.unidad) AS unidad_comercial,
             l.origen AS origen_tarifa,l.importado AS fecha_tarifa
             FROM tarifa_servicios s JOIN tarifa_categorias c ON c.id=s.categoria_id
             LEFT JOIN tarifa_subcategorias sub ON sub.id=s.subcategoria_id
             LEFT JOIN tarifa_condiciones t ON t.servicio_id=s.id LEFT JOIN tarifa_lotes l ON l.lote=t.lote"""


def publicar(fila):
    datos = dict(fila)
    for campo in ("codigo_clave", "nombre_clave"):
        datos.pop(campo)
    for tarifa in TARIFAS:
        base = datos["precio_" + tarifa]
        datos["total_" + tarifa] = None if base is None else base + economia.centimos(Decimal(base)*datos["iva"]/1000000)
    return datos


def leer(db, servicio):
    return db.execute(CONSULTA+" WHERE s.id=?", (servicio,)).fetchone()


def filtrar(db, args, tarifa, limite=None):
    precio = "s.precio_" + tarifa
    ordenes = {"categoria":"c.clave,s.nombre_clave", "nombre":"s.nombre_clave",
               "precio":f"{precio} IS NULL,{precio},s.nombre_clave"}
    orden = ordenes.get(args.get("orden", "categoria"))
    estado = args.get("estado", "todos")
    if orden is None or estado not in {"todos", "activos", "inactivos"}:
        raise ValueError("Filtro de catálogo no válido.")
    filtros, parametros = [], []
    if estado != "todos":
        filtros.append("s.activo=?")
        parametros.append(estado == "activos")
    if args.get("pendiente") == "1":
        filtros.append(f"{precio} IS NULL")
    if args.get("categoria"):
        filtros.append("s.categoria_id=?")
        parametros.append(args["categoria"])
    tokens = clave(args.get("q", "")[:120]).split()[:12]
    codigo = "".join(tokens)
    if codigo and db.execute("SELECT 1 FROM tarifa_servicios WHERE codigo_clave=?",(codigo,)).fetchone():
        filtros.append("s.codigo_clave=?")
        parametros.append(codigo)
    elif tokens:
        seleccion = " INTERSECT ".join("SELECT servicio_id FROM tarifa_busqueda WHERE token>=? AND token<?" for _ in tokens)
        filtros.append(f"s.id IN ({seleccion})")
        parametros.extend(v for t in tokens for v in (t,t+chr(0x10ffff)))
    where = (" WHERE " + " AND ".join(filtros)) if filtros else ""
    limite_sql = ""
    if limite is not None:
        limite_sql = " LIMIT ?"
        parametros.append(limite)
    return [publicar(f) for f in db.execute(CONSULTA+where+f" ORDER BY {orden},s.id"+limite_sql, parametros)]


def tarifa_cliente(tipo):
    if tipo not in {"particular","taller","empresa"}:
        raise ValueError("Tipo de cliente no válido.")
    return "taller" if tipo == "taller" else "publico"


def cotizacion(fila, tipo):
    tarifa = tarifa_cliente(tipo)
    modalidad = fila["modalidad"]
    return {"servicio_id":fila["id"],"codigo":fila["codigo"],
            "concepto":fila["descripcion"] or fila["referencia_comercial"] or fila["nombre"],
            "unidad":fila["unidad_comercial"],"tarifa":tarifa,"precio":economia.euros(fila["precio_"+tarifa]) or None,
            "tasa":economia.euros(fila["iva"]),"revision":fila["revision"],"modalidad":modalidad,
            "orientativa":bool(fila["origen_tarifa"]),"condiciones":fila["condiciones_comerciales"]}


def preparar_lineas(db, entradas, anteriores, tipo, permite_ajuste):
    if not isinstance(entradas,list) or not 1<=len(entradas)<=100 or any(not isinstance(l,dict) for l in entradas):
        raise ValueError("Incluye entre 1 y 100 conceptos válidos.")
    guardadas = {l["catalogo"]["linea"]:l for l in anteriores if "catalogo" in l}
    valores, snapshots, usados = [], [], set()
    for entrada in entradas:
        servicio = entrada.get("servicio_id")
        identificador = entrada.get("catalogo_linea")
        if not servicio and not identificador:
            valores.append(entrada)
            snapshots.append(None)
            continue
        if type(servicio) is not int or not 0<servicio<2**63:
            raise ValueError("Identificador de servicio no válido.")
        if identificador:
            if not isinstance(identificador,str) or identificador not in guardadas or identificador in usados:
                raise ValueError("La línea del catálogo no pertenece a esta valoración.")
            anterior = guardadas[identificador]
            snapshot = anterior["catalogo"]
            if servicio != snapshot["servicio_id"]:
                raise ValueError("Vuelve a seleccionar el servicio para sustituir esta línea.")
            referencia = anterior["precio"]
            usados.add(identificador)
        else:
            fila = leer(db,servicio)
            if not fila or not fila["activo"]:
                raise economia.Conflicto("El servicio ya no está disponible para nuevas valoraciones.")
            if type(entrada.get("catalogo_revision")) is not int or fila["revision"]!=entrada["catalogo_revision"]:
                raise economia.Conflicto("El catálogo ha cambiado. Selecciona de nuevo el servicio antes de guardar.")
            snapshot = cotizacion(fila,tipo) | {"linea":uuid4().hex}
            if entrada.get("catalogo_tarifa",snapshot["tarifa"])!=snapshot["tarifa"]:
                raise economia.Conflicto("Cambió el tipo de cliente. Selecciona de nuevo el servicio.")
            referencia = None if snapshot["modalidad"] == "presupuesto" else snapshot["precio"]
        propuesto = entrada.get("precio")
        if propuesto in (None,""):
            if referencia is None:
                raise ValueError(f"{snapshot['codigo']} está pendiente. Introduce el precio manual para esta orden.")
            propuesto = referencia
        if referencia is not None and economia.numero(propuesto,1000000,4)!=Decimal(referencia) and not permite_ajuste:
            raise PermissionError("Tu perfil no autoriza ajustar una tarifa ya determinada.")
        valores.append(entrada | {"concepto":snapshot["concepto"],"tasa":snapshot["tasa"],"precio":propuesto})
        snapshots.append(snapshot)
    return valores,snapshots


def validar(db, datos, anterior=None):
    campos = dict(anterior) if anterior else {"subcategoria_id":None, "descripcion":"", "palabras":"",
             "observaciones":"", "precio_publico":None, "precio_taller":None, "iva":2100, "activo":1}
    for campo, limite, requerido in (("codigo",32,True),("nombre",150,True),("unidad",40,True),
            ("descripcion",250,False),("palabras",300,False),("observaciones",500,False)):
        campos[campo] = economia.campo(datos.get(campo,campos.get(campo)),limite,requerido)
    campos["codigo"] = campos["codigo"].upper()
    if not re.fullmatch(r"[A-Z0-9]+(?:[./_-][A-Z0-9]+)*", campos["codigo"]):
        raise ValueError("Usa letras, números y separadores en el código de servicio.")
    for campo in ("categoria_id","subcategoria_id"):
        campos[campo] = datos.get(campo,campos.get(campo))
        if (campo == "categoria_id" or campos[campo] is not None) and (
            type(campos[campo]) is not int or not 0 < campos[campo] < 2**63
        ):
            raise ValueError("Selecciona una categoría y subcategoría válidas.")
    if not db.execute("SELECT 1 FROM tarifa_categorias WHERE id=?", (campos["categoria_id"],)).fetchone():
        raise ValueError("La categoría no existe.")
    if campos["subcategoria_id"] is not None and not db.execute("SELECT 1 FROM tarifa_subcategorias WHERE id=? AND categoria_id=?",
                                        (campos["subcategoria_id"],campos["categoria_id"])).fetchone():
        raise ValueError("La subcategoría no pertenece a la categoría.")
    for campo in ("precio_publico","precio_taller"):
        if campo in datos:
            valor = datos[campo]
            campos[campo] = None if valor in ("",None) else economia.centimos(economia.numero(valor,1000000))
    if "iva" in datos:
        campos["iva"] = economia.centimos(economia.numero(datos["iva"],100))
    if "activo" in datos:
        if type(datos["activo"]) is not bool:
            raise ValueError("Estado del servicio no válido.")
        campos["activo"] = datos["activo"]
    return {campo:campos[campo] for campo in CAMPOS}


def guardar(db, datos, anterior=None):
    datos = datos | {"codigo_clave":clave(datos["codigo"]).replace(" ",""),"nombre_clave":clave(datos["nombre"])}
    if anterior:
        servicio = anterior["id"]
        db.execute(f"""UPDATE tarifa_servicios SET {','.join(k+'=?' for k in datos)}, revision=revision+1,
                      modificado=CURRENT_TIMESTAMP WHERE id=?""", (*datos.values(),servicio))
    else:
        servicio = db.execute(f"INSERT INTO tarifa_servicios({','.join(datos)}) VALUES ({','.join('?' for _ in datos)})",
                              tuple(datos.values())).lastrowid
    indexar(db,servicio)
    return servicio


def configurar(app, conexion):
    bp = Blueprint("catalogo", __name__)

    @bp.before_request
    def permiso():
        if request.method not in {"GET","HEAD","OPTIONS"} and g.usuario["perfil"] != "administrador":
            return jsonify(error="Solo Administración puede modificar el catálogo."),403

    @bp.errorhandler(ValueError)
    def entrada_invalida(exc):
        return jsonify(error=str(exc)),409 if isinstance(exc,economia.Conflicto) else 400

    @bp.errorhandler(sqlite3.IntegrityError)
    def restriccion(_):
        return jsonify(error="El código de servicio o el nombre de la categoría ya existe."),409

    def cuerpo():
        datos = request.get_json(silent=True)
        if not isinstance(datos,dict):
            raise ValueError("Datos de catálogo no válidos.")
        return datos

    def tarifa():
        valor = request.args.get("tarifa","publico")
        if valor not in TARIFAS:
            raise ValueError("Tarifa no válida.")
        return valor

    @bp.get("/precios-unitarios")
    def portada():
        return render_template("catalogo.html")

    @bp.get("/api/catalogo/servicios")
    def servicios():
        with closing(conexion()) as db:
            tipo = request.args.get("tipo_cliente")
            return jsonify(filtrar(db,request.args,tarifa_cliente(tipo) if tipo else tarifa()))

    @bp.get("/api/catalogo/servicios/<int:servicio>")
    def ficha(servicio):
        with closing(conexion()) as db:
            fila = leer(db,servicio)
            if not fila:
                return jsonify(error="Servicio no encontrado."),404
            tipo = request.args.get("tipo_cliente")
            elegida = tarifa_cliente(tipo) if tipo else tarifa()
            datos = publicar(fila)
            return jsonify(datos | {"tarifa":elegida,"precio":datos["precio_"+elegida],
                                    "total":datos["total_"+elegida]})

    @bp.get("/api/catalogo/categorias")
    def categorias():
        with closing(conexion()) as db:
            return jsonify(categorias=[dict(f) for f in db.execute("SELECT id,nombre FROM tarifa_categorias ORDER BY clave")],
                           subcategorias=[dict(f) for f in db.execute("SELECT id,categoria_id,nombre FROM tarifa_subcategorias ORDER BY clave")])

    @bp.post("/api/catalogo/categorias")
    def crear_categoria():
        datos = cuerpo()
        nombre = economia.campo(datos.get("nombre"),100)
        padre = datos.get("categoria_id")
        with closing(conexion()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if padre is None:
                id_ = db.execute("INSERT INTO tarifa_categorias(nombre,clave) VALUES (?,?)",(nombre,clave(nombre))).lastrowid
            else:
                if type(padre) is not int or not 0<padre<2**63 or not db.execute(
                    "SELECT 1 FROM tarifa_categorias WHERE id=?",(padre,)).fetchone():
                    raise ValueError("Selecciona la categoría principal.")
                id_ = db.execute("INSERT INTO tarifa_subcategorias(categoria_id,nombre,clave) VALUES (?,?,?)",
                                 (padre,nombre,clave(nombre))).lastrowid
            economia.auditar(db,"crear_subcategoria" if padre else "crear_categoria","catalogo",id_)
        return jsonify(id=id_,nombre=nombre,categoria_id=padre),201

    @bp.post("/api/catalogo/servicios")
    @bp.put("/api/catalogo/servicios/<int:servicio>")
    def escribir(servicio=None):
        datos = cuerpo()
        with closing(conexion()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            anterior = leer(db,servicio) if servicio is not None else None
            if servicio is not None and not anterior:
                return jsonify(error="Servicio no encontrado."),404
            if anterior and (type(datos.get("revision")) is not int or datos["revision"]!=anterior["revision"]):
                raise economia.Conflicto("Otro usuario modificó el servicio. Recarga sus datos antes de guardar.")
            actual = validar(db,datos,anterior)
            modalidad = datos.get("modalidad",anterior["modalidad"] if anterior else "fijo")
            if not isinstance(modalidad,str) or modalidad not in MODALIDADES:
                raise ValueError("Selecciona una modalidad de precio válida.")
            if anterior and modalidad==anterior["modalidad"] and all(anterior[k]==v for k,v in actual.items()):
                return jsonify(publicar(anterior))
            id_ = guardar(db,actual,anterior)
            if modalidad != (anterior["modalidad"] if anterior else "fijo"):
                db.execute("""INSERT INTO tarifa_condiciones(servicio_id,modalidad) VALUES (?,?)
                              ON CONFLICT(servicio_id) DO UPDATE SET modalidad=excluded.modalidad""",(id_,modalidad))
            cambios = [(k,anterior[k] if anterior else None,actual[k]) for k in ("precio_publico","precio_taller","iva")
                       if actual[k] != (anterior[k] if anterior else None)]
            operacion = "crear_servicio" if not anterior else "modificar_tarifa" if cambios else "modificar_servicio"
            evento = economia.auditar(db,operacion,"servicios",id_)
            db.executemany("INSERT INTO tarifa_historial VALUES (?,?,?,?,?)",
                           ((evento,id_,k,a,n) for k,a,n in cambios))
            return jsonify(publicar(leer(db,id_))),200 if anterior else 201

    @bp.get("/api/catalogo/servicios/<int:servicio>/historial")
    def historial(servicio):
        if g.usuario["perfil"]!="administrador":
            return jsonify(error="Solo Administración puede consultar el historial de tarifas."),403
        with closing(conexion()) as db:
            return jsonify([dict(f) for f in db.execute("""SELECT h.campo,h.anterior,h.nuevo,a.fecha_utc AS fecha,u.nombre AS usuario
                FROM tarifa_historial h JOIN seg_auditoria a ON a.id=h.auditoria_id LEFT JOIN seg_usuarios u ON u.id=a.usuario_id
                WHERE h.servicio_id=? ORDER BY a.id DESC,h.campo""",(servicio,))])

    @bp.get("/api/catalogo/tarifas.<formato>")
    def exportar(formato):
        elegida = tarifa()
        with closing(conexion()) as db:
            servicios_ = filtrar(db,request.args,elegida)
        filas=[["Código","Servicio","Categoría / subcategoría","Unidad","Base","IVA %","Total","Estado y modalidad"]]
        for s in servicios_:
            base, total = s["precio_"+elegida], s["total_"+elegida]
            filas.append([s["codigo"],s["referencia_comercial"] or s["nombre"],
                          " / ".join(filter(None,[s["categoria"],s["subcategoria"]])),s["unidad_comercial"],
                          economia.euros(base),economia.euros(s["iva"]),economia.euros(total),
                          " · ".join(filter(None,["Activo" if s["activo"] else "Inactivo",MODALIDADES[s["modalidad"]],
                              "Pendiente" if base is None else "", "Orientativo" if s["origen_tarifa"] else ""]))])
        notas = sorted({s["condiciones_comerciales"] for s in servicios_ if s["condiciones_comerciales"]})
        if any(s["origen_tarifa"] for s in servicios_):
            notas.insert(0,"Las tarifas identificadas como orientativas están pendientes de aprobación definitiva.")
        return economia.exportacion(formato,"Precios unitarios · "+TARIFAS[elegida],filas,notas,"precios-"+elegida)

    @app.cli.command("catalogo-importar-tarifas")
    @click.argument("archivo",type=click.Path(exists=True,dir_okay=False,path_type=Path))
    def importar_tarifas(archivo):
        """Incorpora un lote comercial local y verifica un respaldo antes de escribir."""
        from catalogo_lotes import importar_con_respaldo
        try:
            resultado = importar_con_respaldo(conexion,archivo)
        except (ValueError,OSError,sqlite3.Error) as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(resultado)

    app.register_blueprint(bp)
