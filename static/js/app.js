"use strict";
let tipoOrden = null;
let clienteActual = null;
let vistaConsulta = "";
let filtroTipoCliente = "todos";
let numeroBusqueda = 0;
const el = (id) => document.getElementById(id);
const mensaje = (valor, error = false) => {
  el("mensaje").textContent = valor;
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

function mostrar(id) {
  for (const destino of ["inicio-panel", "formulario", "consultas", "estado", "agenda"]) {
    el(destino).classList.toggle("oculto", destino !== id);
  }
  window.scrollTo({top: 0, behavior: "smooth"});
}
function abrir(tipo) {
  tipoOrden = tipo;
  clienteActual = null;
  el("cliente-seleccionado").textContent = "Todavía no hay cliente seleccionado";
  el("titulo-form").textContent = tipo === "vehiculo" ? "Recepción de vehículo" : "Recepción de servicio";
  el("etiqueta-referencia").textContent = tipo === "vehiculo" ? "Matrícula" : "Referencia del módulo / fabricante";
  el("referencia").placeholder = tipo === "vehiculo" ? "Ej.: 1234-ABC" : "Ej.: Bosch EDC17C10";
  el("busqueda").value = "";
  el("resultados").replaceChildren();
  filtroTipoCliente = "todos";
  document.querySelectorAll(".filtro-cliente").forEach(b=>b.classList.toggle("activo",b.dataset.tipo==="todos"));
  mensaje("");
  mostrar("formulario");
}
el("btn-vehiculo").addEventListener("click", () => abrir("vehiculo"));
el("btn-modulo").addEventListener("click", () => abrir("modulo"));
el("cerrar").addEventListener("click", () => mostrar("inicio-panel"));
el("cerrar-consultas").addEventListener("click", () => mostrar("inicio-panel"));
document.querySelectorAll(".volver").forEach(b => b.addEventListener("click", () => mostrar("inicio-panel")));
el("btn-estado").addEventListener("click", async () => {mostrar("estado"); await actualizar();});
el("btn-clientes").addEventListener("click", () => vista("clientes"));
el("abrir-agenda").addEventListener("click", () => {mostrar("agenda"); cargarAgenda();});

function seleccionar(c) {
  clienteActual = c;
  el("cliente-seleccionado").textContent = "Cliente seleccionado: " + c.nombre + " · " + c.tipo;
  el("resultados").replaceChildren();
  mensaje("Cliente listo para la orden.");
}
async function buscarClientes() {
  const termino = el("busqueda").value.trim();
  const secuencia = ++numeroBusqueda;
  if (!termino) { el("resultados").replaceChildren(); return; }
  try {
    const clientes = await solicitar("/api/buscar?q=" + encodeURIComponent(termino));
    if (secuencia !== numeroBusqueda) return;
    el("resultados").replaceChildren();
    const filtrados = clientes.filter(c => filtroTipoCliente==="todos" || c.tipo===filtroTipoCliente);
    if(!filtrados.length) el("resultados").append(texto("p","No hay coincidencias. Puedes crear un cliente nuevo.","vacio"));
    filtrados.forEach(c => {
      const boton = texto("button", c.nombre + " · " + c.tipo + (c.telefono ? " · " + c.telefono : ""), "resultado");
      boton.type = "button";
      boton.addEventListener("click", () => seleccionar(c));
      el("resultados").append(boton);
    });
  } catch (e) { mensaje(e.message, true); }
}
el("busqueda").addEventListener("input", buscarClientes);
document.querySelectorAll(".filtro-cliente").forEach(b => b.addEventListener("click", () => {
  filtroTipoCliente = b.dataset.tipo;
  document.querySelectorAll(".filtro-cliente").forEach(x=>x.classList.toggle("activo",x===b));
  buscarClientes();
}));
el("guardar-cliente").addEventListener("click", async () => {
  try {
    const c = await solicitar("/api/clientes", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        nombre: el("cliente-nombre").value, telefono: el("cliente-telefono").value,
        nif: el("cliente-nif").value, tipo: el("cliente-tipo").value,
        email: el("cliente-email").value, contacto: el("cliente-contacto").value,
        domicilio: el("cliente-domicilio").value, cp: el("cliente-cp").value,
        localidad: el("cliente-localidad").value, provincia: el("cliente-provincia").value
      })
    });
    seleccionar(c);
    el("cliente-nombre").value = "";
    el("cliente-telefono").value = "";
    for(const id of ["cliente-nif","cliente-email","cliente-contacto","cliente-domicilio","cliente-cp","cliente-localidad","cliente-provincia"]) el(id).value = "";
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
    mensaje("¡Orden " + orden.numero + " guardada en SQLite! Se conservará al reiniciar.");
    el("descripcion").value = "";
    el("referencia").value = "";
    await actualizar();
  } catch (e) { mensaje(e.message, true); }
});

function tarjetaOrden(o) {
  const bloque = document.createElement("article");
  bloque.className = "orden";
  bloque.append(texto("strong", o.numero + " · " + o.cliente));
  bloque.append(texto("p", o.tipo + (o.referencia ? " · " + o.referencia : "") + " — " + o.descripcion));
  bloque.append(texto("div", o.fecha + " · " + o.estado, "detalle"));
  return bloque;
}
async function actualizar() {
  const datos = await solicitar("/api/resumen");
  el("trabajos-curso").textContent = datos.ordenes;
  const lista = el("ordenes");
  lista.replaceChildren();
  if (!datos.ordenes_recientes.length) {
    lista.append(texto("p", "Todavía no hay órdenes registradas.", "vacio"));
  }
  datos.ordenes_recientes.forEach(o => lista.append(tarjetaOrden(o)));
}

