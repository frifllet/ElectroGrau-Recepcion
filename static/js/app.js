"use strict";
let tipoOrden = null;
let clienteActual = null;
let vistaConsulta = "";
let filtroTipoCliente = "todos";
let numeroBusqueda = 0;
let clienteEnFicha = null;
let revisionObjetos = 0;
let objetosEnRecepcion = [];
let objetoActual = null;
let guardandoOrden = false;
let ultimoClienteConfirmado = null;
let ultimoTipoConfirmado = null;
let ordenActualId = null;
let origenOrden = null;
let guardandoCambiosOrden = false;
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
  for (const destino of ["inicio-panel", "formulario", "consultas", "estado", "agenda", "ficha-cliente", "orden-confirmada", "ficha-orden"]) {
    el(destino).classList.toggle("oculto", destino !== id);
  }
  window.scrollTo({top: 0, behavior: "smooth"});
}
function abrir(tipo, clientePreseleccionado = null) {
  tipoOrden = tipo;
  clienteActual = clientePreseleccionado;
  el("cliente-seleccionado").textContent = "Todavía no hay cliente seleccionado";
  el("cliente-seleccionado-panel").classList.add("oculto");
  el("busqueda-cliente-panel").classList.remove("oculto");
  el("datos-recepcion-panel").classList.add("oculto");
  el("alta-cliente-panel").classList.add("oculto");
  el("mostrar-alta-cliente").classList.remove("oculto");
  el("titulo-form").textContent = tipo === "vehiculo" ? "Recepción de vehículo" : "Recepción de servicio";
  el("etiqueta-referencia").textContent = tipo === "vehiculo" ? "Matrícula" : "Referencia del módulo / fabricante";
  el("referencia").placeholder = tipo === "vehiculo" ? "Ej.: 1234-ABC" : "Ej.: Bosch EDC17C10";
  actualizarCamposObjeto();
  el("busqueda").value = "";
  el("referencia").value = "";
  el("descripcion").value = "";
  el("resultados").replaceChildren();
  filtroTipoCliente = "todos";
  document.querySelectorAll(".filtro-cliente").forEach(b=>b.classList.toggle("activo",b.dataset.tipo==="todos"));
  el("objeto-nuevo-check").checked = false;
  el("objeto-nuevo-campos").classList.add("oculto");
  el("objeto-existente").replaceChildren(new Option("Sin elemento seleccionado", ""));
  objetosEnRecepcion=[];objetoActual=null;el("filtro-objetos").value="";
  pintarObjetos();
  for(const id of camposObjeto) el("obj-"+id).value = "";
  if(clienteActual) seleccionar(clienteActual);
  actualizarReferenciaRecepcion();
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
  el("objeto-nuevo-check").checked = false;
  el("objeto-nuevo-campos").classList.add("oculto");
  objetoActual=null;
  el("objeto-existente").value = "";
  el("cliente-seleccionado").textContent = "Cliente seleccionado: " + c.nombre + " · " + c.tipo;
  el("cliente-seleccionado-panel").classList.remove("oculto");
  el("busqueda-cliente-panel").classList.add("oculto");
  el("datos-recepcion-panel").classList.remove("oculto");
  el("alta-cliente-panel").classList.add("oculto");
  el("mostrar-alta-cliente").classList.add("oculto");
  el("resultados").replaceChildren();
  actualizarReferenciaRecepcion();
  mensaje("Cliente listo para la orden.");
  cargarObjetosRecepcion();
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

const camposObjeto=["identificador","marca","modelo","vin","kilometros","clase","referencia_oem","serie","observaciones"];
function tituloObjeto(o) {
  return [o.identificador || o.vin || o.serie, o.marca, o.modelo, o.referencia_oem]
    .filter(Boolean).join(" · ") || (o.tipo==="vehiculo"?"Vehículo":"Módulo")+" #"+o.id;
}
const normalObjeto = v => String(v ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]/g,"");
function pintarObjetos() {
  const contenedor=el("objetos-lista");
  contenedor.replaceChildren();
  const filtro=normalObjeto(el("filtro-objetos").value);
  const items=objetosEnRecepcion.filter(o=>normalObjeto(
    [o.identificador,o.marca,o.modelo,o.vin,o.referencia_oem,o.serie,o.clase].join(" ")
  ).includes(filtro));
  el("objetos-contador").textContent=objetosEnRecepcion.length+" registrado(s)";
  el("objeto-selector-panel").classList.toggle("oculto",Boolean(objetoActual));
  el("objeto-elegido-panel").classList.toggle("oculto",!objetoActual);
  if(objetoActual)el("objeto-elegido-nombre").textContent=tituloObjeto(objetoActual);
  if(!items.length){
    contenedor.append(texto("p",objetosEnRecepcion.length
      ? "No se encontraron elementos con ese filtro."
      : "Todavía no hay elementos de este tipo registrados.","vacio"));
  }
  items.forEach(o=>{
    const boton=document.createElement("button");
    boton.type="button";boton.className="objeto-fila";
    const info=document.createElement("span");info.className="objeto-fila-info";
    info.append(texto("strong",o.identificador||o.vin||o.serie||"Elemento #"+o.id));
    info.append(texto("small",[o.marca,o.modelo,o.clase,o.referencia_oem,o.serie].filter(Boolean).join(" · ")));
    boton.append(info,texto("span","Seleccionar →","objeto-fila-accion"));
    boton.addEventListener("click",()=>seleccionarObjeto(o));
    contenedor.append(boton);
  });
  el("objetos-ayuda").classList.toggle("oculto",Boolean(objetoActual));
}
async function cargarObjetosRecepcion() {
  const revision=++revisionObjetos;
  const clienteId=clienteActual?.id;
  objetoActual=null;
  objetosEnRecepcion=[];
  el("objeto-existente").replaceChildren(new Option("Sin elemento seleccionado",""));
  el("filtro-objetos").value="";
  pintarObjetos();
  if(!clienteId)return;
  try {
    const objetos=await solicitar("/api/clientes/"+clienteId+"/objetos");
    if(revision!==revisionObjetos || clienteActual?.id!==clienteId)return;
    objetosEnRecepcion=objetos.filter(o=>o.tipo===tipoOrden);
    const selector=el("objeto-existente");
    objetosEnRecepcion.forEach(o=>selector.add(new Option(tituloObjeto(o),String(o.id))));
    pintarObjetos();
    actualizarReferenciaRecepcion();
  } catch(e){mensaje(e.message,true);}
}
function seleccionarObjeto(o) {
  objetoActual=o;
  el("objeto-existente").value=String(o.id);
  el("objeto-nuevo-check").checked=false;
  el("objeto-nuevo-campos").classList.add("oculto");
  pintarObjetos();
  actualizarReferenciaRecepcion();
}
function borrarSeleccionObjeto() {
  objetoActual=null;
  el("objeto-existente").value="";
  pintarObjetos();
  actualizarReferenciaRecepcion();
}
el("objeto-cambiar").addEventListener("click",()=> {
  borrarSeleccionObjeto();
  el("filtro-objetos").focus();
});
el("filtro-objetos").addEventListener("input",pintarObjetos);
function actualizarReferenciaRecepcion() {
  const asociada=Boolean(objetoActual || el("objeto-nuevo-check").checked);
  el("referencia-manual-panel").classList.toggle("oculto", asociada);
  if(asociada)el("referencia").value="";
}
function actualizarCamposObjeto() {
  const veh=tipoOrden==="vehiculo";
  el("seccion-objeto-titulo").textContent=veh?"VEHÍCULO ASOCIADO":"MÓDULO ELECTRÓNICO ASOCIADO";
  el("etiqueta-objetos").textContent=veh?"Vehículo ya registrado":"Módulo electrónico ya registrado";
  el("filtro-objetos").placeholder=veh
    ?"Buscar por matrícula, marca, modelo o VIN..."
    :"Buscar fabricante, tipo, referencia OEM o número de serie...";
  el("ayuda-recepcion-objeto").textContent=veh
    ?"Selecciona un vehículo de este cliente o registra uno nuevo. Para una recepción rápida, deja el elemento sin seleccionar."
    :"Selecciona un módulo de este cliente o registra uno nuevo. Para una recepción rápida, deja el elemento sin seleccionar.";

  el("label-obj-identificador").textContent=veh?"Matrícula / identificación":"Referencia del módulo";
  el("obj-identificador").placeholder=veh?"Ej.: 1234 ABC":"Ej.: Bosch EDC17C10";
  for(const id of ["vin","km"])el("obj-"+id+"-zona").classList.toggle("oculto",!veh);
  for(const id of ["clase","oem","serie"])el("obj-"+id+"-zona").classList.toggle("oculto",veh);
}
el("objeto-nuevo-check").addEventListener("change",()=>{
  const nuevo=el("objeto-nuevo-check").checked;
  el("objeto-nuevo-campos").classList.toggle("oculto",!nuevo);
  if(nuevo)borrarSeleccionObjeto();
  actualizarReferenciaRecepcion();
});
el("mostrar-alta-cliente").addEventListener("click",()=>{
  el("alta-cliente-panel").classList.remove("oculto");
  el("mostrar-alta-cliente").classList.add("oculto");
  el("cliente-nombre").focus();
});
el("cancelar-alta-cliente").addEventListener("click",()=>{
  el("alta-cliente-panel").classList.add("oculto");
  if(!clienteActual)el("mostrar-alta-cliente").classList.remove("oculto");
});
el("cambiar-cliente").addEventListener("click",()=>{
  clienteActual=null;
  ++revisionObjetos;
  el("cliente-seleccionado-panel").classList.add("oculto");
  el("busqueda-cliente-panel").classList.remove("oculto");
  el("datos-recepcion-panel").classList.add("oculto");
  el("alta-cliente-panel").classList.add("oculto");
  el("mostrar-alta-cliente").classList.remove("oculto");
  el("busqueda").value="";
  el("resultados").replaceChildren();
  objetoActual=null;objetosEnRecepcion=[];
  el("objeto-existente").replaceChildren(new Option("Sin elemento seleccionado", ""));
  el("filtro-objetos").value="";pintarObjetos();
  actualizarReferenciaRecepcion();
  mensaje("");
  el("busqueda").focus();
});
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
  if (guardandoOrden) return;
  if (!clienteActual) { mensaje("Selecciona o crea primero un cliente.", true); return; }
  guardandoOrden=true;
  const boton=el("crear-orden");
  boton.disabled=true;
  boton.textContent="Guardando orden...";
  const clienteGuardado={...clienteActual};
  const tipoGuardado=tipoOrden;
  try {
    const orden = await solicitar("/api/ordenes", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        cliente_id: clienteGuardado.id, tipo: tipoGuardado, referencia: el("referencia").value,
        descripcion: el("descripcion").value,
        objeto_id: el("objeto-existente").value || null,
        objeto_nuevo: el("objeto-nuevo-check").checked
          ? Object.fromEntries(camposObjeto.map(k=>[k,el("obj-"+k).value])) : null
      })
    });
    // Confirmación separada: no se mantiene visible el formulario editable.
    ultimoClienteConfirmado=clienteGuardado;
    ultimoTipoConfirmado=tipoGuardado;
    ++revisionObjetos; // Cancela cargas antiguas de selección.
    el("confirmacion-numero").textContent=orden.numero;
    el("confirmacion-cliente").textContent="Cliente: "+(orden.cliente_nombre || orden.cliente || clienteGuardado.nombre);
    el("confirmacion-referencia").textContent=orden.tipo+(orden.referencia?" · "+orden.referencia:"");
    mostrar("orden-confirmada");
    // Actualiza contadores de forma independiente, sin revertir la confirmación
    // de una orden que ya haya quedado guardada.
    actualizar().catch(console.error);
  } catch(e) {
    mensaje(e.message,true);
  } finally {
    guardandoOrden=false;
    boton.disabled=false;
    boton.textContent="Guardar orden de prueba en SQLite";
  }
});
el("confirmacion-inicio").addEventListener("click",()=>{
  ultimoClienteConfirmado=null;
  ultimoTipoConfirmado=null;
  clienteActual=null;
  mostrar("inicio-panel");
});
el("confirmacion-otra").addEventListener("click",()=>{
  const cliente=ultimoClienteConfirmado;
  const tipo=ultimoTipoConfirmado;
  ultimoClienteConfirmado=null;
  ultimoTipoConfirmado=null;
  abrir(tipo || "vehiculo", cliente);
});
el("confirmacion-ficha").addEventListener("click",()=>{
  if(ultimoClienteConfirmado)abrirFicha(ultimoClienteConfirmado.id);
});

