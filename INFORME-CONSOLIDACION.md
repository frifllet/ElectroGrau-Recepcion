# Consolidación de ElectroGrau Gestión · 8 de diciembre de 2026

## Estado de las 18 mejoras

| Nº | Estado | Implementación y pendientes |
|---|---|---|
| 1 | Verificada | Subestados técnicos, filtros y anotación del usuario, fecha y hora de cada cambio. |
| 2 | Verificada | Filtros de entrega, liquidación, cobro parcial y total. Probada la factura agrupada con anticipo. |
| 3 | Verificada | Consulta inicial, edición explícita, descarte con aviso y resguardos firmados conservados. |
| 4 | Verificada en Edge | Agenda diaria y cuadrículas semanal y mensual, formulario bajo demanda. Queda la revisión final en Safari físico. |
| 5 | Verificada | Listado inicial en consulta, edición explícita, nombre visible independiente, activación, perfiles y revocación con reautenticación. |
| 6 | Parcial | Copias cifradas y restauración aislada verificadas. Windows denegó el registro de la tarea de las 03:00. Pendientes ejecución automática en el equipo, custodia externa de la clave y confirmación remota de Dropbox. |
| 7 | Verificada | Filtros combinables, intervalos y accesos rápidos, filtro por elemento y protección de solo lectura. |
| 8 | Verificada | Capacidad en GiB, espacio ocupado y tamaños de almacenes. Se conservan las rutas del servidor. |
| 9 | Verificada | Descargas separadas en PDF, CSV y XLSX, filtros comunes y filtros específicos de valoración, pago, cobro y entrega a gestoría. Queda la revisión del formato con la gestoría. |
| 10 | Verificada | Editor común dentro de la orden, catálogo y tarifa, acceso directo al inventario y precio de venta independiente del coste registrado. |
| 11 | Verificada | Condiciones comerciales compartidas entre ficha y Gestión económica. Forma y plazo excepcionales en la liquidación. |
| 12 | Parcial | El panel conduce a la orden, liquidación o cobro seleccionados. Se mantienen los flujos especializados y todavía quedan pasos de gestoría fuera del panel. |
| 13 | Pruebas | Estudio oficial, borradores, numeración, agrupación, emisión y cobro simulados, rectificación total, exportación y filtros históricos. Pendientes rectificación parcial, correo, validación e interoperabilidad con AEAT y gestoría. Emisión fiscal real desactivada. |
| 14 | Verificada en el flujo principal | Listado inicial, alta y edición en la ficha compartida de Compras. El gasto sin proveedor fichado mantiene un formulario específico. |
| 15 | Pruebas | Selección de facturas elegibles, mandatos, prevención de duplicados y propuestas internas confirmadas. Pendientes validación bancaria, archivo operativo y envío, ambos desactivados. |
| 16 | Verificada | Permisos asignables y restricciones de las áreas base desde Administración. Probada la denegación de una API directa. |
| 17 | Parcial | Registro compartido, accesos a listados y facturas, avisos por licencia y vínculo de la factura existente. Queda la revisión de los avisos y del historial de renovaciones en el taller. |
| 18 | Verificada | Márgenes omitidos si faltan datos, comparación, referencias históricas e inventario. La simulación sigue separada de resultados reales. |

## Datos, pruebas y recuperación

- V0.18.0 incorporó dos columnas aditivas para el seguimiento técnico. V0.23.1 añade el nombre visible de usuario y los umbrales de aviso de licencias. Las versiones intermedias no migraron el esquema operativo. El circuito fiscal de pruebas crea su propio almacén independiente.
- Se verificaron copias cifradas antes de cada instalación. Para las migraciones, se contrastaron filas anteriores y huellas de documentos y se ensayó la restauración en una carpeta separada con la versión compatible.
- Pasaron 72 pruebas de regresión en V0.23.2 y 5 pruebas dirigidas de economía y facturación de prueba. En Edge se verificó el guardado de la valoración dentro de la orden y la apertura del formulario de facturas recibidas desde Gastos. Las pruebas de navegador se ejecutaron con bases aisladas y datos ficticios. El directorio operativo no se usó para insertar registros de prueba.
- Para volver a una revisión anterior, detener el servicio después de comprobar el bloqueo de escritor, crear una copia preventiva del estado actual, restaurar la copia compatible en una carpeta separada y verificar integridad y adjuntos. Conservar también los datos que se hubiesen añadido después de la actualización. Ejecutar el código de recuperación con la ruta restaurada y verificar HTTPS antes de reabrir el acceso.
- Chrome, Safari y los dispositivos Apple físicos requieren revisión manual final. En Edge de Windows se comprobó también que los cinco apartados modificados abren sin desbordamiento en resoluciones emuladas de iPad horizontal, iPad vertical e iPhone.

El estudio sobre facturación se encuentra en [FACTURACION-REQUISITOS.md](FACTURACION-REQUISITOS.md). La validación fiscal y la bancaria son autorizaciones independientes.
