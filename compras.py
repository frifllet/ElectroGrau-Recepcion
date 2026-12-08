"""Compras, bienes propios y sus documentos internos."""
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from flask import Blueprint, g, jsonify, render_template, request, send_file

import catalogo
import economia


PERMISOS = {"compras_gestion": "Gestionar compras y documentos",
            "inventario_movimientos": "Registrar movimientos de materiales"}
ESTADOS_PEDIDO = ("Pendiente de realizar", "Pedido realizado", "En preparación", "Enviado",
                  "Recibido parcialmente", "Recibido", "En devolución", "Devuelto", "Cancelado")
ESTADOS_EQUIPO = ("Disponible", "En uso", "Pendiente de instalación", "En mantenimiento",
                  "Averiado", "En devolución", "Retirado")
CATEGORIAS = {
    "proveedores": ("Componentes", "Herramientas", "Equipamiento", "Software", "Servicios", "Otros"),
    "equipos": ("Programadores", "Equipos de diagnosis", "Osciloscopios", "Microscopios", "Fuentes de alimentación",
                "Interfaces", "Adaptadores", "Soldadura", "Informática", "Herramientas manuales", "Equipamiento general"),
    "materiales": ("Componentes electrónicos", "Conectores y terminales", "Fusibles", "Cables", "Material de soldadura",
                   "Consumibles de laboratorio", "Centralitas y módulos de práctica", "Módulos de sustitución",
                   "Llaves y transpondedores", "Otros materiales"),
}
TIPOS_LICENCIA = ("Perpetua", "Suscripción anual", "Acceso temporal", "Créditos", "Pago por uso", "Otra")
TABLAS = {"proveedores":"cmp_proveedores","pedidos":"cmp_pedidos","equipos":"cmp_equipos",
          "materiales":"cmp_materiales","licencias":"cmp_licencias","facturas":"eco_gastos"}