function tarjetaOrden(o) {
  const bloque = document.createElement("article");
  bloque.className = "orden";
  const boton = texto("button", o.numero + " · " + (o.cliente_nombre || o.cliente || "Cliente") + "  ↗", "orden-abrir");
  boton.type = "button";
  boton.setAttribute("aria-label", "Abrir orden " + o.numero);
  boton.addEventListener("click", () => abrirOrden(o.id));
  bloque.append(boton);
  bloque.append(texto("p", o.tipo + (o.referencia ? " · " + o.referencia : "") + " — " + o.descripcion));
  const linea = document.createElement("div");
  linea.className = "orden-detalle-estado";
  linea.append(texto("span", o.fecha, "detalle"));
  const estado=texto("span",o.estado,"estado-orden estado-"+(o.estado||"Recibido").toLowerCase().replace(/ /g,"-"));
  linea.append(estado);
  bloque.append(linea);
  return bloque;
}
async function actualizar() {
  const datos = await solicitar("/api/resumen");
  el("trabajos-curso").textContent = datos.ordenes_en_curso;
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
    v === "curso" ? "Órdenes recibidas o en proceso. Pulsa cualquier trabajo para abrirlo y actualizarlo." :
    v === "historial" ? "Historial completo, incluidos trabajos finalizados y archivados. Pulsa para consultar o corregir una orden." :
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
    const filtrados = datos.filter(obj =>
      (vistaConsulta !== "curso" || ["Recibido", "En proceso"].includes(obj.estado)) &&
      Object.values(obj).some(valor => normal(valor).includes(q)));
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
        const enlace=texto("button",obj.nombre+"  ↗","cliente-abrir");
        enlace.type="button";
        enlace.addEventListener("click",()=>abrirFicha(obj.id));
        card.append(enlace);
        card.append(texto("p", obj.tipo + (obj.telefono ? " · " + obj.telefono : "") + (obj.nif ? " · " + obj.nif : "")));
        lista.append(card);
      }
    });
  } catch (e) {
    lista.append(texto("p", "No se pudieron cargar los datos: " + e.message, "mensaje error"));
  }
}


