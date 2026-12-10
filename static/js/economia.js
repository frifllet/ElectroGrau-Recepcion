"use strict";
const $e = id => document.getElementById(id);
const csrfEco = document.querySelector('meta[name=csrf-token]').content;
const moneda = new Intl.NumberFormat("es-ES",{style:"currency",currency:"EUR"});
const hoyEco = new Intl.DateTimeFormat("sv-SE").format(new Date());
const tiposCliente = [["*","Todos"],["particular","Particular"],["taller","Taller"],["empresa","Empresa"]];
let opcionesEco, vistaEco, previaEco, intentoCobro;
let ordenValorada, permiteAjustar = false, turnoValoracion = 0, turnoServicio = 0, esperaServicio;
let materialesValoracion=[];
let pendientesEco=[], facturasEco=[], gastosEco=[], remesaEco=[];

async function eco(ruta, metodo="GET", datos, headers={}) {
  if(metodo!=="GET")headers["X-CSRF-Token"]=csrfEco;
  const multipart=datos instanceof FormData;
  if(datos && !multipart)headers["Content-Type"]="application/json";
  const respuesta=await (window.EG?.peticion || fetch)("/api/economia/"+ruta,{method:metodo,headers,cache:"no-store",
    body:datos ? (multipart ? datos : JSON.stringify(datos)) : undefined});
  if(respuesta.status===401)location.replace("/acceso");
  const json=await respuesta.json().catch(()=>({}));
  if(!respuesta.ok)throw new Error(json.error || "No se pudo completar la operación.");
  return json;
}
const textoEco=(tag,valor,clase)=>{
  const e=document.createElement(tag);e.textContent=valor;if(clase)e.className=clase;return e;
};
const avisoEco=(mensaje,error=false)=>{
  const e=$e("eco-aviso");e.textContent=mensaje;e.className="mensaje "+(error ? "error":"exito");
};
const dinero=valor=>valor===null || valor===undefined ? "Sin valorar" : moneda.format(valor/100);
const desglose=fila=>"Base "+dinero(fila.base)+" · IVA "+dinero(fila.iva)+" · Total "+dinero(fila.total);
function opciones(id, filas) {
  const e=$e(id);if(!e)return;
  const previa=e.value;
  e.replaceChildren(...filas.map(([v,t])=>new Option(t,v)));
  if(filas.some(([v])=>String(v)===previa))e.value=previa;
}
function listaEco(id, filas){
  $e(id).replaceChildren(...(filas.length ? filas : ["Sin registros."]).map(l=>textoEco("li",l)));
}
function enlaceEco(texto,url){
  const a=textoEco("a",texto,"boton-secundario");
  a.href="/api/economia/"+url;return a;
}
function parametros(form){
  const q=new URLSearchParams(new FormData(form));
  for(const [k,v] of [...q])if(!v || v==="*")q.delete(k);
  return q;
}
function enviar(id,funcion){
  const form=$e(id);if(!form)return;
  form.addEventListener("submit",async e=>{
    e.preventDefault();
    const boton=form.querySelector('button[type="submit"]');
    if(boton.disabled)return;
    if(window.EG && !EG.comenzar(form))return;
    let guardado=false;
    boton.disabled=true;avisoEco("Procesando…");
    try {guardado=(await funcion(form))!==false; if(guardado)avisoEco("Operación completada.");}
    catch(error){avisoEco(error.message,true);}
    finally{boton.disabled=false;window.EG?.terminar(form,guardado);}
  });
}
function accion(id,funcion){
  $e(id)?.addEventListener("click",async e=>{
    try{await funcion(e);}
    catch(error){avisoEco(error.message,true);}
  });
}
const leer=form=>Object.fromEntries(new FormData(form));
const guardar=(ruta,datos,metodo="POST")=>eco(ruta,metodo,datos);
const nombreCliente=id=>opcionesEco.clientes.find(c=>c.id===id)?.nombre || "";
for(const id of ["pref-cliente","trabajos-cliente","mandato-cliente","informe-cliente"]){
  const campo=$e(id+"-buscar");
  if(!campo)continue;
  const valor=$e(id), historial=$e(id+"-historial");
  const quitar=()=>{
    valor.value="";
    historial.classList.add("oculto");
  };
  new SelectorCliente(campo,{
    obligatorio:!["trabajos-cliente","informe-cliente"].includes(id),
    registrado:true,
    cambiar:quitar,
    seleccionar:cliente=>{
      valor.value=cliente.id;
      historial.href="/?cliente="+cliente.id;
      historial.classList.remove("oculto");
      valor.dispatchEvent(new Event("change"));
    }
  });
  campo.form.addEventListener("reset",quitar);
}
function formatos(contenedor,ruta,filtro=""){
  contenedor.append(...["pdf","csv","xlsx"].map(f=>enlaceEco(f.toUpperCase(),ruta+"."+f+filtro)));
}
async function cargarInforme(){
  const q=parametros($e("eco-filtro-informe"));
  const dato=await eco("informe?"+q);
  listaEco("eco-resumen",[
    "Pendiente de facturar · "+desglose(dato.por_facturar),
    "Pendiente de cobro · "+dinero(dato.por_cobrar),
    "Cobrado en el periodo · "+dinero(dato.cobrado),
    "Gastos del periodo · "+desglose(dato.total_gastos),
    "Trabajos pendientes de facturar · "+dato.pendientes.length
  ]);
  const cierre=$e("eco-cierre");
  cierre.replaceChildren();
  for(const [clave,titulo,detalle] of [
    ["pendientes","Trabajos pendientes de facturar",f=>f.numero+" · "+f.nombre+" · "+dinero(f.total)],
    ["preparadas","Liquidaciones preparadas",f=>"#"+f.id+" · "+f.nombre+" · "+dinero(f.total)],
    ["emitidas","Facturas registradas",f=>f.factura+" · "+f.nombre+" · "+dinero(f.total)],
    ["pendientes_cobro","Facturas pendientes de cobro",f=>f.factura+" · "+f.nombre+" · "+dinero(f.saldo)],
    ["cobros","Cobros registrados",f=>f.fecha+" · "+(f.factura || "Anticipo")+" · "+dinero(f.importe)],
    ["gastos","Gastos del periodo",f=>f.fecha+" · "+f.proveedor+" · "+dinero(f.total)],
    ["gastos_gestoria","Gastos pendientes de entregar a gestoría",f=>f.factura+" · "+f.proveedor],
  ]){
    const filas=dato[clave];
    const ul=document.createElement("ul");
    if (!filas.length) ul.append(textoEco("li","Sin registros."));
    for (const fila of filas) {
      const li=textoEco("li",detalle(fila));
      if(clave==="pendientes"){
        const enlace=textoEco("a","Abrir orden","boton-secundario");
        enlace.href="/?orden="+fila.id;
        li.append(" ",enlace);
      }
      if(clave==="preparadas"){
        const trabajos=botonesEco.find(b=>b.dataset.economia==="liquidaciones");
        if(trabajos){
          const boton=textoEco("button","Abrir liquidación","boton-secundario");
          boton.type="button";
          boton.addEventListener("click",()=>{liquidacionPendiente=fila.id;trabajos.click();});
          li.append(" ",boton);
        }
      }
      const cobros=botonesEco.find(b=>b.dataset.economia==="cobros");
      if (clave==="pendientes_cobro" && cobros) {
        const boton=textoEco("button","Registrar cobro","boton-secundario");
        boton.type="button";
        boton.addEventListener("click",()=>{ liquidacionCobroPendiente=fila.id; cobros.click(); });
        li.append(" ",boton);
      }
      ul.append(li);
    }
    const enlaces=textoEco("div","","acciones-orden");
    const filtro=new URLSearchParams(q);
    filtro.set("seccion",clave);
    formatos(enlaces,"informe","?"+filtro);
    cierre.append(textoEco("h3",titulo),enlaces,ul);
  }
  $e("eco-exportar-cierre").replaceChildren();
  formatos($e("eco-exportar-cierre"),"informe","?"+q);
}
enviar("eco-filtro-informe",cargarInforme);

