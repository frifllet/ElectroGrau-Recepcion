# ElectroGrau Recepción V0.12

Prototipo local de la aplicación de gestión del taller ElectroGrau. **Solo para pruebas con datos ficticios**. La base SQLite persiste entre reinicios, pero todavía NO es apta para datos de clientes reales.

## Qué funciona ahora
- Portada de cuatro botones diseñada para pantalla táctil: recepción de vehículos, recepción de servicios/módulos, estado de trabajos y clientes.
- Recepción de vehículos y módulos con creación de cliente y órdenes de prueba persistentes en SQLite.\n- Ficha individual de cliente accesible desde Clientes: contacto, histórico de órdenes y edición de datos ficticios.\n- Accesos rápidos desde la ficha para una nueva recepción con el cliente preseleccionado.\n- Campos básicos fiscales y de contacto: nombre, tipo, NIF, teléfono, email, contacto, domicilio, CP, localidad, provincia.\n- Filtros de particulares, talleres y empresas; búsqueda por nombre sin acentos, NIF, teléfono, email, contacto y referencia/matrícula de órdenes.
- Búsqueda sencilla de clientes, listado e historial de órdenes de esta sesión.
- Estado de trabajos: listado de órdenes en curso; los indicadores de entrega, facturación y cobro todavía están pendientes.
- Agenda de citas ficticias por fecha, visible desde la cabecera, también persistente.

**Importante:** SQLite local en `instance/electrograu_demo.sqlite3`, excluida de Git. Se conserva al detener el servidor; ¡no se sincroniza automáticamente con el ordenador de casa! Hay una firma de demostración y un resguardo imprimible, pero NO una firma con garantías jurídicas ni un documento definitivo. Faltan autenticación, control de acceso, política de copias y revisión legal. No introducir datos reales.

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

## V0.12 · Recorrido completo del prototipo

**Importante: seguir usando solo datos totalmente ficticios. El repositorio es público y la web no tiene control de acceso.**

### Prueba guiada, de principio a fin

1. **Portada → Recepción de servicio** (o Clientes → ficha → Recepción de servicio). Selecciona un cliente ficticio y una ECU existente o crea un módulo ficticio nuevo; describe el motivo de entrada.
2. Pulsa **Guardar orden de prueba en SQLite**. Aparece la confirmación y un botón **Presentar recepción para firma**.
3. En **Confirmación de recepción** puedes enseñar al cliente simulado la orden. Escoge **Presupuesto pendiente**, o **Precio cerrado** e introduce su importe; este último requiere marcar una aceptación independiente del presupuesto.
4. Abre información ampliada sobre protección de datos, marca que se ha facilitado la información, indica un nombre **ficticio** y dibuja una firma **de prueba** con ratón o lápiz táctil. Pulsa **Guardar recepción firmada (demo)**. Una vez guardada, no puede sobrescribirse mediante el formulario.
5. Pulsa **Ver resguardo / imprimir como PDF**. Es una página imprimible del navegador, con aviso de prototipo. No es un resguardo oficial.
6. Pulsa **Abrir seguimiento interno**. Aparecen cuatro pestañas: **Recepción** (datos, estado, resguardo), **Seguimiento** (intervenciones y minutos), **Archivos** (adjuntos locales), **Cierre** (entrega).
7. En **Seguimiento**, registra «Desmontaje de módulo SRS» con 58 minutos, herramienta y mediciones. Puedes pulsar Iniciar, luego Pausar y pasar el tiempo al campo minutos, pero el cronómetro NO registra automáticamente en la base hasta guardar la intervención. Prueba después **Buscar experiencia anterior** escribiendo «SRS».
8. En **Archivos**, adjunta una imagen de prueba PNG/JPG/WebP o un PDF inferior a 8 MB.
9. En **Recepción**, cambia el estado técnico a **Finalizado** y pulsa guardar. Luego en **Cierre**, anota una persona ficticia que recoge y registra la entrega.
10. Vuelve a **Clientes** o **Historial**. Puedes reabrir cualquier orden; las intervenciones, minutos, archivos y entrega permanecen en la SQLite local de prueba.

### Datos y protecciones de desarrollo

