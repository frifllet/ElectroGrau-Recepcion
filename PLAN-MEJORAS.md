# Plan técnico de consolidación de ElectroGrau Gestión

Base de trabajo: V0.17.1, commit `af08491`, comprobado en `main` de GitHub. Flask y Waitress sirven las páginas Jinja y las API. La aplicación comparte SQLite entre los módulos. Tailscale proporciona el acceso HTTPS. Las copias cifradas conservan SQLite y los almacenes de archivos.

| Mejora | Punto de partida | Trabajo técnico |
|---|---|---|
| 1. Trabajos en proceso | Estados y seguimiento en `app.py` | Migración aditiva para el subestado técnico y el autor en el historial. Mantener sin clasificar las órdenes anteriores. Validar y actualizar en una transacción. |
| 2. Trabajos finalizados | Entregas, liquidaciones y cobros separados | Derivar el filtro desde las relaciones existentes. Evaluar los cobros al nivel de factura agrupada y conservar el anticipo como cobro. La existencia de una liquidación sin número de factura no equivale a facturación. |
| 3. Intervenciones anteriores | Detalle, historial, anexos y recepción firmada existentes | Abrir en consulta, edición explícita con descarte y auditoría. Conservar instantáneas y archivos originales. Las anotaciones se añaden al historial técnico. Revisar la integridad de resguardos y entregas desde servidor. |
| 4. Agenda | API con revisiones, idempotencia, sincronización y recepción directa | Calendario auxiliar, controles de periodo, formulario bajo demanda y cuadrículas. Reutilizar las operaciones de cita y los selectores nativos. |
| 5. Usuarios | Gestión y reautenticación ya presentes | Lista de consulta y formularios bajo demanda. Mantener las comprobaciones del último administrador y la revocación. |
| 6. Copias | AES-GCM, verificación y restauración en destino separado | Comprobar la tarea de Windows, recuperación de ejecuciones omitidas y configuración de horario. Separar copia local verificada de sincronización remota confirmada. Ensayar restauración aislada. |
| 7. Actividad | Auditoría y filtros existentes | Revisar filtros de intervalo, presentación y consulta; conservar el control de acceso y la protección del historial. |
| 8. Almacenamiento | Configuración y diagnóstico existentes | Presentar origen, estado y uso de cada almacén de forma legible, ocultando secretos y conservando la separación. |
| 9. Exportaciones económicas | Generador común y panel económico | Independizar selección, filtros y descargas. Validar que el informe filtrado y el archivo coincidan. |
| 10. Valoración de órdenes | Valoración, catálogo e imputaciones existentes | Integrar búsqueda, tarifa aplicable y consumo desde la orden. Mantener instantáneas de precio y controlar concurrencia del inventario. |
| 11. Condiciones comerciales | Preferencias económicas por cliente | Incorporarlas a la ficha existente bajo sus permisos. Migrar únicamente los campos nuevos que se necesiten. |
| 12. Gestión económica | Cobros, liquidaciones y exportaciones separados | Unificar la navegación de trabajos, gestoría y cobros sobre los identificadores actuales y verificar que no se repitan operaciones. |
| 13. Facturación | Registro de facturas externas por liquidación | Revisar normativa y opciones aplicables con fuentes oficiales antes de diseñar. Diseñar emisión en pruebas, numeración transaccional, rectificación, histórico, PDF y exportación. La activación real requiere autorización. |
| 14. Facturas recibidas y gastos | Gastos económicos y vínculos en compras | Una ficha documental compartida e integración con proveedor, pedido, pagos e inventario; ensayar detección y conciliación de duplicados. |
| 15. Domiciliaciones | Mandatos y propuestas SEPA existentes | Simplificar los pasos y comprobar formatos en pruebas con la entidad bancaria antes de generar archivos reales. |
| 16. Permisos | Roles base con autorizaciones adicionales por módulo | Centralizar la matriz y auditar cada ruta y API. Mantener equivalencias y probar denegaciones antes de cambiar permisos operativos. |
| 17. Compras e inventario | Proveedores, pedidos, movimientos, equipos y licencias | Consolidar facturas con la mejora 14 y reutilizar consumos con la 10. Vincular sin replicar expedientes, licencias ni movimientos. |
| 18. Dirección | Informes, tiempos, costes y escenarios | Conciliar valores con órdenes, facturación, costes y cobros. Explicitar datos incompletos y separar previsiones de resultados reales. |

## Validación por fase

