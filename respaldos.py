"""Copias locales verificadas y restauración en un destino nuevo."""
import json
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


NOMBRE_SQLITE = "electrograu.sqlite3"
CARPETAS = ("adjuntos_demo", "laboratorio_archivos", "economia_archivos")


def _inventario(raiz):
    inventario = {}
    for fichero in sorted(raiz.rglob("*")):
        if fichero.is_symlink() or fichero.is_junction():
            raise ValueError("El respaldo contiene un enlace.")
        if fichero.is_file() and fichero != raiz / "manifest.json":
            with fichero.open("rb") as datos:
                inventario[fichero.relative_to(raiz).as_posix()] = file_digest(datos, "sha256").hexdigest()
    return inventario


def _verificar_sqlite(raiz):
    base = raiz / NOMBRE_SQLITE
    with closing(sqlite3.connect(base.as_uri()+"?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("El respaldo SQLite no supera las comprobaciones de integridad.")
        tablas = {fila[0] for fila in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for tabla, carpeta, consulta in (
            ("adjuntos", CARPETAS[0], "SELECT archivo FROM adjuntos"),
            ("lab_archivos", CARPETAS[1], "SELECT ruta,miniatura FROM lab_archivos"),
            ("eco_liquidaciones", CARPETAS[2], "SELECT archivo FROM eco_liquidaciones"),
            ("eco_gastos", CARPETAS[2], "SELECT archivo FROM eco_gastos"),
            ("cmp_documentos", CARPETAS[2], "SELECT archivo FROM cmp_documentos"),
        ):
            if tabla not in tablas:
                continue
            directorio = raiz / carpeta
            for fila in db.execute(consulta):
                for nombre in filter(None, fila):
                    archivo = (directorio / nombre).resolve()
                    if not archivo.is_relative_to(directorio) or not archivo.is_file():
                        raise ValueError("Falta un adjunto referenciado por SQLite.")


def verificar(raiz):
    raiz = Path(raiz).resolve()
    esperado = json.loads((raiz / "manifest.json").read_text(encoding="utf-8"))
    if esperado.get("version") != 1 or esperado.get("sha256") != _inventario(raiz):
        raise ValueError("La copia no coincide con su inventario SHA-256.")
    _verificar_sqlite(raiz)


def copiar(base, almacen_lab, destino, prefijo="copia"):
    base, almacen_lab, destino = (Path(p).resolve() for p in (base, almacen_lab, destino))
    carpetas = {CARPETAS[0]: base.parent / CARPETAS[0], CARPETAS[1]: almacen_lab,
                CARPETAS[2]:base.parent / CARPETAS[2]}
    if not base.is_file():
        raise ValueError("La base SQLite de origen no existe.")
    if any(destino.is_relative_to(ruta) or ruta.is_relative_to(destino) for ruta in carpetas.values()):
        raise ValueError("El destino debe estar separado de los almacenes activos.")
    destino.mkdir(parents=True, exist_ok=True)
    momento = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    final = destino / f"{prefijo}-{momento}-{uuid4().hex[:8]}"
    # Los cambios de adjuntos y la copia se excluyen mediante el bloqueo de escritor.
    with TemporaryDirectory(dir=destino, prefix=".en-curso-") as temporal:
        raiz = Path(temporal) / "datos"
        raiz.mkdir()
        with closing(sqlite3.connect(base.as_uri()+"?mode=rw", uri=True, timeout=60)) as bloqueo:
            bloqueo.execute("BEGIN IMMEDIATE")
            with closing(sqlite3.connect(base.as_uri()+"?mode=ro", uri=True, timeout=60)) as origen:
                with closing(sqlite3.connect(raiz / NOMBRE_SQLITE)) as copia:
                    origen.backup(copia)
            for carpeta, origen in carpetas.items():
                if origen.exists():
                    esperado = _inventario(origen)
                    shutil.copytree(origen, raiz / carpeta)
                    if esperado != _inventario(raiz / carpeta):
                        raise ValueError("La copia de los adjuntos no coincide con el origen.")
        _verificar_sqlite(raiz)
        (raiz / "manifest.json").write_text(json.dumps({"version":1,"sha256":_inventario(raiz)}, indent=2), encoding="utf-8")
        verificar(raiz)
        raiz.rename(final)
    return final


def restaurar(respaldo, destino):
    respaldo, destino = (Path(p).resolve() for p in (respaldo, destino))
    if destino.exists() or destino.is_relative_to(respaldo):
        raise ValueError("La restauración requiere una carpeta nueva fuera de la copia.")
    verificar(respaldo)
    with TemporaryDirectory(dir=destino.parent, prefix=".restauracion-") as temporal:
        raiz = Path(temporal) / "datos"
        shutil.copytree(respaldo, raiz)
        verificar(raiz)
        with closing(sqlite3.connect(raiz / NOMBRE_SQLITE)) as db, db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='seg_sesiones'").fetchone():
                db.execute("DELETE FROM seg_sesiones")
        (raiz / "manifest.json").unlink()
        _verificar_sqlite(raiz)
        raiz.rename(destino)
    return destino