function lineaEco(datos={}, servicio=datos.catalogo){
  const f=document.createElement("fieldset");
  f.className="cuadricula";
  if(datos.material){
    f.dataset.movimiento=datos.material.id;
    const coste=datos.material.coste ?? datos.material.precio;
    f.append(textoEco("legend","Consumo de inventario · #"+datos.material.id+
      (coste==null ? " · Coste sin determinar" : " · Coste unitario interno: "+coste+" €")));
  }
  if(servicio){
    f.dataset.servicio=servicio.servicio_id;
    f.dataset.revision=servicio.revision;
    f.dataset.tarifa=servicio.tarifa;
    f.dataset.linea=servicio.linea || "";
    const modalidad={desde:"Desde",presupuesto:"Sujeto a presupuesto"}[servicio.modalidad];
    f.append(textoEco("legend",[servicio.codigo,servicio.unidad,
      servicio.tarifa==="taller" ? "Venta a talleres" : "Venta al público",
      modalidad,servicio.orientativa ? "Orientativa" : ""].filter(Boolean).join(" · ")));
  }
  const campos=[["tipo","Tipo",datos.tipo || opcionesEco.tipos[0]],
    ["concepto","Concepto",datos.concepto || ""],["cantidad","Cantidad",datos.cantidad || "1"],
    ["precio","Precio unitario",datos.precio ?? ""],["descuento","Descuento %",datos.descuento ?? "0"],["tasa","IVA %",datos.tasa ?? "0"]];
  for(const [k,t,v] of campos){
    const label=textoEco("label",t);
    const input=document.createElement(k==="tipo"?"select":"input");
    if(k==="tipo")input.append(...opcionesEco.tipos.map(o=>new Option(o,o)));
    else {input.maxLength=k==="concepto"?300:15;if(k!=="concepto")input.inputMode="decimal";}
    input.name=k;input.value=v;input.required=true;
    if(servicio && (["concepto","tasa"].includes(k) ||
       k==="precio" && !permiteAjustar && (servicio.linea || servicio.precio!==null))) input.readOnly=true;
    if(k==="precio" && servicio?.precio===null && !datos.precio)input.placeholder="Sin determinar · introduce el importe";
    label.append(input);f.append(label);
  }
  const b=textoEco("button","Quitar concepto","boton-secundario");
  b.type="button";b.addEventListener("click",()=>f.remove());
  f.append(b);$e("eco-lineas").append(f);
}
async function cargarValoracion(){
  const orden=$e("valor-orden").value;
  if(!orden)return;
  const turno=++turnoValoracion;
  const v=await eco("ordenes/"+orden);
  if(turno!==turnoValoracion || $e("valor-orden").value!==orden)return;
  ordenValorada=orden;
  permiteAjustar=v.ajustar;
  cerrarServicios();
  $e("eco-lineas").replaceChildren();
  (v.lineas.length?v.lineas:[{}]).forEach(linea=>lineaEco(linea));
  $e("valor-notas").value=v.observaciones || "";
  materialesValoracion=v.materiales || [];
  opciones("valor-material",[["","Seleccionar consumo"],...materialesValoracion.map(m=>[m.id,m.concepto+" · "+m.cantidad])]);
  const inventario=$e("eco-inventario");
  if(inventario){
    inventario.href="/compras-inventario?orden="+orden;
    inventario.classList.toggle("oculto",v.bloqueada || !opcionesEco.movimientos);
  }
  for(const e of $e("eco-valor-form").querySelectorAll("#eco-lineas input,#eco-lineas select,#eco-lineas button,#valor-notas,#valor-servicio,#eco-linea,#valor-material,#eco-material,button[type=submit]"))e.disabled=v.bloqueada;
  if(v.total!==undefined)avisoEco(desglose(v)+(v.bloqueada?" · Incluida en una liquidación.":""));
}
function cerrarServicios(){
  ++turnoServicio;
  clearTimeout(esperaServicio);
  const lista=$e("valor-coincidencias");
  if(!lista)return;
  lista.hidden=true;
  lista.replaceChildren();
  $e("valor-servicio").setAttribute("aria-expanded","false");
}
function buscarServicios(){
  cerrarServicios();
  const campo=$e("valor-servicio"), aviso=$e("valor-servicio-aviso");
  const q=campo.value.trim();
  aviso.textContent="";
  if(!q)return;
  if(ordenValorada!==$e("valor-orden").value || !ordenValorada){
    aviso.textContent="Carga la valoración de la orden antes de elegir un servicio.";
    return;
  }
  const turno=turnoServicio;
  esperaServicio=setTimeout(async()=>{
    try {
      const datos=await eco("ordenes/"+ordenValorada+"/servicios?"+new URLSearchParams({q}));
      if(turno!==turnoServicio)return;
      const lista=$e("valor-coincidencias");
      for(const s of datos.servicios){
        const manual=s.modalidad==="presupuesto" || s.precio===null;
        const boton=textoEco("button",s.codigo+" · "+s.nombre+" · "+
          (s.modalidad==="presupuesto" ? "Sujeto a presupuesto" : s.precio===null ? "Sin determinar" :
            (s.modalidad==="desde" ? "Desde " : "")+moneda.format(Number(s.precio))+" sin IVA")+
          (s.orientativa ? " · Orientativa" : ""));
        boton.type="button";
        boton.addEventListener("click",()=>{
          const lineas=$e("eco-lineas").querySelectorAll("fieldset");
          if(lineas.length===1 && !lineas[0].dataset.servicio &&
             !lineas[0].querySelector('[name="concepto"]').value.trim() &&
             !lineas[0].querySelector('[name="precio"]').value.trim())lineas[0].remove();
          lineaEco({concepto:s.concepto,precio:manual ? null : s.precio,tasa:s.tasa,tipo:s.unidad.startsWith("hora")?"mano de obra":"servicio"},
              manual ? {...s,precio:null} : s);
          campo.value="";
          cerrarServicios();
          aviso.textContent=[manual ? "Introduce el precio manual para esta orden." : "",s.condiciones].filter(Boolean).join(" ");
          const linea=$e("eco-lineas").lastElementChild;
          linea.querySelector(manual ? '[name="precio"]' : '[name="cantidad"]').focus();
        });
        lista.append(boton);
      }
      lista.hidden=!datos.servicios.length;
      campo.setAttribute("aria-expanded",String(!lista.hidden));
      if(lista.hidden)aviso.textContent="No hay servicios activos que coincidan.";
    } catch (error) {
      if(turno===turnoServicio)aviso.textContent=error.message;
    }
  },120);
}
$e("valor-servicio")?.addEventListener("input",buscarServicios);
$e("valor-servicio")?.addEventListener("keydown",e=>{
  if(e.key==="Escape")cerrarServicios();
  if(e.key==="ArrowDown")$e("valor-coincidencias").querySelector("button")?.focus();
  if(e.key==="Enter" && !$e("valor-coincidencias").hidden){
    e.preventDefault();
    $e("valor-coincidencias").querySelector("button")?.click();
  }
});
$e("valor-orden")?.addEventListener("change",cerrarServicios);
document.addEventListener("pointerdown",e=>{
  if(!e.target.closest(".economia-catalogo"))cerrarServicios();
});
async function cargarPreferencia(){
  const id=$e("pref-cliente").value;
  if(!id)return;
  const d=await eco("clientes/"+id);
  if($e("pref-cliente").value!==id)return;
  for(const k of ["modo","forma","plazo"])$e("pref-"+k).value=d[k];
}
accion("eco-orden-cargar",cargarValoracion);
accion("eco-linea",()=>lineaEco());
accion("eco-material",()=>{
  const m=materialesValoracion.find(x=>x.id===Number($e("valor-material").value));
  if(!m || ordenValorada!==$e("valor-orden").value)return;
  if($e("eco-lineas").querySelector('[data-movimiento="'+m.id+'"]'))throw new Error("Ese consumo ya está en la valoración.");
  const lineas=$e("eco-lineas").querySelectorAll("fieldset");
  if(lineas.length===1 && !lineas[0].querySelector('[name="concepto"]').value.trim())lineas[0].remove();
  lineaEco({tipo:"material",concepto:m.concepto,cantidad:m.cantidad,material:m});
});
$e("pref-cliente")?.addEventListener("change",()=>cargarPreferencia().catch(e=>avisoEco(e.message,true)));
enviar("eco-valor-form",async form=>{
  if(!ordenValorada || ordenValorada!==$e("valor-orden").value)throw new Error("Carga la valoración de la orden actual antes de guardarla.");
  const orden=ordenValorada;
  const lineas=[...form.querySelectorAll("fieldset")].map(f=>{
    const linea=Object.fromEntries([...f.querySelectorAll("[name]")].map(x=>[x.name,x.value]));
    if(f.dataset.movimiento)linea.movimiento_id=Number(f.dataset.movimiento);
    return f.dataset.servicio ? {...linea,servicio_id:Number(f.dataset.servicio),
      catalogo_revision:Number(f.dataset.revision),catalogo_linea:f.dataset.linea || null,catalogo_tarifa:f.dataset.tarifa} : linea;
  });
  const dato=await guardar("ordenes/"+orden,{lineas,observaciones:$e("valor-notas").value},"PUT");
  if(orden!==ordenValorada || orden!==$e("valor-orden").value)return;
  if(dato.lineas){
    $e("eco-lineas").replaceChildren();
    for(const linea of dato.lineas)lineaEco(linea);
  }
  $e("eco-valor-form").querySelector("output")?.remove();
  $e("eco-valor-form").append(textoEco("output",desglose(dato)));
});
enviar("eco-preferencias",form=>{
  const d=leer(form);return guardar("clientes/"+d.cliente,{modo:d.modo,forma:d.forma,plazo:Number(d.plazo)},"PUT");
});

