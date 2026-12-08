"""Valoraciones y seguimiento económico. Los importes persistidos son céntimos."""
import csv
import io
import json
import os
import re
import sqlite3
from calendar import monthrange
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from flask import Blueprint, g, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.exceptions import RequestEntityTooLarge
import seguridad


FORMAS = ("Efectivo","Tarjeta","Transferencia","Domiciliación bancaria","Otros")
TIPOS = ("servicio","mano de obra","material","externo")
PERMISOS = ("valoracion","liquidaciones","cobros","gastos","informes")
PERMISOS_ASIGNABLES = (*PERMISOS,"ajustar_tarifas")
CENTIMO = Decimal(".01")


def inicializar(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS eco_permisos(
        usuario_id INTEGER REFERENCES seg_usuarios(id), alcance TEXT NOT NULL, PRIMARY KEY(usuario_id,alcance));
    CREATE TABLE IF NOT EXISTS eco_preferencias(
        cliente_id INTEGER PRIMARY KEY REFERENCES clientes(id), modo TEXT NOT NULL,
        forma TEXT NOT NULL, plazo INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS eco_valoraciones(
        orden_id INTEGER PRIMARY KEY REFERENCES ordenes(id), lineas TEXT NOT NULL, observaciones TEXT NOT NULL,
        base INTEGER NOT NULL, iva INTEGER NOT NULL, total INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS eco_liquidaciones(
        id INTEGER PRIMARY KEY AUTOINCREMENT, cliente_id INTEGER NOT NULL REFERENCES clientes(id),
        periodo TEXT NOT NULL, preparada TEXT NOT NULL, datos TEXT NOT NULL, forma TEXT NOT NULL,
        plazo INTEGER NOT NULL, base INTEGER NOT NULL, iva INTEGER NOT NULL, total INTEGER NOT NULL,
        factura TEXT, fecha_factura TEXT, vence TEXT, archivo TEXT UNIQUE,
        UNIQUE(cliente_id,factura));
    CREATE TABLE IF NOT EXISTS eco_liquidacion_orden(
        orden_id INTEGER PRIMARY KEY REFERENCES ordenes(id),
        liquidacion_id INTEGER NOT NULL REFERENCES eco_liquidaciones(id));
    CREATE UNIQUE INDEX IF NOT EXISTS eco_factura_cliente ON eco_liquidaciones(cliente_id,factura COLLATE NOCASE);
    CREATE TABLE IF NOT EXISTS eco_cobros(
        id INTEGER PRIMARY KEY AUTOINCREMENT, liquidacion_id INTEGER NOT NULL REFERENCES eco_liquidaciones(id),
        fecha TEXT NOT NULL, importe INTEGER NOT NULL CHECK(importe>0), forma TEXT NOT NULL, referencia TEXT NOT NULL,
        intento TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS eco_gastos(
        id INTEGER PRIMARY KEY AUTOINCREMENT, proveedor TEXT NOT NULL, proveedor_clave TEXT NOT NULL,
        factura TEXT NOT NULL, factura_clave TEXT NOT NULL, fecha TEXT NOT NULL, concepto TEXT NOT NULL, categoria TEXT NOT NULL,
        base INTEGER NOT NULL, iva INTEGER NOT NULL, total INTEGER NOT NULL, pagado INTEGER NOT NULL,
        gestoria INTEGER NOT NULL, archivo TEXT UNIQUE, UNIQUE(proveedor_clave,factura_clave));
    CREATE TABLE IF NOT EXISTS eco_mandatos(
        id INTEGER PRIMARY KEY AUTOINCREMENT, cliente_id INTEGER NOT NULL REFERENCES clientes(id),
        referencia TEXT NOT NULL UNIQUE, firma TEXT NOT NULL, esquema TEXT NOT NULL,
        estado TEXT NOT NULL, protegido BLOB NOT NULL, ultimos TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS eco_remesas(
        id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS eco_remesa_lineas(
        liquidacion_id INTEGER PRIMARY KEY REFERENCES eco_liquidaciones(id),
        remesa_id INTEGER NOT NULL REFERENCES eco_remesas(id), mandato_id INTEGER NOT NULL REFERENCES eco_mandatos(id),
        importe INTEGER NOT NULL, vencimiento TEXT NOT NULL);
    """)


def campo(valor, limite, obligatorio=True):
    if not isinstance(valor,str) or len(valor)>limite or obligatorio and not valor.strip():
        raise ValueError("Revisa los campos obligatorios y su longitud.")
    return valor.strip()


def fecha_iso(valor):
    if not isinstance(valor,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",valor):
        raise ValueError("Introduce una fecha válida.")
    return date.fromisoformat(valor).isoformat()


def periodo_mes(periodo):
    if not isinstance(periodo,str) or not re.fullmatch(r"\d{4}-\d{2}",periodo):
        raise ValueError("Introduce un mes válido.")
    inicio=date.fromisoformat(periodo+"-01")
    return inicio.isoformat(),inicio.replace(day=monthrange(inicio.year,inicio.month)[1]).isoformat()


def numero(valor, maximo, decimales=2):
    if isinstance(valor,bool) or not isinstance(valor,(str,int)):
        raise ValueError("Escribe los importes como números decimales.")
    texto=str(valor).replace(",",".").strip()
    if not re.fullmatch(rf"\d{{1,9}}(?:\.\d{{1,{decimales}}})?",texto):
        raise ValueError("Número decimal no válido.")
    resultado=Decimal(texto)
    if resultado>maximo:
        raise ValueError("El importe o porcentaje supera el límite.")
    return resultado


def centimos(valor):
    return int(valor.quantize(CENTIMO,rounding=ROUND_HALF_UP)*100)


def calcular(lineas):
    if not isinstance(lineas,list) or not 1<=len(lineas)<=100:
        raise ValueError("Incluye entre 1 y 100 conceptos.")
    normalizadas=[]
    for linea in lineas:
        if not isinstance(linea,dict) or linea.get("tipo") not in TIPOS:
            raise ValueError("Tipo de concepto no válido.")
        cantidad=numero(linea.get("cantidad"),100000,3)
        precio=numero(linea.get("precio"),1000000,4)
        descuento=numero(linea.get("descuento","0"),100)
        tasa=numero(linea.get("tasa","0"),100)
        if cantidad==0:
            raise ValueError("La cantidad debe ser positiva.")
        base=centimos(cantidad*precio*(1-descuento/100))
        iva=centimos(Decimal(base)*tasa/10000)
        normalizadas.append(dict(tipo=linea["tipo"],concepto=campo(linea.get("concepto"),300),
            cantidad=str(cantidad),precio=str(precio),descuento=str(descuento),tasa=str(tasa),
            base=base,iva=iva,total=base+iva))
    return normalizadas,{clave:sum(l[clave] for l in normalizadas) for clave in ("base","iva","total")}


def acceso(db, usuario):
    if usuario["perfil"]=="administrador":
        return {*PERMISOS_ASIGNABLES,"banco","administrar"}
    if usuario["perfil"]!="recepcion":
        return set()
    return {f[0] for f in db.execute("SELECT alcance FROM eco_permisos WHERE usuario_id=?",(usuario["id"],))} & set(PERMISOS_ASIGNABLES)


def auditar(db, accion, recurso, id_=None):
    return db.execute("INSERT INTO seg_auditoria(usuario_id,operacion,recurso,recurso_id) VALUES (?,?,?,?)",
                      (g.usuario["id"],accion,recurso,id_)).lastrowid


def forma(valor):
    if valor not in FORMAS:
        raise ValueError("Forma de pago no válida.")
    return valor


def _fecha_orden(valor):
    return datetime.strptime(valor[:10],"%d/%m/%Y").date().isoformat()


def _pendientes(db):
    filas=db.execute("""SELECT o.id,o.numero,o.fecha,o.cliente_id,c.nombre,c.tipo,v.base,v.iva,v.total,
         (SELECT h.fecha FROM historial_ordenes h WHERE h.orden_id=o.id AND h.accion='Estado'
           AND h.detalle LIKE '%→ Finalizado' ORDER BY h.id DESC LIMIT 1) AS fin
         FROM ordenes o JOIN clientes c ON o.cliente_id=c.id LEFT JOIN eco_valoraciones v ON o.id=v.orden_id
         WHERE o.estado IN ('Finalizado','Archivado')
         AND NOT EXISTS(SELECT 1 FROM eco_liquidacion_orden e WHERE e.orden_id=o.id)""")
    return [dict(f)|{"fecha":_fecha_orden(f["fin"] or f["fecha"])} for f in filas]


def _facturas(db,hasta=None):
    resultado=[]
    for fila in db.execute("""SELECT l.*,c.nombre,c.tipo,COALESCE((SELECT SUM(importe) FROM eco_cobros
                       WHERE liquidacion_id=l.id AND (? IS NULL OR fecha<=?)),0) AS cobrado
                       FROM eco_liquidaciones l JOIN clientes c ON c.id=l.cliente_id ORDER BY l.id DESC""",(hasta,hasta)):
        dato=dict(fila)
        dato.pop("datos")
        dato["saldo"]=fila["total"]-fila["cobrado"]
        if fila["factura"] is None:
            estado="Preparado para gestoría"
        elif dato["saldo"]==0:
            estado="Cobrado"
        elif fila["vence"]<(hasta or date.today().isoformat()):
            estado="Vencido"
        elif fila["cobrado"]:
            estado="Cobrado parcialmente"
        else:
            estado="Facturado pendiente de cobro"
        resultado.append(dato|{"estado":estado})
    return resultado


def _propuesta(db, datos):
    ids=datos.get("ordenes")
    if not isinstance(ids,list) or not 1<=len(ids)<=200 or any(type(i) is not int or not 0<i<2**63 for i in ids) or len(set(ids))!=len(ids):
        raise ValueError("Selecciona entre uno y 200 trabajos distintos.")
    inicio,fin=periodo_mes(datos.get("periodo"))
    pendientes={o["id"]:o for o in _pendientes(db)}
    if any(i not in pendientes or pendientes[i]["total"] is None for i in ids):
        raise Conflicto("Algún trabajo ya está incluido o carece de valoración.")
    trabajos=sorted((pendientes[i] for i in ids),key=lambda o:(o["fecha"],o["numero"]))
    cliente_id=trabajos[0]["cliente_id"]
    if any(o["cliente_id"]!=cliente_id or not inicio<=o["fecha"]<=fin for o in trabajos):
        raise ValueError("Selecciona trabajos del mismo cliente y del mes indicado.")
    cliente=dict(db.execute("SELECT nombre,nif,domicilio,cp,localidad,provincia FROM clientes WHERE id=?",(cliente_id,)).fetchone())
    preferencia=db.execute("SELECT modo,forma,plazo FROM eco_preferencias WHERE cliente_id=?",(cliente_id,)).fetchone()
    preferencia=dict(preferencia) if preferencia else {"modo":"individual","forma":"Transferencia","plazo":0}
    if "forma" in datos:
        preferencia["forma"]=forma(datos["forma"])
    if "plazo" in datos:
        plazo=datos["plazo"]
        if type(plazo) is not int or not 0<=plazo<=365:
            raise ValueError("Indica un plazo excepcional entre 0 y 365 días.")
        preferencia["plazo"]=plazo
    if preferencia["modo"]=="individual" and len(trabajos)>1:
        raise ValueError("Este cliente utiliza facturación individual.")
    for orden in trabajos:
        valor=db.execute("SELECT lineas,observaciones FROM eco_valoraciones WHERE orden_id=?",(orden["id"],)).fetchone()
        orden.update(lineas=json.loads(valor["lineas"]),observaciones=valor["observaciones"])
    resumen={k:sum(o[k] for o in trabajos) for k in ("base","iva","total")}
    vista={"cliente_id":cliente_id,"cliente":cliente,"trabajos":trabajos,"periodo":datos["periodo"],**resumen,**preferencia}
    return vista,sha256(json.dumps(vista,sort_keys=True).encode()).hexdigest()


class Conflicto(ValueError):
    pass


def adjuntos(base):
    return Path(base).resolve().parent / "economia_archivos"


def configurar(app, conexion):
    import catalogo
    import compras
    import direccion
    bp=Blueprint("economia",__name__)

    @contextmanager
    def escritura():
        with closing(conexion()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    @bp.before_request
    def proteger():
        alcance=request.view_args.get("alcance") if request.view_args else None
        rutas={"valoracion":"valoracion","servicios_orden":"valoracion","preferencias":"valoracion","pendientes":"liquidaciones",
               "liquidaciones":"liquidaciones","previsualizar":"liquidaciones","facturar":"liquidaciones",
               "exportar":"liquidaciones","cobros":"cobros","facturas_cobro":"cobros","gastos":"gastos","gasto_estado":"gastos",
               "informe":"informes","informe_exportar":"informes","mandatos":"banco","mandato_estado":"banco",
               "remesas":"banco","detalle_remesa":"banco","candidatas_remesa":"banco","permisos":"administrar"}
        with closing(conexion()) as db:
            g.economia=acceso(db,g.usuario)
        requerido=rutas.get(request.endpoint.rsplit(".",1)[-1],alcance)
        if not g.economia or requerido and requerido not in g.economia:
            return jsonify(error="Tu perfil no autoriza esta operación económica."),403
        if request.method=="POST" and request.endpoint in {"economia.facturar","economia.gastos"}:
            request.max_content_length=8*1024**2+65536

    @bp.errorhandler(RequestEntityTooLarge)
    def archivo_grande(_):
        return jsonify(error="El PDF supera el tamaño permitido."),413

    @bp.errorhandler(ValueError)
    @bp.errorhandler(InvalidOperation)
    def entrada_invalida(exc):
        return jsonify(error=str(exc) if isinstance(exc,ValueError) else "Número decimal no válido."),409 if isinstance(exc,Conflicto) else 400

    @bp.errorhandler(sqlite3.IntegrityError)
    def restriccion(_):
        return jsonify(error="La operación ya existe o contiene una referencia no válida."),409

    def cuerpo():
        datos=request.get_json(silent=True)
        if not isinstance(datos,dict):
            raise ValueError("Datos económicos no válidos.")
        return datos

    @bp.get("/economia")
    def portada():
        if request.args.get("apartado")=="administrar" and "administrar" in g.economia:
            return redirect(url_for("administracion.panel", _anchor="usuarios"))
        with closing(conexion()) as db:
            compras_gestion="compras_gestion" in compras.acceso(db,g.usuario)
        return render_template("economia.html",compras_gestion=compras_gestion)

    @bp.get("/api/economia/opciones")
    def opciones():
        with closing(conexion()) as db:
            clientes=[dict(c) for c in db.execute("SELECT id,nombre,tipo FROM clientes ORDER BY nombre,id")]
            ordenes=[dict(o) for o in db.execute("SELECT id,numero,cliente_id,estado FROM ordenes ORDER BY id DESC")]
            movimientos="inventario_movimientos" in compras.acceso(db,g.usuario)
            compras_gestion="compras_gestion" in compras.acceso(db,g.usuario)
        return jsonify(clientes=clientes,ordenes=ordenes,formas=FORMAS,tipos=TIPOS,
                       permisos=sorted(g.economia),movimientos=movimientos,compras_gestion=compras_gestion)

    def tipo_orden(db,id_):
        return db.execute("SELECT c.tipo FROM ordenes o JOIN clientes c ON c.id=o.cliente_id WHERE o.id=?",(id_,)).fetchone()

    @bp.get("/api/economia/ordenes/<int:id_>/servicios")
    def servicios_orden(id_):
        with closing(conexion()) as db:
            tipo = tipo_orden(db,id_)
            if not tipo:
                return jsonify(error="Orden no encontrada."),404
            tarifas = catalogo.filtrar(db,{"estado":"activos","q":request.args.get("q",""),"orden":"nombre"},
                                       catalogo.tarifa_cliente(tipo["tipo"]),limite=25)
            return jsonify(servicios=[catalogo.cotizacion(s,tipo["tipo"])|{"nombre":s["referencia_comercial"] or s["nombre"]} for s in tarifas],
                           ajustar="ajustar_tarifas" in g.economia)

    @bp.route("/api/economia/ordenes/<int:id_>",methods=["GET","PUT"])
    def valoracion(id_):
        with (escritura() if request.method=="PUT" else closing(conexion())) as db:
            tipo = tipo_orden(db,id_)
            if not tipo:
                return jsonify(error="Orden no encontrada."),404
            bloqueada=bool(db.execute("SELECT 1 FROM eco_liquidacion_orden WHERE orden_id=?",(id_,)).fetchone())
            fila=db.execute("SELECT * FROM eco_valoraciones WHERE orden_id=?",(id_,)).fetchone()
            anteriores=json.loads(fila["lineas"]) if fila else []
            if request.method=="GET":
                return jsonify((dict(fila)|{"lineas":anteriores} if fila else {"lineas":[]})|
                               {"bloqueada":bloqueada,"ajustar":"ajustar_tarifas" in g.economia,
                                "materiales":compras.material_para_valoracion(db,id_)})
            if bloqueada:
                raise Conflicto("La orden ya forma parte de una liquidación confirmada.")
            datos=cuerpo()
            try:
                entradas,snapshots=catalogo.preparar_lineas(db,datos.get("lineas"),anteriores,tipo["tipo"],
                                                          "ajustar_tarifas" in g.economia)
            except PermissionError as exc:
                return jsonify(error=str(exc)),403
            lineas,totales=calcular(entradas)
            for linea,snapshot in zip(lineas,snapshots):
                if snapshot:
                    linea["catalogo"]=snapshot
            consumos={m["id"]:m for m in compras.material_para_valoracion(db,id_)}
            usados=set()
            for linea,entrada in zip(lineas,entradas):
                movimiento=entrada.get("movimiento_id")
                if movimiento is None:
                    continue
                if type(movimiento) is not int or movimiento not in consumos or movimiento in usados or "catalogo" in linea:
                    raise ValueError("El consumo no corresponde a esta orden o aparece más de una vez.")
                linea["material"]=consumos[movimiento]
                usados.add(movimiento)
            nota=campo(datos.get("observaciones",""),2000,False)
            db.execute("""INSERT INTO eco_valoraciones VALUES (?,?,?,?,?,?) ON CONFLICT(orden_id) DO UPDATE SET
               lineas=excluded.lineas,observaciones=excluded.observaciones,base=excluded.base,iva=excluded.iva,total=excluded.total""",
               (id_,json.dumps(lineas,ensure_ascii=False),nota,*(totales[k] for k in ("base","iva","total"))))
            db.executemany("INSERT INTO tarifa_valoracion_lineas VALUES (?,?,?) ON CONFLICT(id) DO NOTHING",
                           ((s["linea"],id_,s["servicio_id"]) for s in snapshots if s))
            auditar(db,"guardar_valoracion","ordenes",id_)
            return jsonify(totales | ({"lineas":lineas} if any(snapshots) else {}))

    @bp.route("/api/economia/clientes/<int:id_>",methods=["GET","PUT"])
    def preferencias(id_):
        with (escritura() if request.method=="PUT" else closing(conexion())) as db:
            if not db.execute("SELECT 1 FROM clientes WHERE id=?",(id_,)).fetchone():
                return jsonify(error="Cliente no encontrado."),404
            if request.method=="GET":
                fila=db.execute("SELECT modo,forma,plazo FROM eco_preferencias WHERE cliente_id=?",(id_,)).fetchone()
                return jsonify(dict(fila) if fila else {"modo":"individual","forma":"Transferencia","plazo":0})
            datos=cuerpo()
            modo,plazo=datos.get("modo"),datos.get("plazo")
            if modo not in ("individual","mensual") or type(plazo) is not int or not 0<=plazo<=365:
                raise ValueError("Indica modo de facturación y plazo entre 0 y 365 días.")
            db.execute("""INSERT INTO eco_preferencias VALUES (?,?,?,?) ON CONFLICT(cliente_id) DO UPDATE SET
                         modo=excluded.modo,forma=excluded.forma,plazo=excluded.plazo""",(id_,modo,forma(datos.get("forma")),plazo))
            auditar(db,"preferencia_facturacion","clientes",id_)
            return jsonify(ok=True)

    @bp.get("/api/economia/pendientes")
    def pendientes():
        q=request.args
        inicio=fecha_iso(q["desde"]) if q.get("desde") else "0001-01-01"
        fin=fecha_iso(q["hasta"]) if q.get("hasta") else "9999-12-31"
        minimo=centimos(numero(q["importe"],100000000)) if q.get("importe") else 0
        with closing(conexion()) as db:
            filas=_pendientes(db)
        return jsonify(sorted((o for o in filas if inicio<=o["fecha"]<=fin
                             and (not q.get("tipo") or q["tipo"]==o["tipo"])
                             and (not q.get("cliente") or q["cliente"]==str(o["cliente_id"]))
                             and (o["total"] or 0)>=minimo),key=lambda o:(o["fecha"],o["numero"])))

    @bp.post("/api/economia/liquidaciones/previsualizar")
    def previsualizar():
        with closing(conexion()) as db:
            db.execute("BEGIN")
            propuesta,token=_propuesta(db,cuerpo())
        return jsonify(propuesta=propuesta,token=token)

    @bp.route("/api/economia/liquidaciones",methods=["GET","POST"])
    def liquidaciones():
        if request.method=="GET":
            with closing(conexion()) as db:
                return jsonify(_facturas(db))
        datos=cuerpo()
        with escritura() as db:
            vista,token=_propuesta(db,datos)
            if datos.get("token")!=token:
                raise Conflicto("Actualiza y confirma la vista previa de la liquidación.")
            id_=db.execute("""INSERT INTO eco_liquidaciones(cliente_id,periodo,preparada,datos,forma,plazo,base,iva,total)
                 VALUES (?,?,?,?,?,?,?,?,?)""",(vista["cliente_id"],vista["periodo"],date.today().isoformat(),
                 json.dumps(vista,ensure_ascii=False),vista["forma"],vista["plazo"],vista["base"],vista["iva"],vista["total"])).lastrowid
            db.executemany("INSERT INTO eco_liquidacion_orden VALUES (?,?)",[(o["id"],id_) for o in vista["trabajos"]])
            auditar(db,"preparar_liquidacion","liquidaciones",id_)
        return jsonify(id=id_),201

    def documento_pdf(es_obligatorio=False):
        archivo=request.files.get("documento")
        if not archivo:
            if es_obligatorio:
                raise ValueError("Selecciona un documento PDF.")
            return None
        contenido=archivo.stream.read(8*1024**2+1)
        if len(contenido)>8*1024**2 or not contenido.startswith(b"%PDF-"):
            raise ValueError("Selecciona un PDF de hasta 8 MiB.")
        return contenido

    @contextmanager
    def guardar_documento(contenido):
        if contenido is None:
            yield None
            return
        carpeta=adjuntos(app.config["DATABASE"])
        carpeta.mkdir(exist_ok=True)
        fichero=carpeta / (uuid4().hex+".pdf")
        try:
            with fichero.open("xb") as salida:
                salida.write(contenido)
            yield fichero.name
        except BaseException:
            fichero.unlink(missing_ok=True)
            raise

    @bp.post("/api/economia/liquidaciones/<int:id_>/factura")
    def facturar(id_):
        numero_=campo(request.form.get("factura"),100)
        fecha=fecha_iso(request.form.get("fecha"))
        contenido=documento_pdf()
        with closing(conexion()) as db:
            try:
                db.execute("BEGIN IMMEDIATE")
                fila=db.execute("SELECT factura,fecha_factura,plazo,archivo FROM eco_liquidaciones WHERE id=?",(id_,)).fetchone()
                if not fila:
                    return jsonify(error="Liquidación no encontrada."),404
                if fila["factura"] and (fila["factura"],fila["fecha_factura"])!=(numero_,fecha):
                    raise Conflicto("Ya existe una factura registrada para esta liquidación.")
                if fila["archivo"] and contenido:
                    raise Conflicto("La factura ya tiene un documento adjunto.")
                vence=(date.fromisoformat(fecha)+timedelta(days=fila["plazo"])).isoformat()
                with guardar_documento(contenido) as archivo:
                    db.execute("UPDATE eco_liquidaciones SET factura=?,fecha_factura=?,vence=?,archivo=COALESCE(?,archivo) WHERE id=?",
                               (numero_,fecha,vence,archivo,id_))
                    auditar(db,"registrar_factura_gestoria","liquidaciones",id_)
                    db.commit()
            except BaseException:
                db.rollback()
                raise
        return jsonify(ok=True)

    @bp.route("/api/economia/liquidaciones/<int:id_>/cobros",methods=["GET","POST"])
    def cobros(id_):
        if request.method=="GET":
            with closing(conexion()) as db:
                return jsonify([dict(f) for f in db.execute("""SELECT id,fecha,importe,forma,referencia FROM eco_cobros
                             WHERE liquidacion_id=? ORDER BY fecha,id""",(id_,))])
        datos=cuerpo()
        fecha=fecha_iso(datos.get("fecha"))
        importe=centimos(numero(datos.get("importe"),100000000))
        medio=forma(datos.get("forma"))
        ref=campo(datos.get("referencia",""),120,False)
        intento=request.headers.get("Idempotency-Key")
        if not intento or len(intento)>80:
            raise ValueError("Falta el identificador de registro del cobro.")
        with escritura() as db:
            previo=db.execute("SELECT * FROM eco_cobros WHERE intento=?",(intento,)).fetchone()
            if previo:
                if tuple(previo[k] for k in ("liquidacion_id","fecha","importe","forma","referencia"))!=(id_,fecha,importe,medio,ref):
                    raise Conflicto("El intento ya se utilizó con otros datos.")
                return jsonify(id=previo["id"])
            fila=db.execute("""SELECT total,factura,fecha_factura,COALESCE((SELECT SUM(importe) FROM eco_cobros
                   WHERE liquidacion_id=?),0) AS pagado FROM eco_liquidaciones WHERE id=?""",(id_,id_)).fetchone()
            if not fila or not 0<importe<=fila["total"]-fila["pagado"]:
                raise ValueError("El importe debe estar dentro del saldo de la liquidación.")
            anticipo = not fila["factura"] or fecha < fila["fecha_factura"]
            if anticipo and datos.get("anticipo") is not True:
                raise ValueError("Confirma el anticipo para registrar un cobro anterior a la factura.")
            id_cobro=db.execute("INSERT INTO eco_cobros(liquidacion_id,fecha,importe,forma,referencia,intento) VALUES (?,?,?,?,?,?)",
                                (id_,fecha,importe,medio,ref,intento)).lastrowid
            auditar(db,"registrar_anticipo" if anticipo else "registrar_cobro","liquidaciones",id_)
            return jsonify(id=id_cobro),201

    @bp.get("/api/economia/cobros")
    def facturas_cobro():
        with closing(conexion()) as db:
            filas = _facturas(db)
            return jsonify(filas if request.args.get("incluir_preparadas")=="1" else [f for f in filas if f["factura"]])

    @bp.route("/api/economia/gastos",methods=["GET","POST"])
    def gastos():
        if request.method=="GET":
            with closing(conexion()) as db:
                return jsonify([dict(f) for f in db.execute("SELECT * FROM eco_gastos ORDER BY fecha DESC,id DESC")])
        datos=request.form
        proveedor=campo(datos.get("proveedor"),160)
        factura_=campo(datos.get("factura"),120)
        fecha=fecha_iso(datos.get("fecha"))
        concepto=campo(datos.get("concepto"),400)
        categoria=campo(datos.get("categoria"),80)
        base=centimos(numero(datos.get("base"),100000000))
        iva=centimos(numero(datos.get("iva"),100000000))
        pagado,gestoria=(datos.get(k)=="true" for k in ("pagado","gestoria"))
        contenido=documento_pdf()
        clave=lambda dato:"".join(dato.casefold().split())
        with closing(conexion()) as db:
            try:
                db.execute("BEGIN IMMEDIATE")
                if compras.factura_existente(db,proveedor,factura_):
                    raise Conflicto("Ya existe una factura con ese proveedor y número.")
                with guardar_documento(contenido) as archivo:
                    id_=db.execute("""INSERT INTO eco_gastos(proveedor,proveedor_clave,factura,factura_clave,fecha,concepto,
                       categoria,base,iva,total,pagado,gestoria,archivo) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (proveedor,clave(proveedor),factura_,clave(factura_),fecha,concepto,categoria,base,iva,base+iva,
                        pagado,gestoria,archivo)).lastrowid
                    auditar(db,"alta_gasto","gastos",id_)
                    db.commit()
            except BaseException:
                db.rollback()
                raise
        return jsonify(id=id_),201

    @bp.put("/api/economia/gastos/<int:id_>")
    def gasto_estado(id_):
        datos=cuerpo()
        if any(type(datos.get(k)) is not bool for k in ("pagado","gestoria")):
            raise ValueError("Indica ambos estados del gasto.")
        with escritura() as db:
            if db.execute("SELECT 1 FROM cmp_pagos WHERE gasto_id=?",(id_,)).fetchone():
                actual=db.execute("SELECT pagado FROM eco_gastos WHERE id=?",(id_,)).fetchone()
                if bool(actual["pagado"])!=datos["pagado"]:
                    raise Conflicto("Gestiona el pago en la ficha de factura recibida.")
            if not db.execute("UPDATE eco_gastos SET pagado=?,gestoria=? WHERE id=?",
                              (datos["pagado"],datos["gestoria"],id_)).rowcount:
                return jsonify(error="Gasto no encontrado."),404
            db.execute("""UPDATE cmp_facturas SET entrega_gestoria=CASE WHEN ? THEN coalesce(entrega_gestoria,?) ELSE NULL END
                          WHERE gasto_id=?""",(datos["gestoria"],date.today().isoformat(),id_))
            auditar(db,"estado_gasto","gastos",id_)
        return jsonify(ok=True)

    @bp.get("/api/economia/documentos/<alcance>/<int:id_>")
    def documento(alcance,id_):
        if alcance not in {"gastos","liquidaciones"}:
            return jsonify(error="Documento no encontrado."),404
        with closing(conexion()) as db:
            fila=db.execute(f"SELECT archivo FROM eco_{alcance} WHERE id=?",(id_,)).fetchone()
        if not fila or not fila["archivo"]:
            return jsonify(error="Documento no encontrado."),404
        return send_file(adjuntos(app.config["DATABASE"]) / fila["archivo"],as_attachment=True,
                         mimetype="application/pdf",download_name=f"{alcance}-{id_}.pdf")

    def resumen(db):
        q=request.args
        inicio,fin=periodo_mes(q.get("mes",date.today().strftime("%Y-%m")))
        if q.get("ejercicio"):
            ejercicio = int(q["ejercicio"])
            inicio,fin=date(ejercicio,1,1).isoformat(),date(ejercicio,12,31).isoformat()
        if q.get("semana"):
            if not re.fullmatch(r"[0-9]{4}-W[0-9]{2}",q["semana"]):
                raise ValueError("Indica la semana en formato AAAA-WNN.")
            ejercicio,semana=map(int,q["semana"].split("-W"))
            lunes=date.fromisocalendar(ejercicio,semana,1)
            inicio,fin=lunes.isoformat(),(lunes+timedelta(days=6)).isoformat()
        inicio=fecha_iso(q["desde"]) if q.get("desde") else inicio
        fin=fecha_iso(q["hasta"]) if q.get("hasta") else fin
        if inicio>fin:
            raise ValueError("El inicio debe ser anterior al fin.")
        tipo=q.get("tipo")
        cliente=q.get("cliente",type=int)
        if q.get("cliente") and not cliente:
            raise ValueError("Selecciona un cliente válido.")
        pendientes=[o for o in _pendientes(db) if (q.get("anteriores")=="1" or inicio<=o["fecha"]) and o["fecha"]<=fin
                    and (not tipo or tipo==o["tipo"]) and (not cliente or cliente==o["cliente_id"])]
        if q.get("valoracion") in {"valorado","sin_valorar"}:
            pendientes=[o for o in pendientes if (o["total"] is not None)==(q["valoracion"]=="valorado")]
        liquidadas=[l for l in _facturas(db,fin) if (not tipo or tipo==l["tipo"]) and (not cliente or cliente==l["cliente_id"])]
        preparadas=[l for l in liquidadas if (not l["factura"] or l["fecha_factura"]>fin) and inicio<=l["preparada"]<=fin]
        emitidas=[l for l in liquidadas if l["factura"] and inicio<=l["fecha_factura"]<=fin]
        pendientes_cobro=[l for l in liquidadas if l["factura"] and l["saldo"]>0 and l["fecha_factura"]<=fin]
        estado_cobro=q.get("estado_cobro")
        if estado_cobro:
            estados={"cobrado":lambda f:f["saldo"]==0,
                     "pendiente":lambda f:f["saldo"]>0 and f["cobrado"]==0,
                     "parcial":lambda f:f["saldo"]>0 and f["cobrado"]>0}
            criterio=estados.get(estado_cobro)
            if criterio is None:
                raise ValueError("Estado de cobro no válido.")
            emitidas=list(filter(criterio,emitidas))
            pendientes_cobro=list(filter(criterio,pendientes_cobro))
        cobros_mes=[dict(f) for f in db.execute("""SELECT p.fecha,p.importe,p.forma,l.factura,l.cliente_id,c.nombre FROM eco_cobros p
                   JOIN eco_liquidaciones l ON l.id=p.liquidacion_id JOIN clientes c ON c.id=l.cliente_id
                   WHERE p.fecha BETWEEN ? AND ? AND (? IS NULL OR ?='' OR c.tipo=?)
                   AND (? IS NULL OR c.id=?) ORDER BY p.fecha,p.id""",
                   (inicio,fin,tipo,tipo,tipo,cliente,cliente))]
        gastos_mes=[dict(f) for f in db.execute("""SELECT id,fecha,proveedor,factura,concepto,categoria,base,iva,total,pagado,gestoria
                                      FROM eco_gastos WHERE fecha BETWEEN ? AND ? ORDER BY fecha,id""",(inicio,fin))]
        for campo in ("pagado","gestoria"):
            if q.get(campo) not in (None,"","0","1"):
                raise ValueError("Estado de gasto no válido.")
            if q.get(campo) in ("0","1"):
                gastos_mes=[f for f in gastos_mes if f[campo]==int(q[campo])]
        totales=lambda filas:{k:sum(f[k] or 0 for f in filas) for k in ("base","iva","total")}
        return dict(desde=inicio,hasta=fin,pendientes=pendientes,preparadas=preparadas,
                    emitidas=emitidas,pendientes_cobro=pendientes_cobro,cobros=cobros_mes,gastos=gastos_mes,
                    gastos_gestoria=[f for f in gastos_mes if not f["gestoria"]],
                    por_facturar=totales(pendientes),por_cobrar=sum(f["saldo"] for f in pendientes_cobro),
                    cobrado=sum(p["importe"] for p in cobros_mes),total_gastos=totales(gastos_mes))

    @bp.get("/api/economia/informe")
    def informe():
        with closing(conexion()) as db:
            return jsonify(resumen(db))

    @bp.get("/api/economia/informe.<formato>")
    def informe_exportar(formato):
        with closing(conexion()) as db:
            datos=resumen(db)
            fiscales={fila["id"]:dict(fila) for fila in db.execute("SELECT id,nif,domicilio,cp,localidad,provincia FROM clientes")}
            instantaneas={fila["id"]:json.loads(fila["datos"])["cliente"] for fila in db.execute(
                "SELECT id,datos FROM eco_liquidaciones")}
        filas=[["Categoría","Fecha","Referencia","Detalle","Cliente o proveedor","NIF","Domicilio fiscal","Base","IVA","Total o saldo"]]
        seccion=request.args.get("seccion")
        titulos={"pendientes":"Pendiente facturar","preparadas":"Preparada para gestoría",
                 "emitidas":"Factura registrada","pendientes_cobro":"Pendiente cobro","cobros":"Cobro",
                 "gastos":"Gasto","gastos_gestoria":"Gasto pendiente de entregar a gestoría"}
        if seccion and seccion not in titulos:
            return jsonify(error="Apartado de exportación desconocido."),400
        apartados=[seccion] if seccion else ["pendientes","preparadas","pendientes_cobro","cobros","gastos"]
        for clave in apartados:
            for f in datos[clave]:
                fiscal=(instantaneas.get(f["id"],{}) if clave in {"preparadas","emitidas","pendientes_cobro"}
                        else fiscales.get(f.get("cliente_id"),{}))
                filas.append([titulos[clave],f.get("fecha") or f.get("fecha_factura") or f.get("preparada",""),
                    f.get("numero") or f.get("factura") or f.get("id",""),
                    f.get("concepto") or f.get("forma") or f.get("estado",""),
                    f.get("nombre") or f.get("proveedor",""),fiscal.get("nif",""),
                    " ".join(fiscal[k] for k in ("domicilio","cp","localidad","provincia") if fiscal.get(k)),
                    euros(f.get("base")),euros(f.get("iva")),
                    euros(f.get("saldo") if clave=="pendientes_cobro" else f.get("total",f.get("importe")))])
        return exportacion(formato,titulos.get(seccion,"Resumen interno de cierre"),filas,
                           [datos["desde"]+" a "+datos["hasta"]],nombre=seccion or "cierre")

    @bp.get("/api/economia/liquidaciones/<int:id_>.<formato>")
    def exportar(id_,formato):
        with closing(conexion()) as db:
            fila=db.execute("SELECT datos FROM eco_liquidaciones WHERE id=?",(id_,)).fetchone()
        if not fila:
            return jsonify(error="Liquidación no encontrada."),404
        vista=json.loads(fila["datos"])
        cli=vista["cliente"]
        fiscal=[str(cli.get(k) or "") for k in ("nombre","nif","domicilio","cp","localidad","provincia")]
        filas=[["Orden","Fecha","Concepto","Tipo","Cantidad","Unitario","Descuento","IVA %","Base","IVA","Total"]]
        for o in vista["trabajos"]:
            filas.extend([[o["numero"],o["fecha"],l["concepto"],l["tipo"],l["cantidad"],l["precio"],l["descuento"],
                          l["tasa"],euros(l["base"]),euros(l["iva"]),euros(l["total"])] for l in o["lineas"]])
        filas.append(["","","TOTAL","","","","","",euros(vista["base"]),euros(vista["iva"]),euros(vista["total"])])
        return exportacion(formato,"Propuesta interna para gestoría",filas,
                           [x for x in fiscal if x]+["Forma de pago: "+vista["forma"],"Periodo: "+vista["periodo"]])

    @bp.route("/api/economia/mandatos",methods=["GET","POST"])
    def mandatos():
        if request.method=="GET":
            with closing(conexion()) as db:
                return jsonify([dict(x) for x in db.execute("""SELECT id,cliente_id,referencia,firma,esquema,estado,ultimos
                                FROM eco_mandatos ORDER BY id DESC""")])
        datos=cuerpo()
        cliente=datos.get("cliente_id")
        esquema=datos.get("esquema")
        if type(cliente) is not int or not 0<cliente<2**63 or esquema not in ("CORE","B2B"):
            raise ValueError("Selecciona cliente y esquema CORE o B2B.")
        referencia=campo(datos.get("referencia"),100)
        firma=fecha_iso(datos.get("firma"))
        iban="".join(campo(datos.get("iban"),70).upper().split())
        if not validar_iban(iban):
            raise ValueError("IBAN no válido.")
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from copias_cifradas import cargar_clave
        try:
            ruta=os.environ.get("ELECTROGRAU_CLAVE_BANCARIA")
            clave=cargar_clave(ruta,os.environ.get("ELECTROGRAU_COPIAS"))
            if os.environ.get("ELECTROGRAU_CLAVE_COPIAS") and clave==cargar_clave(
                os.environ["ELECTROGRAU_CLAVE_COPIAS"],os.environ.get("ELECTROGRAU_COPIAS")
            ):
                raise ValueError("Las claves bancaria y de copias deben ser distintas.")
        except (OSError,ValueError) as exc:
            raise ValueError("Configura una clave bancaria externa e independiente de las copias.") from exc
        nonce=os.urandom(12)
        protegido=nonce+AESGCM(clave).encrypt(nonce,iban.encode(),referencia.encode())
        with escritura() as db:
            id_=db.execute("""INSERT INTO eco_mandatos(cliente_id,referencia,firma,esquema,estado,protegido,ultimos)
                            VALUES (?,?,?,?,?,?,?)""",(cliente,referencia,firma,esquema,"Activo",protegido,iban[-4:])).lastrowid
            auditar(db,"alta_mandato","mandatos",id_)
        return jsonify(id=id_),201

    @bp.put("/api/economia/mandatos/<int:id_>")
    def mandato_estado(id_):
        estado=cuerpo().get("estado")
        if estado not in ("Activo","Revocado"):
            raise ValueError("Estado de mandato no válido.")
        with escritura() as db:
            if not db.execute("UPDATE eco_mandatos SET estado=? WHERE id=?",(estado,id_)).rowcount:
                return jsonify(error="Mandato no encontrado."),404
            auditar(db,"estado_mandato","mandatos",id_)
        return jsonify(ok=True)

    @bp.route("/api/economia/remesas",methods=["GET","POST"])
    def remesas():
        if request.method=="GET":
            with closing(conexion()) as db:
                return jsonify([dict(f) for f in db.execute("""SELECT r.id,r.fecha,count(*) AS recibos,sum(l.importe) AS total
                    FROM eco_remesas r JOIN eco_remesa_lineas l ON l.remesa_id=r.id GROUP BY r.id ORDER BY r.id DESC""")])
        datos=cuerpo()
        fecha=fecha_iso(datos.get("fecha"))
        lineas=datos.get("lineas")
        if not isinstance(lineas,list) or not 1<=len(lineas)<=100 or any(not isinstance(l,dict) or
              any(type(l.get(k)) is not int or not 0<l[k]<2**63 for k in ("liquidacion","mandato")) for l in lineas):
            raise ValueError("Selecciona facturas y mandatos para la propuesta.")
        with escritura() as db:
            facturas={f["id"]:f for f in _facturas(db)}
            id_=db.execute("INSERT INTO eco_remesas(fecha) VALUES (?)",(fecha,)).lastrowid
            for l in lineas:
                f=facturas.get(l["liquidacion"])
                m=db.execute("SELECT cliente_id,estado,firma FROM eco_mandatos WHERE id=?",(l["mandato"],)).fetchone()
                if not f or not m or not f["factura"] or f["saldo"]<=0 or f["forma"]!="Domiciliación bancaria" or (
                    m["cliente_id"]!=f["cliente_id"] or m["estado"]!="Activo" or m["firma"]>fecha or f["vence"]>fecha
                ):
                    raise ValueError("La propuesta requiere factura domiciliada con saldo vencido y mandato activo del mismo cliente.")
                db.execute("INSERT INTO eco_remesa_lineas VALUES (?,?,?,?,?)",(f["id"],id_,l["mandato"],f["saldo"],f["vence"]))
            auditar(db,"proponer_remesa","remesas",id_)
        return jsonify(id=id_),201

    @bp.get("/api/economia/remesas/candidatas")
    def candidatas_remesa():
        fecha=fecha_iso(request.args.get("fecha") or date.today().isoformat())
        with closing(conexion()) as db:
            mandatos={}
            for m in db.execute("""SELECT id,cliente_id,referencia,esquema,ultimos FROM eco_mandatos
                                   WHERE estado='Activo' AND firma<=? ORDER BY referencia""",(fecha,)):
                mandatos.setdefault(m["cliente_id"],[]).append(dict(m))
            reservadas={r[0] for r in db.execute("SELECT liquidacion_id FROM eco_remesa_lineas")}
            return jsonify([dict(id=f["id"],factura=f["factura"],cliente=f["nombre"],vence=f["vence"],saldo=f["saldo"],
                                 mandatos=mandatos.get(f["cliente_id"],[]))
                            for f in _facturas(db) if f["factura"] and f["fecha_factura"]<=fecha
                            and f["saldo"]>0 and f["forma"]=="Domiciliación bancaria" and f["vence"]<=fecha
                            and f["id"] not in reservadas])

    @bp.get("/api/economia/remesas/<int:id_>")
    def detalle_remesa(id_):
        with closing(conexion()) as db:
            filas=db.execute("""SELECT f.factura,m.referencia AS mandato,m.ultimos AS iban,l.importe,l.vencimiento
                FROM eco_remesa_lineas l JOIN eco_liquidaciones f ON f.id=l.liquidacion_id
                JOIN eco_mandatos m ON m.id=l.mandato_id WHERE l.remesa_id=? ORDER BY l.vencimiento,l.liquidacion_id""",
                (id_,)).fetchall()
        return jsonify([dict(f) for f in filas])

    @bp.route("/api/economia/permisos",methods=["GET","PUT"])
    def permisos():
        if request.method=="GET":
            with closing(conexion()) as db:
                cuentas=[dict(f) for f in db.execute("SELECT id,nombre,perfil FROM seg_usuarios WHERE perfil IN ('recepcion','laboratorio') AND activo=1")]
                for cuenta in cuentas:
                    cuenta["permisos"]=[f[0] for f in db.execute("SELECT alcance FROM eco_permisos WHERE usuario_id=?",(cuenta["id"],))]
            return jsonify(cuentas=cuentas,alcances=(*PERMISOS_ASIGNABLES,*compras.PERMISOS,direccion.PERMISO,*seguridad.BLOQUEOS),
                           bloqueos_por_perfil=seguridad.BLOQUEOS_PERFIL)
        datos=cuerpo()
        clave=datos.get("clave_admin")
        id_=datos.get("usuario")
        permisos_=datos.get("permisos")
        if type(id_) is not int or not 0<id_<2**63 or not isinstance(permisos_,list) or any(p not in (*PERMISOS_ASIGNABLES,*compras.PERMISOS,direccion.PERMISO,*seguridad.BLOQUEOS) for p in permisos_):
            raise ValueError("Selecciona una cuenta y permisos válidos.")
        if "ajustar_tarifas" in permisos_ and "valoracion" not in permisos_:
            raise ValueError("El ajuste de tarifas requiere el permiso de valoración.")
        from administracion import revalidar
        with escritura() as db:
            error=revalidar(db,{"clave_admin":clave})
            if error:
                return error
            cuenta=db.execute("SELECT perfil FROM seg_usuarios WHERE id=? AND activo=1",(id_,)).fetchone()
            if not cuenta or cuenta["perfil"] not in ("recepcion","laboratorio"):
                raise ValueError("Selecciona una cuenta operativa activa.")
            limites=seguridad.BLOQUEOS_PERFIL[cuenta["perfil"]]
            if any(p in seguridad.BLOQUEOS and p not in limites for p in permisos_):
                raise ValueError("La restricción no corresponde al perfil seleccionado.")
            if cuenta["perfil"]=="laboratorio" and any(p not in ("inventario_movimientos",*limites) for p in permisos_):
                raise ValueError("Laboratorio solo admite movimiento de materiales y restricciones de su perfil.")
            db.execute("DELETE FROM eco_permisos WHERE usuario_id=?",(id_,))
            db.executemany("INSERT INTO eco_permisos VALUES (?,?)",[(id_,p) for p in set(permisos_)])
            auditar(db,"permisos_economicos","usuarios",id_)
        return jsonify(ok=True)

    app.register_blueprint(bp)


def validar_iban(iban):
    if not re.fullmatch(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}",iban):
        return False
    ordenado=iban[4:]+iban[:4]
    return int("".join(c if c.isdigit() else str(ord(c)-55) for c in ordenado))%97==1


def euros(centimos_):
    return "" if centimos_ is None else format(Decimal(centimos_)/100,".2f")


def exportacion(formato,titulo,filas,detalle,nombre="relacion"):
    aviso="DOCUMENTO INTERNO · NO ES UNA FACTURA FISCAL"
    if formato=="csv":
        salida=io.StringIO(newline="")
        escritor=csv.writer(salida,delimiter=";")
        seguro=lambda v:"'"+str(v) if str(v).lstrip().startswith(("=","+","-","@","\t","\r")) else v
        escritor.writerows([[aviso],[titulo],*[ [seguro(x)] for x in detalle],
                            *([seguro(x) for x in fila] for fila in filas)])
        return send_file(io.BytesIO(salida.getvalue().encode("utf-8-sig")),mimetype="text/csv",as_attachment=True,download_name=nombre+".csv")
    salida=io.BytesIO()
    if formato=="xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter
        libro=Workbook()
        hoja=libro.active
        hoja.title="Relación interna"
        cabecera=3+len(detalle)
        for fila in [[aviso],[titulo],*[[x] for x in detalle],*filas]:
            hoja.append(fila)
        for c in hoja[1]+hoja[cabecera]:
            c.fill=PatternFill("solid",fgColor="142327")
            c.font=Font(color="FFFFFF",bold=True)
        for fila in hoja.iter_rows():
            for c in fila:
                if isinstance(c.value,str):
                    c.data_type="s"
                if c.row>cabecera and c.value and filas[0][c.column-1] in {"Base","IVA","IVA %","Total","Total o saldo"}:
                    c.value=Decimal(c.value)
                    c.number_format='#,##0.00'
        for i,col in enumerate(filas[0],1):
            ancho=max(len(str(f[i-1])) for f in filas)
            hoja.column_dimensions[get_column_letter(i)].width=max(13,min(52,ancho+3))
        hoja.freeze_panes=f"A{cabecera+1}"
        libro.save(salida)
        salida.seek(0)
        return send_file(salida,mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                         as_attachment=True,download_name=nombre+".xlsx")
    if formato=="pdf":
        from xml.sax.saxutils import escape
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle
        estilos=getSampleStyleSheet()
        normal=ParagraphStyle("Celda",fontSize=8,leading=10)
        encabezado=ParagraphStyle("Encabezado",parent=normal,textColor=colors.white,fontName="Helvetica-Bold")
        doc=SimpleDocTemplate(salida,pagesize=landscape(A4),leftMargin=28,rightMargin=28,topMargin=27,bottomMargin=27)
        tabla=LongTable([[Paragraph(escape(str(v)),encabezado if i==0 else normal) for v in fila]
                         for i,fila in enumerate(filas)],repeatRows=1,
                         colWidths=[(doc.width-(len(filas[0])-1)*65) if i==2 and len(filas[0])>8
                                    else 65 if len(filas[0])>8 else doc.width/len(filas[0]) for i in range(len(filas[0]))])
        tabla.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#142327")),
                                   ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#eef3ee")]),
                                   ("VALIGN",(0,0),(-1,-1),"TOP")]))
        doc.build([Paragraph(aviso,estilos["Heading3"]),Paragraph(titulo,estilos["Title"]),
                   *[Paragraph(escape(v),estilos["Normal"]) for v in detalle],Spacer(1,12),tabla])
        salida.seek(0)
        return send_file(salida,mimetype="application/pdf",as_attachment=True,download_name=nombre+".pdf")
    raise ValueError("Formato de exportación no disponible.")
