"use strict";

const elCatalogo = id => document.getElementById(id);
const ficha = elCatalogo("catalogo-ficha");
const form = elCatalogo("catalogo-form");
const admin = document.body.dataset.editar === "si";
const eurosCatalogo = new Intl.NumberFormat("es-ES", {style:"currency",currency:"EUR"});
const fechaCatalogo = new Intl.DateTimeFormat("es-ES", {dateStyle:"short",timeStyle:"short"});
const tarifaCampos = {publico:"Público",taller:"Talleres"};
const cambiosCampos = {precio_publico:"Público",precio_taller:"Talleres",iva:"IVA"};
const modalidades = {fijo:"Fijo",desde:"Desde",presupuesto:"Sujeto a presupuesto"};
let tarifa = "publico", servicioActual = null, consulta = 0, temporizador, peticion;
let categorias = [], subcategorias = [];

function textoCatalogo(tag, valor, clase) {
  const nodo = document.createElement(tag);
  nodo.textContent = valor;
  if (clase) nodo.className = clase;
  return nodo;
}

async function apiCatalogo(ruta, metodo = "GET", datos, signal) {
  const headers = metodo === "GET" ? {} : {
    "Content-Type":"application/json","X-CSRF-Token":document.querySelector('meta[name="csrf-token"]').content
  };
  const resp = await (window.EG?.peticion || fetch)("/api/catalogo/" + ruta,
    {method:metodo,headers,cache:"no-store",signal,body:datos===undefined ? undefined : JSON.stringify(datos)});
  if (resp.status === 401) location.replace("/acceso");
  const json = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error(json.error || "No se pudo completar la operación.");
  return json;
}

const importe = v => v === null ? "Sin determinar" : eurosCatalogo.format(v / 100);
const decimal = v => v === null ? "" : (v / 100).toFixed(2).replace(".",",");
const fechaLocal = v => fechaCatalogo.format(new Date(v.includes("T") ? v : v.replace(" ","T") + "Z"));
const mensaje = (id, texto, error = false) => {
  const nodo = elCatalogo(id);
  nodo.textContent = texto;
  nodo.classList.toggle("error",error);
};

function opcionesCatalogo(select, filas, vacio) {
  const previo = select.value;
  select.replaceChildren(new Option(vacio,""),...filas.map(f => new Option(f.nombre,f.id)));
  if ([...select.options].some(o => o.value === previo)) select.value = previo;
}

async function cargarCategorias() {
  ({categorias,subcategorias} = await apiCatalogo("categorias"));
  opcionesCatalogo(elCatalogo("catalogo-categoria"),categorias,"Todas");
  opcionesCatalogo(elCatalogo("ficha-categoria"),categorias,"Seleccionar categoría");
  if (admin) opcionesCatalogo(elCatalogo("catalogo-padre"),categorias,"Ninguna · crear categoría principal");
}

function cambiarSubcategorias() {
  const padre = Number(form.elements.categoria_id.value);
  opcionesCatalogo(elCatalogo("ficha-subcategoria"),subcategorias.filter(s => s.categoria_id === padre),"Sin subcategoría");
}

elCatalogo("ficha-categoria").addEventListener("change",cambiarSubcategorias);

function filtros() {
  const params = new URLSearchParams({tarifa,q:elCatalogo("catalogo-buscar").value,
    categoria:elCatalogo("catalogo-categoria").value,estado:elCatalogo("catalogo-estado").value,
    orden:elCatalogo("catalogo-orden").value});
  if (elCatalogo("catalogo-pendiente").checked) params.set("pendiente","1");
  return params;
}

function refrescar(demora = 0) {
  const turno = ++consulta;
  clearTimeout(temporizador);
  peticion?.abort();
  const params = filtros();
  for (const enlace of document.querySelectorAll("[data-exportar]")) {
    enlace.href = "/api/catalogo/tarifas." + enlace.dataset.exportar + "?" + params;
  }
  temporizador = setTimeout(async () => {
    peticion = new AbortController();
    try {
      const datos = await apiCatalogo("servicios?" + params,"GET",undefined,peticion.signal);
      if (turno !== consulta) return;
      elCatalogo("catalogo-lista").replaceChildren(...datos.map(pintarServicio));
      mensaje("catalogo-aviso",datos.length ? datos.length + (datos.length===1 ? " servicio" : " servicios")
        : "No hay servicios que coincidan.");
    } catch (e) {
      if (turno === consulta) mensaje("catalogo-aviso",e.message,true);
    }
  },demora);
}

