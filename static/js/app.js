"use strict";
let tipoOrden = null;
let citaRecepcion = null;
let secuenciaRecepcion = 0;
let clienteActual = null;
let vistaConsulta = "";
let filtroTipoCliente = "todos";
let altaDesdeClientes = false;
let clienteEnFicha = null;
let revisionObjetos = 0;
let objetosEnRecepcion = [];
let objetoActual = null;
let guardandoOrden = false;
let ultimoClienteConfirmado = null;
let ultimoTipoConfirmado = null;
let ordenActualId = null;
let adjuntosOrden = [];
let colaAdjuntos = [];
let ordenDelSelector = null;
let vistaPreviaAdjunto = null;
let guardandoAdjunto = null;
let origenOrden = null;
let guardandoCambiosOrden = false;
let ordenParaFirma = null;
let firmaDibujada = false;
let cronoDesde = null;
let cronoAcumulado = 0;
let cronoIntervalo = null;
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

// Amplía la zona de apertura de fecha y hora sin cancelar la interacción nativa.
document.addEventListener("click", e => {
  const campo = e.target;
  if (!e.isTrusted || !campo.matches?.("input:is([type=date],[type=time],[type=datetime-local],[type=month],[type=week])")
      || campo.disabled || campo.readOnly || typeof campo.showPicker !== "function") return;
  try {
    campo.showPicker();
  } catch {
    // El navegador conserva su acción nativa cuando no admite la apertura programática.
  }
});
let sesionBloqueada = false;
let actividadLocal = Date.now();
let actividadEnviada = actividadLocal;
const plazoSesion = Number(document.body.dataset.inactividad) * 1000;
const csrfSesion = document.querySelector('meta[name="csrf-token"]')?.content;
function bloquearSesion() {
  if (sesionBloqueada) return;
  sesionBloqueada = true;
  window.EG?.omitirSalida();
  document.body.style.visibility = "hidden";
  location.replace("/acceso");
}
async function peticionSegura(ruta, opciones = {}) {
  const headers = new Headers(opciones.headers);
  if (!["GET", "HEAD"].includes(opciones.method || "GET") && csrfSesion) headers.set("X-CSRF-Token",csrfSesion);
  const respuesta = await fetch(ruta,{...opciones,headers});
  if (respuesta.status === 401) bloquearSesion();
  return respuesta;
}
if (plazoSesion > 0) {
  const comprobarInactividad = () => {
    if (Date.now() - actividadLocal >= plazoSesion) bloquearSesion();
  };
  const registrarActividad = e => {
    if (!e.isTrusted || sesionBloqueada) return;
    comprobarInactividad();
    if (sesionBloqueada) return;
    actividadLocal = Date.now();
    if (actividadLocal - actividadEnviada >= Math.min(15000, plazoSesion / 4)) {
      actividadEnviada = actividadLocal;
      peticionSegura("/sesion/actividad",{method:"POST"}).catch(() => { actividadEnviada = 0; });
    }
  };
  document.addEventListener("pointerdown",registrarActividad,{passive:true});
  document.addEventListener("keydown",registrarActividad);
  setInterval(comprobarInactividad,5000);
  document.addEventListener("visibilitychange",comprobarInactividad);
  window.addEventListener("pageshow", evento => {
    comprobarInactividad();
    if (evento.persisted && !sesionBloqueada) peticionSegura("/sesion/actividad",{method:"POST"}).catch(() => {});
  });
}
async function solicitar(ruta, opciones) {
  let respuesta;
  try { respuesta = await peticionSegura(ruta, opciones); }
  catch (error) {
    if (error instanceof TypeError) throw new Error("No hay conexión con ElectroGrau. Revisa la conexión antes de volver a guardar.");
    throw error;
  }
  const datos = await respuesta.json();
  if (!respuesta.ok) {
    const error = new Error(datos.error || "Se ha producido un error.");
    error.codigo = datos.codigo;
    error.campo = datos.campo;
    throw error;
  }
  return datos;
}

let pantallaActual = "inicio-panel";
function mostrar(id) {
  if (!window.EG?.salidaAprobada()) {
    if (id !== "ficha-orden" && !el("ficha-orden").classList.contains("oculto") && !permitirAbandonarOrden()) return;
    if (id !== "agenda" && !el("agenda").classList.contains("oculto") && !permitirAbandonarCita()) return;
  }
  for (const destino of ["inicio-panel", "recepcion-menu", "formulario", "consultas", "estado", "agenda", "ficha-cliente", "orden-confirmada", "ficha-orden","recepcion-firma","laboratorio-panel"]) {
    el(destino)?.classList.toggle("oculto", destino !== id);
  }
  pantallaActual = id;
  const navegacion = el("navegacion-pantalla");
  if(navegacion) navegacion.hidden = id === "inicio-panel";
  window.scrollTo({top: 0, behavior: "smooth"});
}
function abrir(tipo, clientePreseleccionado = null, cita = null) {
  window.EG?.limpiar(el("datos-recepcion-panel"));
  window.EG?.limpiar(el("alta-cliente-panel"));
  altaDesdeClientes = false;
  citaRecepcion = cita;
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
  selectorRecepcion.fijar();
  el("referencia").value = "";
  el("descripcion").value = cita?.concepto || "";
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
  if(cita && !clientePreseleccionado){
    selectorRecepcion.fijar(null,cita.nombre);
    selectorRecepcion.buscar();
  }
}
el("btn-vehiculo").addEventListener("click", () => abrir("vehiculo"));
el("btn-modulo").addEventListener("click", () => abrir("modulo"));
el("recepcion-menu-vehiculo")?.addEventListener("click", () => abrir("vehiculo"));
el("recepcion-menu-servicio")?.addEventListener("click", () => abrir("modulo"));
el("cerrar").addEventListener("click", () => {
  if(guardandoOrden)return;
  if(altaDesdeClientes){
    altaDesdeClientes=false;
    vista("clientes");
    return;
  }
  const desdeAgenda=Boolean(citaRecepcion);
  citaRecepcion=null;
  ++revisionObjetos;
  mostrar(desdeAgenda ? "agenda" : "inicio-panel");
  if(desdeAgenda)cargarAgenda(true);
});
el("cerrar-consultas").addEventListener("click", () => mostrar("inicio-panel"));
document.querySelectorAll(".volver").forEach(b => b.addEventListener("click", () => mostrar("inicio-panel")));
el("btn-estado").addEventListener("click", async () => {mostrar("estado"); await actualizar();});
el("btn-clientes").addEventListener("click", () => vista("clientes"));
el("abrir-agenda").addEventListener("click", abrirAgendaPrincipal);

function abrirAgendaPrincipal(){
  if (!el("agenda").classList.contains("oculto")) {
    sincronizarAgenda();
    return;
  }
  mostrar("agenda");
  el("agenda-fecha").value = formatoFecha(new Date());
  cambiarVistaAgenda("dia");
  mostrarEditorCita();
  cargarAgenda(true);
}
function abrirLaboratorio(){
  mostrar("laboratorio-panel");
  el("laboratorio-buscar").focus({preventScroll:true});
}
el("btn-agenda").addEventListener("click",abrirAgendaPrincipal);
el("btn-laboratorio").addEventListener("click",abrirLaboratorio);
el("logo-laboratorio").addEventListener("click",abrirLaboratorio);
document.addEventListener("DOMContentLoaded",()=>{
  const proteger = accion => window.EG ? window.EG.proteger(accion) : accion();
  el("navegacion-inicio")?.addEventListener("click", e => {
    if(e.ctrlKey || e.metaKey || e.shiftKey || e.altKey)return;
    e.preventDefault();
    proteger(() => mostrar("inicio-panel"));
  });
  el("navegacion-atras")?.addEventListener("click", () => proteger(() => {
    const retorno = {
      formulario:"cerrar", "ficha-cliente":"volver-clientes", "ficha-orden":"orden-volver",
      "recepcion-firma":"rf-salir",
      consultas:vistaConsulta==="clientes" ? "cerrar-consultas" : "volver-estado-trabajos",
      "orden-confirmada":el("confirmacion-agenda").classList.contains("oculto") ? "confirmacion-inicio" : "confirmacion-agenda"
    }[pantallaActual];
    if(retorno) el(retorno).click();
    else mostrar("inicio-panel");
  }));
  if(el("navegacion-pantalla")) document.body.classList.add("navegacion-unificada");
  const acciones={
    inicio:()=>mostrar("inicio-panel"), agenda:abrirAgendaPrincipal,
    recepcion:()=>mostrar("recepcion-menu"), gestion:()=>el("btn-estado").click(),
    clientes:()=>el("btn-clientes").click(), laboratorio:()=>el("btn-laboratorio").click()
  };
  const vista=document.body.dataset.vistaGlobal;
  if(vista && vista!=="inicio")acciones[vista]?.();
});
let ultimaBusquedaLaboratorio=0;
el("laboratorio-buscar").addEventListener("input",async()=>{
  const secuencia=++ultimaBusquedaLaboratorio;
  const query=el("laboratorio-buscar").value.trim();
  const lista=el("laboratorio-resultados"),info=el("laboratorio-info");
  lista.replaceChildren();
  if(query.length<2){
    info.textContent="Escribe al menos dos caracteres para consultar los trabajos guardados.";
    return;
  }
  info.textContent="Buscando intervenciones anteriores…";
  try{
    const items=await solicitar("/api/intervenciones/buscar?q="+encodeURIComponent(query));
    if(secuencia!==ultimaBusquedaLaboratorio)return;
    info.textContent=items.length+" intervención(es) encontradas en las órdenes de demostración.";
    if(!items.length)lista.append(texto("p","No hay coincidencias registradas.","vacio"));
    items.forEach(item=>{
      const caja=document.createElement("article");
      caja.className="evento-orden";
      const boton=texto("button",item.numero+" · "+item.concepto,"orden-abrir");
      boton.type="button";
      boton.addEventListener("click",()=>abrirOrden(item.orden_id));
      caja.append(boton,texto("span",(item.referencia||"Sin referencia")+" · "+item.fecha+" · "+minutosLegibles(item.minutos),"detalle"));
      if(item.detalle)caja.append(texto("p",item.detalle));
      lista.append(caja);
    });
  }catch(err){
    if(secuencia!==ultimaBusquedaLaboratorio)return;
    info.textContent="No se pudo consultar la biblioteca.";
    lista.append(texto("p",err.message,"mensaje error"));
  }
});