function limpiarPrevia(){
  previaEco=null;$e("eco-previa").replaceChildren();$e("eco-confirmar").classList.add("oculto");
}
async function cargarTrabajos(){
  pendientesEco=await eco("pendientes?"+parametros($e("eco-filtro-trabajos")));
  const e=$e("eco-trabajos");
  e.replaceChildren();
  for(const f of pendientesEco){
    const label=textoEco("label","");
    const c=document.createElement("input");c.type="checkbox";c.value=f.id;c.disabled=f.total===null;
    label.append(c,f.numero+" · "+f.fecha+" · "+f.nombre+" · "+dinero(f.total));e.append(label);
  }
  if(!pendientesEco.length)e.append(textoEco("p","No hay trabajos pendientes con estos filtros."));
  limpiarPrevia();
}
let liquidacionPendiente=null;
async function cargarLiquidaciones(){
  facturasEco=await eco("liquidaciones");
  const lista=$e("eco-lista-liquidaciones");lista.replaceChildren();
  for(const f of facturasEco){
    const fila=textoEco("article","", "orden");
    fila.append(textoEco("strong","#"+f.id+" · "+f.nombre+" · "+f.estado),textoEco("p",desglose(f)));
    if(f.factura)fila.append(textoEco("p","Factura de gestoría "+f.factura+" · "+f.fecha_factura));
    const acciones=textoEco("div","","acciones-orden");
    formatos(acciones,"liquidaciones/"+f.id);
    if(f.archivo)acciones.append(enlaceEco("PDF de gestoría","documentos/liquidaciones/"+f.id));
    fila.append(acciones);lista.append(fila);
  }
  opciones("factura-liquidacion",facturasEco.filter(f=>!f.archivo).map(f=>[f.id,"#"+f.id+" · "+f.nombre]));
  if(liquidacionPendiente){
    $e("factura-liquidacion").value=liquidacionPendiente;
    liquidacionPendiente=null;
    $e("factura-liquidacion").focus();
  }
  mostrarFacturaActual();
}
enviar("eco-filtro-trabajos",cargarTrabajos);
$e("eco-liquidacion-form")?.addEventListener("change",limpiarPrevia);
accion("eco-todos",()=>{for(const c of $e("eco-trabajos").querySelectorAll("input:not(:disabled)"))c.checked=true;limpiarPrevia();});
enviar("eco-liquidacion-form",async ()=>{
  const ordenes=[...$e("eco-trabajos").querySelectorAll("input:checked")].map(c=>Number(c.value));
  const datos={ordenes,periodo:$e("liquidacion-periodo").value};
  const forma=$e("liquidacion-forma").value,plazo=$e("liquidacion-plazo").value;
  if(forma)datos.forma=forma;
  if(plazo!=="")datos.plazo=Number(plazo);
  const {propuesta,token}=await guardar("liquidaciones/previsualizar",datos);
  previaEco={...datos,token};
  const vista=$e("eco-previa");
  vista.replaceChildren(textoEco("h3","Propuesta interna para gestoría"),
    textoEco("p",propuesta.cliente.nombre+" · "+propuesta.forma+" · "+desglose(propuesta)));
  for(const f of propuesta.trabajos){
    vista.append(textoEco("p",f.numero+" · "+f.fecha+" · "+desglose(f)));
    for(const l of f.lineas)vista.append(textoEco("p",l.concepto+" · "+desglose(l),"detalle"));
  }
  $e("eco-confirmar").classList.remove("oculto");
});
accion("eco-confirmar",async e=>{
  const boton=e.currentTarget,datos=previaEco;
  if(!datos || boton.disabled)return;
  boton.disabled=true;
  try {await guardar("liquidaciones",datos);await Promise.all([cargarTrabajos(),cargarLiquidaciones()]);avisoEco("Liquidación preparada.");}
  finally {boton.disabled=false;}
});
enviar("eco-factura",async form=>{
  const datos=new FormData(form),id=datos.get("liquidacion");
  if(!id)throw new Error("Selecciona una liquidación.");
  await guardar("liquidaciones/"+id+"/factura",datos);
  form.reset();await cargarLiquidaciones();
});
function mostrarFacturaActual(){
  const f=facturasEco.find(x=>x.id===Number($e("factura-liquidacion").value));
  $e("factura-factura").value=f?.factura||"";$e("factura-fecha").value=f?.fecha_factura||hoyEco;
}
$e("factura-liquidacion")?.addEventListener("change",mostrarFacturaActual);

