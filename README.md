# ElectroGrau Recepción V0.10

Prototipo local de la aplicación de gestión del taller ElectroGrau. **Solo para pruebas con datos ficticios**. La base SQLite persiste entre reinicios, pero todavía NO es apta para datos de clientes reales.

## Qué funciona ahora
- Portada de cuatro botones diseñada para pantalla táctil: recepción de vehículos, recepción de servicios/módulos, estado de trabajos y clientes.
- Recepción de vehículos y módulos con creación de cliente y órdenes de prueba persistentes en SQLite.\n- Ficha individual de cliente accesible desde Clientes: contacto, histórico de órdenes y edición de datos ficticios.\n- Accesos rápidos desde la ficha para una nueva recepción con el cliente preseleccionado.\n- Campos básicos fiscales y de contacto: nombre, tipo, NIF, teléfono, email, contacto, domicilio, CP, localidad, provincia.\n- Filtros de particulares, talleres y empresas; búsqueda por nombre sin acentos, NIF, teléfono, email, contacto y referencia/matrícula de órdenes.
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

## Imágenes de marca de la V0.10

Por el momento se entregan en un ZIP aparte, ya que el flujo de edición de GitHub usado para esta revisión solo permite editar archivos de texto. Extraer `ElectroGrau_V04_imagenes.zip` dentro de la raíz del proyecto. Deben quedar:

- `static/img/logo-electrograu.webp` — logo aportado por ElectroGrau, recortado sin cambiar su composición.
- `static/img/vehiculo.webp` — imagen del botón de vehículos.
- `static/img/ecu.webp` — imagen del botón de servicio.
- `static/img/estado.webp` — hoja de control del estado de trabajos (V0.10).
- `static/img/clientes.webp` — atención y confianza entre clientes (V0.10).

Los recursos son provisionales y se podrán sustituir por los archivos gráficos originales de calidad de impresión. Mantener el logotipo e identidad visual consistentes.

## Seguridad

Escuchar exclusivamente en 127.0.0.1 hasta implementar controles de acceso, protección CSRF, almacenamiento persistente, seguridad de sesiones y normativa de protección de datos. El repositorio debe configurarse como **privado** antes de incluir contenido confidencial. Nunca subir secretos, fichas reales ni backups al repositorio.

## Imágenes V0.10
Extraer `ElectroGrau_V05_nuevas_imagenes.zip` en la raíz: incluye `static/img/estado.webp` y `static/img/clientes.webp`.

## SQLite y pruebas de la V0.10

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

## Ficha V0.10

Ir a **Clientes**, pulsar el nombre de cualquier cliente ficticio, ver su ficha e historial, modificar datos y abrir nuevas recepciones desde ella. Los datos se conservan en SQLite; la ficha no contiene todavía vehículos y módulos como entidades independientes (se muestran referencias de órdenes). Editar un cliente no modifica la instantánea fiscal de órdenes anteriores.

La prueba de iPad requiere configuración posterior segura: no exponer Flask ni datos reales a la LAN o a Internet en esta fase.

## V0.10: fichas de vehículos y módulos
- Cada cliente puede tener varios vehículos y módulos, registrados al crear una nueva orden.
- Al iniciar una recepción, se puede seleccionar un elemento existente o marcar «Registrar un nuevo vehículo o módulo con esta orden».
- Vehículos: matrícula, marca, modelo, VIN, kilómetros y observaciones.
- Módulos: referencia, fabricante, modelo, categoría (ECU/TCU/SRS/ABS/BCM/BSI...), referencia OEM, número de serie y observaciones.
- En la ficha del cliente, los elementos tienen ficha técnica e historial de órdenes vinculadas.
- Migración automática de SQLite con `CREATE TABLE IF NOT EXISTS` y `ALTER TABLE`: las órdenes anteriores permanecen, pero NO se asignan automáticamente a nuevos vehículos o módulos para evitar asociaciones erróneas.
- La recepción rápida anterior permanece disponible sin crear un elemento.
- Se rechazan vínculos con elementos de otros clientes o categorías.
- Como prototipo, la validación aún no es la definitiva para producción; no usar datos reales.

## V0.10 · Ficha de trabajo y seguimiento

- Todas las tarjetas de órdenes son accesibles desde Estado de trabajos, Historial, ficha de cliente y ficha de vehículo/módulo.
- Cada orden permite corregir la referencia y descripción sin alterar su número, fecha de entrada, cliente o vinculación a vehículo/módulo.
- Desplegable de estados técnicos: **Recibido**, **En proceso**, **Finalizado**, **Archivado**. Una orden archivada permanece consultable y puede reabrirse.
- Cada cambio de estado, referencia o descripción genera una anotación con fecha y valor anterior/nuevo. La orden inicial registra evento de creación; las órdenes previas a V0.10 no tienen histórico retroactivo inventado.
- El contador «Recibidos / en proceso» excluye las órdenes finalizadas y archivadas. No representa estado de cobro ni facturación.
- Migración automática e idempotente: se añade la tabla `historial_ordenes`; no se borran registros existentes.
- **Sigue siendo un prototipo local con datos ficticios**. Sin autenticación, permisos ni auditoría a prueba de manipulaciones. No se deben usar datos reales.

## V0.10 · Navegación contextual y listas compactas

- Desde **Clientes → ficha → Recepción** no vuelve a mostrarse el buscador de clientes: el cliente queda seleccionado. **Cambiar cliente** vuelve explícitamente a la búsqueda.
- Desde portada → recepción sigue apareciendo el buscador general porque aún no hay cliente.
- El selector de vehículos/módulos recupera solo los del cliente actual y del tipo de recepción. Permite buscar por identificador, marca, modelo, VIN, referencia OEM, serie y clase; ignora mayúsculas, tildes y separadores.
- Lista táctil con desplazamiento vertical y altura limitada: en vez de un desplegable larguísimo, muestra unas 3-4 filas. Al elegir un elemento se compacta en una tarjeta con botón «Cambiar elemento».
- Historial de órdenes y lista de objetos de la ficha de cliente con altura máxima y desplazamiento vertical independiente (rueda de ratón o dedo en iPad).
- Corrige el texto `undefined` de algunos títulos de órdenes usando `cliente_nombre` que realmente envía la API.
- No se cambia el esquema SQLite en esta versión. Los datos de prueba existentes permanecen intactos.