function marcarOrigenOrden() {
  for(const id of ["ficha-cliente","consultas","estado","orden-confirmada"]){
    if(!el(id).classList.contains("oculto")) return id;
  }
  return "consultas";
}
function mostrarDetalleOrden(datos) {
  const o=datos.orden;
  ordenActualId=o.id;
  el("orden-titulo").textContent="Orden "+o.numero;
  el("orden-cliente").textContent="Cliente: "+(o.cliente_nombre || o.cliente || "Cliente");
  el("orden-fecha").textContent=o.fecha;
  el("orden-tipo").textContent=o.tipo;
  el("orden-estado-actual").textContent=o.estado;
  el("orden-referencia").value=o.referencia||"";
  el("orden-estado").value=o.estado;
  el("orden-descripcion").value=o.descripcion||"";
  const lista=el("orden-trazabilidad-lista");
  lista.replaceChildren();
  if(!datos.historial.length){
    lista.append(texto("p","Orden anterior a la V0.9: no se registraban los cambios de estado. Desde ahora sí quedarán guardados.","vacio"));
  }
  datos.historial.forEach(evento=>{
    const bloque=document.createElement("article");
    bloque.className="evento-orden";
    bloque.append(texto("strong",evento.accion));
    bloque.append(texto("span",evento.fecha,"detalle"));
    bloque.append(texto("p",evento.detalle));
    lista.append(bloque);
  });
}
async function abrirOrden(id) {
  origenOrden=marcarOrigenOrden();
  try{
    const datos=await solicitar("/api/ordenes/"+encodeURIComponent(id));
    mostrarDetalleOrden(datos);
    el("orden-mensaje").textContent="";
    mostrar("ficha-orden");
  }catch(e){alert("No se pudo abrir la orden: "+e.message);}
}
async function recargarOrden() {
  if(!ordenActualId)return;
  try {
    const datos=await solicitar("/api/ordenes/"+ordenActualId);
    mostrarDetalleOrden(datos);
  }catch(e){el("orden-mensaje").textContent=e.message;el("orden-mensaje").className="mensaje error";}
}
el("orden-descartar").addEventListener("click",()=>{
  recargarOrden();
  el("orden-mensaje").textContent="Cambios sin guardar descartados.";
  el("orden-mensaje").className="mensaje";
});
el("orden-volver").addEventListener("click",async()=>{
  const origen=origenOrden;
  if(origen==="ficha-cliente" && clienteEnFicha){
    await abrirFicha(clienteEnFicha.id);
  } else if(origen==="estado"){
    mostrar("estado");
    await actualizar();
  } else if(origen==="orden-confirmada"){
    mostrar("orden-confirmada");
  } else {
    mostrar("consultas");
    await cargarConsulta();
  }
});
el("orden-editor").addEventListener("submit",async(ev)=>{
  ev.preventDefault();
  if(guardandoCambiosOrden || !ordenActualId)return;
  guardandoCambiosOrden=true;
  const boton=el("orden-guardar");
  boton.disabled=true;boton.textContent="Guardando cambios...";
  try{
    const datos=await solicitar("/api/ordenes/"+ordenActualId,{
      method:"PUT",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({
        referencia:el("orden-referencia").value,
        descripcion:el("orden-descripcion").value,
        estado:el("orden-estado").value
      })
    });
    const nuevo=await solicitar("/api/ordenes/"+ordenActualId);
    mostrarDetalleOrden(nuevo);
    el("orden-mensaje").className="mensaje exito";
    el("orden-mensaje").textContent=datos.cambios
      ? "Cambios guardados. Se ha actualizado el historial de la orden."
      : "La orden ya estaba actualizada; no había cambios.";
    actualizar().catch(console.error);
  }catch(e){
    el("orden-mensaje").className="mensaje error";
    el("orden-mensaje").textContent=e.message;
  }finally{
    guardandoCambiosOrden=false;
    boton.disabled=false;
    boton.textContent="Guardar cambios";
  }
});
const camposFicha = ["nombre","tipo","nif","telefono","email","contacto","domicilio","cp","localidad","provincia"];
function lineaFicha(contenedor,etiqueta,valor,tipo=null) {
  const fila=document.createElement("div");fila.className="fila-ficha";
  fila.append(texto("span",etiqueta,"etiqueta-dato"));
  if(tipo && valor) {
    const enlace=document.createElement("a");
    enlace.textContent=valor;enlace.href=tipo==="tel"?"tel:"+valor.replace(/[^+\\d]/g,""):"mailto:"+valor;
    fila.append(enlace);
  } else fila.append(texto("strong",valor || "—"));
  contenedor.append(fila);
}
async function abrirFicha(id) {
  const bloque=el("ficha-contactos");
  bloque.replaceChildren();
  el("ficha-editor").classList.add("oculto");
  el("ficha-mensaje").textContent="";
  try {
    const datos=await solicitar("/api/clientes/"+encodeURIComponent(id));
    clienteEnFicha=datos.cliente;
    const c=clienteEnFicha;
    el("ficha-nombre").textContent=c.nombre;
    el("ficha-tipo").textContent=c.tipo.toUpperCase()+" · Referencia interna #"+c.id;
    lineaFicha(bloque,"NIF",c.nif);
    lineaFicha(bloque,"Teléfono",c.telefono,"tel");
    lineaFicha(bloque,"Email",c.email,"email");
    lineaFicha(bloque,"Contacto",c.contacto);
    lineaFicha(bloque,"Domicilio",c.domicilio);
    lineaFicha(bloque,"CP / localidad",[c.cp,c.localidad].filter(Boolean).join(" "));
    lineaFicha(bloque,"Provincia",c.provincia);

    const elementos=await solicitar("/api/clientes/"+c.id+"/objetos");
    const listaElementos=el("ficha-elementos-lista");
    listaElementos.replaceChildren();
    el("objeto-historial").classList.add("oculto");
    el("objeto-historial").replaceChildren();
    el("ficha-elementos-cantidad").textContent=elementos.length+" elemento(s)";
    if(!elementos.length)listaElementos.append(texto("p","Aún no hay vehículos ni módulos vinculados. Registra uno al crear una recepción.","vacio"));
    elementos.forEach(o=>{
      const bloque=document.createElement("article");
      bloque.className="elemento-tarjeta";
      bloque.append(texto("span",o.tipo==="vehiculo"?"VEHÍCULO":"MÓDULO","etiqueta-objeto"));
      bloque.append(texto("strong",tituloObjeto(o)));
      const boton=texto("button","Ver trabajos de este elemento →","boton-objeto");
      boton.type="button";boton.addEventListener("click",()=>abrirHistorialObjeto(o.id));
      bloque.append(boton);listaElementos.append(bloque);
    });
    const lista=el("ficha-ordenes");lista.replaceChildren();
    el("ficha-cantidad").textContent=datos.total_ordenes+" orden(es)";
    if(!datos.ordenes.length)lista.append(texto("p","Sin órdenes asociadas todavía.","vacio"));
    datos.ordenes.forEach(o=>lista.append(tarjetaOrden(o)));
    mostrar("ficha-cliente");
  } catch(e) {alert("No se pudo abrir la ficha: "+e.message);}
}

