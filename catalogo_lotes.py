"""Importación idempotente de listas comerciales suministradas localmente."""
import json
import sqlite3
from contextlib import closing
from hashlib import sha256

import catalogo
import economia


def leer_lote(archivo):
    with archivo.open("rb") as flujo:
        contenido = flujo.read(262145)
    if len(contenido) > 262144:
        raise ValueError("El lote comercial supera 256 KiB.")
    lote = json.loads(contenido.decode("utf-8-sig"))
    if not isinstance(lote,dict) or not isinstance(lote.get("referencias"),list) or not lote["referencias"]:
        raise ValueError("El lote comercial debe contener referencias.")
    return lote, sha256(contenido).hexdigest()


def aplicar_lote(db, lote, huella):
    identificador = economia.campo(lote.get("lote"),80)
    origen = economia.campo(lote.get("origen"),180)
    anterior = db.execute("SELECT huella FROM tarifa_lotes WHERE lote=?", (identificador,)).fetchone()
    if anterior:
        if anterior["huella"] != huella:
            raise ValueError("Este lote ya se importó con otro contenido.")
        return "Lote ya incorporado. No se hicieron cambios."
    db.execute("INSERT INTO tarifa_lotes(lote,huella,origen) VALUES (?,?,?)",(identificador,huella,origen))
    creados, reutilizados, precios, conservados = 0, 0, 0, 0
    servicios = set()
    for entrada in lote["referencias"]:
        if not isinstance(entrada,dict):
            raise ValueError("Referencia comercial no válida.")
        nombre = economia.campo(entrada.get("nombre"),150)
        codigo = economia.campo(entrada.get("codigo"),32)
        coincide = economia.campo(entrada.get("equivalente",""),32,False)
        modalidad = entrada.get("modalidad","fijo")
        unidad = economia.campo(entrada.get("unidad"),40)
        condiciones = economia.campo(entrada.get("condiciones",""),900,False)
        if not isinstance(modalidad,str) or modalidad not in catalogo.MODALIDADES:
            raise ValueError("Modalidad comercial no válida.")
        aportados = {campo:entrada.get(campo) for campo in ("precio_taller","precio_publico")}
        if modalidad != "presupuesto" and any(v in (None,"") for v in aportados.values()):
            raise ValueError("Una referencia sin precio debe indicar que está sujeta a presupuesto.")
        datos = {campo:None if v in (None,"") else economia.centimos(economia.numero(v,1000000))
                 for campo,v in aportados.items()}
        claves = [catalogo.clave(c).replace(" ","") for c in (codigo,coincide)]
        encontrados = db.execute("""SELECT * FROM tarifa_servicios WHERE codigo_clave IN (?,?) OR nombre_clave=?""",
                                    (*claves,catalogo.clave(nombre))).fetchall()
        if len(encontrados)>1:
            raise ValueError(f"Hay coincidencias ambiguas para {codigo}. Revisa la equivalencia del lote.")
        cambios = []
        if encontrados:
            fila, = encontrados
            servicio = fila["id"]
            if servicio in servicios or db.execute("SELECT 1 FROM tarifa_condiciones WHERE servicio_id=? AND lote IS NOT NULL",
                                                    (servicio,)).fetchone():
                raise ValueError(f"El servicio de {codigo} ya tiene una referencia comercial.")
            actual = {k:fila[k] for k in catalogo.CAMPOS}
            for campo, valor in datos.items():
                if valor is None:
                    continue
                historial = db.execute("SELECT 1 FROM tarifa_historial WHERE servicio_id=? AND campo=?",
                                        (servicio,campo)).fetchone()
                if actual[campo] is None and not historial:
                    cambios.append((campo,None,valor))
                    actual[campo] = valor
                else:
                    conservados += 1
            catalogo.guardar(db,actual,fila)
            reutilizados += 1
        else:
            categoria = economia.campo(entrada.get("categoria"),100)
            db.execute("INSERT INTO tarifa_categorias(nombre,clave) VALUES (?,?) ON CONFLICT(clave) DO NOTHING",
                       (categoria,catalogo.clave(categoria)))
            categoria_id = db.execute("SELECT id FROM tarifa_categorias WHERE clave=?",(catalogo.clave(categoria),)).fetchone()[0]
            campos = catalogo.validar(db,dict(codigo=codigo,nombre=nombre,descripcion=nombre,
                 unidad=unidad,categoria_id=categoria_id,activo=False,iva="21",**aportados))
            servicio = catalogo.guardar(db,campos)
            cambios = [(k,None,v) for k,v in datos.items() if v is not None]
            creados += 1
        db.execute("""INSERT INTO tarifa_condiciones(servicio_id,modalidad,referencia,condiciones,unidad,lote)
                    VALUES (?,?,?,?,?,?) ON CONFLICT(servicio_id) DO UPDATE SET
                    referencia=excluded.referencia,condiciones=excluded.condiciones,unidad=excluded.unidad,lote=excluded.lote""",
                   (servicio,modalidad,nombre,condiciones,unidad,identificador))
        catalogo.indexar(db,servicio)
        evento = db.execute("INSERT INTO seg_auditoria(operacion,recurso,recurso_id) VALUES ('importar_tarifa','servicios',?)",
                            (servicio,)).lastrowid
        db.executemany("INSERT INTO tarifa_historial VALUES (?,?,?,?,?)",
                       ((evento,servicio,k,a,n) for k,a,n in cambios))
        precios += len(cambios)
        servicios.add(servicio)
    return (f"{len(servicios)} referencias incorporadas. {reutilizados} servicios reutilizados, "
            f"{creados} nuevos inactivos, {precios} importes incorporados y {conservados} conservados.")


def importar_con_respaldo(conexion, archivo):
    from pathlib import Path

    import app as aplicacion
    import copias_cifradas

    lote, huella = leer_lote(archivo)
    base = Path(aplicacion.app.config["DATABASE"]).resolve()
    ruta_clave = aplicacion.ruta_clave_copias()
    if not base.is_file() or not ruta_clave:
        raise ValueError("La base existente y la clave de copias cifradas deben estar configuradas.")
    identificador = economia.campo(lote.get("lote"),80)
    with closing(sqlite3.connect(base.as_uri()+"?mode=ro",uri=True)) as db:
        existe = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tarifa_lotes'").fetchone()
        previo = db.execute("SELECT huella FROM tarifa_lotes WHERE lote=?",(identificador,)).fetchone() if existe else None
        if previo:
            if previo[0] != huella:
                raise ValueError("Este lote ya se importó con otro contenido.")
            return "Lote ya incorporado. No se hicieron cambios."
    destino = aplicacion.destino_copias()
    clave = copias_cifradas.cargar_clave(ruta_clave,destino)
    respaldo = copias_cifradas.copiar(base,aplicacion.raiz_lab(),destino,clave,"v0153")
    copias_cifradas.verificar(respaldo,clave,base.parent)
    aplicacion.inicializar()
    with closing(conexion()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        resultado = aplicar_lote(db,lote,huella)
    return "Copia cifrada verificada: " + respaldo.name + "\n" + resultado