function seleccionar(c) {
  clienteActual = c;
  el("objeto-nuevo-check").checked = false;
  el("objeto-nuevo-campos").classList.add("oculto");
  objetoActual=null;
  el("objeto-existente").value = "";
  el("cliente-seleccionado").textContent = "Cliente registrado: " + c.nombre + " · CL-" + c.id;
  el("recepcion-historial-cliente").href = "/?cliente=" + c.id;
  el("cliente-seleccionado-panel").classList.remove("oculto");
  el("busqueda-cliente-panel").classList.add("oculto");
  el("datos-recepcion-panel").classList.remove("oculto");
  el("alta-cliente-panel").classList.add("oculto");
  el("mostrar-alta-cliente").classList.add("oculto");
  selectorRecepcion.cerrar();
  actualizarReferenciaRecepcion();
  mensaje("Cliente listo para la orden.");
  cargarObjetosRecepcion();
}
const selectorRecepcion = new SelectorCliente(el("busqueda"), {
  seleccionar,
  nuevo: abrirAltaCliente,
  tipo: () => filtroTipoCliente === "todos" ? "" : filtroTipoCliente
});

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
    if(citaRecepcion && (!citaRecepcion.cliente_id || citaRecepcion.cliente_id===clienteId)){
      const cita=citaRecepcion;
      const pista=normalObjeto(cita.vehiculo);
      const coincidencias=pista && !cita.objeto_id ? objetosEnRecepcion.filter(o=>
        [o.identificador,o.vin,o.serie].some(valor=>normalObjeto(valor)===pista)) : [];
      const encontrado=objetosEnRecepcion.find(o=>o.id===cita.objeto_id) ||
        (coincidencias.length===1 ? coincidencias[0] : null);
      if(encontrado && !objetoActual && !el("objeto-nuevo-check").checked)seleccionarObjeto(encontrado);
      else if(!cita.objeto_id && !objetoActual && !el("referencia").value)el("referencia").value=cita.vehiculo.slice(0,70);
    }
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
function abrirAltaCliente(nombre = "") {
  el("alta-cliente-panel").classList.remove("oculto");
  el("mostrar-alta-cliente").classList.add("oculto");
  if(nombre)el("cliente-nombre").value=nombre;
  el("cliente-nombre").focus();
}
el("mostrar-alta-cliente").addEventListener("click",()=>abrirAltaCliente(el("busqueda").value.trim()));
el("cancelar-alta-cliente").addEventListener("click",()=>{
  if(altaDesdeClientes){el("cerrar").click();return;}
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
  selectorRecepcion.fijar();
  objetoActual=null;objetosEnRecepcion=[];
  el("objeto-existente").replaceChildren(new Option("Sin elemento seleccionado", ""));
  el("filtro-objetos").value="";pintarObjetos();
  actualizarReferenciaRecepcion();
  mensaje("");
  el("busqueda").focus();
});
document.querySelectorAll(".filtro-cliente").forEach(b => b.addEventListener("click", () => {
  filtroTipoCliente = b.dataset.tipo;
  document.querySelectorAll(".filtro-cliente").forEach(x=>x.classList.toggle("activo",x===b));
  selectorRecepcion.buscar();
}));
el("guardar-cliente").addEventListener("click", async () => {
  const boton=el("guardar-cliente");
  if(boton.disabled)return;
  const nombre=el("cliente-nombre");
  if(!nombre.value.trim()){window.EG?.campoInvalido(nombre,"Introduce el nombre o la razón social.");return;}
  if(window.EG && !EG.comenzar(boton))return;
  let guardado=false;
  boton.disabled=true;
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
    guardado=true;
    if(altaDesdeClientes){altaDesdeClientes=false;await abrirFicha(c.id);}
    else seleccionar(c);
    el("cliente-nombre").value = "";
    el("cliente-telefono").value = "";
    for(const id of ["cliente-nif","cliente-email","cliente-contacto","cliente-domicilio","cliente-cp","cliente-localidad","cliente-provincia"]) el(id).value = "";
  } catch (e) {
    mensaje(e.message, true);
    if(e.codigo==="cliente_duplicado"){
      const campo=el(e.campo==="nif" ? "cliente-nif" : "cliente-nombre");
      const termino=campo.value.trim();
      window.EG?.campoInvalido(campo,e.message);
      if(altaDesdeClientes){
        selectorConsulta.fijar(null,termino);
        selectorConsulta.buscar();
        el("info-consultas").textContent=e.message;
        return;
      }
      filtroTipoCliente="todos";
      document.querySelectorAll(".filtro-cliente").forEach(b=>b.classList.toggle("activo",b.dataset.tipo==="todos"));
      selectorRecepcion.fijar(null,termino);
      selectorRecepcion.buscar();
    }
  } finally { boton.disabled=false; window.EG?.terminar(boton,guardado); }
});
el("crear-orden").addEventListener("click", async () => {
  if (guardandoOrden) return;
  if (!clienteActual) { mensaje("Selecciona o crea primero un cliente.", true); return; }
  const boton=el("crear-orden");
  if (!el("descripcion").value.trim()) { window.EG?.campoInvalido(el("descripcion"),"Indica la descripción del trabajo."); return; }
  if (window.EG && !EG.comenzar(boton)) return;
  guardandoOrden=true;
  let guardado=false;
  boton.disabled=true;
  boton.textContent="Guardando orden...";
  const clienteGuardado={...clienteActual};
  const tipoGuardado=tipoOrden;
  const citaGuardada=citaRecepcion;
  try {
    const datos={
        cliente_id: clienteGuardado.id, tipo: tipoGuardado, referencia: el("referencia").value,
        descripcion: el("descripcion").value,
        comprobar_duplicado:true,
        ...(citaGuardada ? {cita_id:citaGuardada.id,cita_revision:citaGuardada.revision} : {}),
        objeto_id: el("objeto-existente").value || null,
        objeto_nuevo: el("objeto-nuevo-check").checked
          ? Object.fromEntries(camposObjeto.map(k=>[k,el("obj-"+k).value])) : null
    };
    const enviar=()=>solicitar("/api/ordenes",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(datos)});
    let orden;
    try { orden=await enviar(); }
    catch(error) {
      if(error.codigo!=="orden_posiblemente_duplicada")throw error;
      if(!window.confirm(error.message+" ¿Quieres crear otra orden?"))return;
      datos.confirmar_duplicado=true;
      orden=await enviar();
    }
    guardado=true;
    // Confirmación separada: no se mantiene visible el formulario editable.
    ultimoClienteConfirmado=clienteGuardado;
    ultimoTipoConfirmado=tipoGuardado;
    citaRecepcion=null;
    el("confirmacion-agenda")?.classList.toggle("oculto",!citaGuardada);
    if(citaGuardada){citasCargadas=null;++consultaAgenda;}
    ++revisionObjetos; // Cancela cargas antiguas de selección.
    el("confirmacion-numero").textContent=orden.numero;
    el("confirmacion-firmar").dataset.ordenId=String(orden.id);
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
    window.EG?.terminar(boton,guardado);
  }
});
el("confirmacion-agenda")?.addEventListener("click",()=>{
  mostrar("agenda");
  cargarAgenda(true);
});
el("confirmacion-firmar").addEventListener("click",()=>abrirFirma(Number(el("confirmacion-firmar").dataset.ordenId)));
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
  const situacion = o.subestado || o.situacion_final;
  if (situacion) linea.append(texto("span", situacion,"detalle"));
  bloque.append(linea);
  return bloque;
}
async function actualizar() {
  const datos = await solicitar("/api/resumen");
  const lista = el("ordenes");
  lista.replaceChildren();
  if (!datos.ordenes_recientes.length) {
    lista.append(texto("p", "Todavía no hay órdenes registradas.", "vacio"));
  }
  datos.ordenes_recientes.forEach(o => lista.append(tarjetaOrden(o)));
}

