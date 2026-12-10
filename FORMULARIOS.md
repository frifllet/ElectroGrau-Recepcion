# Formularios adaptables

Las pantallas de trabajo cargan `static/css/formularios.css` después de su hoja de estilos de módulo. Usa `.formulario-adaptable` para grupos nuevos y `.campo` para un bloque que contiene una etiqueta y su control. La clase existente `.cuadricula` usa las mismas reglas.

- Agrupa cada etiqueta y control en la misma celda. Usa `.campo-ancho` cuando un campo deba ocupar la fila completa.
- Deja que la cuadrícula decida cuándo pasar de dos columnas a una. Usa `.filtros-adaptables` en paneles de filtros densos con fechas o periodos. Mantén el margen de 14 px entre celdas y evita anchos fijos y márgenes negativos.
- Conserva los controles nativos de fecha, hora, mes y semana. Comprueba en Safari físico los paneles de selección y el teclado, además de su geometría.
- Permite que las etiquetas y los resultados largos se ajusten al ancho. En tablas que requieren más columnas, utiliza un contenedor local con desplazamiento. Evita recortar campos para corregir su tamaño.

Para comprobar una pantalla nueva, añade su recorrido a `scripts/probar_formularios.py`. En Windows, instala Playwright en un entorno de pruebas, instala su navegador WebKit con `python -m playwright install webkit` y ejecuta `python -m scripts.probar_formularios` desde la raíz con Edge instalado. El script inicia su propio servidor HTTPS con SQLite temporal.
