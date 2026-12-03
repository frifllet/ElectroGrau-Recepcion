# ElectroGrau Recepción

Prototipo inicial V0.1 de la aplicación de recepción para ElectroGrau.

**Estado:** demostración local con datos ficticios. No utilizar aún con datos reales de clientes.

## Requisitos
- Python 3.13
- Paquetes de `requirements.txt`

## Ejecutar en Windows

```cmd
cd /d "%USERPROFILE%\Desarrollo\ElectroGrau"
py -3.13 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python app.py
```

Abrir en el navegador: http://127.0.0.1:5000

## Alcance actual
- Pantalla de inicio responsive
- Alta de cliente de demostración (datos ficticios)
- Recepción de vehículos y módulos
- Búsqueda simple en la sesión
- Órdenes de demostración numeradas

Los datos **se pierden al reiniciar** el servidor. No hay base de datos persistente, autenticación, firma, facturación ni PDF en esta versión. Los próximos hitos incorporarán estas funciones progresivamente.

## Seguridad
Mantener el servidor ligado a 127.0.0.1, sin exponerlo a Internet ni a la red local hasta implementar autenticación, protección de datos y controles de acceso.
