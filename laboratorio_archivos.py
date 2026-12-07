"""Almacenamiento e importación de adjuntos del laboratorio."""
import io
import json
import shutil
import sqlite3
import stat
from datetime import datetime, timezone
from contextlib import closing
from hashlib import file_digest, sha256
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4
from zipfile import BadZipFile, ZipFile
from zlib import error as ErrorCompresion

from PIL import Image, ImageOps, UnidentifiedImageError

import laboratorio as lab


CATEGORIAS = (
    "Identificación", "Conector y pinout", "Placa electrónica", "Componentes",
    "Esquema del fabricante", "Conexión real", "Capturas de diagnosis",
    "Mediciones", "Resultados", "Errores",
)
IMAGENES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
LECTURAS = {".bin", ".hex", ".eep", ".eeprom", ".ori", ".raw", ".rom", ".s19", ".srec", ".dump", ".dat"}
MAX_MANIFIESTO = 200_000


class Conflicto(ValueError):
    pass


class FaltaTituloAlta(ValueError):
    pass


def metadatos(datos, foto, nombre):
    campos = {}
    for clave, limite, defecto in (
        ("titulo", 200, nombre[:200]), ("categoria", 80, ""), ("descripcion", 4000, ""),
    ):
        valor = datos.get(clave, defecto)
        if not isinstance(valor, str) or len(valor) > limite:
            raise ValueError(f"Campo de adjunto no válido: {clave}.")
        campos[clave] = valor.strip()
    campos["titulo"] = campos["titulo"] or nombre[:200]
    categoria = campos["categoria"]
    if (foto or categoria) and categoria not in CATEGORIAS:
        raise ValueError("Selecciona una categoría técnica válida para la fotografía.")
    return campos


def preparar(nombre, contenido, datos):
    if not nombre or len(nombre) > 255 or any(c in nombre for c in "/\\:") or any(ord(c) < 32 for c in nombre):
        raise ValueError("Nombre de archivo no válido.")
    extension = Path(nombre).suffix.lower()
    miniatura = None
    if not contenido:
        raise ValueError(f"Archivo vacío: {nombre}.")
    if extension in {".jpg", ".jpeg", ".png", ".webp"}:
        try:
            with Image.open(io.BytesIO(contenido), formats=list(IMAGENES)) as imagen:
                if imagen.width * imagen.height > 64_000_000:
                    raise ValueError("La fotografía supera los 64 megapíxeles.")
                mime = IMAGENES[imagen.format]
                foto = ImageOps.exif_transpose(imagen)
                foto.thumbnail((480, 480))
                salida = io.BytesIO()
                foto.save(salida, format="WEBP", quality=82)
                miniatura = salida.getvalue()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise ValueError(f"Fotografía no válida: {nombre}.") from exc
    elif extension == ".pdf" and contenido.startswith(b"%PDF-"):
        mime = "application/pdf"
    elif extension in LECTURAS:
        mime = "application/octet-stream"
    else:
        raise ValueError(f"Tipo de archivo no admitido: {nombre}.")
    return {
        "nombre": nombre, "contenido": contenido, "mime": mime, "miniatura": miniatura,
        "huella": sha256(contenido).hexdigest(),
        **metadatos(datos, miniatura is not None, nombre),
    }


def listar(db, expediente_id):
    return [dict(fila) for fila in db.execute(
        """SELECT id,nombre,mime,tamano,titulo,categoria,descripcion,huella
           FROM lab_archivos WHERE expediente_id=? ORDER BY id""", (expediente_id,),
    )]


def obtener(db, expediente_id, archivo_id):
    fila = db.execute(
        "SELECT * FROM lab_archivos WHERE expediente_id=? AND id=?", (expediente_id, archivo_id),
    ).fetchone()
    if fila is None:
        raise LookupError("Adjunto no encontrado.")
    return fila


def respaldo_borrado(base, carpeta_backups, expediente, archivo_id, fuentes):
    """Publica el respaldo solo después de comprobar SQLite y los archivos."""
    carpeta_backups.mkdir(parents=True, exist_ok=True)
    momento = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    objetivo = f"-adjunto-{archivo_id}" if archivo_id is not None else ""
    destino = carpeta_backups / f"{momento}-{expediente['numero']}{objetivo}-{uuid4().hex[:8]}"
    with TemporaryDirectory(dir=carpeta_backups) as temporal:
        respaldo = Path(temporal) / "respaldo"
        respaldo.mkdir()
        with closing(sqlite3.connect(base.as_uri() + "?mode=ro", uri=True)) as origen:
            with closing(sqlite3.connect(respaldo / "electrograu.sqlite3")) as copia:
                origen.backup(copia)
                if copia.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise OSError("La comprobación de integridad del respaldo falló.")
        for ruta, origen in fuentes.items():
            copia = respaldo / "adjuntos" / ruta
            copia.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origen, copia)
            with origen.open("rb") as original, copia.open("rb") as respaldo_archivo:
                if file_digest(original, "sha256").digest() != file_digest(respaldo_archivo, "sha256").digest():
                    raise OSError("El respaldo del archivo no coincide con el original.")
        respaldo.rename(destino)
    return destino