async function cargarMovimientos(){
  const id=$e("cobro-liquidacion").value;
  const datos=id ? await eco("liquidaciones/"+id+"/cobros") : [];
  listaEco("eco-movimientos",datos.map(f=>f.fecha+" · "+dinero(f.importe)+" · "+f.forma+" · "+f.referencia));
}
let liquidacionCobroPendiente=null;
async function cargarCobros(){
  const datos=await eco("cobros?incluir_preparadas=1");
  const etiqueta = f => (f.factura || "Liquidación "+f.id)+" · "+f.nombre;
  listaEco("eco-saldos",datos.map(f=>etiqueta(f)+" · "+f.estado+" · Cobrado "+dinero(f.cobrado)+
    " · Saldo "+dinero(f.saldo)+(f.vence ? " · Vence "+f.vence : "")));
  opciones("cobro-liquidacion",datos.map(f=>[f.id,etiqueta(f)]));
  if (liquidacionCobroPendiente && datos.some(f=>f.id===liquidacionCobroPendiente)) {
    $e("cobro-liquidacion").value=liquidacionCobroPendiente;
    $e("cobro-importe").focus();
  }
  liquidacionCobroPendiente=null;
  await cargarMovimientos();
}
$e("cobro-liquidacion")?.addEventListener("change",()=>cargarMovimientos().catch(e=>avisoEco(e.message,true)));
enviar("eco-cobro",async form=>{
  const d={...leer(form),anticipo:form.elements.anticipo.checked},huella=JSON.stringify(d);
  if(intentoCobro?.huella!==huella)intentoCobro={huella,clave:crypto.randomUUID()};
  await eco("liquidaciones/"+d.liquidacion+"/cobros","POST",d,{"Idempotency-Key":intentoCobro.clave});
  intentoCobro=null;form.importe.value="";await cargarCobros();
});