def inicializar(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS cmp_proveedores(
        id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL, nombre_clave TEXT NOT NULL UNIQUE,
        razon TEXT NOT NULL, fiscal TEXT NOT NULL, fiscal_clave TEXT UNIQUE, pais TEXT NOT NULL,
        direccion TEXT NOT NULL, contacto TEXT NOT NULL, telefono TEXT NOT NULL, email TEXT NOT NULL,
        web TEXT NOT NULL, categoria TEXT NOT NULL, condiciones TEXT NOT NULL, forma TEXT NOT NULL,
        observaciones TEXT NOT NULL, valoracion INTEGER, activo INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS cmp_pedidos(
        id INTEGER PRIMARY KEY AUTOINCREMENT, proveedor_id INTEGER NOT NULL REFERENCES cmp_proveedores(id),
        numero TEXT NOT NULL, numero_clave TEXT NOT NULL, fecha TEXT NOT NULL, moneda TEXT NOT NULL,
        transporte INTEGER NOT NULL, tasa_transporte TEXT NOT NULL, base INTEGER NOT NULL, impuestos INTEGER NOT NULL, total INTEGER NOT NULL,
        forma TEXT NOT NULL, pago TEXT NOT NULL, empresa TEXT NOT NULL, seguimiento TEXT NOT NULL,
        entrega TEXT, observaciones TEXT NOT NULL, estado TEXT NOT NULL, UNIQUE(proveedor_id,numero_clave));
    CREATE TABLE IF NOT EXISTS cmp_equipos(
        id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL, marca TEXT NOT NULL, modelo TEXT NOT NULL,
        serie TEXT NOT NULL, categoria TEXT NOT NULL, proveedor_id INTEGER REFERENCES cmp_proveedores(id),
        compra TEXT, coste INTEGER, moneda TEXT NOT NULL, factura_id INTEGER REFERENCES eco_gastos(id),
        ubicacion TEXT NOT NULL, puesta_servicio TEXT, garantia TEXT NOT NULL, vence TEXT,
        principal_id INTEGER REFERENCES cmp_equipos(id), estado TEXT NOT NULL, observaciones TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS cmp_materiales(
        id INTEGER PRIMARY KEY AUTOINCREMENT, codigo TEXT NOT NULL, codigo_clave TEXT NOT NULL UNIQUE,
        nombre TEXT NOT NULL, referencia TEXT NOT NULL, categoria TEXT NOT NULL,
        proveedor_id INTEGER REFERENCES cmp_proveedores(id), ubicacion TEXT NOT NULL, minimo INTEGER NOT NULL,
        unidad TEXT NOT NULL, coste INTEGER, ultima_compra TEXT, observaciones TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS cmp_lineas(
        id INTEGER PRIMARY KEY AUTOINCREMENT, pedido_id INTEGER NOT NULL REFERENCES cmp_pedidos(id),
        concepto TEXT NOT NULL, cantidad INTEGER NOT NULL CHECK(cantidad>0), precio INTEGER NOT NULL,
        descuento TEXT NOT NULL, tasa TEXT NOT NULL, base INTEGER NOT NULL, iva INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS cmp_recepciones(
        id INTEGER PRIMARY KEY AUTOINCREMENT, linea_id INTEGER NOT NULL REFERENCES cmp_lineas(id),
        cantidad INTEGER NOT NULL CHECK(cantidad>0), usuario_id INTEGER NOT NULL REFERENCES seg_usuarios(id),
        fecha TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, intento TEXT NOT NULL UNIQUE, huella TEXT NOT NULL,
        destino TEXT NOT NULL, equipo_id INTEGER REFERENCES cmp_equipos(id),
        material_id INTEGER REFERENCES cmp_materiales(id), nota TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS cmp_movimientos(
        id INTEGER PRIMARY KEY AUTOINCREMENT, material_id INTEGER NOT NULL REFERENCES cmp_materiales(id),
        tipo TEXT NOT NULL, cantidad INTEGER NOT NULL CHECK(cantidad<>0), coste INTEGER,
        usuario_id INTEGER NOT NULL REFERENCES seg_usuarios(id), fecha TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        motivo TEXT NOT NULL, orden_id INTEGER REFERENCES ordenes(id), negativo INTEGER NOT NULL DEFAULT 0,
        recepcion_id INTEGER UNIQUE REFERENCES cmp_recepciones(id), intento TEXT UNIQUE, huella TEXT);
    CREATE TABLE IF NOT EXISTS cmp_facturas(
        gasto_id INTEGER PRIMARY KEY REFERENCES eco_gastos(id), proveedor_id INTEGER NOT NULL REFERENCES cmp_proveedores(id),
        numero_clave TEXT NOT NULL, pedido_id INTEGER REFERENCES cmp_pedidos(id), origen TEXT NOT NULL,
        revision_fiscal TEXT NOT NULL, vence TEXT, entrega_gestoria TEXT, UNIQUE(proveedor_id,numero_clave));
    CREATE TABLE IF NOT EXISTS cmp_pagos(
        id INTEGER PRIMARY KEY AUTOINCREMENT, gasto_id INTEGER NOT NULL REFERENCES eco_gastos(id),
        fecha TEXT NOT NULL, importe INTEGER NOT NULL CHECK(importe>0), forma TEXT NOT NULL, referencia TEXT NOT NULL,
        usuario_id INTEGER NOT NULL REFERENCES seg_usuarios(id), intento TEXT UNIQUE, huella TEXT);
    CREATE TABLE IF NOT EXISTS cmp_licencias(
        id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL, equipo_id INTEGER REFERENCES cmp_equipos(id),
        proveedor_id INTEGER REFERENCES cmp_proveedores(id), tipo TEXT NOT NULL, contratacion TEXT,
        activacion TEXT, vence TEXT, coste INTEGER, moneda TEXT NOT NULL, periodicidad TEXT NOT NULL,
        renovacion TEXT NOT NULL, estado TEXT NOT NULL, portal TEXT NOT NULL, condiciones TEXT NOT NULL,
        factura_id INTEGER REFERENCES eco_gastos(id));
    CREATE TABLE IF NOT EXISTS cmp_eventos(
        id INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT NOT NULL, recurso TEXT NOT NULL, recurso_id INTEGER NOT NULL,
        usuario_id INTEGER NOT NULL REFERENCES seg_usuarios(id), fecha TEXT NOT NULL, detalle TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS cmp_documentos(
        id INTEGER PRIMARY KEY AUTOINCREMENT, recurso TEXT NOT NULL, recurso_id INTEGER NOT NULL, tipo TEXT NOT NULL,
        archivo TEXT NOT NULL UNIQUE, nombre TEXT NOT NULL, mime TEXT NOT NULL,
        usuario_id INTEGER NOT NULL REFERENCES seg_usuarios(id), fecha TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS cmp_pedido_fecha ON cmp_pedidos(fecha,proveedor_id);
    CREATE INDEX IF NOT EXISTS cmp_equipo_garantia ON cmp_equipos(vence,proveedor_id);
    CREATE INDEX IF NOT EXISTS cmp_mov_material ON cmp_movimientos(material_id,id);
    CREATE INDEX IF NOT EXISTS cmp_mov_orden ON cmp_movimientos(orden_id);
    CREATE INDEX IF NOT EXISTS cmp_linea_pedido ON cmp_lineas(pedido_id);
    CREATE INDEX IF NOT EXISTS cmp_recepcion_linea ON cmp_recepciones(linea_id);
    CREATE INDEX IF NOT EXISTS cmp_documento_recurso ON cmp_documentos(recurso,recurso_id);
    CREATE INDEX IF NOT EXISTS cmp_evento_recurso ON cmp_eventos(recurso,recurso_id);
    CREATE INDEX IF NOT EXISTS cmp_licencia_vence ON cmp_licencias(vence,proveedor_id);
    CREATE INDEX IF NOT EXISTS cmp_factura_pedido ON cmp_facturas(pedido_id);
    """)
    if "avisos" not in {fila[1] for fila in db.execute("PRAGMA table_info(cmp_licencias)")}:
        db.execute("ALTER TABLE cmp_licencias ADD COLUMN avisos TEXT NOT NULL DEFAULT '7,15,30,60'")


def acceso(db, usuario):
    perfil = usuario["perfil"]
    if perfil == "administrador":
        return {"compras_gestion","inventario_movimientos","administrar"}
    asignados = {r[0] for r in db.execute("SELECT alcance FROM eco_permisos WHERE usuario_id=?", (usuario["id"],))}
    return (asignados & PERMISOS.keys() if perfil == "recepcion"
            else {"consulta_tecnica"} | (asignados & {"inventario_movimientos"}))


def normalizar(valor):
    return catalogo.clave(valor).replace(" ", "")


def texto(datos, nombre, limite=160, obligatorio=False):
    return economia.campo(datos.get(nombre,""),limite,obligatorio)


def opcion(datos, campo, valores, defecto=None):
    valor = datos.get(campo,defecto)
    if valor not in valores:
        raise ValueError(f"Selecciona una opción válida para {campo}.")
    return valor


def fecha(datos, nombre, requerida=False):
    valor = datos.get(nombre)
    return economia.fecha_iso(valor) if valor or requerida else None


def monto(datos, campo, opcional=False):
    valor = datos.get(campo)
    return None if opcional and valor in (None,"") else economia.centimos(economia.numero(valor,100000000))


def cantidad(valor):
    return int(economia.numero(valor,1000000,3)*1000)


def enlace(datos, campo):
    from urllib.parse import urlsplit
    valor = texto(datos,campo,500)
    partes = urlsplit(valor)
    if valor and (partes.scheme not in {"https","http"} or not partes.hostname or partes.username or partes.password or partes.query or partes.fragment):
        raise ValueError("Indica una URL pública sin credenciales ni parámetros.")
    return valor


def divisa(datos):
    valor = texto(datos,"moneda",3) or "EUR"
    if not re.fullmatch(r"[A-Z]{3}",valor):
        raise ValueError("Indica un código de moneda de tres letras.")
    return valor


def fila(db, tabla, id_):
    return db.execute(f"SELECT * FROM {tabla} WHERE id=?", (id_,)).fetchone()


def vinculo(db, datos, campo, tabla, requerido=False):
    id_ = datos.get(campo)
    if id_ is None or id_ == "":
        if requerido:
            raise ValueError(f"Selecciona un registro para {campo}.")
        return None
    if type(id_) is not int or not 0<id_<2**63 or not fila(db,tabla,id_):
        raise ValueError(f"El registro de {campo} no existe.")
    return id_


def guardar(db, tabla, valores, id_=None):
    if id_ is not None:
        db.execute(f"UPDATE {tabla} SET {','.join(k+'=?' for k in valores)} WHERE id=?",(*valores.values(),id_))
        return id_
    return db.execute(f"INSERT INTO {tabla}({','.join(valores)}) VALUES ({','.join('?' for _ in valores)})",
                      tuple(valores.values())).lastrowid


def validar_ficha(db, area, d):
    nombre = texto(d,"nombre",160,True)
    n = {"nombre":nombre}
    if area == "proveedores":
        for campo in ("razon","fiscal","pais","direccion","contacto","telefono","email","categoria","condiciones","forma","observaciones"):
            n[campo] = texto(d,campo,1500 if campo in ("condiciones","observaciones") else 250)
        if n["categoria"] and n["categoria"] not in CATEGORIAS[area]:
            raise ValueError("Categoría de proveedor no válida.")
        marca = d.get("activo",True)
        valoracion = d.get("valoracion")
        if type(marca) is not bool or valoracion is not None and (type(valoracion) is not int or not 1<=valoracion<=5):
            raise ValueError("Indica un estado válido y una valoración de 1 a 5.")
        return n | dict(nombre_clave=normalizar(nombre),fiscal_clave=normalizar(n["fiscal"]) or None,
                        web=enlace(d,"web"),valoracion=valoracion,activo=marca)
    n["proveedor_id"] = vinculo(db,d,"proveedor_id","cmp_proveedores")
    n["coste"] = monto(d,"coste",True)
    if area == "licencias":
        return n | dict(equipo_id=vinculo(db,d,"equipo_id","cmp_equipos"),
            tipo=opcion(d,"tipo",TIPOS_LICENCIA),contratacion=fecha(d,"contratacion"),activacion=fecha(d,"activacion"),
            vence=fecha(d,"vence"),moneda=divisa(d),periodicidad=texto(d,"periodicidad"),
            renovacion=opcion(d,"renovacion",("Manual","Automática"),"Manual"),
            estado=opcion(d,"estado",("Activa","Pendiente","Vencida","Cancelada"),"Pendiente"),
            portal=enlace(d,"portal"),condiciones=texto(d,"condiciones",1500),
            factura_id=vinculo(db,d,"factura_id","eco_gastos"))
    n["categoria"] = opcion(d,"categoria",CATEGORIAS[area])
    n["ubicacion"] = texto(d,"ubicacion")
    n["observaciones"] = texto(d,"observaciones",1500)
    if area == "materiales":
        codigo = texto(d,"codigo",60,True)
        if not normalizar(codigo):
            raise ValueError("El código debe contener letras o números.")
        return n | dict(codigo=codigo,codigo_clave=normalizar(codigo),referencia=texto(d,"referencia"),
                        minimo=cantidad(d.get("minimo","0")),unidad=texto(d,"unidad",40,True),
                        ultima_compra=fecha(d,"ultima_compra"))
    return n | dict(marca=texto(d,"marca"),modelo=texto(d,"modelo"),serie=texto(d,"serie"),
        compra=fecha(d,"compra"),moneda=divisa(d),factura_id=vinculo(db,d,"factura_id","eco_gastos"),
        puesta_servicio=fecha(d,"puesta_servicio"),garantia=texto(d,"garantia",400),vence=fecha(d,"vence"),
        principal_id=vinculo(db,d,"principal_id","cmp_equipos"),estado=opcion(d,"estado",ESTADOS_EQUIPO,"Disponible"))


def existencias(db, id_):
    return db.execute("SELECT coalesce(sum(cantidad),0) FROM cmp_movimientos WHERE material_id=?", (id_,)).fetchone()[0]


def comprobar_imputacion(db,gasto):
    if gasto and db.execute("SELECT 1 FROM dir_costes WHERE gasto_id=?",(gasto,)).fetchone():
        raise economia.Conflicto("La factura ya tiene costes imputados a trabajos. Revisa su asignación en Dirección.")


def calcular_lineas(lineas):
    if not isinstance(lineas,list) or not 1<=len(lineas)<=100 or any(not isinstance(l,dict) for l in lineas):
        raise ValueError("Incluye de 1 a 100 productos o servicios.")
    entradas = [l | {"tipo":"material","precio":str(economia.numero(l.get("precio"),1000000))} for l in lineas]
    resultado, sumas = economia.calcular(entradas)
    return [dict(concepto=l["concepto"],cantidad=cantidad(l["cantidad"]),
                 precio=economia.centimos(Decimal(l["precio"])),descuento=l["descuento"],
                 tasa=l["tasa"],base=l["base"],iva=l["iva"]) for l in resultado], sumas


def historico(db, recurso, id_, tipo, detalle):
    guardar(db,"cmp_eventos",dict(tipo=tipo,recurso=recurso,recurso_id=id_,usuario_id=g.usuario["id"],
                                fecha=date.today().isoformat(),detalle=detalle))
    economia.auditar(db,tipo,recurso,id_)


def material_para_valoracion(db, orden):
    resultado=[]
    for r in db.execute("""SELECT mv.id,m.nombre,mv.cantidad,mv.coste FROM cmp_movimientos mv
                            JOIN cmp_materiales m ON m.id=mv.material_id
                            WHERE mv.orden_id=? AND mv.tipo='Salida' ORDER BY mv.id""",(orden,)):
        coste = economia.euros(r["coste"]) or None
        # Los clientes anteriores leen este coste histórico mediante la clave 'precio'.
        resultado.append(dict(id=r["id"],concepto=r["nombre"],cantidad=str(Decimal(-r["cantidad"])/1000),
                              coste=coste,precio=coste))
    return resultado


def factura_existente(db, proveedor, numero):
    p = normalizar(proveedor)
    aliases = {p}
    for proveedor_ in db.execute("SELECT nombre,razon,fiscal FROM cmp_proveedores"):
        claves={normalizar(v) for v in proveedor_ if normalizar(v)}
        if p in claves:
            aliases.update(claves)
    n = normalizar(numero)
    return next((r["id"] for r in db.execute("""SELECT e.id,e.proveedor,e.factura,p.nombre,p.razon,p.fiscal
               FROM eco_gastos e LEFT JOIN cmp_facturas f ON f.gasto_id=e.id
               LEFT JOIN cmp_proveedores p ON p.id=f.proveedor_id""")
               if normalizar(r["factura"])==n and aliases & {normalizar(r[k] or "") for k in ("proveedor","nombre","razon","fiscal")}),None)


def intento(db, tabla, datos):
    identificador=texto(datos,"intento",80,True)
    huella=sha256(json.dumps(datos,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    existente=db.execute(f"SELECT id,huella FROM {tabla} WHERE intento=?",(identificador,)).fetchone()
    if existente and existente["huella"]!=huella:
        raise economia.Conflicto("El identificador de operación ya se utilizó con otros datos.")
    return identificador,huella,existente


def aviso_vence(valor, umbrales=(7,15,30,60)):
    if not valor:
        return None
    dias=(date.fromisoformat(valor)-date.today()).days
    return dict(dias=dias,umbral=next((x for x in umbrales if dias<=x),None))


def acumular(filas, campo="total"):
    totales={}
    for r in filas:
        if r[campo] is not None:
            moneda=r.get("moneda","EUR")
            totales[moneda]=totales.get(moneda,0)+r[campo]
    return totales


def configurar(app, conexion):
    bp=Blueprint("compras",__name__)

    @contextmanager
    def escritura():
        with closing(conexion()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def cuerpo():
        datos=request.get_json(silent=True)
        if not isinstance(datos,dict):
            raise ValueError("Datos no válidos.")
        return datos

    def autorizar(area, escribir=False):
        if "compras_gestion" in g.compras:
            return
        if area in ("materiales","equipos") and not escribir and g.compras:
            return
        if area=="movimientos" and "inventario_movimientos" in g.compras:
            return
        raise PermissionError("Tu perfil no autoriza esta operación.")

    @bp.before_request
    def permisos():
        with closing(conexion()) as db:
            g.compras=acceso(db,g.usuario)
        if not g.compras:
            raise PermissionError("Tu perfil no tiene acceso a Compras e inventario.")
        request.max_content_length=12*1024**2+65536

    @bp.errorhandler(PermissionError)
    def sin_permiso(exc):
        return jsonify(error=str(exc)),403

    @bp.errorhandler(ValueError)
    def invalido(exc):
        return jsonify(error=str(exc)),409 if isinstance(exc,economia.Conflicto) else 400

    @bp.errorhandler(sqlite3.IntegrityError)
    def restriccion(_):
        return jsonify(error="Ya existe un registro equivalente o el vínculo no es válido."),409

    @bp.get("/compras-inventario")
    def portada():
        return render_template("compras.html")

    @bp.get("/api/compras/opciones")
    def opciones():
        return jsonify(categorias=CATEGORIAS,estados_pedido=ESTADOS_PEDIDO,estados_equipo=ESTADOS_EQUIPO,
                       tipos_licencia=TIPOS_LICENCIA,permisos=sorted(g.compras))

    def listados(db,area,q):
        autorizar(area)
        if area=="facturas" and q.get("mes"):
            inicio,fin=economia.periodo_mes(q["mes"])
            q=dict(q)
            q["desde"]=max(q.get("desde") or inicio,inicio)
            q["hasta"]=min(q.get("hasta") or fin,fin)
        sql={
            "materiales":"""SELECT m.*,coalesce((SELECT sum(x.cantidad) FROM cmp_movimientos x WHERE x.material_id=m.id),0) AS stock FROM cmp_materiales m""",
            "facturas":"""SELECT e.*,f.proveedor_id,f.pedido_id,f.origen,f.revision_fiscal,f.vence,f.entrega_gestoria,
                            (SELECT coalesce(sum(importe),0) FROM cmp_pagos WHERE gasto_id=e.id) AS importe_pagado
                         FROM eco_gastos e LEFT JOIN cmp_facturas f ON f.gasto_id=e.id""",
            "pedidos":"""SELECT p.*,v.nombre AS proveedor,v.categoria,EXISTS(SELECT 1 FROM cmp_facturas f WHERE f.pedido_id=p.id) AS facturado
                         FROM cmp_pedidos p JOIN cmp_proveedores v ON v.id=p.proveedor_id""",
        }.get(area,f"SELECT * FROM {TABLAS[area]}")
        filas=[dict(r) for r in db.execute(sql+" ORDER BY id DESC")]
        if "compras_gestion" not in g.compras:
            for r in filas:
                for restricto in ("coste","moneda","proveedor_id","factura_id"):
                    r.pop(restricto,None)
        consulta=normalizar(q.get("q","")[:160])
        campos=("nombre","razon","fiscal","contacto","telefono","email","codigo","referencia","categoria","numero","proveedor","factura","modelo","serie")
        for r in filas:
            if "vence" in r and area in ("equipos","licencias"):
                umbrales=tuple(map(int,r["avisos"].split(","))) if area=="licencias" else (7,15,30,60)
                r["aviso"]=aviso_vence(r["vence"],umbrales)
        return [r for r in filas if
                (not consulta or any(consulta in normalizar(str(r.get(k) or "")) for k in campos)) and
                (not q.get("proveedor") or str(r.get("proveedor_id"))==q["proveedor"]) and
                (not q.get("categoria") or r.get("categoria")==q["categoria"]) and
                (not q.get("desde") or (r.get("fecha") or r.get("compra") or r.get("contratacion") or "")>=q["desde"]) and
                (not q.get("hasta") or (r.get("fecha") or r.get("compra") or r.get("contratacion") or "")<=q["hasta"])]

    @bp.get("/api/compras/<any(proveedores,pedidos,facturas,equipos,materiales,licencias):area>")
    def listado(area):
        with closing(conexion()) as db:
            return jsonify(listados(db,area,request.args))

    @bp.route("/api/compras/<any(proveedores,pedidos,facturas,equipos,materiales,licencias):area>/<int:id_>",methods=["GET"])
    def detalle(area,id_):
        autorizar(area)
        with closing(conexion()) as db:
            registro=next((r for r in listados(db,area,{}) if r["id"]==id_),None)
            if not registro:
                return jsonify(error="Registro no encontrado."),404
            datos = {"registro":registro}
            datos["documentos"]=[dict(r) for r in db.execute("""SELECT id,tipo,nombre,fecha FROM cmp_documentos
                                  WHERE recurso=? AND recurso_id=? AND (tipo!='Factura' OR ?) ORDER BY id DESC""",
                                  (area,id_,"compras_gestion" in g.compras))]
            datos["historial"]=[dict(r) for r in db.execute("""SELECT e.tipo,e.fecha,e.detalle,u.nombre AS usuario
                FROM cmp_eventos e JOIN seg_usuarios u ON u.id=e.usuario_id WHERE recurso=? AND recurso_id=?
                ORDER BY e.id DESC""",(area,id_))]
            if area=="pedidos":
                datos["lineas"]=[dict(r) for r in db.execute("""SELECT l.*,coalesce((SELECT sum(cantidad) FROM cmp_recepciones
                              WHERE linea_id=l.id),0) AS recibido FROM cmp_lineas l WHERE pedido_id=?""",(id_,))]
                datos["recepciones"]=[dict(r) for r in db.execute("""SELECT r.*,l.concepto FROM cmp_recepciones r
                              JOIN cmp_lineas l ON l.id=r.linea_id WHERE l.pedido_id=? ORDER BY r.id""",(id_,))]
            if area=="equipos":
                datos["accesorios"]=[dict(r) for r in db.execute("SELECT id,nombre FROM cmp_equipos WHERE principal_id=?",(id_,))]
                datos["licencias"]=[dict(r) for r in db.execute("SELECT id,nombre,vence,estado FROM cmp_licencias WHERE equipo_id=?",(id_,))]
            if area=="materiales":
                columnas="m.id,m.tipo,m.cantidad,m.fecha,m.motivo,m.orden_id,m.negativo,u.nombre AS usuario"
                if "compras_gestion" in g.compras:
                    columnas+=",m.coste"
                datos["movimientos"]=[dict(r) for r in db.execute(f"""SELECT {columnas} FROM cmp_movimientos m
                    JOIN seg_usuarios u ON u.id=m.usuario_id WHERE material_id=? ORDER BY m.id DESC""",(id_,))]
            if area=="facturas":
                datos["pagos"]=[dict(r) for r in db.execute("SELECT * FROM cmp_pagos WHERE gasto_id=? ORDER BY fecha,id",(id_,))]
            if area=="proveedores":
                for clave in ("pedidos","facturas","equipos","licencias"):
                    datos[clave]=listados(db,clave,{"proveedor":str(id_)})
                datos["acumulado"]=acumular(r for r in datos["pedidos"] if r["estado"] not in ("Cancelado","Devuelto","Pendiente de realizar"))
                datos["incidencias"]=[dict(r) for r in db.execute("""SELECT e.tipo,e.fecha,e.detalle,e.recurso,e.recurso_id
                          FROM cmp_eventos e WHERE e.tipo IN ('Incidencia','Devolución','Garantía')
                          AND ((e.recurso='proveedores' AND e.recurso_id=?)
                            OR (e.recurso='pedidos' AND e.recurso_id IN (SELECT id FROM cmp_pedidos WHERE proveedor_id=?))
                            OR (e.recurso='equipos' AND e.recurso_id IN (SELECT id FROM cmp_equipos WHERE proveedor_id=?)))
                          ORDER BY e.id DESC""",(id_,id_,id_))]
            return jsonify(datos)

    @bp.post("/api/compras/<any(proveedores,equipos,materiales,licencias):area>")
    @bp.put("/api/compras/<any(proveedores,equipos,materiales,licencias):area>/<int:id_>")
    def ficha(area,id_=None):
        autorizar(area,True)
        datos=cuerpo()
        tabla=TABLAS[area]
        with escritura() as db:
            if id_ is not None and not fila(db,tabla,id_):
                return jsonify(error="Registro no encontrado."),404
            valores=validar_ficha(db,area,datos)
            if area=="licencias" and ("avisos" in datos or id_ is None):
                avisos=datos.get("avisos","7,15,30")
                if not isinstance(avisos,str) or not re.fullmatch(r"[0-9]{1,3}(?:\s*,\s*[0-9]{1,3}){0,7}",avisos.strip()):
                    raise ValueError("Indica hasta ocho umbrales de aviso separados por comas.")
                dias=sorted({int(x) for x in avisos.split(",")})
                if not all(1<=n<=365 for n in dias):
                    raise ValueError("Cada aviso debe estar entre 1 y 365 días.")
                valores["avisos"]=",".join(map(str,dias))
            if area=="proveedores":
                identidad={normalizar(valores[k]) for k in ("nombre","razon") if normalizar(valores[k])}
                if not valores["nombre_clave"] or any(identidad & {normalizar(r["nombre"]),normalizar(r["razon"])}
                    for r in db.execute("SELECT id,nombre,razon FROM cmp_proveedores") if r["id"]!=id_):
                    raise economia.Conflicto("Ya existe un proveedor con ese nombre comercial o razón social.")
            if area=="equipos":
                comprobar_imputacion(db,valores["factura_id"])
                padre=valores["principal_id"]
                while padre:
                    if padre==id_:
                        raise ValueError("Un accesorio no puede depender de sí mismo.")
                    padre=fila(db,tabla,padre)["principal_id"]
            nuevo=guardar(db,tabla,valores,id_)
            historico(db,area,nuevo,"editar_ficha" if id_ else "crear_ficha",valores["nombre"])
            return jsonify(id=nuevo),200 if id_ else 201

    @bp.post("/api/compras/pedidos")
    @bp.put("/api/compras/pedidos/<int:id_>")
    def pedido(id_=None):
        autorizar("pedidos",True)
        d=cuerpo()
        with escritura() as db:
            anterior=fila(db,"cmp_pedidos",id_) if id_ is not None else None
            if id_ is not None and not anterior:
                return jsonify(error="Pedido no encontrado."),404
            estado=opcion(d,"estado",ESTADOS_PEDIDO,ESTADOS_PEDIDO[0])
            if estado in ESTADOS_PEDIDO[4:6] and (not anterior or estado!=anterior["estado"]):
                raise ValueError("Usa el registro de recepción para actualizar el estado de entrega.")
            if anterior and anterior["estado"] in ESTADOS_PEDIDO[4:6] and estado not in ESTADOS_PEDIDO[4:8]:
                raise ValueError("Un pedido recibido se puede tramitar como devolución.")
            valores=dict(fecha=fecha(d,"fecha",True),forma=texto(d,"forma"),
                          pago=opcion(d,"pago",("Pendiente","Parcial","Pagado"),"Pendiente"),
                          empresa=texto(d,"empresa"),seguimiento=texto(d,"seguimiento"),entrega=fecha(d,"entrega"),
                          observaciones=texto(d,"observaciones",1500),estado=estado)
            bloqueado=anterior and (db.execute("""SELECT 1 FROM cmp_recepciones r JOIN cmp_lineas l ON l.id=r.linea_id
                            WHERE l.pedido_id=?""",(id_,)).fetchone() or
                            db.execute("SELECT 1 FROM cmp_facturas WHERE pedido_id=?",(id_,)).fetchone())
            if not bloqueado:
                numero=texto(d,"numero",100,True)
                transporte=monto(d,"transporte",True) or 0
                tasa_transporte=economia.numero(d.get("tasa_transporte") or "0",100)
                iva_transporte=economia.centimos(Decimal(transporte)*tasa_transporte/10000)
                lineas,sumas=calcular_lineas(d.get("lineas"))
                valores.update(numero=numero,numero_clave=normalizar(numero),
                    proveedor_id=vinculo(db,d,"proveedor_id","cmp_proveedores",True),moneda=divisa(d),
                    transporte=transporte,tasa_transporte=str(tasa_transporte),base=sumas["base"]+transporte,
                    impuestos=sumas["iva"]+iva_transporte,total=sumas["total"]+transporte+iva_transporte)
            id_=guardar(db,"cmp_pedidos",valores,id_)
            if not bloqueado:
                db.execute("DELETE FROM cmp_lineas WHERE pedido_id=?",(id_,))
                for linea in lineas:
                    guardar(db,"cmp_lineas",linea|{"pedido_id":id_})
            historico(db,"pedidos",id_,"guardar_pedido",estado)
            return jsonify(id=id_),200 if anterior else 201

    @bp.post("/api/compras/pedidos/<int:id_>/recepciones")
    def recepcionar(id_):
        autorizar("pedidos",True)
        d=cuerpo()
        with escritura() as db:
            clave,huella,previo=intento(db,"cmp_recepciones",d|{"pedido":id_})
            if previo:
                return jsonify(id=previo["id"])
            pedido_=fila(db,"cmp_pedidos",id_)
            if not pedido_ or pedido_["estado"] in ESTADOS_PEDIDO[5:]:
                raise economia.Conflicto("El pedido no admite más recepciones.")
            linea=vinculo(db,d,"linea_id","cmp_lineas",True)
            l=db.execute("""SELECT l.*,coalesce((SELECT sum(cantidad) FROM cmp_recepciones WHERE linea_id=l.id),0) AS recibido
                            FROM cmp_lineas l WHERE id=? AND pedido_id=?""",(linea,id_)).fetchone()
            cantidad_=cantidad(d.get("cantidad"))
            if not l or not 0<cantidad_<=l["cantidad"]-l["recibido"]:
                raise economia.Conflicto("La cantidad supera lo pendiente de esta línea.")
            destino=opcion(d,"destino",("Sin alta","Inventario","Equipamiento"),"Sin alta")
            if destino!="Sin alta":
                for factura_ in db.execute("SELECT gasto_id FROM cmp_facturas WHERE pedido_id=?",(id_,)):
                    comprobar_imputacion(db,factura_["gasto_id"])
            equipo=material=None
            coste=economia.centimos(Decimal(l["base"])*10/l["cantidad"])
            if destino=="Inventario":
                if pedido_["moneda"]!="EUR":
                    coste=monto(d,"coste_eur")
                material=vinculo(db,d,"material_id","cmp_materiales")
                if material:
                    guardar(db,"cmp_materiales",{"coste":coste,"ultima_compra":date.today().isoformat()},material)
                else:
                    ficha_material=d.get("material")
                    if not isinstance(ficha_material,dict):
                        raise ValueError("Selecciona o registra el material a recibir.")
                    valores=validar_ficha(db,"materiales",ficha_material|dict(proveedor_id=pedido_["proveedor_id"],
                        coste=economia.euros(coste),ultima_compra=date.today().isoformat()))
                    material=guardar(db,"cmp_materiales",valores)
                    historico(db,"materiales",material,"crear_ficha",valores["nombre"])
            if destino=="Equipamiento":
                if cantidad_!=1000:
                    raise ValueError("Registra cada equipo en una recepción individual.")
                campos=d.get("equipo")
                if not isinstance(campos,dict):
                    raise ValueError("Introduce los datos del equipo.")
                equipo=guardar(db,"cmp_equipos",validar_ficha(db,"equipos",campos|dict(proveedor_id=pedido_["proveedor_id"],
                    compra=pedido_["fecha"],coste=economia.euros(coste),moneda=pedido_["moneda"])))
                historico(db,"equipos",equipo,"crear_equipo_recepcion","Alta al recibir un pedido")
            recepcion=guardar(db,"cmp_recepciones",dict(linea_id=linea,cantidad=cantidad_,usuario_id=g.usuario["id"],
                              intento=clave,huella=huella,destino=destino,equipo_id=equipo,material_id=material,nota=texto(d,"nota",600)))
            if material:
                guardar(db,"cmp_movimientos",dict(material_id=material,tipo="Entrada",cantidad=cantidad_,coste=coste,
                        usuario_id=g.usuario["id"],motivo="Recepción de pedido",recepcion_id=recepcion))
            pendiente=db.execute("""SELECT 1 FROM cmp_lineas l WHERE pedido_id=? AND cantidad>
                        coalesce((SELECT sum(cantidad) FROM cmp_recepciones WHERE linea_id=l.id),0)""",(id_,)).fetchone()
            estado="Recibido parcialmente" if pendiente else "Recibido"
            guardar(db,"cmp_pedidos",{"estado":estado},id_)
            historico(db,"pedidos",id_,"recibir_pedido",estado)
            return jsonify(id=recepcion,equipo_id=equipo,estado=estado),201

    @bp.post("/api/compras/materiales/<int:id_>/movimientos")
    def movimiento(id_):
        autorizar("movimientos",True)
        if "inventario_movimientos" not in g.compras:
            raise PermissionError("Se requiere permiso de movimientos.")
        d=cuerpo()
        tipo=opcion(d,"tipo",("Entrada","Salida","Devolución","Ajuste"))
        motivo=texto(d,"motivo",500,True)
        magnitud=cantidad(d.get("cantidad"))
        delta=-magnitud if tipo=="Salida" or tipo in ("Ajuste","Devolución") and d.get("reducir") is True else magnitud
        if not delta:
            raise ValueError("La cantidad debe ser distinta de cero.")
        with escritura() as db:
            clave,huella,previo=intento(db,"cmp_movimientos",d|{"material":id_})
            if previo:
                return jsonify(id=previo["id"])
            material=fila(db,"cmp_materiales",id_)
            if not material:
                return jsonify(error="Material no encontrado."),404
            orden=vinculo(db,d,"orden_id","ordenes")
            if orden and tipo not in ("Salida","Devolución"):
                raise ValueError("Vincula la orden solo a consumos y devoluciones.")
            negativo=existencias(db,id_)+delta<0
            if negativo and ("administrar" not in g.compras or d.get("autorizar_negativo") is not True):
                raise economia.Conflicto("Existencias insuficientes. Solo Administración puede autorizar un saldo negativo.")
            movimiento_id=guardar(db,"cmp_movimientos",dict(material_id=id_,tipo=tipo,cantidad=delta,
                coste=material["coste"],usuario_id=g.usuario["id"],motivo=motivo,orden_id=orden,
                negativo=negativo,intento=clave,huella=huella))
            historico(db,"materiales",id_,"movimiento_negativo_autorizado" if negativo else "movimiento_material",motivo)
            return jsonify(id=movimiento_id,stock=existencias(db,id_)),201

    @bp.post("/api/compras/facturas")
    @bp.put("/api/compras/facturas/<int:id_>")
    def factura(id_=None):
        autorizar("facturas",True)
        d=cuerpo()
        with escritura() as db:
            proveedor=vinculo(db,d,"proveedor_id","cmp_proveedores",True)
            p=fila(db,"cmp_proveedores",proveedor)
            pedido_=vinculo(db,d,"pedido_id","cmp_pedidos")
            if pedido_ and fila(db,"cmp_pedidos",pedido_)["proveedor_id"]!=proveedor:
                raise ValueError("El pedido corresponde a otro proveedor.")
            if id_ is None:
                id_=vinculo(db,d,"gasto_existente","eco_gastos")
            anterior=fila(db,"eco_gastos",id_) if id_ else None
            if id_ and not anterior:
                return jsonify(error="Factura no encontrada."),404
            if id_ and pedido_ and db.execute("""SELECT 1 FROM cmp_recepciones r JOIN cmp_lineas l ON l.id=r.linea_id
                            WHERE l.pedido_id=? AND r.destino IN ('Inventario','Equipamiento')""",(pedido_,)).fetchone():
                comprobar_imputacion(db,id_)
            fiscal=opcion(d,"origen",("Nacional","Intracomunitaria","Importación"),"Nacional")
            revision=opcion(d,"revision_fiscal",("Pendiente de revisión","Revisada por gestoría"),"Pendiente de revisión")
            numero=texto(d,"factura",120,True)
            numero_clave=normalizar(numero)
            if not numero_clave:
                raise ValueError("Indica un número de factura identificable.")
            for alias in (p["nombre"],p["razon"],p["fiscal"]):
                repetida=factura_existente(db,alias,numero) if alias else None
                if repetida and repetida!=id_:
                    return jsonify(error="La factura ya está en Gestión económica. Vincula ese gasto existente.",gasto_id=repetida),409
            base,iva=monto(d,"base"),monto(d,"iva")
            if anterior:
                pagos=db.execute("SELECT coalesce(sum(importe),0) FROM cmp_pagos WHERE gasto_id=?",(id_,)).fetchone()[0]
                if pagos>base+iva:
                    raise ValueError("El total no puede quedar por debajo de los pagos registrados.")
                imputado=db.execute("SELECT coalesce(sum(importe),0) FROM dir_costes WHERE gasto_id=?",(id_,)).fetchone()[0]
                if imputado>base:
                    raise ValueError("La base no puede quedar por debajo de los costes ya imputados.")
            entrega=fecha(d,"entrega_gestoria")
            vinculado=anterior and db.execute("SELECT 1 FROM cmp_facturas WHERE gasto_id=?",(id_,)).fetchone()
            gestoria=bool(entrega) or bool(anterior and anterior["gestoria"] and not vinculado)
            valores=dict(proveedor=p["nombre"],proveedor_clave=normalizar(p["nombre"]),factura=numero,
                         factura_clave=numero_clave,fecha=fecha(d,"fecha",True),concepto=texto(d,"concepto",400,True),
                         categoria=texto(d,"categoria",80) or "Compras",base=base,iva=iva,total=base+iva,
                         pagado=bool(anterior and anterior["pagado"]),gestoria=gestoria)
            if anterior and pagos:
                valores["pagado"]=pagos==base+iva
            gasto=guardar(db,"eco_gastos",valores,id_)
            db.execute("""INSERT INTO cmp_facturas VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(gasto_id) DO UPDATE SET
                proveedor_id=excluded.proveedor_id,numero_clave=excluded.numero_clave,pedido_id=excluded.pedido_id,
                origen=excluded.origen,revision_fiscal=excluded.revision_fiscal,vence=excluded.vence,
                entrega_gestoria=excluded.entrega_gestoria""",
                (gasto,proveedor,numero_clave,pedido_,fiscal,revision,fecha(d,"vence"),entrega))
            historico(db,"facturas",gasto,"vincular_factura" if anterior else "crear_factura",numero)
            return jsonify(id=gasto),200 if anterior else 201

    @bp.post("/api/compras/facturas/<int:id_>/pagos")
    def pagar(id_):
        autorizar("facturas",True)
        datos=cuerpo()
        with escritura() as db:
            intento_=huella=None
            if datos.get("intento"):
                intento_,huella,existente=intento(db,"cmp_pagos",datos|{"factura_id":id_})
                if existente:
                    return jsonify(id=existente["id"])
            gasto=fila(db,"eco_gastos",id_)
            if not gasto:
                return jsonify(error="Factura no encontrada."),404
            importe=monto(datos,"importe")
            previo=db.execute("SELECT coalesce(sum(importe),0) FROM cmp_pagos WHERE gasto_id=?",(id_,)).fetchone()[0]
            if gasto["pagado"] or not 0<importe<=gasto["total"]-previo:
                raise economia.Conflicto("El importe supera el saldo pendiente.")
            pago=guardar(db,"cmp_pagos",dict(gasto_id=id_,importe=importe,fecha=fecha(datos,"fecha",True),
                         forma=texto(datos,"forma",80,True),referencia=texto(datos,"referencia"),usuario_id=g.usuario["id"],
                         intento=intento_,huella=huella))
            db.execute("UPDATE eco_gastos SET pagado=? WHERE id=?",(previo+importe==gasto["total"],id_))
            historico(db,"facturas",id_,"pago_factura","Pago registrado")
            return jsonify(id=pago),201

    @bp.post("/api/compras/<any(proveedores,pedidos,equipos,licencias):area>/<int:id_>/eventos")
    def evento(area,id_):
        autorizar(area,True)
        d=cuerpo()
        tipos=("Mantenimiento","Calibración","Garantía","Incidencia","Devolución","Nota")
        tipo=opcion(d,"tipo",tipos)
        detalle_=texto(d,"detalle",1600,True)
        with escritura() as db:
            if not fila(db,TABLAS[area],id_):
                return jsonify(error="Registro no encontrado."),404
            historico(db,area,id_,tipo,detalle_)
        return jsonify(ok=True),201

    @bp.post("/api/compras/<any(pedidos,facturas,equipos,licencias):area>/<int:id_>/documentos")
    def adjuntar(area,id_):
        autorizar(area,True)
        archivo=request.files.get("archivo")
        if not archivo:
            raise ValueError("Selecciona un documento PDF o una imagen.")
        contenido=archivo.stream.read(12*1024**2+1)
        tipo=opcion(request.form,"tipo",("Factura","Fotografía","Manual","Documentación"),"Documentación")
        if not 0<len(contenido)<=12*1024**2:
            raise ValueError("El documento debe tener hasta 12 MiB.")
        formatos={"JPEG":(".jpg","image/jpeg"),"PNG":(".png","image/png"),"WEBP":(".webp","image/webp")}
        if contenido.startswith(b"%PDF-") and tipo!="Fotografía":
            extension,mime=".pdf","application/pdf"
        else:
            from io import BytesIO
            from PIL import Image,UnidentifiedImageError
            try:
                with Image.open(BytesIO(contenido)) as img:
                    extension,mime=formatos[img.format]
                    img.verify()
            except (UnidentifiedImageError,KeyError,OSError,Image.DecompressionBombError) as exc:
                raise ValueError("Usa PDF, JPEG, PNG o WebP.") from exc
        raiz=economia.adjuntos(app.config["DATABASE"])
        nombre="cmp-"+uuid4().hex+extension
        raiz.mkdir(parents=True,exist_ok=True)
        destino=raiz/nombre
        try:
            with escritura() as db:
                if not fila(db,TABLAS[area],id_):
                    return jsonify(error="Registro no encontrado."),404
                destino.write_bytes(contenido)
                doc=guardar(db,"cmp_documentos",dict(recurso=area,recurso_id=id_,tipo=tipo,archivo=nombre,
                            nombre=Path(archivo.filename or nombre).name[:160],mime=mime,usuario_id=g.usuario["id"]))
                historico(db,area,id_,"adjuntar_documento",tipo)
        except BaseException:
            destino.unlink(missing_ok=True)
            raise
        return jsonify(id=doc),201

    @bp.get("/api/compras/documentos/<int:id_>")
    def documento(id_):
        with closing(conexion()) as db:
            d=fila(db,"cmp_documentos",id_)
            if not d:
                return jsonify(error="Documento no encontrado."),404
            autorizar(d["recurso"])
            if d["tipo"]=="Factura":
                autorizar("facturas")
            return send_file(economia.adjuntos(app.config["DATABASE"])/d["archivo"],
                             as_attachment=not (request.args.get("vista")=="1" and d["mime"].startswith("image/")),
                             mimetype=d["mime"],download_name=d["nombre"])

    @bp.get("/api/compras/facturas/<int:id_>/archivo")
    def archivo_gasto(id_):
        autorizar("facturas")
        with closing(conexion()) as db:
            d=fila(db,"eco_gastos",id_)
            if not d or not d["archivo"]:
                return jsonify(error="Factura sin documento."),404
            return send_file(economia.adjuntos(app.config["DATABASE"])/d["archivo"],as_attachment=True,
                             mimetype="application/pdf",download_name=f"factura-{id_}.pdf")

    @bp.get("/api/compras/panel")
    def panel():
        opciones_=dict(request.args)
        with closing(conexion()) as db:
            equipos=listados(db,"equipos",opciones_)
            materiales=listados(db,"materiales",opciones_)
            bajo=[r for r in materiales if r["stock"]<r["minimo"]]
            garantias=[r for r in equipos if r["aviso"] and r["aviso"]["umbral"] and r["estado"]!="Retirado"]
            datos=dict(stock_bajo=bajo,garantias=garantias)
            if "compras_gestion" in g.compras:
                pedidos=listados(db,"pedidos",opciones_)
                facturas=listados(db,"facturas",opciones_)
                licencias=listados(db,"licencias",opciones_)
                inicio,fin=economia.periodo_mes(request.args.get("mes",date.today().strftime("%Y-%m")))
                datos.update(inversion=acumular(equipos,"coste"),compras_mes=acumular(
                    r for r in pedidos if inicio<=r["fecha"]<=fin and r["estado"] not in ("Pendiente de realizar","Devuelto","Cancelado")),
                    valor_inventario=sum(economia.centimos(Decimal(r["stock"])*r["coste"]/100000) for r in materiales if r["coste"] is not None),
                    pedidos_pendientes=[r for r in pedidos if r["estado"] in ESTADOS_PEDIDO[:5]],
                    facturas_pendientes=[r for r in pedidos if r["estado"] in ESTADOS_PEDIDO[4:6] and not r["facturado"]],
                    gestoria=[r for r in facturas if not r["gestoria"]],
                    licencias=[r for r in licencias if r["aviso"] and r["aviso"]["umbral"] and r["estado"]!="Cancelada"],
                    gastos_corrientes=sum(r["total"] for r in facturas if inicio<=r["fecha"]<=fin and
                        not db.execute("SELECT 1 FROM cmp_equipos WHERE factura_id=?",(r["id"],)).fetchone() and
                        not db.execute("""SELECT 1 FROM cmp_facturas f JOIN cmp_lineas l ON l.pedido_id=f.pedido_id
                            JOIN cmp_recepciones rec ON rec.linea_id=l.id WHERE f.gasto_id=? AND rec.destino IN ('Inventario','Equipamiento')""",
                            (r["id"],)).fetchone()))
            return jsonify(datos)

    @bp.get("/api/compras/ordenes/<int:id_>/consumos")
    def consumos(id_):
        autorizar("materiales")
        with closing(conexion()) as db:
            if not fila(db,"ordenes",id_):
                return jsonify(error="Orden no encontrada."),404
            filas=[dict(r) for r in db.execute("""SELECT x.tipo,x.fecha,x.cantidad,x.motivo,m.nombre
                        FROM cmp_movimientos x JOIN cmp_materiales m ON m.id=x.material_id
                        WHERE x.orden_id=? ORDER BY x.id DESC""",(id_,))]
            return jsonify(filas)

    @bp.get("/api/compras/<any(facturas,pedidos,equipos,materiales,licencias):area>.<formato>")
    def exportar(area,formato):
        with closing(conexion()) as db:
            datos=listados(db,area,request.args)
        campos={
            "facturas":[("fecha","Fecha"),("proveedor","Proveedor"),("factura","Número"),("base","Base"),
                        ("iva","IVA"),("total","Total"),("origen","Origen"),("entrega_gestoria","Gestoría")],
            "pedidos":[("fecha","Fecha"),("proveedor","Proveedor"),("numero","Número"),("estado","Estado"),("total","Total"),("moneda","Moneda")],
            "equipos":[("nombre","Nombre"),("marca","Marca"),("modelo","Modelo"),("ubicacion","Ubicación"),("estado","Estado"),("vence","Garantía")],
            "materiales":[("codigo","Código"),("nombre","Nombre"),("categoria","Categoría"),("ubicacion","Ubicación"),("stock","Existencias"),("unidad","Unidad")],
            "licencias":[("nombre","Software"),("tipo","Tipo"),("vence","Vence"),("estado","Estado"),("renovacion","Renovación")],
        }[area]
        def celda(campo,valor):
            if campo in ("base","iva","total"):
                return economia.euros(valor)
            if campo=="stock":
                return str(Decimal(valor)/1000)
            return "" if valor is None else valor
        filas=[[rotulo for _,rotulo in campos]]+[[celda(k,r.get(k)) for k,_ in campos] for r in datos]
        return economia.exportacion(formato,area.capitalize(),filas,[],"compras-"+area)

    app.register_blueprint(bp)