function vista(v) {
  vistaConsulta = v;
  el("filtro-consultas").value = "";
  const titulos = {
    clientes: "Clientes", historial: "Historial de trabajos",
    curso: "Trabajos en curso", entrega: "Pendientes de entrega",
    facturar: "Pendientes de facturar", cobrar: "Pendientes de cobro"
  };
  el("titulo-consultas").textContent = titulos[v];
  el("info-consultas").textContent = v === "clientes" ? "Clientes ficticios guardados en la base de datos local." :
    ["historial", "curso"].includes(v) ? "Consulta y busca las órdenes ficticias conservadas en SQLite." :
    "Este apartado se activará cuando incorporemos estados, facturación y cobros.";
  el("filtro-consultas").classList.toggle("oculto", !["clientes", "historial", "curso"].includes(v));
  document.querySelector('label[for="filtro-consultas"]').classList.toggle("oculto", !["clientes", "historial", "curso"].includes(v));
  mostrar("consultas");
  cargarConsulta();
}
document.querySelectorAll("[data-vista]").forEach(b => b.addEventListener("click", () => vista(b.dataset.vista)));
el("filtro-consultas").addEventListener("input", cargarConsulta);
async function cargarConsulta() {
  const lista = el("lista-consultas");
  lista.replaceChildren();
  if (["entrega", "facturar", "cobrar"].includes(vistaConsulta)) {
    const aviso = texto("div", "Todavía no hay seguimiento de entrega, facturación o cobros en esta versión. Los guiones del panel indican que estos datos aún no se calculan.", "aviso-funcion");
    lista.append(aviso);
    return;
  }
  try {
    const url = vistaConsulta === "clientes" ? "/api/clientes" : "/api/ordenes";
    const datos = await solicitar(url);
    const normal = (v) => String(v ?? "").normalize("NFD").replace(/[\\u0300-\\u036f]/g,"").toLowerCase().replace(/\\s+/g,"");
    const q = normal(el("filtro-consultas").value.trim());
    const filtrados = datos.filter(obj => Object.values(obj).some(valor => normal(valor).includes(q)));
    if (!filtrados.length) {
      lista.append(texto("p", "No hay resultados para esta búsqueda.", "vacio"));
      return;
    }
    filtrados.slice().reverse().forEach(obj => {
      if (vistaConsulta !== "clientes") {
        lista.append(tarjetaOrden(obj));
      } else {
        const card = document.createElement("article");
        card.className = "orden";
        card.append(texto("strong", obj.nombre));
        card.append(texto("p", obj.tipo + (obj.telefono ? " · " + obj.telefono : "") + (obj.nif ? " · " + obj.nif : "")));
        lista.append(card);
      }
    });
  } catch (e) {
    lista.append(texto("p", "No se pudieron cargar los datos: " + e.message, "mensaje error"));
  }
}
function fechaActual() {
  const ahora = new Date();
  el("reloj").textContent = ahora.toLocaleDateString("es-ES", {
    weekday: "long", day: "numeric", month: "short", year: "numeric"
  });
  el("hora-actual").textContent = ahora.toLocaleTimeString("es-ES", {hour: "2-digit", minute: "2-digit"});
}
fechaActual();
setInterval(fechaActual, 30000);
const formatoFecha = (d) => [d.getFullYear(), String(d.getMonth()+1).padStart(2, "0"), String(d.getDate()).padStart(2, "0")].join("-");
el("agenda-fecha").value = formatoFecha(new Date());
el("agenda-fecha").addEventListener("change", cargarAgenda);
async function cargarAgenda() {
  const fecha = el("agenda-fecha").value;
  if (!fecha) return;
  const lista = el("agenda-lista");
  lista.replaceChildren();
  el("agenda-dia-titulo").textContent = "Citas previstas · " + new Date(fecha+"T12:00:00").toLocaleDateString("es-ES",{weekday:"long",day:"numeric",month:"long"});
  try {
    const citas = await solicitar("/api/agenda?fecha="+encodeURIComponent(fecha));
    if (!citas.length) lista.append(texto("p","No hay citas previstas para este día.","vacio"));
    citas.forEach(c => {
      const bloque=document.createElement("article");
      bloque.className="orden";
      bloque.append(texto("strong",c.hora+" · "+c.nombre));
      bloque.append(texto("p",c.concepto));
      lista.append(bloque);
    });
  } catch(e) {lista.append(texto("p",e.message,"mensaje error"));}
}
el("guardar-cita").addEventListener("click", async () => {
  const m=el("agenda-mensaje");
  try {
    const cita=await solicitar("/api/agenda",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({fecha:el("agenda-fecha").value,hora:el("agenda-hora").value,
        nombre:el("agenda-nombre").value,concepto:el("agenda-concepto").value})});
    m.textContent="Cita ficticia añadida para las "+cita.hora+".";
    m.style.color="#c9fc93";
    el("agenda-nombre").value="";
    el("agenda-concepto").value="";
    await cargarAgenda();
  } catch(e) {m.textContent=e.message;m.style.color="#ff9797";}
});
actualizar().catch(console.error);
