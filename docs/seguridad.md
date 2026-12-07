# ElectroGrau Gestión V0.13.0

## Preparación

La aplicación arranca con acceso bloqueado hasta configurar una clave de sesión y preparar SQLite. Utiliza una clave aleatoria de al menos 32 caracteres generada en el equipo, por ejemplo con `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Introduce el resultado en el almacén privado del servicio como `ELECTROGRAU_SECRET_KEY`. No lo guardes en el repositorio ni lo compartas por chat. Usa claves, bases y carpetas distintas para demostración y un eventual entorno con datos reales.

| Variable | Uso |
|---|---|
| `ELECTROGRAU_DATABASE` | Ruta absoluta de SQLite en el disco local. El valor predeterminado es `instance/electrograu_demo.sqlite3`. |
| `ELECTROGRAU_LAB_ARCHIVOS` | Almacén técnico. Por defecto, `laboratorio_archivos` junto a SQLite. Gestión usa `adjuntos_demo` junto a SQLite. |
| `ELECTROGRAU_COPIAS` | Carpeta privada de destino. Por defecto, `copias` junto a SQLite. Puede ser una carpeta local sincronizada por Dropbox. |
| `ELECTROGRAU_HOSTS` | Lista de nombres DNS autorizados, separados por comas. Usa el nombre HTTPS privado realmente configurado en el proxy. |
| `ELECTROGRAU_INACTIVIDAD_SEG` | Bloqueo por inactividad. Valor inicial de 1800 segundos. El sondeo automático de Agenda no amplía la sesión. |
| `ELECTROGRAU_INTENTOS_MAX`, `ELECTROGRAU_INTENTOS_VENTANA_SEG` | Valores iniciales de 5 fallos por cuenta en 900 segundos. Hay además un límite por dirección visto por Flask, de diez veces el límite de cuenta. Un proxy puede compartir esa dirección entre varios dispositivos. |

Detén el proceso anterior durante la preparación para evitar escrituras concurrentes de versiones distintas. Usa el entorno virtual del proyecto.

```powershell
python -m pip install -r requirements.txt
python -m flask --app app seguridad-preparar
python -m flask --app app usuario operador-admin --perfil administrador
python -m flask --app app usuario operador-recepcion --perfil recepcion
python -m flask --app app usuario operador-laboratorio --perfil laboratorio
```

`seguridad-preparar` verifica una copia antes de migrar una base existente y se detiene si falla la comprobación. El comando de usuarios solicita la contraseña sin mostrarla. Ejecuta `usuario NOMBRE` para renovarla o `usuario NOMBRE --desactivar` para retirar el acceso. Ambas operaciones revocan las sesiones anteriores.

| Perfil | Acceso |
|---|---|
| Administrador | Todas las áreas y consulta de actividad en `GET /api/seguridad/actividad`. |
| Recepción | Clientes, Agenda, recepciones, trabajos, entregas y documentos vinculados. |
| Laboratorio | Expedientes técnicos, consulta y edición de trabajos, intervenciones, resguardos y adjuntos. |

Las operaciones principales generan un registro con usuario, fecha UTC, tipo de operación e identificador del recurso. Las modificaciones de cuentas desde la consola quedan registradas como operación local del sistema. El historial es de solo lectura desde la aplicación y las cuentas de operación necesitan acceso distinto al de administración de archivos. Limita la escritura sobre SQLite y las copias a la cuenta de servicio y operadores autorizados.

## Acceso HTTPS desde dispositivos

En Windows, sirve la aplicación con Waitress ligado exclusivamente a loopback y conserva el proxy HTTPS privado existente. Mantén en ese proxy el mismo nombre y URL de inicio para que sigan funcionando los accesos directos. El siguiente comando conserva el puerto local habitual. El límite de archivos del proxy debe admitir el tamaño máximo configurado de los ZIP más el margen de la petición multipart.

```powershell
waitress-serve --listen=127.0.0.1:5000 --max-request-body-size=73400320 app:app
```

En el PC, iPhone e iPad, entra por el nombre HTTPS privado con Tailscale conectado. Mantén sus controles de acceso, evita publicar Flask o Waitress en Internet y configura una redirección de HTTP a HTTPS en el proxy si existe una entrada HTTP. Los clientes usan cookies Secure, HttpOnly y SameSite y todas las operaciones que escriben comprueban CSRF. Conserva los archivos privados fuera de `static/`. Los accesos directos conservan su icono y muestran el inicio de sesión.

## Copia diaria y restauración

Usa una carpeta restringida y separada de los almacenes activos. Para Dropbox, selecciona una carpeta local disponible sin conexión, con acceso solo para personal autorizado, y comprueba la sincronización. Conserva **SQLite activa fuera de Dropbox**. Los respaldos contienen firmas, adjuntos y hashes de contraseñas. Define cifrado, acceso y conservación conforme a tu evaluación de riesgos.

```powershell
python -m flask --app app copia-seguridad
python -m flask --app app verificar-copia RUTA_COPIA
python scripts/copia_diaria.py --base RUTA_SQLITE --destino RUTA_COPIAS --registrar
python -m flask --app app restaurar-copia RUTA_COPIA RUTA_NUEVA
```

La tarea de Windows se programa a las **03:00**, ajustable con `--hora`. Usa la cuenta local que la registra y revisa que pueda leer los archivos de origen y escribir el destino. Si el almacén del laboratorio está fuera de su ruta predeterminada, añade `--adjuntos-laboratorio RUTA`. Para probar la copia sin registrar la tarea, ejecuta el mismo comando sin `--registrar`. Una vez registrada, ejecútala desde el Programador y verifica su resultado y el manifiesto. El script respalda SQLite mediante su API de backup, incluye las firmas de la base y copia originales, miniaturas y documentos. Verifica SQLite, sus referencias a archivos y las huellas SHA-256 antes de publicar la copia. Las copias anteriores se conservan.

La restauración se hace en una carpeta nueva. Para ensayarla, apunta una instancia privada separada a su `electrograu.sqlite3`, usa una clave de sesión diferente y verifica login, Agenda, resguardos y descarga de adjuntos. Los archivos restaurados usan las carpetas estándar junto a la base; deja sin definir cualquier ruta de almacén anterior. Las sesiones del respaldo se invalidan al restaurar. Conserva la instalación original hasta validar la restauración.

## Validación y privacidad

En una base aislada pasaron 43 pruebas, con migración respaldada, autenticación, permisos, CSRF, caducidad, Agenda, auditoría y restauración. Se recuperaron un resguardo firmado, un PDF y una fotografía con su miniatura. En Edge de Windows se probó el ciclo de login, alta y edición de cita y cierre de sesión por HTTPS con certificado local de prueba. También se verificó el arranque en Waitress ligado a loopback. La revisión de los 129 archivos históricos identificados por Git no detectó bases SQLite, documentos privados por firma de archivo ni los patrones de credenciales buscados.

Antes de habilitar datos reales, define permisos de Windows, acceso a Dropbox, cifrado, plazos de conservación, tratamiento de incidencias y gestión de derechos de las personas. Evalúa los riesgos del tratamiento y mantén su documentación. Las medidas de esta versión facilitan ese trabajo. [Orientación de la AEPD](https://www.aepd.es/derechos-y-deberes/cumple-tus-deberes/medidas-de-cumplimiento/seguridad-de-los-tratamientos)

Haz una prueba manual en Safari de iPhone e iPad y desde cada acceso de pantalla de inicio. Comprueba el login, la recuperación desde segundo plano, la expiración sin tocar la pantalla, la Agenda y la descarga de un adjunto con cada perfil aplicable. Prueba también el certificado HTTPS desde Windows y la ejecución diaria con la cuenta elegida.