function vista(v) {
  vistaConsulta = v;
  selectorConsulta.fijar();
  el("filtro-consultas").value = "";
  const titulos = {
    clientes: "Clientes", historial: "Historial de trabajos",
    Recibido: "Trabajos recibidos", "En proceso": "Trabajos en proceso",
    Finalizado: "Trabajos finalizados", Archivado: "Trabajos archivados"
  };
  el("titulo-consultas").textContent = titulos[v];
  el("volver-estado-trabajos").classList.toggle("oculto",v==="clientes");
  el("info-consultas").textContent = v === "clientes" ? "Clientes ficticios guardados en la base de datos local." :
    "Selecciona un trabajo para consultar su ficha.";
  el("consulta-cliente-panel").classList.remove("oculto");
  el("consulta-alta-cliente").classList.toggle("oculto",v!=="clientes");
  el("filtro-consultas").classList.toggle("oculto", v==="clientes");
  document.querySelector('label[for="filtro-consultas"]').classList.toggle("oculto", v==="clientes");
  el("filtros-trabajos").classList.toggle("oculto", !["En proceso","Finalizado"].includes(v));
  for (const [estado,id] of [["En proceso","filtro-subestado-proceso"],["Finalizado","filtro-subestado-final"]]) {
    el(id).value = "";
    el(id).classList.toggle("oculto", v!==estado);
    el(id).labels[0].classList.toggle("oculto", v!==estado);
  }
  mostrar("consultas");
  cargarConsulta();
}
function altaDesdeFicha(nombre = "") {
  abrir("vehiculo");
  altaDesdeClientes=true;
  el("titulo-form").textContent="Nuevo cliente";
  abrirAltaCliente(nombre);
}
const selectorConsulta = new SelectorCliente(el("consulta-cliente"), {
  seleccionar: cliente => vistaConsulta==="clientes" ? abrirFicha(cliente.id) : cargarConsulta(),
  cambiar: cargarConsulta,
  nuevo: altaDesdeFicha,
  permitirNuevo: () => vistaConsulta==="clientes"
});
el("consulta-alta-cliente").addEventListener("click",()=>altaDesdeFicha(el("consulta-cliente").value.trim()));
document.querySelectorAll("[data-vista]").forEach(b => b.addEventListener("click", () => vista(b.dataset.vista)));
el("volver-estado-trabajos").addEventListener("click", async () => {
  mostrar("estado");
  await actualizar();
});
el("filtro-consultas").addEventListener("input", cargarConsulta);
for (const id of ["filtro-subestado-proceso","filtro-subestado-final"]) el(id).addEventListener("change", cargarConsulta);
let turnoConsulta=0;
async function cargarConsulta() {
  const turno=++turnoConsulta;
  const lista = el("lista-consultas");
  lista.replaceChildren();
  try {
    const url = vistaConsulta === "clientes" ? "/api/clientes" : "/api/ordenes";
    const datos = await solicitar(url);
    if(turno!==turnoConsulta)return;
    const normal = (v) => String(v ?? "").normalize("NFD").replace(/[\\u0300-\\u036f]/g,"").toLowerCase().replace(/\\s+/g,"");
    const q = normal(el("filtro-consultas").value.trim());
    const filtrados = datos.filter(obj =>
      (vistaConsulta === "clientes" || !selectorConsulta.cliente || obj.cliente_id===selectorConsulta.cliente.id) &&
      (["clientes","historial"].includes(vistaConsulta) || obj.estado === vistaConsulta) &&
      (!el("filtro-subestado-proceso").value || obj.subestado === el("filtro-subestado-proceso").value) &&
      (!el("filtro-subestado-final").value || obj.situacion_final === el("filtro-subestado-final").value) &&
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
    if(turno===turnoConsulta)lista.append(texto("p", "No se pudieron cargar los datos: " + e.message, "mensaje error"));
  }
}


function marcarOrigenOrden() {
  for(const id of ["ficha-cliente","consultas","estado","orden-confirmada","laboratorio-panel","agenda"]){
    if(!el(id).classList.contains("oculto")) return id;
  }
  return "consultas";
}
const camposEdicionOrden = ["orden-referencia","orden-estado","orden-subestado","orden-descripcion"];
const leerEdicionOrden = () => camposEdicionOrden.map(id => el(id).value).join("\u0000");
let originalOrden = "";
let editandoOrden = false;
function editarOrden(activo) {
  editandoOrden = activo;
  for (const id of camposEdicionOrden) el(id).disabled = !activo;
  el("orden-editar").classList.toggle("oculto", activo);
  for (const id of ["orden-guardar","orden-descartar"]) el(id).classList.toggle("oculto", !activo);
}
function permitirAbandonarOrden() {
  return window.EG?.salidaAprobada() || !guardandoCambiosOrden && (!editandoOrden || originalOrden === leerEdicionOrden() ||
    window.confirm("Hay cambios sin guardar en la orden. ¿Quieres descartarlos?"));
}
function mostrarSubestadoOrden() {
  el("orden-subestado-campo").classList.toggle("oculto", el("orden-estado").value !== "En proceso");
}
el("orden-estado").addEventListener("change",mostrarSubestadoOrden);
el("orden-editar").addEventListener("click", () => editarOrden(true));
function mostrarDetalleOrden(datos) {
  const o=datos.orden;
  if(el("orden-factura-prueba"))el("orden-factura-prueba").href="/facturacion-pruebas?orden="+o.id;
  el("orden-tiempos").href="/ordenes/"+o.id+"/tiempos";
  if(el("orden-inventario"))el("orden-inventario").href="/compras-inventario?orden="+o.id;
  if(ordenActualId!==o.id){
    colaAdjuntos=[];
    ordenDelSelector=null;
    mostrarAdjuntoPendiente();
    el("archivo-mensaje").textContent="";
  }
  ordenActualId=o.id;
  el("orden-titulo").textContent="Orden "+o.numero;
  el("orden-cliente").textContent="Cliente: "+(o.cliente_nombre || o.cliente || "Cliente");
  el("orden-fecha").textContent=o.fecha;
  el("orden-tipo").textContent=o.tipo;
  el("orden-estado-actual").textContent=[o.estado,o.subestado].filter(Boolean).join(" · ");
  el("orden-referencia").value=o.referencia||"";
  el("orden-estado").value=o.estado;
  el("orden-subestado").value=o.subestado||"";
  el("orden-descripcion").value=o.descripcion||"";
  mostrarSubestadoOrden();
  originalOrden = leerEdicionOrden();
  editarOrden(false);
  el("orden-firma-estado").textContent=datos.recepcion
    ?"Recepción firmada en la demo por "+datos.recepcion.firmante+" · "+datos.recepcion.fecha
    :"Recepción pendiente de firma. La orden de prueba sigue registrada.";
  el("orden-firmar").classList.toggle("oculto",Boolean(datos.recepcion) || document.body.dataset.perfil === "laboratorio");
  el("orden-resguardo").classList.toggle("oculto",!datos.recepcion);
  el("orden-resguardo").href="/api/ordenes/"+o.id+"/resguardo";
  pintarIntervenciones(datos.intervenciones||[],datos.minutos_totales||0);
  pintarArchivos(datos.adjuntos||[]);
  pintarEntrega(datos.entrega,o.estado);

  const lista=el("orden-trazabilidad-lista");
  lista.replaceChildren();
  if(!datos.historial.length){
    lista.append(texto("p","Orden anterior a la V0.9: no se registraban los cambios de estado. Desde ahora sí quedarán guardados.","vacio"));
  }
  datos.historial.forEach(evento=>{
    const bloque=document.createElement("article");
    bloque.className="evento-orden";
    bloque.append(texto("strong",evento.accion));
    bloque.append(texto("span",[evento.fecha,evento.usuario].filter(Boolean).join(" · "),"detalle"));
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
    cambiarTabOrden("entrada");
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
  if (!permitirAbandonarOrden()) return;
  recargarOrden();
  el("orden-mensaje").textContent="Cambios sin guardar descartados.";
  el("orden-mensaje").className="mensaje";
});
el("orden-volver").addEventListener("click",async()=>{
  if (!permitirAbandonarOrden()) return;
  editarOrden(false);
  const origen=origenOrden;
  if(origen==="ficha-cliente" && clienteEnFicha){
    await abrirFicha(clienteEnFicha.id);
  } else if(origen==="estado"){
    mostrar("estado");
    await actualizar();
  } else if(origen==="orden-confirmada"){
    mostrar("orden-confirmada");
  } else if(origen==="laboratorio-panel"){
    mostrar("laboratorio-panel");
  } else if(origen==="agenda"){
    mostrar("agenda");
    await cargarAgenda(true);
  } else {
    mostrar("consultas");
    await cargarConsulta();
  }
});
el("orden-editor").addEventListener("submit",async(ev)=>{
  ev.preventDefault();
  if(guardandoCambiosOrden || !ordenActualId || !editandoOrden)return;
  const formulario=ev.currentTarget;
  if(window.EG && !EG.comenzar(formulario))return;
  let guardado=false;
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
        estado:el("orden-estado").value,
        subestado:el("orden-subestado").value
      })
    });
    guardado=true;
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
    window.EG?.terminar(formulario,guardado);
  }
});

/* V0.12 · Flujo de aceptación y diario técnico: datos y firmas SOLO de prueba. */
function cambiarTabOrden(tab){
  for(const id of ["entrada","diario","archivos","cierre","valoracion"]){
    el("tab-"+id)?.classList.toggle("oculto",id!==tab);
  }
  document.querySelectorAll(".tab-trabajo").forEach(b=>b.classList.toggle("activo",b.dataset.tab===tab));
  if(tab==="valoracion" && ordenActualId)document.dispatchEvent(new CustomEvent("valoracion-orden",{detail:ordenActualId}));
}
document.querySelectorAll(".tab-trabajo").forEach(b=>b.addEventListener("click",()=>cambiarTabOrden(b.dataset.tab)));
el("orden-firmar").addEventListener("click",()=>abrirFirma(ordenActualId));