Partir de una copia verificada y probar migraciones repetidas sobre SQLite aislada. Ejecutar regresión completa y comprobar en navegador los procedimientos afectados. Registrar aparte cualquier comprobación pendiente en Safari sobre dispositivos físicos. Mantener los cambios por fase y publicar únicamente código, pruebas y documentación apta para GitHub. Las operaciones fiscales y bancarias reales quedan sujetas a aprobación.

## Fase 1 · V0.18.0

- `app.py` y `economia.py` incorporan los subestados, la situación de las órdenes finalizadas y el registro expreso de anticipos en liquidaciones preparadas. La situación de cobro se calcula para la factura completa, incluidas las facturas agrupadas.
- `templates/index.html`, `static/css/style.css` y `static/js/app.js` presentan los filtros, el seguimiento en modo consulta y las vistas de agenda. Los controles de cobro de `templates/economia.html` y `static/js/economia.js` muestran las liquidaciones preparadas como destino de un anticipo.
- La migración añade `ordenes.subestado`, vacío en registros anteriores, y `historial_ordenes.usuario`, nulo para eventos anteriores. Los nombres de usuario se obtienen de la sesión en los cambios nuevos. Los resguardos firmados se conservan en su instantánea original.
- Preparación y verificación con copias y bases aisladas. La activación en taller requiere autorización para migrar su SQLite operativa. Queda pendiente la comprobación en Safari en iPad e iPhone físicos.
- Resultado: 69 pruebas de regresión superadas y verificación específica de la migración desde el esquema anterior y del anticipo aplicado a una factura agrupada. En Edge de Windows se comprobó la creación y edición de citas, las cuadrículas, los filtros y la consulta y edición del seguimiento. Las interacciones táctiles y el ancho se comprobaron por emulación a 1024 × 768, 768 × 1024 y 390 × 844.

## Fase 2 · V0.19.0

- Usuarios en consulta inicial, operaciones independientes, permisos asignados visibles y acceso directo a su editor autorizado. El nombre mostrado corresponde todavía al identificador de cuenta. Un nombre visible independiente queda pendiente.
- Registro con intervalos en la zona horaria del servidor, accesos rápidos, filtro por elemento y protección de solo lectura.
- Copias con ensayo de restauración aislada desde el panel, confirmación de contraseña, inventario de tamaños y espacio disponible. El ensayo elimina el temporal descifrado al concluir. La recuperación de producción se hace por procedimiento supervisado y con ruta independiente.
- La tarea de Windows se prepara con `scripts/copia_diaria.py --registrar --hora 03:00` y las rutas locales. `--reprogramar --hora HH:MM` permite cambiar el horario como la misma cuenta. `--segunda-copia` habilita una copia adicional local en el mismo volumen, verificada antes de su traslado. La confirmación de sincronización remota y la custodia externa de la clave siguen pendientes. Windows denegó el registro de la tarea en la sesión automatizada. Se requiere una consola con los permisos adecuados.
- Esta entrega no requiere modificar el esquema.
- Se obtuvo una copia cifrada y verificada antes de actualizar y quedó conservada la revisión V0.18.0. Pasaron 69 pruebas. Edge sobre HTTPS aislado confirmó alta de usuarios, creación, verificación y restauración de prueba de copias, actividad, almacenamiento y bloqueo. Se comprobó V0.19.0 por HTTPS en la instalación operativa.

## Fase 3 · V0.20.0

- Panel económico con descargas PDF, CSV y XLSX por apartado. Se mantienen los informes conjuntos. Los filtros incluyen cliente, tipo, ejercicio, semana, mes e intervalo, y permiten incluir pendientes anteriores y distinguir su estado de valoración.
- Las condiciones comerciales se editan desde la ficha del cliente con los permisos económicos existentes. La liquidación recupera las condiciones habituales y admite forma y plazo excepcionales en la propia operación.
- Accesos de retorno desde valoración a la orden, navegación al inventario con la orden seleccionada y separación entre el coste interno de un consumo y su precio de venta. Registrar cobro desde el panel selecciona la liquidación correspondiente sin repetir la búsqueda.
- Se conservan las pantallas especializadas para las operaciones que todavía requieren su flujo completo. Quedan pendientes el editor de valoración dentro de la propia ficha y la integración restante de trabajos y gestoría. Esta entrega no requiere migrar SQLite.

## Fase 4 · V0.21.0 de pruebas