def borrar(db, base, raiz, carpeta_backups, expediente_id, confirmacion, archivo_id=None):
    borrados = []
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            expediente = lab.obtener(db, expediente_id)
            if archivo_id is None:
                if confirmacion != {"numero": expediente["numero"], "titulo": expediente["titulo"]}:
                    raise Conflicto("Los datos del expediente han cambiado. Abre de nuevo su ficha para confirmar.")
                filas = db.execute("SELECT * FROM lab_archivos WHERE expediente_id=?", (expediente_id,)).fetchall()
            else:
                fila = obtener(db, expediente_id, archivo_id)
                if confirmacion != {"numero": expediente["numero"], "titulo": fila["titulo"], "huella": fila["huella"]}:
                    raise Conflicto("Los datos del adjunto han cambiado. Recarga la ficha para confirmar.")
                filas = [fila]
            fuentes = {}
            compartidas = set()
            ids = {fila["id"] for fila in filas}
            for fila in filas:
                for ruta in filter(None, (fila["ruta"], fila["miniatura"])):
                    archivo = (raiz / ruta).resolve()
                    if (archivo.parent != raiz / expediente["uuid"] or not archivo.is_file()
                            or archivo.relative_to(raiz).as_posix() != ruta):
                        raise OSError("Un archivo asociado falta o está fuera de la carpeta del expediente.")
                    fuentes[ruta] = archivo
                    referencias = db.execute("SELECT id FROM lab_archivos WHERE ruta=? OR miniatura=?", (ruta, ruta))
                    if any(ref["id"] not in ids for ref in referencias):
                        compartidas.add(ruta)
            respaldo = respaldo_borrado(base, carpeta_backups, expediente, archivo_id, fuentes)
            if archivo_id is None:
                db.execute("DELETE FROM lab_archivos WHERE expediente_id=?", (expediente_id,))
                db.execute("DELETE FROM lab_revisiones WHERE expediente_id=?", (expediente_id,))
                db.execute("DELETE FROM lab_expedientes WHERE id=?", (expediente_id,))
            else:
                db.execute("DELETE FROM lab_archivos WHERE id=? AND expediente_id=?", (archivo_id, expediente_id))
            for ruta, archivo in fuentes.items():
                if ruta not in compartidas:
                    archivo.unlink()
                    borrados.append((respaldo / "adjuntos" / ruta, archivo))
    except BaseException:
        for copia, archivo in borrados:
            shutil.copy2(copia, archivo)
        raise
    return respaldo.name