const rfCanvas=el("rf-canvas");
const rfCtx=rfCanvas.getContext("2d");
let rfPintando=false;
function limpiarFirma(){
  rfCtx.clearRect(0,0,rfCanvas.width,rfCanvas.height);
  rfCtx.lineWidth=2.7;
  rfCtx.lineCap="round";
  rfCtx.lineJoin="round";
  rfCtx.strokeStyle="#15291a";
  firmaDibujada=false;
  if(el("rf-firma-editada")) el("rf-firma-editada").value="";
}
function coordFirma(e){
  const r=rfCanvas.getBoundingClientRect();
  return {x:(e.clientX-r.left)*rfCanvas.width/r.width,
          y:(e.clientY-r.top)*rfCanvas.height/r.height};
}
rfCanvas.addEventListener("pointerdown",e=>{
  if(el("rf-guardar").disabled)return;
  rfPintando=true;
  const p=coordFirma(e);
  rfCtx.beginPath();rfCtx.moveTo(p.x,p.y);rfCtx.lineTo(p.x+.1,p.y+.1);rfCtx.stroke();
  rfCanvas.setPointerCapture(e.pointerId);
  firmaDibujada=true;
  if(el("rf-firma-editada")) el("rf-firma-editada").value="dibujada";
});
rfCanvas.addEventListener("pointermove",e=>{
  if(!rfPintando)return;
  const p=coordFirma(e);rfCtx.lineTo(p.x,p.y);rfCtx.stroke();
});
const finFirma=()=>{rfPintando=false;};
rfCanvas.addEventListener("pointerup",finFirma);
rfCanvas.addEventListener("pointercancel",finFirma);
el("rf-limpiar").addEventListener("click",limpiarFirma);
function ajustarPresupuestoFirma(){
  const cerrado=el("rf-presupuesto").value==="cerrado";
  el("rf-precio-panel").classList.toggle("oculto",!cerrado);
  el("rf-presupuesto-aviso").textContent=cerrado
    ?"Se requiere aceptación separada del precio cerrado. La firma de entrega se registra en la misma operación."
    :"Presupuesto pendiente: recibir el vehículo o módulo NO significa aprobar todavía su reparación.";
  if(!cerrado){el("rf-precio").value="";el("rf-acepta-presupuesto").checked=false;}
}
el("rf-presupuesto").addEventListener("change",ajustarPresupuestoFirma);
async function abrirFirma(id){
  if(!id)return;
  try{
    const datos=await solicitar("/api/ordenes/"+id);
    if(datos.recepcion){
      alert("Esta recepción ya está firmada en la demostración. Puedes ver el resguardo desde la ficha de trabajo.");
      return;
    }
    ordenParaFirma=id;
    const o=datos.orden;
    el("rf-numero").textContent=o.numero+" · "+o.fecha;
    el("rf-cliente").textContent="Cliente: "+(o.cliente_nombre||"");
    el("rf-elemento").textContent="Elemento: "+(o.referencia||"Sin referencia");
    el("rf-descripcion").textContent=o.descripcion||"";
    el("rf-firmante").value="";
    el("rf-informado").checked=false;
    el("rf-presupuesto").value="pendiente";
    ajustarPresupuestoFirma();
    el("rf-precio").value="";
    el("rf-acepta-presupuesto").checked=false;
    el("rf-guardar").disabled=false;
    el("rf-limpiar").disabled=false;
    el("rf-resultado").classList.add("oculto");
    el("rf-mensaje").textContent="";
    limpiarFirma();
    window.EG?.limpiar(el("recepcion-firma"));
    mostrar("recepcion-firma");
  }catch(e){alert("No se pudo preparar la firma: "+e.message);}
}
el("rf-salir").addEventListener("click",()=>{
  if(ordenParaFirma){
    const id=ordenParaFirma;
    origenOrden="consultas";
    abrirOrden(id);
  } else mostrar("inicio-panel");
});
el("rf-guardar").addEventListener("click",async()=>{
  if(!ordenParaFirma || el("rf-guardar").disabled)return;
  const m=el("rf-mensaje");
  if(!el("rf-firmante").value.trim()){
    window.EG?.campoInvalido(el("rf-firmante"),"Indica el nombre de la persona que firma.");
    m.textContent="Indica el nombre de la persona que firma.";
    m.className="mensaje error";
    return;
  }
  if(!firmaDibujada){m.textContent="Falta firmar en el recuadro.";m.className="mensaje error";return;}
  if(!el("rf-informado").checked){m.textContent="Confirma que se ha facilitado la información.";m.className="mensaje error";return;}
  const boton=el("rf-guardar");
  if(window.EG && !EG.comenzar(boton))return;
  boton.disabled=true;
  let guardado=false;
  try{
    if(!window.confirm("¿Guardar la recepción firmada? El documento quedará cerrado y no se podrá sobrescribir."))return;
    await solicitar("/api/ordenes/"+ordenParaFirma+"/recepcion",{
      method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({
        firmante:el("rf-firmante").value,
        firma:rfCanvas.toDataURL("image/png"),
        informacion_entregada:el("rf-informado").checked,
        modo_presupuesto:el("rf-presupuesto").value,
        importe_presupuesto:el("rf-precio").value,
        aceptacion_presupuesto:el("rf-acepta-presupuesto").checked
      })
    });
    guardado=true;
    m.textContent="Recepción de prueba cerrada y guardada. No se puede sobrescribir.";
    m.className="mensaje exito";
    el("rf-resultado").classList.remove("oculto");
    el("rf-resguardo").href="/api/ordenes/"+ordenParaFirma+"/resguardo";
    el("rf-limpiar").disabled=true;
  }catch(e){
    m.textContent=e.message;m.className="mensaje error";
  }finally{
    boton.disabled=guardado;
    window.EG?.terminar(boton,guardado);
  }
});
el("rf-inicio").addEventListener("click",()=>{
  ordenParaFirma=null;
  mostrar("inicio-panel");
});
el("rf-trabajar").addEventListener("click",()=>{
  if(!ordenParaFirma)return;
  origenOrden="consultas";
  abrirOrden(ordenParaFirma);
});

function minutosLegibles(n){
  const h=Math.floor(n/60),m=n%60;
  return (h?h+" h ":"")+m+" min";
}
function pintarIntervenciones(items,total){
  el("intervenciones-total").textContent=minutosLegibles(total)+" acumulados";
  const l=el("intervenciones-lista");l.replaceChildren();
  if(!items.length)l.append(texto("p","Aún no hay actuaciones técnicas registradas.","vacio"));
  items.forEach(item=>{
    const card=document.createElement("article");card.className="evento-orden";
    card.append(texto("strong",item.concepto));
    card.append(texto("span",item.fecha+" · "+minutosLegibles(item.minutos)+(item.categoria?" · "+item.categoria:""),"detalle"));
    if(item.detalle)card.append(texto("p",item.detalle));
    l.append(card);
  });
}
function pintarArchivos(items){
  adjuntosOrden=items;
  const l=el("archivos-lista");l.replaceChildren();
  if(!items.length)l.append(texto("p","No hay archivos adjuntos todavía.","vacio"));
  items.forEach(item=>{
    const c=document.createElement("article");c.className="evento-orden";
    const a=document.createElement("a");
    a.href="/api/ordenes/"+ordenActualId+"/adjuntos/"+item.id;
    a.textContent=item.nombre;a.className="enlace-adjunto";a.rel="noopener";
    c.append(a,texto("span",item.fecha+" · "+Math.ceil(item.tamano/1024)+" KB","detalle"));
    if(item.descripcion)c.append(texto("p",item.descripcion));
    l.append(c);
  });
}

function mostrarAdjuntoPendiente(){
  const pendiente=colaAdjuntos[0], imagen=el("archivo-vista-previa");
  imagen.removeAttribute("src");
  imagen.classList.add("oculto");
  el("archivo-vista-no-disponible").classList.add("oculto");
  if(vistaPreviaAdjunto)URL.revokeObjectURL(vistaPreviaAdjunto);
  vistaPreviaAdjunto=null;
  el("archivo-form").classList.toggle("oculto",!pendiente);
  el("archivo-descripcion").value="";
  if(!pendiente)return;
  el("archivo-pendiente").textContent=pendiente.archivo.name+
    (colaAdjuntos.length>1 ? " · "+colaAdjuntos.length+" pendientes" : "");
  if(pendiente.foto){
    vistaPreviaAdjunto=URL.createObjectURL(pendiente.archivo);
    imagen.src=vistaPreviaAdjunto;
  }
}