async function cargarGastos(){
  gastosEco=await eco("gastos");
  const lista=$e("eco-lista-gastos");lista.replaceChildren();
  for(const f of gastosEco){
    const li=textoEco("li",f.fecha+" · "+f.proveedor+" · "+f.factura+" · "+desglose(f)+
      " · "+(f.pagado?"Pagado":"Pendiente de pago")+" · "+(f.gestoria?"Entregado":"Pendiente de gestoría"));
    if(f.archivo)li.append(enlaceEco("PDF","documentos/gastos/"+f.id));
    if (opcionesEco.compras_gestion) {
      const enlace=textoEco("a","Abrir ficha en Compras","boton-secundario");
      enlace.href="/compras-inventario?area=facturas&factura="+f.id;
      li.append(" ",enlace);
    }
    lista.append(li);
  }
  opciones("estado-gasto",gastosEco.map(f=>[f.id,f.proveedor+" · "+f.factura]));
  mostrarEstadoGasto();
}
function mostrarEstadoGasto(){
  const form=$e("eco-gasto-estado"),f=gastosEco.find(g=>g.id===Number(form.gasto.value));
  form.pagado.checked=Boolean(f?.pagado);form.gestoria.checked=Boolean(f?.gestoria);
}
$e("estado-gasto")?.addEventListener("change",mostrarEstadoGasto);
for(const [boton,id] of [["eco-nuevo-gasto","eco-gasto"],["eco-editar-estado-gasto","eco-gasto-estado"]])
  $e(boton)?.addEventListener("click",()=>{$e(id).hidden=false;$e(id).querySelector("input,select")?.focus();});