def insertar(db, raiz, expediente, archivo, escritos):
    existente = db.execute(
        "SELECT id FROM lab_archivos WHERE expediente_id=? AND huella=?",
        (expediente["id"], archivo["huella"]),
    ).fetchone()
    if existente:
        return existente["id"]
    carpeta = raiz / expediente["uuid"]
    carpeta.mkdir(parents=True, exist_ok=True)
    identificador = uuid4().hex
    original = carpeta / identificador
    miniatura = carpeta / (identificador + ".webp") if archivo["miniatura"] is not None else None
    for destino, contenido in ((original, archivo["contenido"]), (miniatura, archivo["miniatura"])):
        if destino is not None:
            with destino.open("xb") as salida:
                escritos.append(destino)
                salida.write(contenido)
    return db.execute(
        """INSERT INTO lab_archivos(expediente_id,huella,nombre,ruta,miniatura,mime,tamano,titulo,categoria,descripcion)
           VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (expediente["id"], archivo["huella"], archivo["nombre"], original.relative_to(raiz).as_posix(),
         miniatura.relative_to(raiz).as_posix() if miniatura else None, archivo["mime"],
         len(archivo["contenido"]), archivo["titulo"], archivo["categoria"], archivo["descripcion"]),
    ).lastrowid


def ruta_zip(nombre):
    ruta = PurePosixPath(nombre)
    if (not ruta.parts or ruta.is_absolute() or "\\" in nombre or ":" in nombre
            or any(p in {"", ".", ".."} for p in nombre.rstrip("/").split("/"))):
        raise ValueError("Ruta no válida dentro del ZIP.")
    return ruta


def leer_zip(contenido, max_archivo, max_expandido, max_entradas):
    try:
        with ZipFile(io.BytesIO(contenido)) as zip_file:
            entradas = zip_file.infolist()
            if len(entradas) > max_entradas or sum(e.file_size for e in entradas) > max_expandido:
                raise ValueError("El ZIP supera los límites de contenido.")
            miembros = {}
            for entrada in entradas:
                ruta = ruta_zip(entrada.filename)
                if ruta in miembros or entrada.flag_bits & 1 or stat.S_ISLNK(entrada.external_attr >> 16):
                    raise ValueError("El ZIP contiene entradas repetidas, cifradas o enlaces.")
                miembros[ruta] = entrada
            manifiesto = miembros.get(PurePosixPath("manifest.json"))
            if manifiesto is None or manifiesto.file_size > MAX_MANIFIESTO:
                raise ValueError("Falta manifest.json en la raíz o supera el límite permitido.")
            paquete = json.loads(zip_file.read(manifiesto))
            if not isinstance(paquete, dict) or paquete.get("esquema") != "electrograu.lab.zip.v1":
                raise ValueError("Esquema de paquete no compatible.")
            datos = paquete.get("expediente")
            inventario = paquete.get("archivos", [])
            if not isinstance(datos, dict) or not isinstance(inventario, list) or len(inventario) >= max_entradas:
                raise ValueError("Expediente o inventario no válido.")
            if set(datos) - (lab.CAMPOS.keys() | {"estado", "uuid"}):
                raise ValueError("El expediente contiene campos desconocidos.")
            uuid = str(UUID(datos["uuid"])) if "uuid" in datos and isinstance(datos["uuid"], str) else None
            if "uuid" in datos and uuid is None:
                raise ValueError("UUID no válido.")
            archivos = {}
            usados = {PurePosixPath("manifest.json")}
            for item in inventario:
                if not isinstance(item, dict) or not isinstance(item.get("ruta"), str):
                    raise ValueError("Entrada del inventario no válida.")
                ruta = ruta_zip(item["ruta"])
                entrada = miembros.get(ruta)
                if ruta in usados or entrada is None or entrada.is_dir() or entrada.file_size > max_archivo:
                    raise ValueError("El inventario referencia un archivo repetido, ausente o demasiado grande.")
                usados.add(ruta)
                archivo = preparar(ruta.name, zip_file.read(entrada), item)
                archivos.setdefault(archivo["huella"], archivo)
            if usados != {ruta for ruta, entrada in miembros.items() if not entrada.is_dir()}:
                raise ValueError("El ZIP contiene archivos que no figuran en el inventario.")
            return uuid, datos, archivos
    except (BadZipFile, UnicodeError, NotImplementedError, RuntimeError, ErrorCompresion, RecursionError) as exc:
        raise ValueError("No se pudo leer el ZIP o su manifiesto.") from exc


def planificar(db, uuid, datos, archivos, destino, alta, huella_zip, titulo_nuevo=None):
    actual = lab.obtener(db, destino) if destino is not None else None
    if uuid:
        fila = db.execute("SELECT id FROM lab_expedientes WHERE uuid=?", (uuid,)).fetchone()
        if actual is not None and actual["uuid"] != uuid:
            raise ValueError("El UUID del paquete no coincide con el expediente seleccionado.")
        if fila is not None:
            actual = lab.obtener(db, fila["id"])
    if actual is None and not uuid and not alta:
        raise ValueError("Selecciona un expediente de destino o marca la opción de crear uno nuevo.")
    if actual is None and "titulo" not in datos:
        if not isinstance(titulo_nuevo, str) or not titulo_nuevo.strip():
            raise FaltaTituloAlta("El ZIP no incluye un título y su expediente de destino no existe. "
                                  "Escribe un título para crear un expediente nuevo con sus adjuntos.")
        datos = {**datos, "titulo": titulo_nuevo}
    anteriores = {k: actual.get(k, "") for k in (*lab.CAMPOS, "estado")} if actual else {}
    campos, estado = lab.validar({**anteriores, **datos})
    nuevos = {**campos, "estado": estado}
    cambios = {k: {"antes": anteriores.get(k, ""), "despues": v}
               for k, v in nuevos.items() if v != anteriores.get(k, "")}
    existentes = {fila[0] for fila in db.execute(
        "SELECT huella FROM lab_archivos WHERE expediente_id=?", (actual["id"],),
    )} if actual else set()
    pendientes = [archivo for huella, archivo in archivos.items() if huella not in existentes]
    contexto = [huella_zip, actual["id"] if actual else None, actual["actualizado"] if actual else None,
                sorted(existentes), nuevos]
    vista = {
        "token": sha256(json.dumps(contexto).encode()).hexdigest(),
        "expediente": actual["numero"] if actual else None, "titulo": nuevos["titulo"],
        "cambios": cambios, "archivos": [
            {k: a[k] for k in ("nombre", "titulo", "categoria", "descripcion")} for a in pendientes
        ], "repetidos": len(archivos) - len(pendientes),
    }
    return actual, nuevos, pendientes, vista