el("archivo-vista-previa").addEventListener("load",()=>{
  if(vistaPreviaAdjunto)el("archivo-vista-previa").classList.remove("oculto");
});
el("archivo-vista-previa").addEventListener("error",()=>{
  if(vistaPreviaAdjunto)el("archivo-vista-no-disponible").classList.remove("oculto");
});
for(const boton of document.querySelectorAll("[data-selector-archivo]")){
  const selector=el(boton.dataset.selectorArchivo);
  boton.addEventListener("click",()=>{
    ordenDelSelector=ordenActualId;
    selector.click();
  });
  selector.addEventListener("change",()=>{
    const archivos=[...selector.files];
    selector.value="";
    if(ordenDelSelector!==ordenActualId || !ordenActualId || !archivos.length)return;
    const yaHabiaAdjuntos=colaAdjuntos.length>0;
    colaAdjuntos.push(...archivos.map(archivo=>({archivo,foto:selector.id!=="archivo-documento"})));
    if(yaHabiaAdjuntos)el("archivo-pendiente").textContent=
      colaAdjuntos[0].archivo.name+" · "+colaAdjuntos.length+" pendientes";
    else mostrarAdjuntoPendiente();
  });
}
el("archivo-omitir").addEventListener("click",()=>{
  colaAdjuntos.shift();
  mostrarAdjuntoPendiente();
  el("archivo-mensaje").textContent="";
});
function pintarEntrega(entrega,estado){
  el("entrega-estado").textContent=entrega
    ?"Entregado el "+entrega.fecha+" a "+entrega.receptor
    :"Entrega todavía no registrada. Estado técnico actual: "+estado;
  el("entrega-form").classList.toggle("oculto",Boolean(entrega));
}
el("intervencion-form").addEventListener("submit",async e=>{
  e.preventDefault();if(!ordenActualId)return;
  const formulario=e.currentTarget;
  if(window.EG && !EG.comenzar(formulario))return;
  let guardado=false;
  const m=el("it-mensaje");
  try{
    await solicitar("/api/ordenes/"+ordenActualId+"/intervenciones",{
      method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({
        concepto:el("it-concepto").value,categoria:el("it-categoria").value,
        detalle:el("it-detalle").value,minutos:el("it-minutos").value
      })
    });
    guardado=true;
    el("it-concepto").value="";el("it-detalle").value="";
    el("it-minutos").value="0";el("it-categoria").value="";
    cronoAcumulado=0;cronoDesde=null;actualizarCrono();
    const d=await solicitar("/api/ordenes/"+ordenActualId);
    pintarIntervenciones(d.intervenciones,d.minutos_totales);
    m.textContent="Intervención técnica guardada.";m.className="mensaje exito";
  }catch(err){m.textContent=err.message;m.className="mensaje error";}
  finally{window.EG?.terminar(formulario,guardado);}
});
function msCrono(){
  return cronoAcumulado+(cronoDesde?Date.now()-cronoDesde:0);
}
function actualizarCrono(){
  const seg=Math.floor(msCrono()/1000);
  el("it-crono").textContent=String(Math.floor(seg/60)).padStart(2,"0")+":"+String(seg%60).padStart(2,"0");
}
el("it-iniciar").addEventListener("click",()=>{
  if(cronoDesde)return;
  cronoDesde=Date.now();
  actualizarCrono();
  if(cronoIntervalo)clearInterval(cronoIntervalo);
  cronoIntervalo=setInterval(actualizarCrono,1000);
});
el("it-pausar").addEventListener("click",()=>{
  if(cronoDesde){cronoAcumulado+=Date.now()-cronoDesde;cronoDesde=null;}
  if(cronoIntervalo){clearInterval(cronoIntervalo);cronoIntervalo=null;}
  el("it-minutos").value=String(Math.ceil(msCrono()/60000));
  actualizarCrono();
});
el("experiencia-buscar").addEventListener("input",async()=>{
  const q=el("experiencia-buscar").value.trim();
  const l=el("experiencia-resultados");l.replaceChildren();
  if(q.length<2)return;
  try{
    const items=await solicitar("/api/intervenciones/buscar?q="+encodeURIComponent(q));
    items.forEach(i=>{
      const c=document.createElement("article");c.className="evento-orden";
      const b=texto("button",i.numero+" · "+i.concepto,"orden-abrir");
      b.type="button";b.addEventListener("click",()=>abrirOrden(i.orden_id));
      c.append(b,texto("span",i.referencia+" · "+minutosLegibles(i.minutos),"detalle"));
      if(i.detalle)c.append(texto("p",i.detalle));
      l.append(c);
    });
    if(!items.length)l.append(texto("p","No hay coincidencias registradas.","vacio"));
  }catch(e){l.append(texto("p",e.message,"mensaje error"));}
});
el("archivo-form").addEventListener("submit",async e=>{
  e.preventDefault();
  const orden=ordenActualId, pendiente=colaAdjuntos[0], m=el("archivo-mensaje");
  if(!orden || !pendiente || guardandoAdjunto)return;
  const form=new FormData();
  form.append("archivo",pendiente.archivo);
  form.append("descripcion",el("archivo-descripcion").value);
  guardandoAdjunto=pendiente;
  for(const id of ["archivo-guardar","archivo-omitir","archivo-descripcion"])el(id).disabled=true;
  m.textContent="Guardando adjunto…";m.className="mensaje";
  try{
    const adjunto=await solicitar("/api/ordenes/"+orden+"/adjuntos",{method:"POST",body:form});
    if(ordenActualId===orden){
      pintarArchivos([adjunto,...adjuntosOrden.filter(item=>item.id!==adjunto.id)]);
      if(colaAdjuntos[0]===pendiente){
        colaAdjuntos.shift();
        mostrarAdjuntoPendiente();
      }
      m.textContent="Archivo guardado en esta orden.";m.className="mensaje exito";
    }
  }catch(err){
    if(ordenActualId===orden){m.textContent=err.message;m.className="mensaje error";}
  }finally{
    guardandoAdjunto=null;
    for(const id of ["archivo-guardar","archivo-omitir","archivo-descripcion"])el(id).disabled=false;
  }
});
el("entrega-form").addEventListener("submit",async e=>{
  e.preventDefault();if(!ordenActualId)return;
  const formulario=e.currentTarget;
  if(window.EG && !EG.comenzar(formulario))return;
  let guardado=false;
  const m=el("entrega-mensaje");
  try{
    if(!window.confirm("¿Registrar la entrega? El registro quedará en el historial de la orden."))return;
    await solicitar("/api/ordenes/"+ordenActualId+"/entrega",{
      method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({receptor:el("entrega-receptor").value,
        observaciones:el("entrega-notas").value})
    });
    guardado=true;
    const datos=await solicitar("/api/ordenes/"+ordenActualId);
    pintarEntrega(datos.entrega,datos.orden.estado);
    m.textContent="Entrega registrada.";m.className="mensaje exito";
  }catch(err){m.textContent=err.message;m.className="mensaje error";}
  finally{window.EG?.terminar(formulario,guardado);}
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
const condicionesFicha=el("ficha-condiciones");
let fichaCondicionesId=null;
function limpiarCondicionesFicha() {
  if (!condicionesFicha) return;
  condicionesFicha.open=false;
  fichaCondicionesId=null;
  el("ficha-condiciones-form").reset();
  el("ficha-condiciones-guardar").disabled=true;
  el("ficha-condiciones-aviso").textContent="";
}
condicionesFicha?.addEventListener("toggle",async ()=>{
  const id=clienteEnFicha?.id;
  if (!id || !condicionesFicha.open || fichaCondicionesId===id) return;
  const mensaje=el("ficha-condiciones-aviso");
  try {
    const datos=await solicitar("/api/economia/clientes/"+id);
    if (clienteEnFicha?.id!==id || !condicionesFicha.open) return;
    el("ficha-facturacion").value=datos.modo;
    el("ficha-forma-pago").value=datos.forma;
    el("ficha-plazo-pago").value=datos.plazo;
    fichaCondicionesId=id;
    el("ficha-condiciones-guardar").disabled=false;
    mensaje.textContent="";
  } catch(e) { if(clienteEnFicha?.id===id) mensaje.textContent=e.message; }
});
el("ficha-condiciones-form")?.addEventListener("submit",async e=>{
  e.preventDefault();
  const id=fichaCondicionesId, boton=el("ficha-condiciones-guardar");
  if (!id || boton.disabled || clienteEnFicha?.id!==id) return;
  const formulario=e.currentTarget;
  if(window.EG && !EG.comenzar(formulario))return;
  let guardado=false;
  boton.disabled=true;
  try {
    await solicitar("/api/economia/clientes/"+id,{method:"PUT",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({modo:el("ficha-facturacion").value,forma:el("ficha-forma-pago").value,
        plazo:Number(el("ficha-plazo-pago").value)})});
    guardado=true;
    if (fichaCondicionesId===id) el("ficha-condiciones-aviso").textContent="Condiciones guardadas.";
  } catch(error) {
    if (fichaCondicionesId===id) el("ficha-condiciones-aviso").textContent=error.message;
  } finally { if (fichaCondicionesId===id) boton.disabled=false; window.EG?.terminar(formulario,guardado); }
});
async function abrirFicha(id) {
  const bloque=el("ficha-contactos");
  bloque.replaceChildren();
  el("ficha-editor").classList.add("oculto");
  limpiarCondicionesFicha();
  el("ficha-mensaje").textContent="";
  try {
    const datos=await solicitar("/api/clientes/"+encodeURIComponent(id));
    clienteEnFicha=datos.cliente;
    const c=clienteEnFicha;
    el("ficha-nombre").textContent=c.nombre;
    el("ficha-tipo").textContent=c.tipo.toUpperCase()+" · CL-"+c.id;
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
  const formulario=ev.currentTarget;
  if(window.EG && !EG.comenzar(formulario))return;
  let guardado=false;
  const datos={};
  for(const campo of camposFicha)datos[campo]=el("editar-"+campo).value;
  try {
    await solicitar("/api/clientes/"+clienteEnFicha.id,{
      method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify(datos)
    });
    guardado=true;
    const id=clienteEnFicha.id;
    await abrirFicha(id);
    el("ficha-mensaje").textContent="Ficha de prueba actualizada correctamente.";
    el("ficha-mensaje").className="mensaje exito";
  } catch(e){
    el("ficha-mensaje").textContent=e.message;
    el("ficha-mensaje").className="mensaje error";
  } finally { window.EG?.terminar(formulario,guardado); }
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
const camposCita = {
  fecha:"agenda-fecha-cita", hora:"agenda-hora", nombre:"agenda-nombre",
  vehiculo:"agenda-vehiculo", concepto:"agenda-concepto",
  observaciones:"agenda-observaciones", estado:"agenda-estado"
};
let citaEnEdicion = null;
let guardandoCita = false;
let consultaAgenda = 0;
let vistaAgenda = "dia";
let citasCargadas = null;
let actualizandoAgenda = false;
let datosInicialesCita = "";
let intentoCreacionCita = null;
let ultimoDiaAgenda = formatoFecha(new Date());
const fechaLocalAgenda = fecha => new Date(fecha+"T12:00:00");
const formatoDiaAgenda = new Intl.DateTimeFormat("es-ES",{weekday:"long",day:"numeric",month:"long"});
const formatoMesAgenda = new Intl.DateTimeFormat("es-ES",{month:"long",year:"numeric"});
const botonesVistaAgenda = document.querySelectorAll("[data-vista-agenda]");
const camposVinculoCita = {cliente_id:"agenda-cliente-vinculado",objeto_id:"agenda-objeto-vinculado",orden_id:"agenda-orden-vinculada"};
let consultaVinculos = 0;
const leerCita = () => ({
  ...Object.fromEntries(Object.entries(camposCita).map(([campo,id]) => [campo,el(id).value])),
  ...Object.fromEntries(Object.entries(camposVinculoCita).filter(([,id])=>el(id)).map(([campo,id])=>[campo,Number(el(id).value) || null]))
});
const citaConCambios = () => datosInicialesCita !== JSON.stringify(leerCita());
const permitirAbandonarCita = () => window.EG?.salidaAprobada() || !guardandoCita &&
  (!citaConCambios() || window.confirm("Hay cambios sin guardar en la cita. ¿Quieres descartarlos?"));
function desplazarDia(fecha, dias) {
  const copia = new Date(fecha);
  copia.setDate(copia.getDate()+dias);
  return copia;
}
const lunesAgenda = fecha => desplazarDia(fecha, -((fecha.getDay()+6)%7));

function cambiarVistaAgenda(vista) {
  vistaAgenda = vista;
  for (const boton of botonesVistaAgenda) {
    const activa = boton.dataset.vistaAgenda === vista;
    boton.setAttribute("aria-pressed", activa);
    boton.classList.toggle("boton-principal", activa);
    boton.classList.toggle("boton-secundario", !activa);
  }
}

el("agenda-fecha").value = ultimoDiaAgenda;
el("agenda-fecha-cita").value = el("agenda-fecha").value;
datosInicialesCita = JSON.stringify(leerCita());
document.querySelector(".salir-sesion")?.addEventListener("submit", e => {
  if (e.submitter?.getAttribute("formaction") === "/bloquear") sesionBloqueada = true;
});
function seleccionarDiaAgenda(fecha, verDia = true) {
  if (!fecha) return;
  el("agenda-fecha").value = fecha;
  if (!citaEnEdicion && !citaConCambios()) {
    el("agenda-fecha-cita").value = fecha;
    datosInicialesCita = JSON.stringify(leerCita());
  }
  if (verDia) cambiarVistaAgenda("dia");
  cargarAgenda();
}
el("agenda-fecha").addEventListener("change", () => {
  const campo = el("agenda-fecha");
  if (!campo.value) campo.value = ultimoDiaAgenda;
  seleccionarDiaAgenda(campo.value);
});
el("agenda-fecha-cita").addEventListener("change", () => {
  const estado = el("agenda-estado");
  if (citaEnEdicion?.estado === "Cancelada" && estado.value === "Cancelada" &&
      el("agenda-fecha-cita").value && el("agenda-fecha-cita").value !== citaEnEdicion.fecha) {
    estado.value = "Programada";
  }
});
for (const boton of botonesVistaAgenda) boton.addEventListener("click", () => {
  cambiarVistaAgenda(boton.dataset.vistaAgenda);
  cargarAgenda();
});
function cambiarMesAgenda(salto) {
  const fecha = fechaLocalAgenda(el("agenda-fecha").value);
  const mes = new Date(fecha.getFullYear(),fecha.getMonth()+salto,1,12);
  const ultimo = new Date(mes.getFullYear(),mes.getMonth()+1,0,12).getDate();
  mes.setDate(Math.min(fecha.getDate(),ultimo));
  seleccionarDiaAgenda(formatoFecha(mes),false);
}
el("agenda-mes-anterior").addEventListener("click", () => cambiarMesAgenda(-1));
el("agenda-mes-siguiente").addEventListener("click", () => cambiarMesAgenda(1));
function cambiarPeriodoAgenda(salto) {
  if (vistaAgenda === "mes") return cambiarMesAgenda(salto);
  const fecha = fechaLocalAgenda(el("agenda-fecha").value);
  seleccionarDiaAgenda(formatoFecha(desplazarDia(fecha, salto * (vistaAgenda === "semana" ? 7 : 1))), false);
}
el("agenda-periodo-anterior").addEventListener("click", () => cambiarPeriodoAgenda(-1));
el("agenda-periodo-siguiente").addEventListener("click", () => cambiarPeriodoAgenda(1));
el("agenda-hoy").addEventListener("click", () => seleccionarDiaAgenda(formatoFecha(new Date()), false));
el("agenda-nueva").addEventListener("click", () => {
  if (permitirAbandonarCita()) mostrarEditorCita(null, true);
});
el("agenda-calendario").addEventListener("click", e => {
  const boton = e.target.closest("button[data-fecha]");
  if (boton) seleccionarDiaAgenda(boton.dataset.fecha);
});

function mostrarEditorCita(cita = null, abierto = Boolean(cita)) {
  citaEnEdicion = cita;
  el("agenda-form").reset();
  el("agenda-form").classList.toggle("oculto", !abierto);
  el("agenda-nueva").setAttribute("aria-expanded", abierto);
  el("agenda-fecha-cita").value = el("agenda-fecha").value;
  if (cita) {
    for (const [campo, id] of Object.entries(camposCita)) el(id).value = cita[campo] ?? "";
    el("agenda-hora").value = cita.hora.split(":").map(parte => parte.padStart(2,"0")).join(":");
  }
  el("agenda-editor-titulo").textContent = cita ? "Editar cita" : "Nueva cita";
  el("guardar-cita").textContent = cita ? "Guardar cambios" : "Guardar cita";
  el("agenda-cancelar-cita").classList.toggle("oculto", !cita || cita.estado === "Cancelada");
  el("agenda-eliminar-cita").classList.toggle("oculto", !cita);
  intentoCreacionCita = null;
  const cliente=cita?.cliente_id ? {id:cita.cliente_id,nombre:cita.nombre} : null;
  selectorAgenda.fijar(cliente,cita?.nombre || "");
  asignarClienteAgenda(cliente);
  el("agenda-nombre").readOnly=Boolean(cita?.orden_id);
  el("agenda-abrir-orden").classList.toggle("oculto",!cita?.orden_id);
  for (const id of Object.values(camposVinculoCita)) el(id).disabled=Boolean(cita?.orden_id);
  cargarVinculosAgenda(cita);
  datosInicialesCita = JSON.stringify(leerCita());
  if (abierto) {
    el("agenda-mensaje").textContent = "";
    el("agenda-editor-titulo").scrollIntoView({block:"start"});
    el("agenda-editor-titulo").focus({preventScroll:true});
  }
}

async function cargarVinculosAgenda(cita = null) {
  const turno=++consultaVinculos;
  const cliente=el("agenda-cliente-vinculado").value;
  const objetos=el("agenda-objeto-vinculado"), ordenes=el("agenda-orden-vinculada");
  objetos.replaceChildren(new Option("Sin vínculo",""));
  ordenes.replaceChildren(new Option("Sin vínculo",""));
  if (!cliente) return;
  if (cita?.objeto_id) objetos.add(new Option("Cargando…",cita.objeto_id,true,true));
  if (cita?.orden_id) ordenes.add(new Option("Cargando…",cita.orden_id,true,true));
  try {
    const datos=await solicitar("/api/agenda/vinculos?cliente_id="+cliente);
    if (turno!==consultaVinculos) return;
    objetos.replaceChildren(new Option("Sin vínculo",""),...datos.objetos.map(o=>
      new Option([o.tipo==="vehiculo"?"Vehículo":"Módulo",o.identificador||o.serie,o.marca,o.modelo].filter(Boolean).join(" · "),o.id)));
    ordenes.replaceChildren(new Option("Sin vínculo",""),...datos.ordenes.map(o=>new Option(o.numero,o.id)));
    objetos.value=cita?.objeto_id || "";
    ordenes.value=cita?.orden_id || "";
  } catch (e) { if(turno===consultaVinculos)el("agenda-mensaje").textContent=e.message; }
}

function asignarClienteAgenda(cliente) {
  el("agenda-cliente-vinculado").value=cliente?.id || "";
  const historial=el("agenda-historial-cliente");
  historial.classList.toggle("oculto",!cliente);
  if(cliente)historial.href="/?cliente="+cliente.id;
}
const selectorAgenda = new SelectorCliente(el("agenda-nombre"), {
  seleccionar: cliente => {
    asignarClienteAgenda(cliente);
    cargarVinculosAgenda();
  },
  cambiar: () => {
    asignarClienteAgenda(null);
    cargarVinculosAgenda();
  },
  nuevo: () => { el("agenda-mensaje").textContent="Cliente provisional. Puedes guardar la cita sin crear todavía su ficha."; }
});
el("agenda-abrir-orden")?.addEventListener("click",()=>{
  if(citaEnEdicion?.orden_id && permitirAbandonarCita()) {
    const id=citaEnEdicion.orden_id;
    mostrarEditorCita();
    abrirOrden(id);
  }
});
async function recepcionarCita(id,tipo) {
  if(!permitirAbandonarCita())return;
  const turno=++secuenciaRecepcion;
  try {
    const {cita,cliente}=await solicitar("/api/agenda/"+id+"/recepcion",{cache:"no-store"});
    if(turno!==secuenciaRecepcion || el("agenda").classList.contains("oculto"))return;
    mostrarEditorCita();
    if(cita.orden_id)await abrirOrden(cita.orden_id);
    else abrir(tipo,cliente,{...cita,cliente_id:cliente?.id || cita.cliente_id});
  } catch(error) {el("agenda-mensaje").textContent=error.message;}
}

function pintarCalendario(fecha, inicio, fin, dias) {
  const calendario = el("agenda-calendario");
  const foco = calendario.contains(document.activeElement) ? document.activeElement.dataset.fecha : null;
  const hoy = formatoFecha(new Date());
  calendario.replaceChildren();
  el("agenda-mes-titulo").textContent = formatoMesAgenda.format(fecha);
  for (let dia = inicio; dia <= fin; dia = desplazarDia(dia,1)) {
    const clave = formatoFecha(dia);
    const boton = texto("button", dia.getDate());
    const previstas = dias.get(clave)?.filter(c => c.estado !== "Cancelada").length ?? 0;
    boton.type = "button";
    boton.dataset.fecha = clave;
    boton.classList.toggle("otro-mes", dia.getMonth() !== fecha.getMonth());
    boton.classList.toggle("con-citas", previstas > 0);
    boton.setAttribute("aria-pressed", clave === formatoFecha(fecha));
    if (clave === hoy) boton.setAttribute("aria-current","date");
    boton.setAttribute("aria-label", formatoDiaAgenda.format(dia)+(previstas ? " · "+previstas+" citas programadas" : ""));
    calendario.append(boton);
    if (clave === foco) boton.focus({preventScroll:true});
  }
}

function tarjetaCita(c, vista = "dia") {
  if (vista !== "dia") {
    const detalle = texto("details", "", "agenda-cita-compacta");
    const cancelada = c.estado === "Cancelada";
    const resumen = texto("summary", "");
    if (vista === "semana") {
      const datos = texto("span", "", "agenda-cita-datos");
      if (!cancelada) datos.append(texto("time", c.hora));
      datos.append(texto("strong", c.nombre));
      if (cancelada) datos.append(texto("span", "CANCELADA", "agenda-cancelada"));
      else {
        datos.append(texto("span", c.estado, "detalle"));
        if (c.vehiculo) datos.append(texto("span", c.vehiculo));
        datos.append(texto("span", c.concepto));
      }
      resumen.append(datos);
    } else {
      resumen.textContent = cancelada ? c.nombre + " · CANCELADA" : c.hora + " · " + c.nombre;
    }
    resumen.dataset.estado = c.estado;
    detalle.append(resumen, tarjetaCita(c));
    return detalle;
  }
  const bloque = texto("article", "", "orden");
  if (c.estado === "Cancelada") {
    bloque.append(texto("strong",c.nombre), texto("p","CANCELADA","agenda-cancelada"));
  } else {
    const nombre = texto("strong", "");
    const indicador = texto("span", "", "agenda-semaforo");
    indicador.dataset.estado = c.estado;
    indicador.setAttribute("aria-hidden","true");
    nombre.append(c.hora+" · "+c.nombre, indicador);
    bloque.append(nombre, texto("p",c.estado,"detalle"));
    if (c.vehiculo) bloque.append(texto("p",c.vehiculo));
    bloque.append(texto("p",c.concepto));
    if (c.observaciones) bloque.append(texto("p",c.observaciones));
  }
  const editar = texto("button","Editar cita","boton-secundario agenda-editar");
  editar.type = "button";
  editar.addEventListener("click", () => {
    if (!permitirAbandonarCita()) return;
    mostrarEditorCita(c);
  });
  const acciones=texto("div","","acciones-orden");
  if(c.orden_id){
    const orden=texto("button","Abrir orden "+(c.orden_numero || "#"+c.orden_id),"boton-principal");
    orden.type="button";
    orden.addEventListener("click",()=>{
      if(!permitirAbandonarCita())return;
      mostrarEditorCita();
      abrirOrden(c.orden_id);
    });
    acciones.append(orden);
  } else if(["Programada","Confirmada"].includes(c.estado)){
    for(const [tipo,nombre] of [["vehiculo","Recepción de vehículo"],["modulo","Recepción de servicio"]]){
      const boton=texto("button",nombre,"boton-principal");
      boton.type="button";
      boton.addEventListener("click",()=>recepcionarCita(c.id,tipo));
      acciones.append(boton);
    }
  }
  acciones.append(editar);
  bloque.append(acciones);
  return bloque;
}

const turnosAgendaIniciales = {manana_desde:"08:00",manana_hasta:"14:00",tarde_desde:"15:30",tarde_hasta:"20:00"};

function pintarTurnosAgenda(lista, lunes, dias) {
  const horarios = citasCargadas?.turnos || turnosAgendaIniciales;
  const turnos = [
    {id:"manana", nombre:"MAÑANA", desde:horarios.manana_desde, hasta:horarios.manana_hasta},
    {id:"tarde", nombre:"TARDE", desde:horarios.tarde_desde, hasta:horarios.tarde_hasta},
    {id:"fuera", nombre:"FUERA DE HORARIO"}
  ];
  const semana = Array.from({length:6}, (_, i) => desplazarDia(lunes,i));
  const porDia = semana.map(dia => {
    const grupos = {manana:[],tarde:[],fuera:[]};
    for (const cita of dias.get(formatoFecha(dia)) || []) {
      const hora = cita.hora.split(":").map(parte => parte.padStart(2,"0")).join(":");
      const turno = turnos.find(({desde,hasta}) => desde <= hora && hora < hasta);
      grupos[turno?.id || "fuera"].push(cita);
    }
    return grupos;
  });
  const desplazable = texto("div","","agenda-turnos-scroll");
  const cuadrante = texto("div","","agenda-cuadrante agenda-semanal agenda-turnos");
  for (const dia of semana) {
    const clave = formatoFecha(dia);
    const boton = texto("button",dia.toLocaleDateString("es-ES",{weekday:"short",day:"numeric"}),"agenda-celda-dia");
    boton.type = "button";
    boton.setAttribute("aria-label",formatoDiaAgenda.format(dia));
    if (clave === formatoFecha(new Date())) boton.setAttribute("aria-current","date");
    boton.addEventListener("click",() => seleccionarDiaAgenda(clave));
    cuadrante.append(boton);
  }
  for (const {id,nombre,desde,hasta} of turnos) {
    if (id === "fuera" && porDia.every(grupos => !grupos.fuera.length)) continue;
    const titulo = texto("h4",nombre,"agenda-turno-titulo");
    titulo.id = "agenda-turno-" + id;
    if (desde) titulo.append(texto("span",desde + "–" + hasta));
    cuadrante.append(titulo);
    semana.forEach((dia,i) => {
      const fecha = formatoFecha(dia);
      const celda = texto("section","","agenda-celda agenda-turno-celda");
      celda.dataset.turno = id;
      celda.dataset.fecha = fecha;
      celda.setAttribute("aria-label",formatoDiaAgenda.format(dia) + " · " + nombre);
      celda.append(...porDia[i][id].map(cita => tarjetaCita(cita,"semana")));
      if (desde) {
        const nueva = texto("button","+ Cita","agenda-turno-nueva");
        nueva.type = "button";
        nueva.setAttribute("aria-label","Nueva cita · " + formatoDiaAgenda.format(dia) + " · " + nombre);
        nueva.addEventListener("click",() => {
          const abrir = () => {
            seleccionarDiaAgenda(fecha,false);
            mostrarEditorCita(null,true);
            el("agenda-hora").value = desde;
            datosInicialesCita = JSON.stringify(leerCita());
          };
          if (window.EG) EG.proteger(() => { if (permitirAbandonarCita()) abrir(); });
          else if (permitirAbandonarCita()) abrir();
        });
        celda.append(nueva);
      }
      cuadrante.append(celda);
    });
  }
  desplazable.append(cuadrante);
  lista.append(desplazable);
}

function pintarCitasAgenda(fecha, dias) {
  const lista = el("agenda-lista");
  lista.replaceChildren();
  const mensual = vistaAgenda === "mes";
  const semanal = vistaAgenda === "semana";
  const lunes = lunesAgenda(fecha), sabado = desplazarDia(lunes,5);
  const inicio = mensual ? lunesAgenda(new Date(fecha.getFullYear(),fecha.getMonth(),1,12)) : semanal ? lunes : fecha;
  const fin = mensual ? desplazarDia(lunesAgenda(new Date(fecha.getFullYear(),fecha.getMonth()+1,0,12)),6) : semanal ? sabado : fecha;
  el("agenda").classList.toggle("agenda-vista-semanal", semanal);
  el("agenda-dia-titulo").textContent = mensual ? "Citas · " + formatoMesAgenda.format(fecha) : semanal
    ? "Semana del " + formatoDiaAgenda.format(lunes) + " al " + formatoDiaAgenda.format(sabado)
    : "Citas · " + formatoDiaAgenda.format(fecha);
  if (!dias) {
    lista.append(texto("p","Cargando citas…","vacio"));
    return;
  }
  if (semanal) {
    pintarTurnosAgenda(lista,lunes,dias);
    return;
  }
  if (mensual) {
    const cuadrante = texto("div", "", "agenda-cuadrante agenda-mensual");
    const hoy = formatoFecha(new Date());
    for (let dia = inicio; dia <= fin; dia = desplazarDia(dia,1)) {
      const celda = texto("section", "", "agenda-celda");
      const clave = formatoFecha(dia);
      celda.classList.toggle("agenda-celda-externa", mensual && dia.getMonth() !== fecha.getMonth());
      const enlace = texto("button", dia.toLocaleDateString("es-ES",{weekday:"short",day:"numeric"}), "agenda-celda-dia");
      enlace.type = "button";
      enlace.setAttribute("aria-label", formatoDiaAgenda.format(dia));
      if (clave === hoy) enlace.setAttribute("aria-current","date");
      enlace.addEventListener("click", () => seleccionarDiaAgenda(clave));
      celda.append(enlace, ...(dias.get(clave) ?? []).map(cita => tarjetaCita(cita, "mes")));
      cuadrante.append(celda);
    }
    lista.append(cuadrante);
    return;
  }
  for (let dia = inicio; dia <= fin; dia = desplazarDia(dia,1)) {
    const citas = dias.get(formatoFecha(dia)) ?? [];
    if (!citas.length) continue;
    lista.append(...citas.map(cita => tarjetaCita(cita)));
  }
  if (!lista.childElementCount) lista.append(texto("p",
    mensual ? "No hay citas programadas para este mes" :
      semanal ? "No hay citas programadas para esta semana" : "No hay citas programadas para este día","vacio"));
}

async function cargarAgenda(forzar = false) {
  const seleccion = el("agenda-fecha").value;
  if (!seleccion) return;
  ultimoDiaAgenda = seleccion;
  const fecha = fechaLocalAgenda(seleccion);
  const primero = new Date(fecha.getFullYear(),fecha.getMonth(),1,12);
  const ultimo = new Date(fecha.getFullYear(),fecha.getMonth()+1,0,12);
  const inicio = lunesAgenda(primero), fin = desplazarDia(lunesAgenda(ultimo),6);
  const consulta = new URLSearchParams({desde:formatoFecha(inicio),hasta:formatoFecha(fin),turnos:"1"}).toString();
  const turno = ++consultaAgenda;
  const mismaConsulta = citasCargadas?.consulta === consulta;
  if (!forzar && mismaConsulta) {
    pintarCalendario(fecha,inicio,fin,citasCargadas.dias);
    pintarCitasAgenda(fecha,citasCargadas.dias);
    return;
  }
  if (!mismaConsulta) {
    citasCargadas = null;
    pintarCalendario(fecha,inicio,fin,new Map());
    pintarCitasAgenda(fecha,null);
  }
  try {
    const respuesta = await solicitar("/api/agenda?"+consulta,{cache:"no-store"});
    if (turno !== consultaAgenda) return;
    el("agenda-error-calendario").textContent = "";
    const {citas,turnos} = Array.isArray(respuesta) ? {citas:respuesta} : respuesta;
    const huella = JSON.stringify(respuesta);
    if (mismaConsulta && citasCargadas.huella === huella) return;
    const dias = new Map();
    for (const cita of citas) {
      if (!dias.has(cita.fecha)) dias.set(cita.fecha,[]);
      dias.get(cita.fecha).push(cita);
    }
    citasCargadas = {consulta,dias,turnos,huella};
    pintarCalendario(fecha,inicio,fin,dias);
    pintarCitasAgenda(fecha,dias);
    const edicion = citaEnEdicion;
    if (edicion && edicion.fecha >= formatoFecha(inicio) && edicion.fecha <= formatoFecha(fin) &&
        citas.find(cita => cita.id === edicion.id)?.revision !== edicion.revision) {
      const m = el("agenda-mensaje");
      m.textContent = "Esta cita cambió en otro dispositivo. Tu edición sigue abierta.";
      m.className = "mensaje error";
    }
  } catch (e) {
    if (turno !== consultaAgenda) return;
    if (!mismaConsulta) el("agenda-lista").replaceChildren();
    el("agenda-error-calendario").textContent = e.message;
  }
}

async function sincronizarAgenda() {
  if (actualizandoAgenda || guardandoCita || document.visibilityState !== "visible" ||
      el("agenda").classList.contains("oculto")) return;
  actualizandoAgenda = true;
  try {
    await cargarAgenda(true);
  } finally {
    actualizandoAgenda = false;
  }
}
setInterval(sincronizarAgenda,15000);
window.addEventListener("focus",sincronizarAgenda);
window.addEventListener("pageshow",sincronizarAgenda);
document.addEventListener("visibilitychange",sincronizarAgenda);

function confirmarAccionCita(accion, cita, mensaje) {
  const dialogo = el("agenda-confirmacion");
  el("agenda-confirmacion-titulo").textContent = accion + " cita";
  el("agenda-confirmacion-cita").textContent = mensaje ?? cita.nombre + " · " +
    new Date(cita.fecha+"T12:00:00").toLocaleDateString("es-ES") + " · " + cita.hora;
  dialogo.returnValue = "";
  dialogo.showModal();
  return new Promise(resolve => {
    dialogo.addEventListener("close", () => resolve(dialogo.returnValue === "confirmar"), {once:true});
  });
}

async function modificarAgenda(metodo, datos, id, mensajeExito) {
  if (guardandoCita) return;
  const formulario=el("agenda-form");
  if(window.EG && !EG.comenzar(formulario))return;
  let guardado=false;
  guardandoCita = true;
  const controles = el("agenda-form").querySelectorAll("input, textarea, select, button");
  controles.forEach(control => { control.disabled = true; });
  const m = el("agenda-mensaje");
  m.textContent = "";
  try {
    let ruta = "/api/agenda" + (id ? "/"+id : "");
    const revision = citaEnEdicion?.revision;
    const opciones = {method:metodo,headers:{"Content-Type":"application/json"}};
    if (metodo === "DELETE") ruta += "?revision="+encodeURIComponent(revision);
    if (metodo === "POST") {
      const huella = JSON.stringify(datos);
      if (intentoCreacionCita?.huella !== huella) {
        const clave = Array.from(crypto.getRandomValues(new Uint8Array(16)), x => x.toString(16).padStart(2,"0")).join("");
        intentoCreacionCita = {huella,clave};
      }
      opciones.headers["Idempotency-Key"] = intentoCreacionCita.clave;
    }
    if (datos) {
      opciones.body = JSON.stringify({...datos,revision});
    }
    let cita;
    try {
      cita = await solicitar(ruta,opciones);
    } catch (e) {
      if (e.codigo !== "horario_ocupado") throw e;
      if (!await confirmarAccionCita("Confirmar coincidencia de", datos, e.message + " ¿Guardar de todos modos?")) return;
      opciones.body = JSON.stringify({...datos,revision,confirmar_horario:true});
      cita = await solicitar(ruta,opciones);
    }
    guardado=true;
    if (cita.fecha) el("agenda-fecha").value = cita.fecha;
    mostrarEditorCita();
    m.textContent = mensajeExito;
    m.className = "mensaje exito";
    citasCargadas = null;
    await cargarAgenda(true);
  } catch(e) {
    m.textContent = e.message;
    m.className = "mensaje error";
    if (e.codigo === "cita_cambiada") await cargarAgenda(true);
  } finally {
    guardandoCita = false;
    controles.forEach(control => { control.disabled = false; });
    if(citaEnEdicion?.orden_id)for(const id of Object.values(camposVinculoCita))if(el(id))el(id).disabled=true;
    window.EG?.terminar(formulario,guardado);
  }
}

el("agenda-form").addEventListener("submit", async e => {
  e.preventDefault();
  if (guardandoCita) return;
  const cita = citaEnEdicion;
  const datos = leerCita();
  if (datos.estado === "Cancelada" && cita?.estado !== "Cancelada" &&
      !await confirmarAccionCita("Cancelar", datos)) return;
  await modificarAgenda(cita ? "PUT" : "POST", datos, cita?.id, cita ? "Cambios guardados." : "Cita añadida.");
});
el("agenda-salir-edicion").addEventListener("click", () => {
  if (!permitirAbandonarCita()) return;
  mostrarEditorCita();
  el("agenda-mensaje").textContent = "";
});
el("agenda-cancelar-cita").addEventListener("click", async () => {
  const cita = citaEnEdicion;
  if (cita && permitirAbandonarCita() && await confirmarAccionCita("Cancelar", cita)) {
    await modificarAgenda("PUT", {estado:"Cancelada"}, cita.id, "Cita cancelada.");
  }
});
el("agenda-eliminar-cita").addEventListener("click", async () => {
  const cita = citaEnEdicion;
  if (cita && permitirAbandonarCita() && await confirmarAccionCita("Eliminar definitivamente", cita)) {
    await modificarAgenda("DELETE", null, cita.id, "Cita eliminada.");
  }
});
actualizar().catch(console.error);
const ordenEnlace=new URLSearchParams(location.search).get("orden");
if (/^[1-9]\d*$/.test(ordenEnlace || "")) abrirOrden(ordenEnlace);
const clienteEnlace=new URLSearchParams(location.search).get("cliente");
if (/^[1-9]\d*$/.test(clienteEnlace || "") && document.body.dataset.perfil!=="laboratorio") {
  vista("clientes");
  abrirFicha(clienteEnlace);
}
