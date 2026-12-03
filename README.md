# ElectroGrau Recepción V0.6

Prototipo local de la aplicación de gestión del taller ElectroGrau. **Solo para pruebas con datos ficticios**. La base SQLite persiste entre reinicios, pero todavía NO es apta para datos de clientes reales.

## Qué funciona ahora
- Portada de cuatro botones diseñada para pantalla táctil: recepción de vehículos, recepción de servicios/módulos, estado de trabajos y clientes.
- Recepción de vehículos y módulos con creación de cliente y órdenes de prueba persistentes en SQLite.\n- Campos básicos fiscales y de contacto: nombre, tipo, NIF, teléfono, email, contacto, domicilio, CP, localidad, provincia.\n- Filtros de particulares, talleres y empresas; búsqueda por nombre sin acentos, NIF, teléfono, email, contacto y referencia/matrícula de órdenes.
- Búsqueda sencilla de clientes, listado e historial de órdenes de esta sesión.
- Estado de trabajos: listado de órdenes en curso; los indicadores de entrega, facturación y cobro todavía están pendientes.
- Agenda de citas ficticias por fecha, visible desde la cabecera, también persistente.

**Importante:** SQLite local en `instance/electrograu_demo.sqlite3`, excluida de Git. Se conserva al detener el servidor; ¡no se sincroniza automáticamente con el ordenador de casa! No hay autenticación, firmas, facturación, control de acceso, procedimiento de copias ni revisión legal. No introducir datos reales.

## Instalar y arrancar en Windows

```cmd
cd /d "%USERPROFILE%\Desarrollo\ElectroGrau-Recepcion"
py -3.13 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -u app.py
```

Entrar en http://127.0.0.1:5000 desde ese ordenador.

En actualizaciones:

```cmd
cd /d "%USERPROFILE%\Desarrollo\ElectroGrau-Recepcion"
git pull origin main
.venv\Scripts\activate
python -u app.py
```

## Imágenes de marca de la V0.6

Por el momento se entregan en un ZIP aparte, ya que el flujo de edición de GitHub usado para esta revisión solo permite editar archivos de texto. Extraer `ElectroGrau_V04_imagenes.zip` dentro de la raíz del proyecto. Deben quedar:

- `static/img/logo-electrograu.webp` — logo aportado por ElectroGrau, recortado sin cambiar su composición.
- `static/img/vehiculo.webp` — imagen del botón de vehículos.
- `static/img/ecu.webp` — imagen del botón de servicio.
- `static/img/estado.webp` — hoja de control del estado de trabajos (V0.6).
- `static/img/clientes.webp` — atención y confianza entre clientes (V0.6).

Los recursos son provisionales y se podrán sustituir por los archivos gráficos originales de calidad de impresión. Mantener el logotipo e identidad visual consistentes.

## Seguridad

Escuchar exclusivamente en 127.0.0.1 hasta implementar controles de acceso, protección CSRF, almacenamiento persistente, seguridad de sesiones y normativa de protección de datos. El repositorio debe configurarse como **privado** antes de incluir contenido confidencial. Nunca subir secretos, fichas reales ni backups al repositorio.

## Imágenes V0.6
Extraer `ElectroGrau_V05_nuevas_imagenes.zip` en la raíz: incluye `static/img/estado.webp` y `static/img/clientes.webp`.

## SQLite y pruebas de la V0.6

- La base se crea automáticamente al arrancar: `instance/electrograu_demo.sqlite3`.
- **No borrar esta carpeta ni el archivo SQLite** salvo para reiniciar las pruebas ficticias.
- No guardar la base activa dentro de Dropbox. La persistencia local **no es una copia de seguridad**.
- Para ejecutar pruebas automáticas sin afectar a la base del taller:

```cmd
.venv\Scripts\activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

La aplicación escucha **solo en 127.0.0.1**. La conexión del iPad a través de la LAN se hará en otra fase cuando tengamos acceso protegido, HTTPS y control de dispositivos. Nunca abrir el puerto a Internet.
