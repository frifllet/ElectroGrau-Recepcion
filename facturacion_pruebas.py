"""Circuito de facturación de prueba, separado de libros y pagos operativos."""

import json
import re
from calendar import monthrange
import sqlite3
from contextlib import closing, contextmanager
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from flask import Blueprint, g, jsonify, render_template, request, send_file

import economia


AVISO = "FACTURA DE PRUEBA · SIN VALIDEZ FISCAL"


@contextmanager
def almacen(base, escritura=False):
    ruta = Path(base).resolve().parent / "facturacion_pruebas.sqlite3"
    if ruta == Path(base).resolve():
        raise ValueError("La facturación de prueba requiere una base independiente.")
    with closing(sqlite3.connect(ruta, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS documentos(
            id INTEGER PRIMARY KEY, serie TEXT NOT NULL, ejercicio INTEGER NOT NULL,
            numero INTEGER, fecha TEXT NOT NULL, contenido TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
            autor INTEGER NOT NULL, rectifica INTEGER REFERENCES documentos(id),
            cobrado INTEGER NOT NULL DEFAULT 0, pdf BLOB, UNIQUE(serie,ejercicio,numero))""")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS ordenes_emitidas(
                orden_id INTEGER PRIMARY KEY, documento_id INTEGER NOT NULL REFERENCES documentos(id));
            CREATE TRIGGER IF NOT EXISTS documentos_inmutables
            BEFORE UPDATE ON documentos WHEN OLD.numero IS NOT NULL
            BEGIN SELECT RAISE(ABORT,'Documento emitido'); END;
            CREATE TRIGGER IF NOT EXISTS documentos_no_borrables
            BEFORE DELETE ON documentos WHEN OLD.numero IS NOT NULL
            BEGIN SELECT RAISE(ABORT,'Documento emitido'); END;
        """)
        if escritura:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
        yield db


def identificacion(datos):
    if not isinstance(datos, dict):
        raise ValueError("Faltan datos de identificación.")
    return {campo:economia.campo(datos.get(campo),limite)
            for campo,limite in (("nombre",150),("nif",24),("domicilio",250))}


def abrir_registro(db, id_):
    fila = db.execute("SELECT * FROM documentos WHERE id=?", (id_,)).fetchone()
    if fila is None:
        raise LookupError("Documento de prueba no encontrado.")
    return dict(fila)


def presentar(fila):
    contenido = json.loads(fila["contenido"])
    salida = {k:v for k,v in fila.items() if k not in {"contenido","pdf"}}
    salida["referencia"] = (f'{fila["serie"]}-{fila["ejercicio"]}-{fila["numero"]:05d}'
                            if fila["numero"] else f'Borrador {fila["id"]}')
    salida["saldo"] = contenido["total"] - fila["cobrado"]
    return salida | contenido | {"aviso": AVISO}


def pdf_prueba(d):
    filas=[["Concepto","Cantidad","Unitario","Descuento %","IVA %","Base","IVA","Total"],
           *([l["concepto"],l["cantidad"],l["precio"],l["descuento"],l["tasa"],
              *[economia.euros(l[k]) for k in ("base","iva","total")]] for l in d["lineas"])]
    detalle=[AVISO,d["fecha"],"ElectroGrau Gestión · "+d["emisor"]["nombre"],
             d["emisor"]["nif"]+" · "+d["emisor"]["domicilio"],
             "Cliente: "+d["cliente"]["nombre"]+" · "+d["cliente"]["nif"],
             d["cliente"]["domicilio"],"Pago: "+d["forma"]+" · Vencimiento: "+d["vence"],
             "Base: "+economia.euros(d["base"])+" € · IVA: "+economia.euros(d["iva"])+" €",
             "Total: "+economia.euros(d["total"])+" €"]
    if d["rectifica"]:
        detalle.append("Rectifica el documento de prueba #"+str(d["rectifica"])+" · "+d["motivo"])
    return economia.exportacion("pdf",d["referencia"],filas,detalle,nombre=d["referencia"].replace(" ","-"))


def configurar(app, conexion):
    bp = Blueprint("facturacion", __name__)

    @bp.errorhandler(ValueError)
    def invalido(error):
        return jsonify(error=str(error)),400

    @bp.errorhandler(LookupError)
    def inexistente(error):
        return jsonify(error=str(error)),404

    @bp.errorhandler(sqlite3.IntegrityError)
    def conflicto(_):
        return jsonify(error="El documento está protegido o la operación ya estaba registrada."),409

    @bp.before_request
    def limitado():
        if g.usuario["perfil"]!="administrador":
            return jsonify(error="Acceso reservado a Administración."),403

    def base():
        return app.config["DATABASE"]

    def entrada():
        datos=request.get_json(silent=True)
        if not isinstance(datos,dict):
            raise ValueError("Indica los datos del documento de prueba.")
        return datos

    def recuperar_ordenes(ids):
        if not isinstance(ids,list) or not 1<=len(ids)<=100 or any(type(id_) is not int or id_<=0 for id_ in ids) or len(set(ids))!=len(ids):
            raise ValueError("Selecciona entre una y cien órdenes distintas.")
        marcadores=",".join("?" for _ in ids)
        with closing(conexion()) as db:
            filas=db.execute(f"""SELECT o.id,o.numero,o.cliente_id,c.nombre,c.nif,c.domicilio,c.tipo AS tipo_cliente,v.lineas
                FROM ordenes o JOIN clientes c ON o.cliente_id=c.id JOIN eco_valoraciones v ON v.orden_id=o.id
                WHERE o.id IN ({marcadores}) ORDER BY o.id""",ids).fetchall()
        if len(filas)!=len(ids) or len({f["cliente_id"] for f in filas})!=1:
            raise ValueError("Las órdenes deben estar valoradas y pertenecer al mismo cliente.")
        datos=filas[0]
        conceptos=[]
        for fila in filas:
            conceptos.extend({k:l[k] for k in ("tipo","concepto","cantidad","precio","descuento","tasa")}
                             for l in json.loads(fila["lineas"]))
        return dict(cliente={k:datos[k] for k in ("nombre","nif","domicilio")},lineas=conceptos,
                    referencias=[f["numero"] for f in filas],tipo_cliente=datos["tipo_cliente"])

    @bp.post("/api/facturacion-pruebas/ordenes")
    def origenes():
        return jsonify(recuperar_ordenes(entrada().get("ordenes")))

    @bp.get("/facturacion-pruebas")
    def portada():
        return render_template("facturacion_pruebas.html",aviso=AVISO,formas=economia.FORMAS)

    def intervalo():
        args=request.args
        desde=hasta=None
        if args.get("ejercicio"):
            ano=int(args["ejercicio"])
            trimestre=args.get("trimestre",type=int)
            if trimestre and not 1<=trimestre<=4:
                raise ValueError("Trimestre no válido.")
            m=1 if not trimestre else 3*trimestre-2
            ultimo=12 if not trimestre else m+2
            desde,hasta=date(ano,m,1).isoformat(),date(ano,ultimo,monthrange(ano,ultimo)[1]).isoformat()
        if args.get("mes"):
            desde,hasta=economia.periodo_mes(args["mes"])
        if args.get("semana"):
            if not re.fullmatch(r"[0-9]{4}-W[0-9]{2}",args["semana"]):
                raise ValueError("Semana no válida.")
            ano,semana=map(int,args["semana"].split("-W"))
            desde,hasta=(date.fromisocalendar(ano,semana,d).isoformat() for d in (1,7))
        if args.get("dia"):
            desde=hasta=args["dia"]
        desde=args.get("desde") or desde
        hasta=args.get("hasta") or hasta
        if desde:
            desde=economia.fecha_iso(desde)
        if hasta:
            hasta=economia.fecha_iso(hasta)
        if desde and hasta and desde>hasta:
            raise ValueError("El intervalo no es válido.")
        return desde,desde,hasta,hasta

    def listado(db,emitidas=False):
        filas=db.execute("""SELECT * FROM documentos
                           WHERE (? IS NULL OR fecha>=?) AND (? IS NULL OR fecha<=?)
                           AND (?=0 OR numero IS NOT NULL) ORDER BY id DESC""",(*intervalo(),emitidas))
        args=request.args
        cliente=(args.get("cliente") or "").strip().casefold()
        serie=args.get("serie")
        numero=args.get("numero")
        tipo=args.get("tipo_cliente")
        estado=args.get("estado")
        for fila in filas:
            d=presentar(dict(fila))
            if (cliente and cliente not in d["cliente"]["nombre"].casefold()
                or serie and serie!=d["serie"] or numero and numero.lstrip("0")!=str(d["numero"])
                or tipo and tipo!=d.get("tipo_cliente")):
                continue
            estado_real=("borrador" if d["numero"] is None else "rectificativa" if d["rectifica"] else
                         "cobrada" if d["saldo"]==0 else "pendiente")
            if not estado or estado==estado_real:
                yield fila

    @bp.get("/api/facturacion-pruebas")
    def listar():
        with almacen(base()) as db:
            return jsonify([presentar(dict(fila)) for fila in listado(db)])

    @bp.get("/api/facturacion-pruebas/historico.<formato>")
    def exportar_historial(formato):
        if formato not in {"csv","xlsx","zip"}:
            raise ValueError("Formato de exportación desconocido.")
        with almacen(base()) as db:
            registros=[dict(fila) for fila in listado(db,True)]
        documentos=[presentar(registro) for registro in registros]
        filas=[["Documento","Fecha","Cliente","NIF","Base","IVA","Total","Cobrado","Saldo"]]
        for d in documentos:
            filas.append([d["referencia"],d["fecha"],d["cliente"]["nombre"],d["cliente"]["nif"],
                          *[economia.euros(d[k]) for k in ("base","iva","total","cobrado","saldo")]])
        detalle=[AVISO,"Documentos: "+str(len(documentos)),
                 " · ".join(k.capitalize()+" "+economia.euros(sum(d[k] for d in documentos))+" €"
                            for k in ("base","iva","total","cobrado","saldo"))]
        if formato!="zip":
            return economia.exportacion(formato,"Histórico de pruebas",filas,detalle,nombre="facturacion-pruebas")
        salida=BytesIO()
        with ZipFile(salida,"w") as zip_:
            csv=economia.exportacion("csv","Histórico de pruebas",filas,detalle)
            csv.direct_passthrough=False
            zip_.writestr("facturacion-pruebas.csv",csv.get_data())
            for d,registro in zip(documentos,registros):
                zip_.writestr(d["referencia"]+".pdf",registro["pdf"])
        salida.seek(0)
        return send_file(salida,mimetype="application/zip",as_attachment=True,download_name="facturacion-pruebas.zip")

    @bp.post("/api/facturacion-pruebas")
    @bp.put("/api/facturacion-pruebas/<int:id_>")
    def borrador(id_=None):
        datos=entrada()
        fecha=economia.fecha_iso(datos.get("fecha"))
        emisor=identificacion(datos.get("emisor"))
        ordenes=datos.get("ordenes",[])
        origen=recuperar_ordenes(ordenes) if ordenes else None
        receptor=identificacion(origen["cliente"] if origen else datos.get("cliente"))
        tipo_cliente=origen["tipo_cliente"] if origen else datos.get("tipo_cliente") or "particular"
        if tipo_cliente not in ("particular","taller","empresa"):
            raise ValueError("Tipo de cliente no válido.")
        modo=economia.forma(datos.get("forma"))
        plazo=datos.get("plazo",0)
        if type(plazo) is not int or not 0<=plazo<=365:
            raise ValueError("El plazo debe estar entre 0 y 365 días.")
        lineas,totales=economia.calcular(origen["lineas"] if origen else datos.get("lineas"))
        if not lineas or totales["total"]<=0:
            raise ValueError("Introduce conceptos con un total positivo.")
        contenido=dict(emisor=emisor,cliente=receptor,forma=modo,plazo=plazo,lineas=lineas,
                       vence=(date.fromisoformat(fecha)+timedelta(days=plazo)).isoformat(),
                       ordenes=ordenes,referencias=origen["referencias"] if origen else [],
                       tipo_cliente=tipo_cliente,**totales)
        with almacen(base(),True) as db:
            if id_ is None:
                id_=db.execute("""INSERT INTO documentos(serie,ejercicio,fecha,contenido,autor)
                             VALUES ('PRUEBA',?,?,?,?)""",
                             (int(fecha[:4]),fecha,json.dumps(contenido),g.usuario["id"])).lastrowid
                estado=201
            else:
                actual=abrir_registro(db,id_)
                if actual["numero"] is not None or actual["revision"]!=datos.get("revision") or actual["rectifica"]:
                    return jsonify(error="El documento ya se emitió o cambió desde que se abrió."),409
                db.execute("UPDATE documentos SET fecha=?,ejercicio=?,contenido=?,revision=revision+1 WHERE id=?",
                           (fecha,int(fecha[:4]),json.dumps(contenido),id_))
                estado=200
            return jsonify(presentar(abrir_registro(db,id_))),estado

    @bp.post("/api/facturacion-pruebas/<int:id_>/emitir")
    def emitir(id_):
        datos=entrada()
        with almacen(base(),True) as db:
            fila=abrir_registro(db,id_)
            if fila["numero"] is not None:
                return jsonify(presentar(fila))
            if datos.get("revision")!=fila["revision"]:
                return jsonify(error="El borrador cambió desde que se abrió."),409
            documento=presentar(fila)
            if not fila["rectifica"]:
                db.executemany("INSERT INTO ordenes_emitidas VALUES (?,?)",
                               ((orden,id_) for orden in documento["ordenes"]))
            cobro=documento["total"] if datos.get("cobrar") is True and not fila["rectifica"] else 0
            numero=db.execute("SELECT COALESCE(MAX(numero),0)+1 FROM documentos WHERE serie=? AND ejercicio=?",
                              (fila["serie"],fila["ejercicio"])).fetchone()[0]
            pdf=pdf_prueba(presentar(fila|{"numero":numero,"cobrado":cobro}))
            pdf.direct_passthrough=False
            db.execute("UPDATE documentos SET numero=?,cobrado=?,pdf=?,revision=revision+1 WHERE id=?",
                       (numero,cobro,pdf.get_data(),id_))
            return jsonify(presentar(abrir_registro(db,id_)))

    @bp.post("/api/facturacion-pruebas/<int:id_>/rectificar")
    def rectificar(id_):
        motivo=economia.campo(entrada().get("motivo"),350)
        with almacen(base(),True) as db:
            original=abrir_registro(db,id_)
            if original["numero"] is None or original["rectifica"]:
                raise ValueError("Selecciona una factura original de prueba emitida.")
            if db.execute("SELECT 1 FROM documentos WHERE rectifica=?",(id_,)).fetchone():
                return jsonify(error="Ya existe una rectificación de esta factura de prueba."),409
            contenido=json.loads(original["contenido"])
            fecha=date.today().isoformat()
            contenido.update(motivo=motivo,vence=fecha)
            for datos in (contenido,*contenido["lineas"]):
                for clave in ("base","iva","total"):
                    datos[clave]=-datos[clave]
            nuevo=db.execute("""INSERT INTO documentos(serie,ejercicio,fecha,contenido,autor,rectifica)
                               VALUES ('RECT-PRUEBA',?,?,?,?,?)""",
                            (int(fecha[:4]),fecha,json.dumps(contenido),g.usuario["id"],id_)).lastrowid
            return jsonify(presentar(abrir_registro(db,nuevo))),201

    @bp.get("/facturacion-pruebas/<int:id_>/documento")
    def documento(id_):
        with almacen(base()) as db:
            datos=presentar(abrir_registro(db,id_))
        return render_template("factura_prueba_documento.html",d=datos,euros=economia.euros)

    @bp.get("/api/facturacion-pruebas/<int:id_>.pdf")
    def documento_pdf(id_):
        with almacen(base()) as db:
            fila=abrir_registro(db,id_)
        d=presentar(fila)
        if fila["pdf"]:
            return send_file(BytesIO(fila["pdf"]),mimetype="application/pdf",as_attachment=True,
                             download_name=d["referencia"]+".pdf")
        return pdf_prueba(d)

    app.register_blueprint(bp)