for(const boton of document.querySelectorAll("[data-cerrar-gasto]"))boton.addEventListener("click",()=>{boton.form.reset();boton.form.hidden=true;});
enviar("eco-gasto",async form=>{await guardar("gastos",new FormData(form));form.reset();form.hidden=true;await cargarGastos();});
enviar("eco-gasto-estado",async form=>{
  await guardar("gastos/"+form.gasto.value,{pagado:form.pagado.checked,gestoria:form.gestoria.checked},"PUT");
  form.hidden=true;
  await cargarGastos();
});

async function cargarBanco(){
  const [mandatos,remesas]=await Promise.all([eco("mandatos"),eco("remesas")]);
  listaEco("eco-lista-mandatos",mandatos.map(m=>m.referencia+" · "+nombreCliente(m.cliente_id)+" · "+m.esquema+" · "+m.estado+" · IBAN …"+m.ultimos));
  const lista=$e("eco-lista-remesas");lista.replaceChildren();
  for(const r of remesas){
    const detalle=document.createElement("details");
    const lineas=document.createElement("ul");
    detalle.append(textoEco("summary","#"+r.id+" · "+r.fecha+" · "+r.recibos+" recibos · "+dinero(r.total)),lineas);
    detalle.addEventListener("toggle",async ()=>{
      if(!detalle.open || lineas.childElementCount)return;
      try{
        const filas=await eco("remesas/"+r.id);
        lineas.append(...filas.map(f=>textoEco("li",f.factura+" · "+f.mandato+" · IBAN …"+f.iban+" · "+
                       f.vencimiento+" · "+dinero(f.importe))));
      }catch(error){avisoEco(error.message,true);}
    });
    const li=document.createElement("li");li.append(detalle);lista.append(li);
  }
  opciones("cambio-mandato",mandatos.map(m=>[m.id,m.referencia]));
  await cargarCandidatasRemesa();
}
async function cargarCandidatasRemesa(){
  const fecha=$e("remesa-fecha").value;
  const datos=await eco("remesas/candidatas?fecha="+encodeURIComponent(fecha));
  if(fecha!==$e("remesa-fecha").value)return;
  facturasEco=datos;
  opciones("remesa-liquidacion",facturasEco.map(f=>[f.id,f.factura+" · "+f.cliente+" · "+dinero(f.saldo)+" · vence "+f.vence]));
  cargarMandatosRemesa();
}
function cargarMandatosRemesa(){
  const f=facturasEco.find(x=>x.id===Number($e("remesa-liquidacion").value));
  const mandatos=f?.mandatos || [];
  opciones("remesa-mandato",[["","Seleccionar autorización"],...mandatos.map(m=>[m.id,m.referencia+" · IBAN …"+m.ultimos])]);
  if(mandatos.length===1)$e("remesa-mandato").value=mandatos[0].id;
}
$e("remesa-liquidacion")?.addEventListener("change",cargarMandatosRemesa);
$e("remesa-fecha")?.addEventListener("change",()=>{
  remesaEco=[];
  $e("eco-remesa-lineas").replaceChildren();
  cargarCandidatasRemesa().catch(e=>avisoEco(e.message,true));
});
enviar("eco-mandato",async form=>{
  const d=leer(form);form.iban.value="";
  await guardar("mandatos",{...d,cliente_id:Number(d.cliente)});form.reset();await cargarBanco();
});
enviar("eco-mandato-estado",async form=>{
  const d=leer(form);await guardar("mandatos/"+d.mandato,{estado:d.estado},"PUT");await cargarBanco();
});
accion("eco-remesa-agregar",()=>{
  const liquidacion=Number($e("remesa-liquidacion").value),mandato=Number($e("remesa-mandato").value);
  if(!liquidacion || !mandato)throw new Error("Selecciona factura y mandato.");
  if(remesaEco.some(l=>l.liquidacion===liquidacion))throw new Error("Factura ya seleccionada.");
  remesaEco.push({liquidacion,mandato});
  listaEco("eco-remesa-lineas",remesaEco.map(l=>facturasEco.find(f=>f.id===l.liquidacion)?.factura || "#"+l.liquidacion));
});
enviar("eco-remesa",async form=>{
  const fecha=form.fecha.value;
  if(!remesaEco.length)throw new Error("Añade al menos una factura a la propuesta.");
  const total=remesaEco.reduce((importe,l)=>importe+(facturasEco.find(f=>f.id===l.liquidacion)?.saldo || 0),0);
  if(!confirm("¿Guardar una propuesta interna de "+remesaEco.length+" recibos por "+dinero(total)+"?"))return false;
  await guardar("remesas",{fecha,lineas:remesaEco});remesaEco=[];$e("eco-remesa-lineas").replaceChildren();await cargarBanco();
});