- Facturación de prueba exclusiva para Administración. Crea y edita borradores manuales o recupera conceptos de órdenes valoradas del mismo cliente, agrupa órdenes, numera por serie y ejercicio, registra cobros simulados y permite rectificaciones por anulación total.
- Las facturas emitidas en pruebas conservan una instantánea y sus PDF. El histórico por intervalo exporta CSV, XLSX y un ZIP con los PDF originales de prueba.
- Los documentos se guardan en una SQLite de prueba independiente. El módulo no modifica liquidaciones, cobros ni facturas operativas. Los PDF y las series están marcados como prueba. El archivo de pruebas queda fuera del repositorio y no se incluye en el respaldo de producción.
- Consultar `FACTURACION-REQUISITOS.md` para el estudio oficial. Quedan pendientes la integración y validación normativa, el correo, la rectificación parcial y los filtros adicionales de histórico. La AEAT y la gestoría no han validado esta implementación.
- Pasaron 71 pruebas en un entorno aislado. La prueba adicional del histórico vacío se repitió junto con las pruebas específicas. En Edge se verificaron el alta de borradores y la apertura de la vista del documento marcado.

## Fases 5 y 6 · V0.22.0

- Facturas recibidas y gastos abre el listado y mantiene cerrados los formularios hasta iniciar una operación. Los registros enlazan a la ficha de Compras cuando el usuario tiene permiso. Comparten el identificador de `eco_gastos`. El panel de Compras ofrece accesos a sus listados y a los documentos vinculados.
- Domiciliaciones muestra facturas elegibles para la fecha elegida, descarta las que ya están en propuestas y sugiere el mandato cuando solo hay uno aplicable. La confirmación indica recibos e importe. Los datos bancarios se muestran enmascarados. Las propuestas no registran cobros y el circuito carece de generación bancaria operativa.
- La asignación de los permisos individuales que existían se reúne en la ficha de Administración, con reautenticación y auditoría del servidor. Se conserva la API existente. Continúa pendiente convertir los permisos base de Recepción y Laboratorio en opciones individuales.
- Los avisos configurables por licencia y el vínculo explícito de cada renovación con su factura quedan pendientes. La actualización reutiliza las tablas existentes y no migra SQLite.

## Fase 7 · V0.23.0

- Dirección conserva sus pantallas y periodos. La interfaz y las exportaciones omiten el margen cuando faltan costes, tiempos o valoraciones. El cuadro añade el valor actual de existencias y avisa cuando hay artículos sin coste.
- Los anticipos de liquidaciones sin factura quedan fuera del pendiente por cliente hasta que exista factura. Los pagos anteriores a la emisión quedan fuera del cálculo de días de cobro.
- Los escenarios mantienen sus entradas manuales y ofrecen recuperar los gastos fijos conocidos, el importe medio y el porcentaje variable cuando hay información suficiente. La facturación histórica y el tiempo registrado se muestran como referencias independientes.
- Esta fase no altera el esquema ni sustituye los datos originales de costes y cobros.

## Ajustes transversales · V0.23.1

- La cuenta puede tener un nombre visible independiente del identificador de acceso. La edición mantiene las reglas de reautenticación y los controles del último administrador.
- Administración puede restringir por cuenta las áreas base de Recepción y Laboratorio. Las restricciones se comprueban en servidor y en los accesos principales. Las autorizaciones por módulo conservan sus límites de perfil.
- Las licencias nuevas proponen avisos a 30, 15 y 7 días. La migración conserva 60, 30, 15 y 7 días para licencias anteriores, incluidas las fichas Autel. La ficha admite vincular la factura existente de la licencia o renovación.
- Migración aditiva de `seg_usuarios.nombre_visible` y `cmp_licencias.avisos`. Se conservan las columnas anteriores y los documentos. Las restricciones individuales reutilizan la tabla de permisos y solo se aplican cuando el administrador las asigna.

## Integración de los flujos · V0.23.2

- El editor de valoración es un componente común de la orden y de Gestión económica. El panel económico permite abrir una orden o liquidación concreta y exportar con filtros específicos de valoración, cobro, pago y gestoría.
- Para quienes gestionan Compras, el alta principal de gastos lleva a la ficha compartida de factura recibida. Se conserva el alta de gastos sin proveedor fichado y el control independiente de pago y entrega a gestoría.
- El histórico de facturación de prueba admite ejercicio, trimestre, mes, semana, día, intervalo, cliente, tipo, serie, número y estado. Los totales y las descargas respetan estos filtros. La emisión fiscal real y los archivos bancarios operativos continúan fuera del circuito.
- Esta entrega no requiere migrar SQLite. El estado individual de las 18 mejoras figura en `INFORME-CONSOLIDACION.md`.
