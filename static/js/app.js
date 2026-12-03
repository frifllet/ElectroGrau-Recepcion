"use strict";
let tipoOrden = null;
let clienteActual = null;
const el = (id) => document.getElementById(id);
const mensaje = (texto, error = false) => {
  el("mensaje").textContent = texto;
  el("mensaje").className = "mensaje " + (error ? "error" : "exito");
};
const texto = (tag, content, cls) => {
  const node = document.createElement(tag);
  node.textContent = content;
  if (cls) node.className = cls;
  return node;
};

async function solicitar(ruta, opciones) {
  const respuesta = await fetch(ruta, opciones);
  const datos = await respuesta.json();
  if (!respuesta.ok) throw new Error(datos.error || "Se ha producido un error.");
  return datos;
}

function abrir(tipo) {
  tipoOrden = tipo;
  clienteActual = null;
  el("cliente-seleccionado").textContent = "Todavía no hay cliente seleccionado";
  el("titulo-form").textContent = tipo === "vehiculo" ? "Recepción de vehículo" : "Recepción de servicio";
  el("etiqueta-referencia").textContent = tipo === "vehiculo" ? "Matrícula" : "Referencia del módulo / fabricante";
  el("referencia").placeholder = tipo === "vehiculo" ? "Ej.: 1234-ABC" : "Ej.: Bosch EDC17C10";
  el("formulario").classList.remove("oculto");
  el("formulario").scrollIntoView({ behavior: "smooth" });
}
el("btn-vehiculo").addEventListener("click", () => abrir("vehiculo"));
el("btn-modulo").addEventListener("click", () => abrir("modulo"));
el("cerrar").addEventListener("click", () => el("formulario").classList.add("oculto"));

function seleccionar(c) {
  clienteActual = c;
  el("cliente-seleccionado").textContent = "Cliente seleccionado: " + c.nombre + " · " + c.tipo;
  el("resultados").replaceChildren();
  mensaje("Cliente listo para la orden.");
}

el("busqueda").addEventListener("input", async () => {
  const termino = el("busqueda").value.trim();
  if (!termino) { el("resultados").replaceChildren(); return; }
  try {
    const clientes = await solicitar("/api/buscar?q=" + encodeURIComponent(termino));
    el("resultados").replaceChildren();
    clientes.forEach(c => {
      const boton = texto("button", c.nombre + " · " + (c.telefono || c.nif || c.tipo), "resultado");
      boton.type = "button";
      boton.addEventListener("click", () => seleccionar(c));
      el("resultados").append(boton);
    });
  } catch (e) { mensaje(e.message, true); }
});

el("guardar-cliente").addEventListener("click", async () => {
  try {
    const c = await solicitar("/api/clientes", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        nombre: el("cliente-nombre").value, telefono: el("cliente-telefono").value,
        nif: el("cliente-nif").value, tipo: el("cliente-tipo").value
      })
    });
    seleccionar(c);
    el("cliente-nombre").value = "";
    el("cliente-telefono").value = "";
    el("cliente-nif").value = "";
  } catch (e) { mensaje(e.message, true); }
});

el("crear-orden").addEventListener("click", async () => {
  if (!clienteActual) { mensaje("Selecciona o crea primero un cliente.", true); return; }
  try {
    const orden = await solicitar("/api/ordenes", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        cliente_id: clienteActual.id, tipo: tipoOrden, referencia: el("referencia").value,
        descripcion: el("descripcion").value
      })
    });
    mensaje("¡Orden " + orden.numero + " creada correctamente!");
    el("descripcion").value = "";
    el("referencia").value = "";
    await actualizar();
  } catch (e) { mensaje(e.message, true); }
});

async function actualizar() {
  const datos = await solicitar("/api/resumen");
  el("total-clientes").textContent = datos.clientes;
  el("total-ordenes").textContent = datos.ordenes;
  const lista = el("ordenes");
  lista.replaceChildren();
  if (!datos.ordenes_recientes.length) {
    lista.append(texto("p", "Todavía no hay órdenes. ¡Prueba creando la primera!", "vacio"));
  }
  datos.ordenes_recientes.forEach(o => {
    const bloque = document.createElement("article");
    bloque.className = "orden";
    bloque.append(texto("strong", o.numero + " · " + o.cliente));
    bloque.append(texto("p", o.tipo + (o.referencia ? " · " + o.referencia : "") + " — " + o.descripcion));
    bloque.append(texto("div", o.fecha + " · " + o.estado, "detalle"));
    lista.append(bloque);
  });
}
el("reloj").textContent = new Date().toLocaleDateString("es-ES", {
  weekday: "long", day: "numeric", month: "long", year: "numeric"
});
actualizar().catch(console.error);
