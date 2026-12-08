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
| 9 | Parcial | Descargas separadas en PDF, CSV y XLSX con filtros comunes. Quedan filtros de estado específicos por apartado y la revisión del formato final con gestoría. |
| 10 | Parcial | Valoración preseleccionada desde la orden, catálogo, tarifa e inventario vinculados, coste distinto del precio de venta. El editor aún se abre en una pantalla separada. |
| 11 | Verificada | Condiciones comerciales compartidas entre ficha y Gestión económica. Forma y plazo excepcionales en la liquidación. |
| 12 | Parcial | El panel conduce al cobro de la factura seleccionada. Se mantienen los flujos especializados de trabajos y gestoría. |
| 13 | Pruebas | Estudio oficial, borradores, numeración, agrupación, emisión y cobro simulados, rectificación total y exportación. Pendientes casos fiscales, histórico avanzado, correo, validación e interoperabilidad con AEAT y gestoría. Emisión fiscal real desactivada. |
| 14 | Parcial | Listado inicial y formularios bajo demanda, vínculo al registro compartido de Compras. Queda completar la edición y el filtrado desde una ficha unificada. |
| 15 | Pruebas | Selección de facturas elegibles, mandatos, prevención de duplicados y propuestas internas confirmadas. Pendientes validación bancaria, archivo operativo y envío, ambos desactivados. |
| 16 | Verificada | Permisos asignables y restricciones de las áreas base desde Administración. Probada la denegación de una API directa. |
| 17 | Parcial | Registro compartido, accesos a listados y facturas, avisos por licencia y vínculo de la factura existente. Queda la revisión de los avisos y del historial de renovaciones en el taller. |
| 18 | Verificada | Márgenes omitidos si faltan datos, comparación, referencias históricas e inventario. La simulación sigue separada de resultados reales. |

## Datos, pruebas y recuperación

- V0.18.0 incorporó dos columnas aditivas para el seguimiento técnico. V0.23.1 añade el nombre visible de usuario y los umbrales de aviso de licencias. Las versiones intermedias no migraron el esquema operativo. El circuito fiscal de pruebas crea su propio almacén independiente.
- Se verificaron copias cifradas antes de cada instalación. Para las migraciones, se contrastaron filas anteriores y huellas de documentos y se ensayó la restauración en una carpeta separada con la versión compatible.
- Las revisiones instaladas se comprobaron por HTTPS. Las pruebas de navegador se ejecutaron con bases aisladas y datos ficticios. El directorio operativo no se usó para insertar registros de prueba.
- Para volver a una revisión anterior, detener el servicio después de comprobar el bloqueo de escritor, crear una copia preventiva del estado actual, restaurar la copia compatible en una carpeta separada y verificar integridad y adjuntos. Conservar también los datos que se hubiesen añadido después de la actualización. Ejecutar el código de recuperación con la ruta restaurada y verificar HTTPS antes de reabrir el acceso.
- Chrome, Safari y los dispositivos Apple físicos requieren revisión manual final. Las comprobaciones de navegador realizadas en este ciclo se hicieron en Edge para Windows.

El estudio sobre facturación se encuentra en [FACTURACION-REQUISITOS.md](FACTURACION-REQUISITOS.md). La validación fiscal y la bancaria son autorizaciones independientes.