const botonesEco=[...document.querySelectorAll("[data-economia]")];
const cargasEco={
  informes:cargarInforme,valoracion:()=>Promise.all([cargarValoracion(),cargarPreferencia()]),
  liquidaciones:()=>Promise.all([cargarTrabajos(),cargarLiquidaciones()]),cobros:cargarCobros,
  gastos:cargarGastos,banco:cargarBanco
};
for(const boton of botonesEco)boton.addEventListener("click",()=>{
  if(!opcionesEco)return;
  vistaEco=boton.dataset.economia;
  for(const b of botonesEco){
    const actual=b===boton;
    b.setAttribute("aria-pressed",actual);
    b.classList.toggle("boton-principal",actual);b.classList.toggle("boton-secundario",!actual);
    $e("eco-"+b.dataset.economia).classList.toggle("oculto",!actual);
  }
  avisoEco("");cargasEco[vistaEco]().catch(e=>avisoEco(e.message,true));
});
async function iniciarEconomia(){
  opcionesEco=await eco("opciones");
  for(const id of ["informe-tipo","trabajos-tipo"])opciones(id,tiposCliente);
  opciones("liquidacion-forma",[["","Usar la habitual"],...opcionesEco.formas.map(f=>[f,f])]);
  for(const id of ["pref-forma","cobro-forma"])opciones(id,opcionesEco.formas.map(f=>[f,f]));
  opciones("valor-orden",opcionesEco.ordenes.map(o=>[o.id,o.numero+" · "+nombreCliente(o.cliente_id)]));
  for(const id of ["informe-mes","liquidacion-periodo"])if($e(id))$e(id).value=hoyEco.slice(0,7);
  for(const id of ["factura-fecha","cobro-fecha","gasto-fecha","mandato-firma","remesa-fecha"])if($e(id))$e(id).value=hoyEco;
  const parametros=new URLSearchParams(location.search);
  const orden=parametros.get("orden");
  const apartado=botonesEco.find(b=>b.dataset.economia===parametros.get("apartado"));
  const valorar=botonesEco.find(b=>b.dataset.economia==="valoracion");
  if(orden && valorar){$e("valor-orden").value=orden;valorar.click();}
  else (apartado || botonesEco[0])?.click();
}
if($e("tab-valoracion")){
  const form=$e("eco-valor-form");
  let cargaIntegrada=0;
  document.addEventListener("valoracion-orden",async ({detail})=>{
    const turno=++cargaIntegrada;
    const campo=$e("valor-orden");
    if(campo.value===String(detail) && ordenValorada===campo.value)return;
    form.hidden=true;
    form.querySelector("output")?.remove();
    campo.value=String(detail);
    avisoEco("Cargando valoración…");
    try {
      opcionesEco ||= await eco("opciones");
      if(turno!==cargaIntegrada)return;
      avisoEco("");
      await cargarValoracion();
      if(turno===cargaIntegrada)form.hidden=false;
    }catch(error){if(turno===cargaIntegrada)avisoEco(error.message,true);}
  });
}else{
  iniciarEconomia().catch(e=>avisoEco(e.message,true));
}