- Tablas nuevas `recepciones_firmadas`, `intervenciones`, `adjuntos`, `entregas` creadas con `CREATE TABLE IF NOT EXISTS`, sin eliminar registros antiguos.
- Las firmas de demostración guardan una imagen PNG en base64, una instantánea JSON del contenido mostrado y una huella SHA-256. Esta huella **no autentica al firmante**, no usa sellado de tiempo cualificado ni firma electrónica cualificada.
- Los archivos de prueba se guardan bajo `instance/adjuntos_demo` y están excluidos de Git; **no** se copian todavía automáticamente a Dropbox. Los PDF se obtienen mediante «Imprimir / Guardar como PDF» desde el resguardo, no se archivan automáticamente.
- Las intervenciones técnicas solo son notas internas. La entrega es independiente del estado técnico; la facturación y el cobro siguen pendientes.
- La ficha de recepción firmada no puede sobrescribirse desde su endpoint. Editar después la descripción de la orden **no modifica la instantánea que se firmó**, por lo que cualquier alcance o precio posterior necesita autorización adicional.
- El cronómetro es un apoyo de pantalla; antes de cerrar o recargar hay que detenerlo y guardar manualmente la intervención para no perder ese tiempo.
- Para un uso real todavía faltan HTTPS, acceso por roles, protección CSRF, validación de identidad y representación, entrega al cliente de resguardo legal, validación de documentos, privacidad real y política de conservación, copias verificadas y procedimientos RGPD. NO utilizar datos personales reales ni exponer el servidor Flask al iPad o Internet.


## V0.15.0 · Gestión económica

Consulta la [guía de valoración, gestoría, cobros, gastos y propuestas SEPA](docs/gestion-economica.md).

## V0.14.0 · Agenda y órdenes de trabajo

Las citas pueden conservar sus campos libres y vincularse a un cliente y a su vehículo, módulo u orden. Desde una cita guardada con cliente y objeto se puede crear una orden una sola vez; una cita cancelada debe reactivarse antes. La migración añade vínculos opcionales tras el respaldo verificado de `seguridad-preparar`.

## V0.13.1 · Administración y seguridad operativa

El panel para administradores integra usuarios, copias cifradas, auditoría, seguridad, almacenamiento y diagnóstico. Consulta la [guía de clave, recuperación y tarea diaria](docs/seguridad.md).

## V0.13.0 · Seguridad

Consulta la [guía de preparación, usuarios, HTTPS, copias y restauración](docs/seguridad.md) antes de iniciar la aplicación. La configuración de seguridad de esta versión requiere una preparación previa de SQLite y el alta de usuarios individuales.

## V0.12.7 · Sincronización de Agenda

- La agenda visible consulta las citas cada 15 segundos y al recuperar el foco. La consulta conserva el día, la vista y el borrador abierto. Crear, editar, cancelar o eliminar fuerza una consulta nueva.
- El navegador reutiliza la clave de un alta si se reintenta el mismo envío. Una coincidencia de fecha y hora con otra cita programada o confirmada exige confirmación. Las ediciones y los borrados se vinculan a la revisión abierta en pantalla; tras un conflicto, conserva el borrador y vuelve a abrir la cita actual antes de volver a guardar.
- La migración añade una revisión inicial a las citas existentes y una tabla de claves de alta para reconocer reintentos. Antes de activar la versión en un servidor con datos, verifica una copia de SQLite. Valida la migración sobre una base independiente estableciendo `ELECTROGRAU_DATABASE` antes de iniciar Flask o las pruebas.
- Verificado sobre SQLite aislada con 39 pruebas automatizadas. En Edge de Windows se comprobaron los selectores con ratón y toques emulados, el ciclo completo de las citas, la navegación rápida, el refresco por intervalo y foco con un borrador abierto, los conflictos entre dos clientes y la persistencia tras reiniciar Flask en otro proceso.
- En iPhone e iPad queda pendiente probar en Safari y desde el icono de inicio la selección táctil de fecha y hora, el formato de 24 horas con los ajustes del dispositivo, la vuelta desde segundo plano con una edición abierta y el aviso al salir o recargar. Los selectores nativos se conservan para que Safari pueda mostrarlos.

## V0.12.3 · Portada para iPad: seis accesos