function pintarServicio(servicio) {
  const fila = textoCatalogo("article","","catalogo-fila");
  const datos = textoCatalogo("div","");
  datos.append(textoCatalogo("p",
    [servicio.codigo,servicio.categoria,servicio.subcategoria,servicio.activo ? "Activo" : "Inactivo"].filter(Boolean).join(" · "),
    "detalle"));
  const nombre = textoCatalogo("button",servicio.nombre,"boton-texto");
  nombre.type = "button";
  nombre.addEventListener("click",() => abrirFicha(servicio));
  const titulo = textoCatalogo("h3","");
  titulo.append(nombre);
  datos.append(titulo,textoCatalogo("p",servicio.unidad_comercial + (servicio.observaciones && !servicio.activo ? " · " + servicio.observaciones : ""),"secundario"));
  if (servicio.referencia_comercial && servicio.referencia_comercial!==servicio.nombre)
    datos.append(textoCatalogo("p",servicio.referencia_comercial,"detalle"));
  if (servicio.origen_tarifa) datos.append(textoCatalogo("p","Orientativa · Pendiente de aprobación definitiva","detalle"));
  const campo = "precio_" + tarifa, base = servicio[campo], total = servicio["total_" + tarifa];
  const precio = textoCatalogo("div","");
  const etiqueta = modalidades[servicio.modalidad];
  precio.append(textoCatalogo("p",etiqueta + " · " + (base === null ? "Sin determinar" :
    importe(base) + " sin IVA · " + importe(total) + " con IVA"),
    base === null ? "catalogo-pendiente" : "catalogo-importe"));
  if (admin) {
    const rapido = textoCatalogo("form","","catalogo-precio");
    const rotulo = textoCatalogo("label","Precio sin IVA (€)");
    const entrada = document.createElement("input");
    entrada.value = decimal(base);
    entrada.inputMode = "decimal";
    entrada.maxLength = 12;
    entrada.placeholder = "Sin determinar";
    entrada.setAttribute("aria-label","Precio " + tarifaCampos[tarifa] + " de " + servicio.nombre);
    const boton = textoCatalogo("button","Guardar","boton-secundario");
    rotulo.append(entrada);
    rapido.append(rotulo,boton);
    rapido.addEventListener("submit",async e => {
      e.preventDefault();
      if (boton.disabled) return;
      boton.disabled = true;
      try {
        await apiCatalogo("servicios/" + servicio.id,"PUT",{revision:servicio.revision,[campo]:entrada.value.trim() || null});
        refrescar();
      } catch (error) { mensaje("catalogo-aviso",error.message,true); }
      finally { boton.disabled = false; }
    });
    precio.append(rapido);
  }
  fila.append(datos,precio);
  return fila;
}

async function abrirFicha(datos = null) {
  servicioActual = datos;
  form.reset();
  form.elements.activo.checked = Boolean(datos?.activo ?? true);
  for (const campo of ["codigo","nombre","categoria_id","descripcion","palabras","unidad","observaciones"]) {
    form.elements[campo].value = datos?.[campo] ?? "";
    form.elements[campo].disabled = !admin;
  }
  cambiarSubcategorias();
  form.elements.subcategoria_id.value = datos?.subcategoria_id ?? "";
  form.elements.iva.value = decimal(datos?.iva ?? 2100);
  form.elements.modalidad.value = datos?.modalidad || "fijo";
  for (const campo of ["precio_publico","precio_taller"]) form.elements[campo].value = decimal(datos?.[campo] ?? null);
  for (const control of form.querySelectorAll("input,textarea,select")) control.disabled = !admin;
  elCatalogo("catalogo-ficha-titulo").textContent = datos?.referencia_comercial || datos?.nombre || "Nuevo servicio";
  elCatalogo("catalogo-ficha-fechas").textContent = datos
    ? "ID " + datos.id + " · Creado " + fechaLocal(datos.creado) + " · Modificado " + fechaLocal(datos.modificado) : "";
  const origen = elCatalogo("catalogo-ficha-origen");
  origen.hidden = !datos?.origen_tarifa;
  origen.textContent = datos?.origen_tarifa
    ? "Tarifa orientativa · Pendiente de aprobación definitiva · " + datos.origen_tarifa + " · " + fechaLocal(datos.fecha_tarifa) : "";
  const condiciones = elCatalogo("catalogo-ficha-condiciones");
  condiciones.hidden = !datos?.condiciones_comerciales;
  condiciones.textContent = datos?.condiciones_comerciales || "";
  mensaje("catalogo-ficha-aviso","");
  pintarTotal();
  if (!ficha.open) ficha.showModal();
  if (!admin) return;
  const historial = elCatalogo("catalogo-historial");
  historial.classList.toggle("oculto",!datos);
  historial.open = false;
  elCatalogo("catalogo-cambios").replaceChildren();
  if (!datos) return;
  try {
    const filas = await apiCatalogo("servicios/" + datos.id + "/historial");
    if (servicioActual !== datos) return;
    elCatalogo("catalogo-cambios").replaceChildren(...(filas.length ? filas.map(f => {
      const valor = v => f.campo === "iva" ? v === null ? "Sin determinar" : decimal(v) + " %" : importe(v);
      return textoCatalogo("li",fechaLocal(f.fecha) + " · " + (f.usuario || "Sistema") + " · " + cambiosCampos[f.campo]
        + " · " + valor(f.anterior) + " → " + valor(f.nuevo));
    }) : [textoCatalogo("li","Sin cambios de precio registrados.")]));
  } catch (error) {
    if (servicioActual === datos) mensaje("catalogo-ficha-aviso",error.message,true);
  }
}

