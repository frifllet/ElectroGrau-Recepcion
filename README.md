# ElectroGrau Recepción V0.5

Prototipo local de la aplicación de gestión del taller ElectroGrau. **Solo para pruebas con datos ficticios**.

## Qué funciona ahora
- Portada de cuatro botones diseñada para pantalla táctil: recepción de vehículos, recepción de servicios/módulos, estado de trabajos y clientes.
- Recepción de vehículos y módulos con creación de cliente y órdenes de prueba.
- Búsqueda sencilla de clientes, listado e historial de órdenes de esta sesión.
- Estado de trabajos: listado de órdenes en curso; los indicadores de entrega, facturación y cobro todavía están pendientes.
- Agenda de citas ficticias por fecha, visible desde la cabecera.

**Importante:** todos los datos se guardan únicamente en memoria y se pierden al detener el servidor. No hay autenticación, firma, facturación ni base de datos real. No introducir datos de clientes.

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

## Imágenes de marca de la V0.5

Por el momento se entregan en un ZIP aparte, ya que el flujo de edición de GitHub usado para esta revisión solo permite editar archivos de texto. Extraer `ElectroGrau_V04_imagenes.zip` dentro de la raíz del proyecto. Deben quedar:

- `static/img/logo-electrograu.webp` — logo aportado por ElectroGrau, recortado sin cambiar su composición.
- `static/img/vehiculo.webp` — imagen del botón de vehículos.
- `static/img/ecu.webp` — imagen del botón de servicio.
- `static/img/estado.webp` — hoja de control del estado de trabajos (V0.5).
- `static/img/clientes.webp` — atención y confianza entre clientes (V0.5).

Los recursos son provisionales y se podrán sustituir por los archivos gráficos originales de calidad de impresión. Mantener el logotipo e identidad visual consistentes.

## Seguridad

Escuchar exclusivamente en 127.0.0.1 hasta implementar controles de acceso, protección CSRF, almacenamiento persistente, seguridad de sesiones y normativa de protección de datos. El repositorio debe configurarse como **privado** antes de incluir contenido confidencial. Nunca subir secretos, fichas reales ni backups al repositorio.

## Imágenes V0.5
Extraer `ElectroGrau_V05_nuevas_imagenes.zip` en la raíz: incluye `static/img/estado.webp` y `static/img/clientes.webp`.