async function abrirHistorialObjeto(id){
  const bloque=el("objeto-historial");bloque.replaceChildren();
  try{
    const datos=await solicitar("/api/objetos/"+id);
    bloque.append(texto("h3","Ficha técnica · "+tituloObjeto(datos.objeto)));
    const o=datos.objeto;
    const campos=[["Marca",o.marca],["Modelo",o.modelo],["Matrícula / referencia",o.identificador],
      ["VIN",o.vin],["Kilómetros",o.kilometros],["Tipo de módulo",o.clase],
      ["Referencia OEM",o.referencia_oem],["N.º de serie",o.serie],["Observaciones",o.observaciones]];
    const ficha=document.createElement("div");ficha.className="ficha-contactos";
    campos.filter(x=>x[1]).forEach(([etiqueta,valor])=>lineaFicha(ficha,etiqueta,valor));
    bloque.append(ficha);
    bloque.append(texto("h3","Intervenciones de este elemento"));
    if(!datos.ordenes.length)bloque.append(texto("p","Este elemento aún no tiene órdenes vinculadas.","vacio"));
    datos.ordenes.forEach(o=>bloque.append(tarjetaOrden(o)));
    bloque.classList.remove("oculto");
    bloque.scrollIntoView({behavior:"smooth",block:"nearest"});
  }catch(e){bloque.append(texto("p",e.message,"mensaje error"));bloque.classList.remove("oculto");}
}
el("volver-clientes").addEventListener("click",()=>vista("clientes"));
el("ficha-nueva-vehiculo").addEventListener("click",()=>abrir("vehiculo",clienteEnFicha));
el("ficha-nueva-servicio").addEventListener("click",()=>abrir("modulo",clienteEnFicha));
el("ficha-editar").addEventListener("click",()=>{
  if(!clienteEnFicha)return;
  for(const campo of camposFicha)el("editar-"+campo).value=clienteEnFicha[campo]||"";
  el("ficha-editor").classList.remove("oculto");
  el("ficha-editor").scrollIntoView({behavior:"smooth",block:"nearest"});
});
el("ficha-cancelar").addEventListener("click",()=>el("ficha-editor").classList.add("oculto"));
el("ficha-editor").addEventListener("submit",async(ev)=>{
  ev.preventDefault();
  if(!clienteEnFicha)return;
  const datos={};
  for(const campo of camposFicha)datos[campo]=el("editar-"+campo).value;
  try {
    await solicitar("/api/clientes/"+clienteEnFicha.id,{
      method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify(datos)
    });
    const id=clienteEnFicha.id;
    await abrirFicha(id);
    el("ficha-mensaje").textContent="Ficha de prueba actualizada correctamente.";
    el("ficha-mensaje").className="mensaje exito";
  } catch(e){
    el("ficha-mensaje").textContent=e.message;
    el("ficha-mensaje").className="mensaje error";
  }
});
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
