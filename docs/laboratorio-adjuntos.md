# Adjuntos de expedientes técnicos

Abre un expediente existente para añadir fotografías, PDF o lecturas de centralita desde su ficha. Las fotografías admitidas son JPEG, PNG y WebP. Selecciona una categoría técnica al subir una fotografía. Puedes editar el título, la categoría y la descripción técnica después de la subida. Pulsa una miniatura para ver la fotografía ampliada. El enlace «Abrir original» conserva el fichero y su resolución.

Las lecturas se descargan como archivos. Se admiten las extensiones `.bin`, `.hex`, `.eep`, `.eeprom`, `.ori`, `.raw`, `.rom`, `.s19`, `.srec`, `.dump` y `.dat`.

## Eliminar un adjunto o un expediente

Desde la ficha, usa «Eliminar expediente» o «Eliminar adjunto» en la tarjeta correspondiente. Revisa el código y el título en el diálogo antes de confirmar. El borrado de un expediente incluye sus revisiones y adjuntos. El borrado individual conserva la ficha.

Antes de borrar, la aplicación comprueba la integridad de una copia de SQLite y verifica por SHA-256 los archivos afectados, incluidos los originales y sus miniaturas. Cada respaldo queda en `backups_laboratorio/` junto a la base de datos. Si falla el respaldo, se cancela la eliminación. Para recuperar un registro, abre primero una copia del respaldo en una ubicación independiente.

## Importar un paquete ZIP

Incluye un `manifest.json` codificado en UTF-8 en la raíz y todos los archivos declarados. Las rutas distinguen mayúsculas y minúsculas. Usa el UUID que aparece al abrir el panel de importación desde la ficha de destino. El siguiente ejemplo contiene datos ficticios.

```json
{
  "esquema": "electrograu.lab.zip.v1",
  "expediente": {
    "uuid": "f69701d1-fe46-492d-8fe1-10b37941d101",
    "titulo": "Prueba de banco",
    "resultado": "Pendiente de contrastar"
  },
  "archivos": [
    {
      "ruta": "fotos/conector.jpg",
      "titulo": "Vista del conector",
      "categoria": "Conector y pinout",
      "descripcion": "Vista frontal con las posiciones señaladas."
    },
    {
      "ruta": "documentos/ensayo.pdf",
      "titulo": "Informe de ensayo"
    }
  ]
}
```

Pulsa «Ver cambios» y revisa el destino, los campos y los archivos antes de confirmar. Un campo ausente conserva su valor. Para vaciar un campo de texto opcional, envía una cadena vacía y verifica el cambio en la vista previa. Un archivo con la misma huella conserva los metadatos de la ficha. Para un paquete sin UUID, marca «Usar el expediente abierto» o confirma que deseas crear uno nuevo. Reutiliza el UUID de la ficha si más adelante preparas otro paquete para ese expediente.

Si un ZIP de solo adjuntos apunta a un UUID que ya no existe y el manifiesto carece de título, «Ver cambios» muestra el campo «Título del nuevo expediente». Rellénalo y vuelve a generar la vista previa. «Confirmar importación» crea una ficha nueva con el UUID del paquete y sus adjuntos.

## Configuración en el PC

Las variables se leen al iniciar la aplicación. Los límites de tamaño se expresan en bytes.

| Variable | Valor predeterminado |
|---|---|
| `ELECTROGRAU_LAB_ARCHIVOS` | `laboratorio_archivos` junto a la base SQLite |
| `ELECTROGRAU_LAB_MAX_ARCHIVO` | 32 MiB por archivo |
| `ELECTROGRAU_LAB_MAX_ZIP` | 64 MiB de ZIP comprimido |
| `ELECTROGRAU_LAB_MAX_EXPANDIDO` | 128 MiB de ZIP descomprimido |
| `ELECTROGRAU_LAB_MAX_ENTRADAS` | 100 entradas ZIP contando el manifiesto y los directorios explícitos |
| `ELECTROGRAU_DATABASE` | `instance/electrograu_demo.sqlite3` |

Para activar la versión, actualiza primero el respaldo de SQLite y las carpetas de archivos, verifica su restauración e instala `requirements.txt` en el entorno virtual. Conserva la ruta habitual de SQLite y arranca la aplicación en la ventana de mantenimiento autorizada. El arranque añade la tabla de adjuntos. Si eliges Dropbox, configura la carpeta de archivos mediante una ruta absoluta, deja su contenido disponible sin conexión, conserva SQLite fuera de Dropbox y utiliza el PC como único servidor que escribe. Si cambias la ruta después de empezar a usarla, copia previamente el árbol completo de adjuntos.

El servidor sigue escuchando en el PC. Para Safari en el iPad, configura un acceso autenticado por HTTPS en la red privada con un proxy hacia el servidor local y ajusta también el límite del proxy si procede. Comprueba en ambos dispositivos la apertura de fotos y PDF. La aplicación admite JPEG, PNG y WebP seleccionados desde iPad. Para fotos en HEIC, exporta una copia en JPEG antes de adjuntarla.

## Pruebas aisladas

Establece `ELECTROGRAU_DATABASE` con la ruta de una SQLite independiente antes de cargar la aplicación. Ejecuta `python -B -m pytest -q -p no:cacheprovider test_laboratorio.py tests` para excluir las copias guardadas en `backups/`.
