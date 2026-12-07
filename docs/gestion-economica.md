# Gestión económica V0.15.0

## Flujo de trabajo

1. Valora la orden con cantidades, precios unitarios, descuentos e IVA por concepto. La aplicación redondea la base y el IVA de cada línea a céntimos, con redondeo al más próximo y los medios hacia arriba. Los totales son la suma de las líneas. El estado técnico se conserva.
2. Selecciona órdenes terminadas y valoradas. Los filtros de cliente, tipo, fecha de finalización e importe mínimo ayudan a preparar la selección. Las órdenes históricas sin anotación de finalización usan la fecha de la orden.
3. Configura para cada cliente el modo individual o agrupado mensual, la forma habitual y el plazo. Revisa las líneas, los totales y el cliente de la propuesta antes de confirmarla. La confirmación congela la valoración incluida y vincula cada orden a una única liquidación.
4. Entrega la **propuesta interna** en PDF, CSV o Excel. Lleva datos fiscales, referencias de órdenes, fechas, conceptos, IVA, base, total y método de pago. La gestoría emite la factura fiscal por su propio procedimiento.
5. Registra número y fecha de la factura externa. Puedes adjuntar su PDF al hacerlo o más tarde. El vencimiento se calcula desde la fecha de factura y el plazo guardado en la liquidación. Registra cada cobro por separado hasta completar el saldo.
6. Registra gastos con base, IVA, PDF, pago y entrega a gestoría. El mismo proveedor y número de factura identifican un gasto único. El panel de cierre separa trabajos, liquidaciones, saldos, cobros y gastos y permite exportar el periodo.

El informe aplica el tipo de cliente a los trabajos y cobros. Los gastos se muestran para todo el periodo porque se contabilizan por proveedor. Las cifras de cierre son un control interno y deben cotejarse con la contabilidad de gestoría.

## Permisos y datos bancarios

Administración tiene acceso completo. Recepción empieza sin acceso económico y recibe permisos explícitos por operación. Laboratorio conserva su acceso técnico. Los permisos, valoraciones, liquidaciones, facturas, cobros, gastos y mandatos registran su operación e identificador en la auditoría sin incluir IBAN ni documentos.

Para registrar mandatos en una instalación autorizada, configura `ELECTROGRAU_CLAVE_BANCARIA` como ruta a una clave externa de 32 bytes, distinta de la destinada a copias. Se puede generar con `flask --app app crear-clave-copias RUTA_PRIVADA` en una carpeta con acceso restringido. Custódiala por separado y conserva su copia de recuperación. El IBAN queda cifrado con AES-GCM y la pantalla muestra únicamente sus cuatro últimas cifras.

Las propuestas SEPA agrupan facturas domiciliadas con saldo, un mandato activo del mismo cliente y un vencimiento igual o anterior a la fecha prevista. Toda propuesta es interna. Quedan pendientes el formato definitivo del banco y su validación por la entidad financiera. Ningún flujo realiza cargos ni transmite archivos bancarios.

## Migración, copias y activación

Esta versión añade tablas económicas y el almacén `economia_archivos` junto a SQLite. La copia cifrada incorpora ese almacén y comprueba las referencias de los PDF. Antes de activar la versión, ejecuta `seguridad-preparar` con las rutas y claves de la instalación y un respaldo verificado. Ensaya la restauración en una carpeta independiente. Consulta la [guía de seguridad](seguridad.md).

Las pruebas se realizan con datos ficticios. La clave bancaria y los permisos concretos de Recepción para uso real quedan por configurar con el propietario.

## Resultados de prueba

Pasaron 51 pruebas en una base aislada. Se comprobaron los cálculos exactos, el bloqueo de duplicados, los vencimientos, los cobros parciales y completos, los permisos, las propuestas SEPA con datos ficticios, la lectura de las exportaciones y la restauración cifrada con sus PDF. En Edge por HTTPS aislado se creó una cita vinculada, se convirtió en orden y se recorrió el flujo de valoración, propuesta, registro de factura externa y cobro parcial. Se inspeccionó el PDF renderizado.

Quedan pendientes la prueba tras la migración del taller, los selectores y descargas en Safari de iPhone e iPad, y la revisión de las exportaciones con gestoría. No se probó ninguna comunicación bancaria.
