"""Ejecuta una copia o registra su ejecución diaria en Windows."""
import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET


PROYECTO = Path(__file__).resolve().parents[1]
CONFIGURACION = PROYECTO / "instance" / "copia_diaria.json"
TAREA = "ElectroGrau - copia diaria"


def registrar_tarea(identidad, hora):
    inicio = datetime.combine(datetime.today(), hora)
    if inicio <= datetime.now():
        inicio += timedelta(days=1)
    tarea = ET.Element("Task", {"version":"1.3", "xmlns":"http://schemas.microsoft.com/windows/2004/02/mit/task"})
    calendario = ET.SubElement(ET.SubElement(tarea,"Triggers"),"CalendarTrigger")
    ET.SubElement(calendario,"StartBoundary").text = inicio.isoformat(timespec="seconds")
    ET.SubElement(ET.SubElement(calendario,"ScheduleByDay"),"DaysInterval").text = "1"
    principal = ET.SubElement(ET.SubElement(tarea,"Principals"),"Principal",{"id":"operador"})
    ET.SubElement(principal,"UserId").text = identidad
    ET.SubElement(principal,"LogonType").text = "S4U"
    ET.SubElement(principal,"RunLevel").text = "LeastPrivilege"
    ajustes = ET.SubElement(tarea,"Settings")
    ET.SubElement(ajustes,"MultipleInstancesPolicy").text = "IgnoreNew"
    ET.SubElement(ajustes,"StartWhenAvailable").text = "true"
    accion = ET.SubElement(ET.SubElement(tarea,"Actions",{"Context":"operador"}),"Exec")
    ET.SubElement(accion,"Command").text = sys.executable
    ET.SubElement(accion,"Arguments").text = subprocess.list2cmdline(["-B",__file__,"--ejecutar-tarea"])
    ET.SubElement(accion,"WorkingDirectory").text = str(PROYECTO)
    with TemporaryDirectory() as carpeta:
        xml = Path(carpeta) / "tarea.xml"
        ET.ElementTree(tarea).write(xml,encoding="utf-16",xml_declaration=True)
        subprocess.run(["schtasks.exe","/Create","/TN",TAREA,"/XML",str(xml)],stdin=subprocess.DEVNULL,check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path)
    parser.add_argument("--destino", type=Path)
    parser.add_argument("--adjuntos-laboratorio", type=Path)
    parser.add_argument("--clave", type=Path)
    parser.add_argument("--registrar", action="store_true")
    parser.add_argument("--ejecutar-tarea", action="store_true")
    parser.add_argument("--hora", default="03:00")
    args = parser.parse_args()
    if args.ejecutar_tarea:
        opciones = json.loads(CONFIGURACION.read_text(encoding="utf-8"))
    else:
        if not args.base or not args.base.is_file() or not args.destino or not args.clave:
            parser.error("Indica --base, --destino y la ruta externa de --clave.")
        almacen = args.adjuntos_laboratorio or args.base.parent / "laboratorio_archivos"
        opciones = {"base": str(args.base.resolve(strict=True)), "destino": str(args.destino.resolve()),
                    "almacen_lab": str(almacen.resolve()), "archivo_clave":str(args.clave.resolve())}
    sys.path.insert(0,str(PROYECTO))
    import administracion
    import copias_cifradas
    archivo_clave=opciones.pop("archivo_clave")
    if args.registrar:
        if sys.platform != "win32" or args.ejecutar_tarea:
            parser.error("El registro de la tarea requiere Windows y rutas explícitas.")
        hora = datetime.strptime(args.hora, "%H:%M").time()
        copias_cifradas.cargar_clave(archivo_clave,opciones["destino"])
        CONFIGURACION.parent.mkdir(parents=True, exist_ok=True)
        with CONFIGURACION.open("x", encoding="utf-8") as fichero:
            json.dump({**opciones,"archivo_clave":archivo_clave}, fichero, indent=2)
        try:
            identidad = subprocess.check_output(["whoami"], text=True).strip()
            registrar_tarea(identidad,hora)
        except subprocess.CalledProcessError:
            CONFIGURACION.unlink()
            parser.exit(1,"Windows no registró la tarea. Revisa los permisos del Programador de tareas.\n")
        except Exception:
            CONFIGURACION.unlink()
            raise
        return
    try:
        clave=copias_cifradas.cargar_clave(archivo_clave,opciones["destino"])
        archivo=copias_cifradas.copiar(**opciones,clave=clave)
    except Exception:
        administracion.registrar_copia(opciones["base"],None,"diaria","error")
        raise
    administracion.registrar_copia(opciones["base"],archivo.name,"diaria","correcta")
    print(archivo)


if __name__ == "__main__":
    main()