- Se mantienen intactos los cuatro accesos originales y se añade una tercera fila: **Agenda y citas** (abre la agenda SQLite existente) y **Control de empresa** (panel informativo y acceso a Estado de trabajos; gastos/proveedores aún en preparación).
- Acceso discreto **Laboratorio técnico** debajo de las seis tarjetas; el logotipo también abre ese panel. El buscador del laboratorio consulta las intervenciones técnicas guardadas con `/api/intervenciones/buscar` y permite volver a la ficha de cada orden.
- Diseño adaptable a iPad en orientación vertical y horizontal. Los dos mosaicos nuevos utilizan ilustraciones SVG originales dentro del mismo estilo oscuro/lima. Se conservan las imágenes, nombres y acciones de las cuatro tarjetas existentes.
- No se cambia el esquema SQLite ni se borra, migra o reinicia ninguna base de datos. Actualizar con `git pull origin main`, reiniciar Flask y recargar la web-app del iPad (si está en caché, cerrarla y volver a abrirla).
- **Todavía exclusivamente pruebas con datos ficticios**: no hay permisos/usuarios dentro de la aplicación; el enlace a Laboratorio técnico desde el logotipo no es un mecanismo de autenticación. La conexión privada por Tailscale no sustituye los permisos internos.

## V0.15.3 · Importar tarifas comerciales locales

Con la aplicación detenida, configura la base y la clave de copias de la instalación y ejecuta `python -m flask --app app catalogo-importar-tarifas RUTA_DEL_LOTE.json`. El comando verifica una copia cifrada antes de preparar el esquema y aplica el lote en una transacción. Conserva el archivo del propietario en almacenamiento local excluido de Git.

El JSON contiene `lote`, `origen` y una lista `referencias`. Cada referencia contiene `codigo`, `nombre`, `categoria`, `unidad`, `precio_taller` y `precio_publico` en euros sin IVA. Admite `equivalente` para reutilizar un código existente, `modalidad` (`fijo`, `desde` o `presupuesto`) y `condiciones`. Un identificador de lote aplicado con el mismo archivo no modifica las tarifas al reimportarlo.

## V0.16.0 · Compras e inventario

Administración asigna los permisos **Gestionar compras y documentos** y **Registrar movimientos de materiales** desde **Gestión económica → Permisos**. Laboratorio puede consultar equipamiento y existencias propias. Los movimientos necesitan permiso y un motivo, y el saldo negativo requiere autorización expresa de Administración en esa operación.

Las facturas recibidas reutilizan los gastos de Gestión económica. Para asociar una factura anterior, abre su ficha existente, selecciona el proveedor y guarda el vínculo. Registra base e impuestos en euros según los datos facilitados a gestoría. En los pedidos en otra moneda, la recepción a inventario pide el coste equivalente en euros.

Los avisos de garantía, licencia y stock se consultan en el panel. El indicador mensual separa compras, inversión, valor de existencias y gastos. Los documentos se incluyen en el almacén económico y la copia cifrada de la instalación.

## V0.17.0 · Dirección y estadísticas

Administración puede conceder **Consultar Dirección y estadísticas** a Recepción desde **Gestión económica → Permisos**. La edición de costes, clasificaciones, escenarios y correcciones de tiempo sigue reservada a Administración. La ficha de cada orden enlaza al registro de tiempo opcional. Los tramos efectivos son independientes de las pausas, la espera de recambios y la permanencia.

Los indicadores usan la fecha de factura emitida para facturación y la fecha de pago para cobros y pagos registrados. Los saldos se calculan al cierre y la comparación usa el intervalo anterior de igual duración. El flujo de caja registrado solo incluye movimientos con fecha y no representa el saldo bancario. El margen operativo es una estimación con los costes conocidos. En trabajos y servicios se indican los casos con datos incompletos y no se atribuyen horas ni costes comunes entre varios servicios sin un reparto respaldado por datos.

La inversión y los costes de adquisición se mantienen por moneda. La estimación de recuperación de un equipo usa los trabajos vinculados con márgenes completos y los costes registrados de adquisición y mantenimiento. Los escenarios económicos empiezan vacíos y se guardan por separado de los datos operativos.

## V0.17.1 · Navegación de Control de empresa

La portada conserva los seis accesos principales para Administración y los accesos operativos de cada perfil. Los cinco módulos empresariales se abren desde **Control de empresa** y ofrecen retorno directo al menú y al inicio. Cada tarjeta usa los permisos ya vigentes en su módulo.

El panel anterior de Control de empresa anunciaba funciones que ya cubren Gestión económica, Compras e inventario y Dirección y estadísticas. Los accesos directos desde una orden y desde Estado de trabajos conservan su flujo propio. Sigue pendiente un resumen unificado de entrega, facturación y cobro en Estado de trabajos. La consulta de esos datos se realiza en las fichas y módulos operativos existentes.
