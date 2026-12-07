"""Copias con AES-256-GCM y verificación antes de extraer."""
import os
import re
import tarfile
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

import respaldos


MAGIA = b"EGBAK\x01"
TAM_NONCE = 12
TAM_TAG = 16
BLOQUE = 1024**2
EXTENSION = ".egbak"
NOMBRE_COPIA = re.compile(r"(?:copia|antes-de-migrar)-\d{8}T\d{6}Z-[a-f0-9]{8}(?:\.egbak)?\Z")
PROYECTO = Path(__file__).resolve().parent


def ruta_clave(ruta, destino):
    if not ruta:
        raise ValueError("Configura una clave externa de copias.")
    ruta = Path(ruta).resolve()
    if ruta.is_relative_to(PROYECTO) or destino and ruta.is_relative_to(Path(destino).resolve()):
        raise ValueError("La clave debe estar fuera del proyecto y de la carpeta de copias.")
    return ruta


def cargar_clave(ruta, destino):
    with ruta_clave(ruta,destino).open("rb") as archivo:
        clave = archivo.read(33)
    if len(clave) != 32:
        raise ValueError("La clave de copias debe tener 32 bytes.")
    return clave


def generar_clave(ruta, destino):
    ruta = ruta_clave(ruta,destino)
    with os.fdopen(os.open(ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),"wb") as archivo:
        archivo.write(os.urandom(32))


class _FlujoCifrado:
    def __init__(self, salida, cifrador):
        self.salida = salida
        self.cifrador = cifrador

    def write(self, bloque):
        self.salida.write(self.cifrador.update(bloque))
        return len(bloque)


@contextmanager
def abrir_copia(origen, clave, trabajo_local):
    origen = Path(origen).resolve()
    if origen.is_dir():
        yield origen
        return
    with TemporaryDirectory(dir=trabajo_local, prefix=".verificar-") as temporal:
        raiz = Path(temporal)
        archivo_tar = raiz / "datos.tar"
        with origen.open("rb") as entrada, archivo_tar.open("xb") as salida:
            tamano = os.fstat(entrada.fileno()).st_size
            cabecera = entrada.read(len(MAGIA)+TAM_NONCE)
            restantes = tamano-len(cabecera)-TAM_TAG
            if not cabecera.startswith(MAGIA) or len(cabecera) != len(MAGIA)+TAM_NONCE or restantes <= 0:
                raise ValueError("El formato de la copia cifrada no es válido.")
            descifrar = Cipher(algorithms.AES(clave),modes.GCM(cabecera[len(MAGIA):])).decryptor()
            descifrar.authenticate_additional_data(cabecera)
            try:
                while restantes:
                    fragmento = entrada.read(min(restantes,BLOQUE))
                    if not fragmento:
                        raise ValueError("La copia está incompleta.")
                    salida.write(descifrar.update(fragmento))
                    restantes -= len(fragmento)
                salida.write(descifrar.finalize_with_tag(entrada.read(TAM_TAG)))
            except InvalidTag as exc:
                raise ValueError("No se pudo autenticar la copia. Comprueba la clave y la integridad.") from exc
        datos = raiz / "datos"
        datos.mkdir()
        with tarfile.open(archivo_tar,mode="r:") as archivo:
            miembros = archivo.getmembers()
            if any(not (parte.isfile() or parte.isdir()) for parte in miembros):
                raise ValueError("La copia contiene un tipo de archivo inválido.")
            archivo.extractall(datos,members=miembros,filter="data")
        yield datos


def verificar(origen, clave, trabajo_local):
    with abrir_copia(origen,clave,trabajo_local) as datos:
        respaldos.verificar(datos)


def restaurar(origen, destino, clave, trabajo_local):
    with abrir_copia(origen,clave,trabajo_local) as datos:
        return respaldos.restaurar(datos,destino)


def copiar(base, almacen_lab, destino, clave, prefijo="copia"):
    base, almacen_lab, destino = (Path(p).resolve() for p in (base,almacen_lab,destino))
    for activo in (base.parent / "adjuntos_demo",almacen_lab,base.parent / "economia_archivos"):
        if destino.is_relative_to(activo) or activo.is_relative_to(destino):
            raise ValueError("El destino debe estar separado de los almacenes activos.")
    destino.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=base.parent,prefix=".copia-local-") as temporal:
        local = respaldos.copiar(base,almacen_lab,temporal,prefijo)
        final = destino / (local.name+EXTENSION)
        cabecera = MAGIA + os.urandom(TAM_NONCE)
        cifrar = Cipher(algorithms.AES(clave),modes.GCM(cabecera[len(MAGIA):])).encryptor()
        cifrar.authenticate_additional_data(cabecera)
        with NamedTemporaryFile(dir=destino,prefix=".en-curso-",delete=False) as salida:
            provisional = Path(salida.name)
            try:
                salida.write(cabecera)
                with tarfile.open(fileobj=_FlujoCifrado(salida,cifrar),mode="w|",dereference=True) as archivo:
                    for elemento in sorted(local.iterdir()):
                        archivo.add(elemento,arcname=elemento.name)
                salida.write(cifrar.finalize())
                salida.write(cifrar.tag)
                salida.close()
                verificar(provisional,clave,temporal)
                provisional.rename(final)
            finally:
                salida.close()
                provisional.unlink(missing_ok=True)
    return final
