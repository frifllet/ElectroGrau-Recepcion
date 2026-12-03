"""ElectroGrau Recepción V0.4 - prototipo local con datos ficticios en memoria."""
from datetime import datetime, date
from itertools import count
from threading import Lock
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
app.json.ensure_ascii = False

# DEMOSTRACIÓN: no usar datos personales reales. Sin persistencia.
clientes = []
ordenes = []
citas = []
numerador = count(1)
bloqueo = Lock()

TIPOS = {"vehiculo": "Vehículo", "modulo": "Módulo electrónico"}


@app.get("/")
def inicio():
    return render_template("index.html")


@app.get("/api/resumen")
def resumen():
    with bloqueo:
        return jsonify({"clientes": len(clientes), "ordenes": len(ordenes),
                        "ordenes_recientes": list(reversed(ordenes[-5:]))})


@app.get("/api/clientes")
def listar_clientes():
    with bloqueo:
        return jsonify(list(clientes))


@app.get("/api/ordenes")
def listar_ordenes():
    with bloqueo:
        return jsonify(list(ordenes))


@app.get("/api/buscar")
def buscar():
    termino = request.args.get("q", "").strip().casefold()[:100]
    with bloqueo:
        coincidencias = [c for c in clientes if termino and
                         termino in (c["nombre"] + " " + c["telefono"] + " " + c["nif"]).casefold()]
        return jsonify(coincidencias[:12])


@app.post("/api/clientes")
def alta_cliente():
    data = request.get_json(silent=True) or {}
    nombre = str(data.get("nombre", "")).strip()[:120]
    telefono = str(data.get("telefono", "")).strip()[:30]
    nif = str(data.get("nif", "")).strip().upper()[:20]
    tipo = str(data.get("tipo", "particular")).strip()
    if not nombre:
        return jsonify({"error": "Introduce el nombre del cliente."}), 400
    if tipo not in {"particular", "taller", "empresa"}:
        return jsonify({"error": "Tipo de cliente no válido."}), 400
    with bloqueo:
        if nif and any(c["nif"] == nif for c in clientes):
            return jsonify({"error": "Ya existe un cliente con ese NIF."}), 409
        cliente = {"id": len(clientes) + 1, "nombre": nombre,
                   "telefono": telefono, "nif": nif, "tipo": tipo}
        clientes.append(cliente)
    return jsonify(cliente), 201


@app.post("/api/ordenes")
def alta_orden():
    data = request.get_json(silent=True) or {}
    try:
        cliente_id = int(data.get("cliente_id"))
    except (ValueError, TypeError):
        return jsonify({"error": "Selecciona un cliente."}), 400
    tipo = str(data.get("tipo", ""))
    descripcion = str(data.get("descripcion", "")).strip()[:500]
    referencia = str(data.get("referencia", "")).strip()[:70]
    if tipo not in TIPOS or not descripcion:
        return jsonify({"error": "Indica el tipo y la descripción de la avería."}), 400
    with bloqueo:
        cliente = next((c for c in clientes if c["id"] == cliente_id), None)
        if not cliente:
            return jsonify({"error": "Cliente no encontrado."}), 404
        orden = {
            "numero": f"OT-{datetime.now():%Y}-{next(numerador):04d}",
            "cliente": cliente["nombre"], "tipo": TIPOS[tipo],
            "referencia": referencia, "descripcion": descripcion,
            "estado": "Recibido", "fecha": datetime.now().strftime("%d/%m/%Y %H:%M")
        }
        ordenes.append(orden)
    return jsonify(orden), 201


@app.get("/api/agenda")
def listar_citas():
    fecha = request.args.get("fecha", "")
    try:
        date.fromisoformat(fecha)
    except ValueError:
        return jsonify({"error": "Fecha no válida."}), 400
    with bloqueo:
        resultado = [dict(c) for c in citas if c["fecha"] == fecha]
    return jsonify(sorted(resultado, key=lambda c: c["hora"]))


@app.post("/api/agenda")
def crear_cita():
    data = request.get_json(silent=True) or {}
    fecha = str(data.get("fecha", "")).strip()
    hora = str(data.get("hora", "")).strip()
    nombre = str(data.get("nombre", "")).strip()[:120]
    concepto = str(data.get("concepto", "")).strip()[:180]
    try:
        date.fromisoformat(fecha)
        datetime.strptime(hora, "%H:%M")
    except ValueError:
        return jsonify({"error": "Introduce fecha y hora válidas."}), 400
    if not nombre or not concepto:
        return jsonify({"error": "Indica el nombre y el trabajo previsto."}), 400
    with bloqueo:
        cita = {"id": len(citas) + 1, "fecha": fecha, "hora": hora,
                "nombre": nombre, "concepto": concepto}
        citas.append(cita)
    return jsonify(cita), 201


if __name__ == "__main__":
    # V0.2: no exponer a la red local ni a Internet.
    app.run(host="127.0.0.1", port=5000, debug=False)
