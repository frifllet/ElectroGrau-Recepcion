"""Indicadores operativos y registro de costes y tiempos."""
import json
import sqlite3
from calendar import monthrange
from collections import defaultdict
from contextlib import closing,contextmanager
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal,ROUND_CEILING

from flask import Blueprint,g,jsonify,render_template,request

import economia as eco


PERMISO="direccion_lectura"
COSTES=("Archivos externos","Licencias y accesos","Servicios subcontratados","Transporte","Otros costes directos")
GASTOS=("Alquiler","Suministros","Seguros","Gestoría","Licencias","Consumibles","Servicios externos",
        "Transporte","Gastos financieros","Otros gastos corrientes","Inversión en equipamiento")
ESCENARIOS=("Conservador","Previsto","Optimista")


def inicializar(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS dir_sesiones(
      id INTEGER PRIMARY KEY AUTOINCREMENT, orden_id INTEGER NOT NULL REFERENCES ordenes(id),
      usuario_id INTEGER NOT NULL REFERENCES seg_usuarios(id),
      tipo TEXT NOT NULL CHECK(tipo IN ('Intervención','Espera de recambios')),
      inicio INTEGER NOT NULL, actual INTEGER, fin INTEGER, estado TEXT NOT NULL,
      CHECK(fin IS NULL OR fin>=inicio));
    CREATE TABLE IF NOT EXISTS dir_tramos(
      id INTEGER PRIMARY KEY AUTOINCREMENT,sesion_id INTEGER NOT NULL REFERENCES dir_sesiones(id),
      inicio INTEGER NOT NULL,fin INTEGER NOT NULL CHECK(fin>inicio));
    CREATE INDEX IF NOT EXISTS dir_sesion_orden ON dir_sesiones(orden_id,tipo,inicio);
    CREATE INDEX IF NOT EXISTS dir_tramo_sesion ON dir_tramos(sesion_id,inicio);
    CREATE UNIQUE INDEX IF NOT EXISTS dir_sesion_abierta ON dir_sesiones(orden_id) WHERE estado IN ('En curso','En pausa');
    CREATE UNIQUE INDEX IF NOT EXISTS dir_usuario_abierto ON dir_sesiones(usuario_id) WHERE estado IN ('En curso','En pausa') AND tipo='Intervención';
    CREATE TABLE IF NOT EXISTS dir_correcciones(
      id INTEGER PRIMARY KEY AUTOINCREMENT,tramo_id INTEGER NOT NULL REFERENCES dir_tramos(id),
      usuario_id INTEGER NOT NULL REFERENCES seg_usuarios(id),fecha TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      anterior_inicio INTEGER NOT NULL,anterior_fin INTEGER NOT NULL,nuevo_inicio INTEGER NOT NULL,
      nuevo_fin INTEGER NOT NULL,motivo TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS dir_costes(
      id INTEGER PRIMARY KEY AUTOINCREMENT,orden_id INTEGER NOT NULL REFERENCES ordenes(id),
      gasto_id INTEGER REFERENCES eco_gastos(id),tipo TEXT NOT NULL,importe INTEGER NOT NULL CHECK(importe>0),
      fecha TEXT NOT NULL,concepto TEXT NOT NULL,usuario_id INTEGER NOT NULL REFERENCES seg_usuarios(id));
    CREATE UNIQUE INDEX IF NOT EXISTS dir_coste_factura_orden ON dir_costes(gasto_id,orden_id,tipo);
    CREATE UNIQUE INDEX IF NOT EXISTS dir_coste_manual_unico ON dir_costes(orden_id,tipo,fecha,concepto,importe) WHERE gasto_id IS NULL;
    CREATE INDEX IF NOT EXISTS dir_coste_orden ON dir_costes(orden_id);
    CREATE TABLE IF NOT EXISTS dir_clasificaciones(
      gasto_id INTEGER PRIMARY KEY REFERENCES eco_gastos(id),categoria TEXT NOT NULL,naturaleza TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS dir_revision(
      orden_id INTEGER PRIMARY KEY REFERENCES ordenes(id),costes INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS dir_equipos(
      equipo_id INTEGER NOT NULL REFERENCES cmp_equipos(id),orden_id INTEGER NOT NULL REFERENCES ordenes(id),
      PRIMARY KEY(equipo_id,orden_id),UNIQUE(orden_id));
    CREATE TABLE IF NOT EXISTS dir_mantenimiento(
      id INTEGER PRIMARY KEY AUTOINCREMENT,equipo_id INTEGER NOT NULL REFERENCES cmp_equipos(id),
      gasto_id INTEGER NOT NULL UNIQUE REFERENCES eco_gastos(id));
    CREATE TABLE IF NOT EXISTS dir_escenarios(
      nombre TEXT PRIMARY KEY,datos TEXT NOT NULL,actualizado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    """)


def acceso(db,usuario):
    return usuario["perfil"]=="administrador" or bool(db.execute(
        "SELECT 1 FROM eco_permisos WHERE usuario_id=? AND alcance=?",(usuario["id"],PERMISO)).fetchone())


def periodo(q,hoy=None):
    hoy=hoy or date.today()
    modo=q.get("periodo","mes")
    if modo=="personalizado":
        a,b=(date.fromisoformat(eco.fecha_iso(q.get(k))) for k in ("desde","hasta"))
    elif modo=="hoy":
        a=b=hoy
    elif modo=="semana":
        a=hoy-timedelta(days=hoy.weekday()); b=a+timedelta(days=6)
    elif modo in ("mes","trimestre","anio"):
        mes=hoy.month if modo=="mes" else (hoy.month-1)//3*3+1 if modo=="trimestre" else 1
        ultimo=mes+({"mes":0,"trimestre":2,"anio":11}[modo])
        a=date(hoy.year,mes,1); b=date(hoy.year,ultimo,monthrange(hoy.year,ultimo)[1])
    else:
        raise ValueError("Periodo no válido.")
    if a>b or (b-a).days>3652 or a.year<1900 or b.year>2200:
        raise ValueError("Introduce un rango válido de hasta diez años.")
    return a,b


def entero(n,d):
    return eco.centimos(Decimal(n)/Decimal(d)/100) if d else None


def fecha_orden(valor):
    if not valor:
        return None
    if "/" in valor:
        return datetime.strptime(valor[:10],"%d/%m/%Y").date().isoformat()
    return date.fromisoformat(valor[:10]).isoformat()


def tramos(db,orden):
    return [dict(r) for r in db.execute("""SELECT t.*,s.tipo,s.usuario_id FROM dir_tramos t JOIN dir_sesiones s
                    ON s.id=t.sesion_id WHERE s.orden_id=? ORDER BY t.inicio,t.id""",(orden,))]


def comprobar_solape(db,orden,usuario,tipo,inicio,fin,excluir=None,sesion=None):
    if inicio>=fin:
        raise ValueError("El fin debe ser posterior al inicio.")
    superpuesto=db.execute("""SELECT 1 FROM dir_tramos t JOIN dir_sesiones s ON s.id=t.sesion_id
        WHERE (s.orden_id=? OR (?='Intervención' AND s.usuario_id=? AND s.tipo='Intervención'))
        AND t.inicio<? AND t.fin>? AND t.id IS NOT ? LIMIT 1""",(orden,tipo,usuario,fin,inicio,excluir)).fetchone()
    activo=db.execute("""SELECT 1 FROM dir_sesiones WHERE estado='En curso' AND id IS NOT ?
        AND (orden_id=? OR (?='Intervención' AND usuario_id=? AND tipo='Intervención')) AND actual<? LIMIT 1""",
        (sesion,orden,tipo,usuario,fin)).fetchone()
    if superpuesto or activo:
        raise eco.Conflicto("El tramo se solapa con una intervención o espera existente.")


def instante(valor):
    try:
        dt=datetime.fromisoformat(valor)
        if dt.tzinfo is None:
            raise ValueError()
        return int(dt.timestamp())
    except (ValueError,TypeError,OverflowError,OSError) as exc:
        raise ValueError("Indica una fecha y hora con zona horaria.") from exc


def simulacion(d):
    def n(k,maximo=100000000):
        return eco.numero(d.get(k),maximo)
    fijos=n("fijos")
    variable=n("variable_pct",100)
    if variable>=100:
        raise ValueError("El porcentaje variable debe ser inferior al 100 %.")
    remuneracion=n("remuneracion")
    objetivo=n("facturacion")
    ticket=n("ticket")
    dias=n("dias",31)
    horas=n("horas",744)
    margen=1-variable/100
    equilibrio=fijos/margen
    necesario=max((fijos+remuneracion)/margen,objetivo)
    trabajos=int((necesario/ticket).to_integral_value(rounding=ROUND_CEILING)) if ticket else None
    return {"equilibrio":eco.centimos(equilibrio),"necesario":eco.centimos(necesario),"trabajos":trabajos,
            "diarios":str((Decimal(trabajos)/dias).quantize(Decimal(".01"))) if trabajos is not None and dias else None,
            "hora":eco.centimos(necesario/horas) if horas else None}


def fuente(db):
    def filas(sql):
        return [dict(r) for r in db.execute(sql)]
    facturas=filas("""SELECT l.id,l.cliente_id,l.fecha_factura,l.vence,l.base,l.total,c.tipo
        FROM eco_liquidaciones l JOIN clientes c ON c.id=l.cliente_id WHERE l.factura IS NOT NULL AND l.fecha_factura IS NOT NULL""")
    cobros=filas("""SELECT p.*,l.cliente_id,l.fecha_factura FROM eco_cobros p
                  JOIN eco_liquidaciones l ON l.id=p.liquidacion_id""")
    gastos=filas("""SELECT g.*,d.categoria AS clase,d.naturaleza,
      (SELECT coalesce(sum(importe),0) FROM dir_costes WHERE gasto_id=g.id) AS imputado,
      EXISTS(SELECT 1 FROM cmp_equipos WHERE factura_id=g.id) OR EXISTS(SELECT 1 FROM cmp_facturas f
          JOIN cmp_lineas l ON l.pedido_id=f.pedido_id JOIN cmp_recepciones r ON r.linea_id=l.id
          WHERE f.gasto_id=g.id AND r.destino='Equipamiento') AS inversion,
      EXISTS(SELECT 1 FROM cmp_facturas f JOIN cmp_lineas l ON l.pedido_id=f.pedido_id
          JOIN cmp_recepciones r ON r.linea_id=l.id WHERE f.gasto_id=g.id AND r.destino='Inventario') AS inventario
      FROM eco_gastos g LEFT JOIN dir_clasificaciones d ON d.gasto_id=g.id""")
    pagos=filas("SELECT fecha,importe FROM cmp_pagos")
    existencias=filas("""SELECT m.coste,SUM(x.cantidad) AS cantidad FROM cmp_materiales m
        JOIN cmp_movimientos x ON x.material_id=m.id GROUP BY m.id HAVING SUM(x.cantidad)>0""")
    equipos=filas("""SELECT e.*,p.nombre AS proveedor,
       (SELECT sum(g.base) FROM dir_mantenimiento m JOIN eco_gastos g ON g.id=m.gasto_id WHERE m.equipo_id=e.id) mantenimiento
       FROM cmp_equipos e LEFT JOIN cmp_proveedores p ON p.id=e.proveedor_id""")
    licencias=filas("SELECT id,nombre,equipo_id,vence,coste,moneda,estado FROM cmp_licencias")
    clientes=filas("SELECT id,nombre,tipo,substr(creado,1,10) AS creado FROM clientes")
    ordenes=filas("""SELECT o.id,o.numero,o.cliente_id,o.tipo,o.estado,o.fecha,c.tipo AS tipo_cliente,
      coalesce((SELECT json_extract(t.value,'$.base') FROM json_each(l.datos,'$.trabajos') t
                        WHERE json_extract(t.value,'$.id')=o.id),v.base) AS valor,
      CASE WHEN l.id IS NULL THEN v.lineas ELSE (SELECT json_extract(t.value,'$.lineas') FROM json_each(l.datos,'$.trabajos') t
                        WHERE json_extract(t.value,'$.id')=o.id) END AS lineas,
      l.fecha_factura,l.id AS liquidacion,coalesce(r.costes,0) AS revisado,eq.equipo_id,
      (SELECT h.fecha FROM historial_ordenes h WHERE h.orden_id=o.id AND h.accion='Estado'
       AND h.detalle LIKE '%→ Finalizado' ORDER BY h.id DESC LIMIT 1) AS cierre,
      (SELECT e.fecha FROM entregas e WHERE e.orden_id=o.id) AS entrega
      FROM ordenes o JOIN clientes c ON c.id=o.cliente_id LEFT JOIN eco_valoraciones v ON v.orden_id=o.id
      LEFT JOIN eco_liquidacion_orden lo ON lo.orden_id=o.id LEFT JOIN eco_liquidaciones l ON l.id=lo.liquidacion_id
      LEFT JOIN dir_revision r ON r.orden_id=o.id LEFT JOIN dir_equipos eq ON eq.orden_id=o.id""")
    duraciones=defaultdict(lambda:defaultdict(int))
    for r in filas("""SELECT s.orden_id,s.tipo,sum(t.fin-t.inicio) AS segundos FROM dir_sesiones s
                       JOIN dir_tramos t ON t.sesion_id=s.id GROUP BY s.orden_id,s.tipo"""):
        duraciones[r["orden_id"]][r["tipo"]]=r["segundos"]
    costes=defaultdict(list)
    for r in filas("SELECT * FROM dir_costes ORDER BY id"):
        costes[r["orden_id"]].append(r)
    materiales=defaultdict(dict)
    for r in filas("""SELECT x.*,m.nombre FROM cmp_movimientos x JOIN cmp_materiales m ON m.id=x.material_id
                       WHERE x.orden_id IS NOT NULL ORDER BY x.id"""):
        lotes=materiales[r["orden_id"]].setdefault(r["material_id"],[])
        if r["tipo"]=="Salida":
            lotes.append([r["nombre"],-r["cantidad"],r["coste"]])
        elif r["tipo"]=="Devolución" and r["cantidad"]>0:
            devuelto=r["cantidad"]
            for lote in reversed(lotes):
                descontar=min(devuelto,lote[1])
                lote[1]-=descontar; devuelto-=descontar
                if not devuelto:
                    break
    for o in ordenes:
        id_=o["id"]
        o.update(fecha=fecha_orden(o["fecha"]),cierre=fecha_orden(o["cierre"]),entrega=fecha_orden(o["entrega"]),
                 lineas=json.loads(o["lineas"] or "[]"),costes=costes[id_],segundos=duraciones[id_]["Intervención"],
                 espera=duraciones[id_]["Espera de recambios"])
        o["materiales"]=[{"concepto":nombre,"cantidad_miles":unidades,"coste":precio,
                          "importe":entero(unidades*precio,1000) if precio is not None else None}
                         for lotes in materiales[id_].values() for nombre,unidades,precio in lotes if unidades>0]
        o["coste"]=sum(c["importe"] for c in o["costes"])+sum(m["importe"] or 0 for m in o["materiales"])
        o["completo"]=bool(o["revisado"] and o["segundos"] and o["valor"] is not None and
                          all(m["importe"] is not None for m in o["materiales"]))
        o["margen"]=None if o["valor"] is None else o["valor"]-o["coste"]
        o["por_hora"]=entero(o["margen"]*3600,o["segundos"]) if o["margen"] is not None else None
        o["margen_con_datos_completos"]=o["margen"] if o["completo"] else None
        o["hora_con_datos_completos"]=o["por_hora"] if o["completo"] else None
        o["permanencia_dias"]=(date.fromisoformat(o["entrega"])-date.fromisoformat(o["fecha"])).days if o["entrega"] else None
    servicios={r["id"]:r for r in filas("""SELECT s.id,s.codigo,s.nombre,c.nombre AS categoria
                FROM tarifa_servicios s JOIN tarifa_categorias c ON c.id=s.categoria_id""")}
    return dict(facturas=facturas,cobros=cobros,gastos=gastos,pagos=pagos,equipos=equipos,licencias=licencias,existencias=existencias,
                clientes=clientes,ordenes=ordenes,servicios=servicios)


def clasificar(gasto):
    if gasto["inversion"] or gasto["clase"]=="Inversión en equipamiento":
        return "Inversión en equipamiento"
    if gasto["inventario"]:
        return "Compras para inventario"
    return gasto["clase"] or "Sin clasificar"


def dentro(fecha,a,b):
    return bool(fecha and a<=fecha<=b)


def resumir(fuente_,a,b):
    d=fuente_
    facturas=[x for x in d["facturas"] if dentro(x["fecha_factura"],a,b)]
    cobros=[x for x in d["cobros"] if dentro(x["fecha"],a,b)]
    acumulados=defaultdict(int)
    for c in d["cobros"]:
        if c["fecha"]<=b:
            acumulados[c["liquidacion_id"]]+=c["importe"]
    saldos=[(x,max(0,x["total"]-acumulados[x["id"]])) for x in d["facturas"] if x["fecha_factura"]<=b]
    trabajos=[o for o in d["ordenes"] if o["estado"] in ("Finalizado","Archivado","Entregado") and dentro(o["cierre"],a,b)]
    gastos=[x for x in d["gastos"] if dentro(x["fecha"],a,b)]
    corrientes=sum(max(0,x["base"]-x["imputado"]) for x in gastos
                  if clasificar(x) not in ("Inversión en equipamiento","Compras para inventario"))
    inversion=defaultdict(int)
    for e in d["equipos"]:
        if e["coste"] is not None and dentro(e["compra"],a,b):
            inversion[e["moneda"]]+=e["coste"]
    total_cobrado=sum(x["importe"] for x in cobros)
    euros=sum(x["base"] for x in facturas)
    facturados=[o for o in d["ordenes"] if dentro(o["fecha_factura"],a,b)]
    directos=sum(o["coste"] for o in facturados)
    provisional=any(not o["completo"] for o in facturados) or any(clasificar(x)=="Sin clasificar" for x in gastos)
    return dict(base=euros,total=sum(x["total"] for x in facturas),cobros=total_cobrado,
        pendiente=sum(s for _,s in saldos),vencido=sum(s for x,s in saldos if x["vence"] and x["vence"]<b),gastos=corrientes,
        directos=directos,inversion=dict(inversion),margen=euros-directos-corrientes,
        margen_con_datos_completos=None if provisional else euros-directos-corrientes,
        provisional=provisional,
        caja=total_cobrado-sum(p["importe"] for p in d["pagos"] if dentro(p["fecha"],a,b)),
        trabajos=len(trabajos),ticket=entero(euros,len(facturados)),
        nuevos=sum(dentro(c["creado"],a,b) for c in d["clientes"]),
        talleres=len({o["cliente_id"] for o in trabajos if o["tipo_cliente"]=="taller"}),
        trabajos_pendientes=sum(o["estado"] in ("Recibido","En proceso") and o["fecha"]<=b for o in d["ordenes"]),
        por_facturar=sum(bool(o["cierre"] and o["cierre"]<=b and
                          (not o["fecha_factura"] or o["fecha_factura"]>b)) for o in d["ordenes"]),
        talleres_base=sum(x["base"] for x in facturas if x["tipo"]=="taller"),
        particulares_base=sum(x["base"] for x in facturas if x["tipo"]=="particular"),
        empresas_base=sum(x["base"] for x in facturas if x["tipo"]=="empresa"))


def informe(db,q):
    inicio,fin=periodo(q)
    a,b=inicio.isoformat(),fin.isoformat()
    d=fuente(db)
    resumen=resumir(d,a,b)
    trabajos=[o for o in d["ordenes"] if dentro(o["cierre"] or o["fecha"],a,b)]
    finalizados=[o for o in trabajos if o["cierre"] and o["estado"] in ("Finalizado","Entregado","Archivado")]
    finalizados_ids={o["id"] for o in finalizados}
    todos_facturados=[o for o in d["ordenes"] if dentro(o["fecha_factura"],a,b)]
    facturas_cliente=defaultdict(int)
    for o in todos_facturados:
        facturas_cliente[o["cliente_id"]]+=1
    por_cliente=defaultdict(list)
    for o in finalizados:
        por_cliente[o["cliente_id"]].append(o)
    clientes=[]
    for c in d["clientes"]:
        id_=c["id"]
        ts=por_cliente[id_]
        fs=[f for f in d["facturas"] if f["cliente_id"]==id_ and f["fecha_factura"]<=b]
        if not ts and not fs and not dentro(c["creado"],a,b):
            continue
        ps=[p for p in d["cobros"] if p["cliente_id"]==id_ and p["fecha"]<=b]
        fs_periodo=[f for f in fs if f["fecha_factura"]>=a]
        importe=sum(f["base"] for f in fs_periodo)
        dias=[((date.fromisoformat(p["fecha"])-date.fromisoformat(p["fecha_factura"])).days,p["importe"])
              for p in ps if p["fecha_factura"] and p["fecha"]>=max(a,p["fecha_factura"])]
        facturas_cliente_ids={f["id"] for f in fs}
        visitas=sorted({o["cierre"] for o in ts})
        frecuencia=(date.fromisoformat(visitas[-1])-date.fromisoformat(visitas[0])).days if len(visitas)>1 else None
        clientes.append(c | dict(trabajos=len(ts),facturacion=importe,medio=entero(importe,facturas_cliente[id_]),
            pendiente=max(0,sum(f["total"] for f in fs)-sum(p["importe"] for p in ps
                                                          if p["liquidacion_id"] in facturas_cliente_ids)),
            dias_cobro=entero(sum(dias_*importe for dias_,importe in dias),sum(importe for _,importe in dias)),
            frecuencia=entero(frecuencia,len(visitas)-1) if frecuencia is not None else None,
            ultimo=max((o["cierre"] for o in d["ordenes"] if o["cliente_id"]==id_ and o["cierre"] and o["cierre"]<=b),default=None),
            nuevo=dentro(c["creado"],a,b),recurrente=sum(o["cliente_id"]==id_ and bool(o["cierre"] and o["cierre"]<=b) for o in d["ordenes"])>1,
            margen=sum(o["margen"] for o in ts) if ts and all(o["completo"] for o in ts) else None))
    servicios={}
    for o in finalizados+[o for o in todos_facturados if o["id"] not in finalizados_ids]:
        ids={l["catalogo"]["servicio_id"] for l in o["lineas"] if l.get("catalogo")}
        tiene_atribucion=len(ids)==1 and all(l.get("catalogo") or l.get("tipo")=="material" for l in o["lineas"])
        for id_ in ids:
            ficha=d["servicios"].get(id_)
            if not ficha:
                continue
            k=(id_,o["tipo_cliente"])
            s=servicios.setdefault(k,ficha | dict(tipo=o["tipo_cliente"],trabajos=0,base=0,facturados=0,casos=0,
                         coste=0,segundos=0,margen=0,evolucion={}))
            if o["id"] in finalizados_ids:
                s["trabajos"]+=1
            if dentro(o["fecha_factura"],a,b):
                subtotal=sum(l["base"] for l in o["lineas"] if l.get("catalogo",{}).get("servicio_id")==id_)
                s["base"]+=subtotal;s["facturados"]+=1
                mes=o["fecha_factura"][:7];s["evolucion"][mes]=s["evolucion"].get(mes,0)+subtotal
            if o["id"] in finalizados_ids and o["completo"] and tiene_atribucion:
                s["casos"]+=1;s["coste"]+=o["coste"];s["segundos"]+=o["segundos"];s["margen"]+=o["margen"]
    for s in servicios.values():
        s.update(importe_medio=entero(s["base"],s["facturados"]),coste_medio=entero(s["coste"],s["casos"]),
            tiempo_medio=entero(s["segundos"],s["casos"]),margen_medio=entero(s["margen"],s["casos"]),
            margen_hora=entero(s["margen"]*3600,s["segundos"]))
    gastos=[g | {"clasificacion":clasificar(g),"operativo":max(0,g["base"]-g["imputado"])
             if clasificar(g) not in ("Inversión en equipamiento","Compras para inventario") else 0}
             for g in d["gastos"] if dentro(g["fecha"],a,b)]
    equipo=[]
    hoy=date.today()
    for e in d["equipos"]:
        ls=[l for l in d["licencias"] if l["equipo_id"]==e["id"]]
        asociados=[o for o in d["ordenes"] if o["equipo_id"]==e["id"]]
        estimacion=None
        if asociados and e["moneda"]=="EUR" and e["coste"] is not None and all(o["completo"] for o in asociados):
            estimacion=sum(o["margen"] for o in asociados)-e["coste"]-(e["mantenimiento"] or 0)
        equipo.append({k:e[k] for k in ("id","nombre","categoria","proveedor","compra","coste","moneda","vence","mantenimiento")} |
            dict(adquirido=dentro(e["compra"],a,b),licencias=ls,trabajos=len(asociados),recuperacion=estimacion,
                 garantia_proxima=bool(e["vence"] and hoy.isoformat()<=e["vence"]<=(hoy+timedelta(days=60)).isoformat())))
    mensual=[]
    mes=inicio.replace(day=1)
    while mes<=fin:
        ultimo=mes.replace(day=monthrange(mes.year,mes.month)[1])
        m=resumir(d,max(inicio,mes).isoformat(),min(fin,ultimo).isoformat())
        acumulada=sum(e["coste"] or 0 for e in d["equipos"] if e["moneda"]=="EUR" and e["compra"] and e["compra"]<=min(fin,ultimo).isoformat())
        mensual.append({"mes":mes.isoformat()[:7],"inversion_acumulada":acumulada}|m)
        mes=ultimo+timedelta(days=1)
    duracion=fin-inicio+timedelta(days=1)
    anterior=(inicio-duracion,inicio-timedelta(days=1))
    stock=d["existencias"]
    inventario_actual=dict(valor=sum(entero(x["cantidad"]*x["coste"],1000) for x in stock if x["coste"] is not None),
                           articulos_sin_coste=sum(x["coste"] is None for x in stock))
    periodos={g["fecha"][:7] for g in gastos if g["naturaleza"]=="Fijo" and g["operativo"]>0}
    fijos=sum(g["operativo"] for g in gastos if g["naturaleza"]=="Fijo")
    coste_variable=sum(g["operativo"] for g in gastos if g["naturaleza"]=="Variable")+resumen["directos"]
    segundos=[o["segundos"] for o in finalizados if o["segundos"]]
    sugerencias=dict(fijos=entero(fijos,len(periodos)),ticket=resumen["ticket"],
                    variable_pct=entero(coste_variable*10000,resumen["base"]) if resumen["base"] and not resumen["provisional"] else None,
                    tiempo_medio=entero(sum(segundos),len(segundos)),facturacion_historica=resumen["base"])
    return dict(desde=a,hasta=b,resumen=resumen,comparacion=resumir(d,*(x.isoformat() for x in anterior)),
                comparacion_desde=anterior[0].isoformat(),comparacion_hasta=anterior[1].isoformat(),
                trabajos=trabajos,clientes=clientes,servicios=list(servicios.values()),gastos=gastos,equipos=equipo,
                mensual=mensual,inventario_actual=inventario_actual,sugerencias=sugerencias)


def configurar(app,conexion):
    bp=Blueprint("direccion",__name__)

    @contextmanager
    def escritura():
        with closing(conexion()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def cuerpo():
        d=request.get_json(silent=True)
        if not isinstance(d,dict):
            raise ValueError("Datos no válidos.")
        return d

    def ficha(db,tabla,id_):
        if type(id_) is not int or not 0<id_<2**63:
            raise ValueError("Identificador no válido.")
        r=db.execute(f"SELECT * FROM {tabla} WHERE id=?",(id_,)).fetchone()
        if r is None:
            raise ValueError("El registro no existe.")
        return r

    def admin():
        if g.usuario["perfil"]!="administrador":
            raise PermissionError("Esta operación requiere Administración.")

    @bp.before_request
    def proteger():
        if request.endpoint.rsplit(".",1)[-1] in {"tiempos","operar_tiempo","pagina_tiempos"}:
            return
        with closing(conexion()) as db:
            if not acceso(db,g.usuario):
                raise PermissionError("Tu perfil no autoriza el acceso a Dirección.")
        if request.method not in {"GET","HEAD","OPTIONS"} and request.endpoint!="direccion.calcular":
            admin()

    @bp.errorhandler(PermissionError)
    def denegado(exc):
        return jsonify(error=str(exc)),403

    @bp.errorhandler(ValueError)
    def invalido(exc):
        return jsonify(error=str(exc)),409 if isinstance(exc,eco.Conflicto) else 400

    @bp.errorhandler(sqlite3.IntegrityError)
    def restricciones(_):
        return jsonify(error="La operación ya está registrada o se solapa con otra."),409

    @bp.get("/direccion")
    def portada():
        return render_template("direccion.html",admin=g.usuario["perfil"]=="administrador",
                               costes=COSTES,gastos=GASTOS,escenarios=ESCENARIOS)

    @bp.get("/api/direccion/informe")
    def datos_informe():
        with closing(conexion()) as db:
            db.execute("BEGIN")
            return jsonify(informe(db,request.args))

    @bp.get("/api/direccion/informe.<formato>")
    def exportar(formato):
        with closing(conexion()) as db:
            db.execute("BEGIN")
            i=informe(db,request.args)
        hoja=request.args.get("seccion","cuadro")
        definiciones=["Periodo: "+i["desde"]+" a "+i["hasta"],
          "Facturación por fecha de factura emitida. Cobros por fecha efectiva registrada.",
          "Saldos al cierre; caja registrada = cobros menos pagos registrados. No es tesorería bancaria.",
          "Margen operativo estimado: base facturada menos costes directos conocidos y gastos corrientes."]
        campos={
          "trabajos":("Número","Cliente (ID)","Base","Coste","Margen","Segundos","Estado de costes"),
          "clientes":("Cliente","Tipo","Trabajos","Base","Saldo","Días de cobro"),
          "servicios":("Código","Servicio","Tipo","Trabajos","Base","Margen medio","Margen/hora"),
          "gastos":("Fecha","Categoría","Naturaleza","Base","Operativo"),
          "equipos":("Equipo","Categoría","Proveedor","Coste","Moneda","Recuperación estimada"),
        }
        euros=eco.euros
        if hoja=="cuadro":
            filas=[["Indicador","Valor"]]+[[k,json.dumps(v,ensure_ascii=False) if isinstance(v,dict) else
                   euros(v) if k in {"base","total","cobros","pendiente","vencido","gastos","directos","margen_con_datos_completos","caja","ticket","talleres_base","particulares_base","empresas_base"}
                   else v] for k,v in i["resumen"].items() if k!="margen"]
        elif hoja=="trabajos":
            filas=[campos[hoja]]+[[o["numero"],o["cliente_id"],euros(o["valor"]),euros(o["coste"]),euros(o["margen_con_datos_completos"]),
                                  o["segundos"],"Completo" if o["completo"] else "Provisional"] for o in i[hoja]]
        elif hoja=="clientes":
            filas=[campos[hoja]]+[[c["nombre"],c["tipo"],c["trabajos"],euros(c["facturacion"]),
                                  euros(c["pendiente"]),c["dias_cobro"] if c["dias_cobro"] is not None else ""] for c in i[hoja]]
        elif hoja=="servicios":
            filas=[campos[hoja]]+[[s["codigo"],s["nombre"],s["tipo"],s["trabajos"],euros(s["base"]),
                                  euros(s["margen_medio"]),euros(s["margen_hora"])] for s in i[hoja]]
        elif hoja=="gastos":
            filas=[campos[hoja]]+[[g["fecha"],g["clasificacion"],g["naturaleza"] or "",euros(g["base"]),
                                  euros(g["operativo"])] for g in i[hoja]]
        elif hoja=="equipos":
            filas=[campos[hoja]]+[[e["nombre"],e["categoria"],e["proveedor"] or "",euros(e["coste"]),e["moneda"],
                                  euros(e["recuperacion"])] for e in i[hoja]]
        else:
            raise ValueError("Informe no disponible.")
        return eco.exportacion(formato,"Dirección y estadísticas",filas,definiciones,"direccion-"+hoja)

    @bp.get("/api/direccion/ordenes/<int:orden>/tiempos")
    def tiempos(orden):
        with closing(conexion()) as db:
            o=ficha(db,"ordenes",orden)
            entrega=db.execute("SELECT fecha FROM entregas WHERE orden_id=?",(orden,)).fetchone()
            sesiones=[dict(r) for r in db.execute("SELECT * FROM dir_sesiones WHERE orden_id=? ORDER BY id DESC",(orden,))]
            return jsonify(numero=o["numero"],entrada=o["fecha"],entrega=entrega[0] if entrega else None,
                           sesiones=sesiones,tramos=tramos(db,orden),administrar=g.usuario["perfil"]=="administrador",
                           usuario=g.usuario["id"])

    @bp.get("/ordenes/<int:orden>/tiempos")
    def pagina_tiempos(orden):
        with closing(conexion()) as db:
            o=ficha(db,"ordenes",orden)
        return render_template("tiempos.html",orden=orden,numero=o["numero"])

    @bp.post("/api/direccion/ordenes/<int:orden>/tiempos")
    def operar_tiempo(orden):
        d=cuerpo()
        accion=d.get("accion")
        tipo=d.get("tipo","Intervención")
        if tipo not in ("Intervención","Espera de recambios"):
            raise ValueError("Tipo de tiempo inválido.")
        usuario=g.usuario["id"]
        ahora=int(datetime.now(timezone.utc).timestamp())
        with escritura() as db:
            ficha(db,"ordenes",orden)
            if accion=="iniciar":
                abierta=db.execute("SELECT * FROM dir_sesiones WHERE orden_id=? AND estado IN ('En curso','En pausa')",(orden,)).fetchone()
                if abierta:
                    if abierta["usuario_id"]==usuario and abierta["tipo"]==tipo and abierta["estado"]=="En curso":
                        return jsonify(id=abierta["id"])
                    raise eco.Conflicto("Ya hay una sesión abierta en la orden.")
                comprobar_solape(db,orden,usuario,tipo,ahora,ahora+1)
                id_=db.execute("""INSERT INTO dir_sesiones(orden_id,usuario_id,tipo,inicio,actual,estado)
                                  VALUES (?,?,?,?,?,'En curso')""",(orden,usuario,tipo,ahora,ahora)).lastrowid
            elif accion=="manual":
                inicio,fin=(instante(d.get(k)) for k in ("inicio","fin"))
                if fin>ahora or fin-inicio>86400:
                    raise ValueError("Registra un tramo pasado de hasta 24 horas.")
                comprobar_solape(db,orden,usuario,tipo,inicio,fin)
                id_=db.execute("""INSERT INTO dir_sesiones(orden_id,usuario_id,tipo,inicio,fin,estado)
                                  VALUES (?,?,?,?,?,'Finalizada')""",(orden,usuario,tipo,inicio,fin)).lastrowid
                db.execute("INSERT INTO dir_tramos(sesion_id,inicio,fin) VALUES (?,?,?)",(id_,inicio,fin))
            elif accion=="corregir":
                admin()
                id_=d.get("tramo_id")
                tramo=ficha(db,"dir_tramos",id_)
                s=ficha(db,"dir_sesiones",tramo["sesion_id"])
                if s["orden_id"]!=orden or s["estado"]!="Finalizada":
                    raise ValueError("La corrección se aplica a tramos de una sesión finalizada de esta orden.")
                motivo=eco.campo(d.get("motivo"),600)
                inicio,fin=(instante(d.get(k)) for k in ("inicio","fin"))
                if fin>ahora or fin-inicio>86400:
                    raise ValueError("Registra un tramo pasado de hasta 24 horas.")
                comprobar_solape(db,orden,s["usuario_id"],s["tipo"],inicio,fin,excluir=id_)
                db.execute("""INSERT INTO dir_correcciones(tramo_id,usuario_id,anterior_inicio,anterior_fin,nuevo_inicio,nuevo_fin,motivo)
                              VALUES (?,?,?,?,?,?,?)""",(id_,usuario,tramo["inicio"],tramo["fin"],inicio,fin,motivo))
                db.execute("UPDATE dir_tramos SET inicio=?,fin=? WHERE id=?",(inicio,fin,id_))
                db.execute("""UPDATE dir_sesiones SET inicio=(SELECT min(inicio) FROM dir_tramos WHERE sesion_id=?),
                              fin=(SELECT max(fin) FROM dir_tramos WHERE sesion_id=?) WHERE id=?""",(s["id"],s["id"],s["id"]))
            elif accion in ("pausar","reanudar","finalizar"):
                id_=d.get("sesion_id")
                s=ficha(db,"dir_sesiones",id_)
                if s["orden_id"]!=orden or s["usuario_id"]!=usuario and g.usuario["perfil"]!="administrador":
                    raise PermissionError("La sesión pertenece a otra orden o usuario.")
                estado={"pausar":"En pausa","reanudar":"En curso","finalizar":"Finalizada"}[accion]
                if s["estado"]==estado:
                    return jsonify(id=id_)
                if s["estado"]=="Finalizada" or accion=="reanudar" and s["estado"]!="En pausa":
                    raise eco.Conflicto("La sesión cambió de estado. Recarga sus datos.")
                if accion=="reanudar":
                    comprobar_solape(db,orden,s["usuario_id"],s["tipo"],ahora,ahora+1,sesion=id_)
                if s["estado"]=="En curso" and ahora>s["actual"]:
                    comprobar_solape(db,orden,s["usuario_id"],s["tipo"],s["actual"],ahora,sesion=id_)
                    db.execute("INSERT INTO dir_tramos(sesion_id,inicio,fin) VALUES (?,?,?)",(id_,s["actual"],ahora))
                db.execute("UPDATE dir_sesiones SET estado=?,actual=?,fin=? WHERE id=?",
                           (estado,ahora if estado=="En curso" else None,ahora if estado=="Finalizada" else None,id_))
            else:
                raise ValueError("Acción de tiempo no válida.")
            eco.auditar(db,"tiempo_"+accion,"ordenes",orden)
        return jsonify(id=id_)

    @bp.post("/api/direccion/ordenes/<int:orden>/costes")
    def coste(orden):
        d=cuerpo()
        tipo=d.get("tipo")
        if tipo not in COSTES:
            raise ValueError("Selecciona un tipo de coste directo.")
        importe=eco.centimos(eco.numero(d.get("importe"),100000000))
        if importe<=0:
            raise ValueError("Introduce un coste positivo.")
        gasto=d.get("gasto_id")
        concepto=eco.campo(d.get("concepto"),300)
        with escritura() as db:
            ficha(db,"ordenes",orden)
            if gasto is not None:
                existente=ficha(db,"eco_gastos",gasto)
                actual=db.execute("SELECT coalesce(sum(importe),0) FROM dir_costes WHERE gasto_id=?",(gasto,)).fetchone()[0]
                mantenimiento=db.execute("SELECT 1 FROM dir_mantenimiento WHERE gasto_id=?",(gasto,)).fetchone()
                if mantenimiento or actual+importe>existente["base"] or any(x["id"]==gasto and clasificar(x) in
                     ("Inversión en equipamiento","Compras para inventario") for x in fuente(db)["gastos"]):
                    raise eco.Conflicto("El importe supera la base disponible o la compra está asignada a inversión o inventario.")
            id_=db.execute("""INSERT INTO dir_costes(orden_id,gasto_id,tipo,importe,fecha,concepto,usuario_id)
                            VALUES (?,?,?,?,?,?,?)""",(orden,gasto,tipo,importe,eco.fecha_iso(d.get("fecha")),concepto,g.usuario["id"])).lastrowid
            eco.auditar(db,"imputar_coste","ordenes",orden)
        return jsonify(id=id_),201

    @bp.put("/api/direccion/ordenes/<int:orden>/revision")
    def revision(orden):
        d=cuerpo()
        if type(d.get("costes")) is not bool:
            raise ValueError("Confirma el estado de revisión.")
        with escritura() as db:
            ficha(db,"ordenes",orden)
            db.execute("""INSERT INTO dir_revision VALUES (?,?) ON CONFLICT(orden_id) DO UPDATE SET costes=excluded.costes""",
                       (orden,d["costes"]))
            eco.auditar(db,"revisar_costes","ordenes",orden)
        return jsonify(ok=True)

    @bp.put("/api/direccion/gastos/<int:id_>")
    def clasificacion(id_):
        d=cuerpo()
        if d.get("categoria") not in GASTOS or d.get("naturaleza") not in ("Fijo","Variable"):
            raise ValueError("Selecciona la categoría y naturaleza del gasto.")
        with escritura() as db:
            ficha(db,"eco_gastos",id_)
            if d["categoria"]=="Inversión en equipamiento" and db.execute("SELECT 1 FROM dir_costes WHERE gasto_id=?",(id_,)).fetchone():
                raise eco.Conflicto("El gasto ya está imputado a una orden.")
            db.execute("""INSERT INTO dir_clasificaciones VALUES (?,?,?) ON CONFLICT(gasto_id) DO UPDATE SET
                       categoria=excluded.categoria,naturaleza=excluded.naturaleza""",(id_,d["categoria"],d["naturaleza"]))
            eco.auditar(db,"clasificar_gasto","gastos",id_)
        return jsonify(ok=True)

    @bp.post("/api/direccion/equipos/<int:id_>/vinculos")
    def equipo(id_):
        d=cuerpo()
        with escritura() as db:
            ficha(db,"cmp_equipos",id_)
            if d.get("orden_id"):
                orden=ficha(db,"ordenes",d["orden_id"])["id"]
                db.execute("INSERT INTO dir_equipos VALUES (?,?)",(id_,orden))
            else:
                gasto=ficha(db,"eco_gastos",d.get("gasto_id"))["id"]
                if db.execute("SELECT 1 FROM dir_costes WHERE gasto_id=?",(gasto,)).fetchone():
                    raise eco.Conflicto("El gasto ya se imputó a una orden.")
                db.execute("INSERT INTO dir_mantenimiento(equipo_id,gasto_id) VALUES (?,?)",(id_,gasto))
            eco.auditar(db,"vincular_inversion","equipos",id_)
        return jsonify(ok=True),201

    @bp.get("/api/direccion/escenarios")
    def escenarios():
        with closing(conexion()) as db:
            return jsonify({r["nombre"]:json.loads(r["datos"]) for r in db.execute("SELECT * FROM dir_escenarios")})

    @bp.post("/api/direccion/simulacion")
    def calcular():
        return jsonify(simulacion(cuerpo()))

    @bp.put("/api/direccion/escenarios/<nombre>")
    def guardar_escenario(nombre):
        if nombre not in ESCENARIOS:
            raise ValueError("Escenario no válido.")
        d=cuerpo()
        valores={k:d.get(k) for k in ("fijos","variable_pct","remuneracion","facturacion","ticket","dias","horas")}
        resultado=simulacion(valores)
        with escritura() as db:
            db.execute("""INSERT INTO dir_escenarios(nombre,datos) VALUES (?,?) ON CONFLICT(nombre)
                          DO UPDATE SET datos=excluded.datos,actualizado=CURRENT_TIMESTAMP""",
                       (nombre,json.dumps(valores)))
            eco.auditar(db,"guardar_escenario","direccion")
        return jsonify(resultado)

    app.register_blueprint(bp)