function centimosFormulario(valor) {
  const partes = /^(\d{1,9})(?:[,.](\d{1,2}))?$/.exec(valor.trim());
  return partes ? Number(partes[1])*100 + Number((partes[2] || "").padEnd(2,"0")) : null;
}

function pintarTotal() {
  const iva = centimosFormulario(form.elements.iva.value);
  for (const t of Object.keys(tarifaCampos)) {
    const base=centimosFormulario(form.elements["precio_" + t].value);
    elCatalogo("ficha-total-" + t).textContent=base === null ? "Sin determinar" :
      iva === null || iva > 10000 ? "Revisa el IVA" : importe(base + Math.floor((base * iva + 5000) / 10000)) + " con IVA";
  }
}

form.addEventListener("input",pintarTotal);
form.addEventListener("submit",async e => {
  e.preventDefault();
  if (!admin || e.submitter.disabled) return;
  if(window.EG && !EG.comenzar(form))return;
  let guardado=false;
  const datos = Object.fromEntries(new FormData(form));
  datos.categoria_id=Number(datos.categoria_id);
  datos.subcategoria_id=Number(datos.subcategoria_id) || null;
  datos.activo=form.elements.activo.checked;
  const id = servicioActual?.id;
  if (id) datos.revision=servicioActual.revision;
  e.submitter.disabled=true;
  try {
    await apiCatalogo("servicios" + (id ? "/" + id : ""),id ? "PUT" : "POST",datos);
    guardado=true;
    ficha.close();
    refrescar();
  } catch (error) { mensaje("catalogo-ficha-aviso",error.message,true); }
  finally { e.submitter.disabled=false; window.EG?.terminar(form,guardado); }
});

for (const boton of document.querySelectorAll("[data-cerrar]")) {
  boton.addEventListener("click",() => {
    const cerrar=()=>boton.closest("dialog").close();
    window.EG ? EG.proteger(cerrar) : cerrar();
  });
}
for (const boton of document.querySelectorAll("[data-tarifa]")) {
  boton.addEventListener("click",() => {
    tarifa=boton.dataset.tarifa;
    for (const t of document.querySelectorAll("[data-tarifa]")) {
      t.setAttribute("aria-pressed",String(t===boton));
      t.classList.toggle("boton-principal",t===boton);
      t.classList.toggle("boton-secundario",t!==boton);
    }
    refrescar();
  });
}
elCatalogo("catalogo-buscar").addEventListener("input",() => refrescar(120));
for (const id of ["catalogo-categoria","catalogo-estado","catalogo-orden","catalogo-pendiente"]) {
  elCatalogo(id).addEventListener("change",() => refrescar());
}
elCatalogo("catalogo-nuevo")?.addEventListener("click",() => abrirFicha());
elCatalogo("catalogo-nueva-categoria")?.addEventListener("click",() => {
  elCatalogo("catalogo-form-categoria").reset();
  mensaje("catalogo-categoria-aviso","");
  elCatalogo("catalogo-modal-categoria").showModal();
});
elCatalogo("catalogo-form-categoria")?.addEventListener("submit",async e => {
  e.preventDefault();
  if (e.submitter.disabled) return;
  const datos = Object.fromEntries(new FormData(e.target));
  datos.categoria_id = Number(datos.categoria_id) || null;
  e.submitter.disabled = true;
  try {
    await apiCatalogo("categorias","POST",datos);
    await cargarCategorias();
    elCatalogo("catalogo-modal-categoria").close();
    refrescar();
  } catch (error) { mensaje("catalogo-categoria-aviso",error.message,true); }
  finally { e.submitter.disabled = false; }
});
cargarCategorias().then(() => refrescar()).catch(e => mensaje("catalogo-aviso",e.message,true));
