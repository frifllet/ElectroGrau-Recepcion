"use strict";

const $c = id => document.getElementById(id);
const nav = [...document.querySelectorAll("[data-area]")];
const dialogo = $c("cmp-ficha");
const filtros = $c("cmp-filtros");
const fechaLocal = () => new Intl.DateTimeFormat("sv-SE").format(new Date());
const titulos = Object.fromEntries(nav.map(b => [b.dataset.area,b.textContent]));
const nombres = {proveedores:"proveedor",pedidos:"pedido",facturas:"factura",equipos:"equipo",materiales:"material",licencias:"licencia"};
const ordenVinculada = Number(new URLSearchParams(location.search).get("orden")) || null;
const estadosPago = ["Pendiente","Parcial","Pagado"];
let area, config, listas = {}, turno = 0, turnoFicha = 0, demora;
const puedeGestionar = () => config.permisos.includes("compras_gestion");
const puedeMover = () => config.permisos.includes("inventario_movimientos");
const administrador = () => config.permisos.includes("administrar");

function nodo(tag, texto = "", clase) {
  const n=document.createElement(tag);
  n.textContent=texto;
  if(clase)n.className=clase;
  return n;
}
function boton(texto, funcion, clase="boton-secundario") {
  const b=nodo("button",texto,clase);
  b.type="button";b.addEventListener("click",funcion);
  return b;
}
function enlace(texto, url) {
  const a=nodo("a",texto,"boton-secundario");
  a.href=url;
  return a;
}
function aviso(id, texto, error=false) {
  $c(id).textContent=texto;
  $c(id).className="mensaje "+(error ? "error":"");
}
async function api(ruta, metodo="GET", datos) {
  const cabeceras={};
  if(metodo!=="GET")cabeceras["X-CSRF-Token"]=document.querySelector('meta[name="csrf-token"]').content;
  if(datos && !(datos instanceof FormData))cabeceras["Content-Type"]="application/json";
  const r=await (window.EG?.peticion || fetch)("/api/compras/"+ruta,{method:metodo,headers:cabeceras,cache:"no-store",
    body:datos instanceof FormData ? datos : datos ? JSON.stringify(datos) : undefined});
  if(r.status===401)location.replace("/acceso");
  const json=await r.json().catch(()=>({}));
  if(!r.ok)throw Object.assign(new Error(json.error || "No se pudo completar la operación."),{datos:json});
  return json;
}
function moneda(v, divisa="EUR") {
  return v===null || v===undefined ? "Sin determinar" :
    new Intl.NumberFormat("es-ES",{style:"currency",currency:divisa}).format(v/100);
}
const cantidadVisible = v => (v/1000).toLocaleString("es-ES",{maximumFractionDigits:3});
const decimal = v => v===null || v===undefined ? "" : (v/100).toFixed(2);
const opciones = filas => filas.map(v => typeof v==="string" ? [v,v] : v);
const refs = (clave, nombre) => (listas[clave] || []).map(r=>[r.id,nombre(r)]);
const prov = () => refs("proveedores",r=>r.nombre);
const eq = () => refs("equipos",r=>r.nombre);
const fac = () => refs("facturas",r=>r.factura+" · "+r.proveedor);
const ped = () => refs("pedidos",r=>r.numero+" · "+r.proveedor);

function control(nombre, rotulo, tipo="text", valor="", ajustes={}) {
  const etiqueta=nodo("label",rotulo);
  const c=document.createElement(tipo==="select" || tipo==="textarea" ? tipo : "input");
  if(c.tagName==="INPUT")c.type=tipo;
  c.name=nombre;
  if(tipo==="select")c.append(new Option(ajustes.vacio || "Seleccionar…",""),...opciones(ajustes.opciones || []).map(([v,t])=>new Option(t,v)));
  if(tipo==="checkbox")c.checked=Boolean(valor);
  else if(tipo!=="file")c.value=valor ?? "";
  if(tipo==="file")c.accept="application/pdf,image/jpeg,image/png,image/webp";
  if(ajustes.decimal)c.inputMode="decimal";
  c.required=Boolean(ajustes.requerido);
  c.dataset.formato=ajustes.formato || "";
  if(tipo==="date" && ajustes.max)c.max=ajustes.max;
  etiqueta.append(c);
  return etiqueta;
}
const sel = (n,l,lista,requerido=false) => [n,l,"select",{opciones:lista,requerido}];
const text = (n,l,requerido=false,tipo="text") => [n,l,tipo,{requerido}];
const id = (n,l,lista,requerido=false) => [n,l,"select",{opciones:lista,requerido,formato:"id"}];
const dinero = (n,l,requerido=false) => [n,l,"text",{decimal:true,requerido,formato:"dinero"}];
const cifra = (n,l) => [n,l,"text",{decimal:true,formato:"cantidad"}];
const check = (n,l) => [n,l,"checkbox"];
const proveedor = requerida => id("proveedor_id","Proveedor",prov(),requerida);

function campos(area_,excluir) {
  const cat=sel("categoria","Categoría",config.categorias[area_] || [],area_!=="proveedores");
  switch(area_) {
    case "proveedores": return [text("nombre","Nombre comercial",true),text("razon","Razón social"),text("fiscal","Identificación fiscal"),
      text("pais","País"),text("direccion","Dirección"),text("contacto","Persona de contacto"),text("telefono","Teléfono",false,"tel"),
      text("email","Correo electrónico",false,"email"),text("web","Página web",false,"url"),cat,text("forma","Forma de pago"),
      id("valoracion","Valoración interna",["1","2","3","4","5"]),check("activo","Activo"),text("condiciones","Condiciones comerciales",false,"textarea"),
      text("observaciones","Observaciones",false,"textarea")];
    case "pedidos": return [proveedor(true),text("numero","Número de pedido",true),text("fecha","Fecha",true,"date"),
      text("moneda","Moneda"),dinero("transporte","Gastos de transporte"),cifra("tasa_transporte","Impuesto de transporte %"),
      text("forma","Forma de pago"),sel("pago","Estado del pago",estadosPago,true),
      text("empresa","Transportista"),text("seguimiento","Seguimiento"),text("entrega","Entrega prevista",false,"date"),
      sel("estado","Estado",config.estados_pedido,true),text("observaciones","Observaciones",false,"textarea")];
    case "facturas": return [proveedor(true),id("pedido_id","Pedido vinculado",ped()),text("factura","Número de factura",true),
      text("fecha","Fecha",true,"date"),text("concepto","Concepto",true),text("categoria","Categoría contable"),
      dinero("base","Base imponible en EUR",true),dinero("iva","Impuestos en EUR",true),
      sel("origen","Origen de la compra",["Nacional","Intracomunitaria","Importación"],true),
      sel("revision_fiscal","Revisión fiscal",["Pendiente de revisión","Revisada por gestoría"],true),
      text("vence","Vencimiento",false,"date"),text("entrega_gestoria","Entregada a gestoría el",false,"date")];
    case "equipos": return [text("nombre","Nombre",true),text("marca","Marca"),text("modelo","Modelo"),text("serie","Número de serie"),cat,
      proveedor(),text("compra","Fecha de compra",false,"date"),dinero("coste","Coste de adquisición"),text("moneda","Moneda"),
      id("factura_id","Factura vinculada",fac()),text("ubicacion","Ubicación física"),text("puesta_servicio","Puesta en servicio",false,"date"),
      text("garantia","Garantía"),text("vence","Vencimiento de garantía",false,"date"),
      id("principal_id","Equipo principal",eq().filter(([x])=>x!==excluir)),sel("estado","Estado",config.estados_equipo,true),
      text("observaciones","Observaciones",false,"textarea")];
    case "materiales": return [text("codigo","Código interno",true),text("nombre","Denominación",true),text("referencia","Referencia del fabricante"),cat,
      proveedor(),text("ubicacion","Ubicación física"),cifra("minimo","Stock mínimo"),text("unidad","Unidad de medida",true),
      dinero("coste","Coste de adquisición en EUR"),text("ultima_compra","Última compra",false,"date"),text("observaciones","Observaciones",false,"textarea")];
    case "licencias": return [text("nombre","Software",true),id("equipo_id","Equipo asociado",eq()),proveedor(),
      sel("tipo","Tipo de licencia",config.tipos_licencia,true),text("contratacion","Contratación",false,"date"),text("activacion","Activación",false,"date"),
      text("vence","Vencimiento",false,"date"),dinero("coste","Coste"),text("moneda","Moneda"),text("periodicidad","Periodicidad"),
      sel("renovacion","Renovación",["Manual","Automática"],true),sel("estado","Estado",["Activa","Pendiente","Vencida","Cancelada"],true),
      text("avisos","Avisos de renovación en días (separados por comas)"),text("portal","Portal oficial",false,"url"),
      text("condiciones","Condiciones de renovación sin claves",false,"textarea"),id("factura_id","Factura de licencia o renovación",fac())];
  }
}
function grupo(campos_,valores={},almacenado=false) {
  const bloque=nodo("div","","cuadricula");
  for(const [n,l,t,a={}] of campos_){
    let v=valores[n];
    if(almacenado && a.formato==="dinero")v=decimal(v);
    if(almacenado && a.formato==="cantidad")v=v===undefined ? "" : v/1000;
    bloque.append(control(n,l,t,v,a));
  }
  return bloque;
}
function leer(contenedor) {
  return Object.fromEntries([...contenedor.querySelectorAll("[name]")].filter(e=>!e.disabled).map(e=>[e.name,
    e.type==="checkbox" ? e.checked : e.dataset.formato==="id" ? Number(e.value)||null : e.value]));
}
function formulario(contenido, accion, etiqueta="Guardar") {
  const f=nodo("form");f.dataset.guardarCambios="";f.append(contenido);
  const b=nodo("button",etiqueta,"boton-principal");b.type="submit";f.append(b);
  f.addEventListener("submit",async e=>{
    e.preventDefault();
    if(b.disabled)return;
    if(window.EG && !EG.comenzar(f))return;
    let guardado=false;
    b.disabled=true;aviso("cmp-ficha-aviso","");
    try {guardado=(await accion(f))!==false;}
    catch(error){aviso("cmp-ficha-aviso",error.message,true);}
    finally{b.disabled=false;window.EG?.terminar(f,guardado);}
  });
  return f;
}
function seccion(titulo,contenido) {
  const d=nodo("details");d.append(nodo("summary",titulo),contenido);return d;
}
function tabla(cabeceras,filas) {
  if(!filas.length)return nodo("p","Sin registros.","secundario");
  const wrap=nodo("div","","compra-tabla-wrap"), t=nodo("table","","compra-tabla"), thead=t.createTHead();
  for(const c of cabeceras)thead.rows[0] ? thead.rows[0].append(nodo("th",c)) : thead.insertRow().append(nodo("th",c));
  const body=t.createTBody();
  for(const r of filas){
    const fila=body.insertRow();
    for(const celda of r){
      const td=fila.insertCell();
      if(celda instanceof Node)td.append(celda);
      else td.textContent=celda ?? "—";
    }
  }
  wrap.append(t);return wrap;
}
function textoRegistro(a,r) {
  if(a==="pedidos")return r.numero+" · "+r.proveedor;
  if(a==="facturas")return r.factura+" · "+r.proveedor;
  return r.codigo ? r.codigo+" · "+r.nombre : r.nombre;
}
function listaRegistros(a,filas) {
  const lista=nodo("div","","compra-lista");
  for(const r of filas){
    const articulo=nodo("article","","orden");
    articulo.append(boton(textoRegistro(a,r),()=>abrir(a,r.id),"boton-texto"));
    const avisoV=r.aviso?.umbral ? (r.aviso.dias<0 ? "Vencido" : "Vence en "+r.aviso.dias+" días") : "";
    const resumen=[r.categoria,r.estado,r.activo===0 ? "Inactivo" : "",r.fecha,r.ubicacion,
      r.stock===undefined ? "" : cantidadVisible(r.stock)+" "+r.unidad+(r.stock<r.minimo ? " · Bajo mínimo":""),
      r.total===undefined ? "" : moneda(r.total,r.moneda), avisoV].filter(Boolean).join(" · ");
    articulo.append(nodo("p",resumen));lista.append(articulo);
  }
  if(!filas.length)lista.append(nodo("p","No hay registros con estos filtros.","vacio"));
  return lista;
}
function pintarPanel(d) {
  const bloque=nodo("div","","compra-indicadores");
  function indicador(t,v,contenido,area) {
    const n=nodo("article","","compra-indicador");
    n.append(nodo("h3",t),nodo("strong",v));
    if(contenido)n.append(contenido);
    if(area){
      const acceso=nodo("button","Abrir listado","boton-secundario");
      acceso.type="button";
      acceso.setAttribute("aria-label","Abrir listado: "+t);
      acceso.addEventListener("click",()=>cambiarArea(area));
      n.append(acceso);
    }
    bloque.append(n);
  }
  const lista=(t,a,r)=>indicador(t,r.length,r.length ? seccion("Ver registros",listaRegistros(a,r)) : null,a);
  const totales=o=>Object.entries(o).map(([m,v])=>moneda(v,m)).join(" · ") || "—";
  if(puedeGestionar()){
    indicador("Inversión acumulada en equipamiento",totales(d.inversion),null,"equipos");
    indicador("Compras del mes",totales(d.compras_mes),null,"pedidos");
    indicador("Gastos corrientes del mes",moneda(d.gastos_corrientes),null,"facturas");
    indicador("Valor de inventario",moneda(d.valor_inventario),null,"materiales");
    lista("Pedidos pendientes de recibir","pedidos",d.pedidos_pendientes);
    lista("Facturas pendientes de recibir","pedidos",d.facturas_pendientes);
    lista("Pendientes de gestoría","facturas",d.gestoria);
    lista("Licencias próximas a vencer","licencias",d.licencias);
  }
  lista("Garantías próximas a vencer","equipos",d.garantias);
  lista("Materiales por debajo del mínimo","materiales",d.stock_bajo);
  return bloque;
}
async function precargar() {
  const claves=puedeGestionar() ? ["proveedores","pedidos","facturas","equipos","materiales"] : ["equipos","materiales"];
  listas=Object.fromEntries(await Promise.all(claves.map(async k=>[k,await api(k)])));
}
function opcionesFiltro(c, filas) {
  const valor=c.value;
  c.replaceChildren(new Option("Todos",""),...opciones(filas).map(([v,t])=>new Option(t,v)));
  if([...c.options].some(o=>o.value===valor))c.value=valor;
}
function pintarFiltros() {
  const aplicables=area==="panel" ? ["mes","desde","hasta","proveedor","categoria"]
    : ["q",...(area==="facturas" ? ["mes"] : []),...(["pedidos","facturas","equipos","licencias"].includes(area) ? ["desde","hasta"] : []),
        ...(area!=="proveedores" && puedeGestionar() ? ["proveedor"] : []),"categoria"];
  const cats=config.categorias[area] || (area==="panel" ? [...new Set(Object.values(config.categorias).flat())]
    : [...new Set((listas[area] || []).map(x=>x.categoria).filter(Boolean))]);
  opcionesFiltro(filtros.elements.proveedor,prov());
  opcionesFiltro(filtros.elements.categoria,cats);
  for(const e of filtros.querySelectorAll("[data-filtro]"))
    e.hidden=!aplicables.includes(e.dataset.filtro) || e.dataset.filtro==="categoria" && !cats.length ||
      e.dataset.filtro==="proveedor" && !puedeGestionar();
}
async function cargar() {
  const t=++turno, actual=area;
  const q=new URLSearchParams([...new FormData(filtros)].filter(([k,v])=>v && !filtros.elements[k].parentElement.hidden));
  const acciones=$c("cmp-acciones");
  acciones.replaceChildren();
  if(puedeGestionar() && actual!=="panel")acciones.append(boton("Nuevo registro",()=>abrir(actual),"boton-principal"));
  if(!["panel","proveedores"].includes(actual))
    for(const [ext,rotulo] of [["pdf","PDF"],["csv","CSV"],["xlsx","Excel"]])
      acciones.append(enlace("Exportar "+rotulo,"/api/compras/"+actual+"."+ext+"?"+q));
  try{
    const d=await api(actual+"?"+q);
    if(t!==turno)return;
    $c("cmp-listado").replaceChildren(actual==="panel" ? pintarPanel(d) : listaRegistros(actual,d));
    aviso("cmp-aviso",actual==="panel" ? "" : d.length+" registros");
  }catch(e){if(t===turno)aviso("cmp-aviso",e.message,true);}
}
function cambiarArea(nueva) {
  area=nueva;filtros.reset();pintarFiltros();
  $c("cmp-titulo").textContent=titulos[area];
  $c("cmp-inventario-propio").hidden=area!=="materiales";
  for(const b of nav){
    const activa=b.dataset.area===area;
    b.setAttribute("aria-pressed",String(activa));
    b.className=activa ? "boton-principal":"boton-secundario";
  }
  cargar();
}
filtros.addEventListener("submit",e=>e.preventDefault());
filtros.addEventListener("input",()=>{
  ++turno;clearTimeout(demora);demora=setTimeout(cargar,120);
});
for(const b of nav)b.addEventListener("click",()=>cambiarArea(b.dataset.area));

async function guardarFicha(a,r,datos) {
  const resultado=await api(a+(r?.id ? "/"+r.id : ""),r?.id ? "PUT" : "POST",datos);
  await precargar();
  pintarFiltros();cargar();
  await abrir(a,resultado.id);
  aviso("cmp-ficha-aviso","Registro guardado.");
}
function editor(a,r,detalle) {
  const defecto={activo:true,fecha:fechaLocal(),moneda:"EUR",estado:a==="pedidos" ? config.estados_pedido[0] : a==="equipos" ? config.estados_equipo[0] : "Pendiente",
    pago:"Pendiente",origen:"Nacional",revision_fiscal:"Pendiente de revisión",renovacion:"Manual",minimo:0,avisos:"7,15,30"};
  const contenido=nodo("div");
  const datos=grupo(campos(a,r?.id),{...defecto,...r},!!r);
  contenido.append(datos);
  let lineas;
  if(a==="pedidos"){
    const camposLinea=[text("concepto","Producto o servicio",true),cifra("cantidad","Cantidad"),dinero("precio","Precio unitario"),
      cifra("descuento","Descuento %"),cifra("tasa","Impuesto %")];
    lineas=nodo("div");
    const bloqueado=detalle?.recepciones.length || listas.facturas?.some(x=>x.pedido_id===r?.id && r?.id);
    function linea(l){
      const f=nodo("fieldset");
      const registro=l ? {...l,precio:decimal(l.precio),cantidad:l.cantidad/1000} : {cantidad:"1",descuento:"0",tasa:"0"};
      f.append(grupo(camposLinea,registro),boton("Quitar línea",()=>f.remove()));
      lineas.append(f);
    }
    if(bloqueado){
      for(const nombre of ["proveedor_id","numero","moneda","transporte","tasa_transporte"])datos.querySelector('[name="'+nombre+'"]').disabled=true;
    }else{
      for(const l of detalle?.lineas || [null])linea(l);
      contenido.append(lineas,boton("Añadir línea",()=>linea(null)));
    }
  }
  return formulario(contenido,async()=>{
    const d=leer(datos);
    if(lineas)d.lineas=[...lineas.children].map(leer);
    await guardarFicha(a,r,d);
  },a==="facturas" && r?.id && !r.proveedor_id ? "Vincular gasto existente":"Guardar registro");
}
function fichaSimple(a,r) {
  const etiquetas={nombre:"Nombre",marca:"Marca",modelo:"Modelo",serie:"Número de serie",categoria:"Categoría",ubicacion:"Ubicación",
    estado:"Estado",puesta_servicio:"Puesta en servicio",vence:"Vencimiento",codigo:"Código",minimo:"Stock mínimo",stock:"Existencias",
    unidad:"Unidad",observaciones:"Observaciones",garantia:"Garantía",avisos:"Avisos de renovación (días)"};
  return tabla(["Campo","Valor"],Object.entries(etiquetas).filter(([k])=>r[k]!==undefined)
    .map(([k,l])=>[l,["minimo","stock"].includes(k) ? cantidadVisible(r[k]) : r[k]]));
}
function operacionesPedido(r,d) {
  const bloque=nodo("div");
  bloque.append(tabla(["Producto o servicio","Cantidad","Recibido","Base","Impuestos"],
    d.lineas.map(l=>[l.concepto,cantidadVisible(l.cantidad),cantidadVisible(l.recibido),moneda(l.base,r.moneda),moneda(l.iva,r.moneda)])));
  bloque.append(nodo("p","Total "+moneda(r.total,r.moneda)));
  bloque.append(seccion("Recepciones registradas",tabla(["Producto","Cantidad","Destino","Fecha"],
    d.recepciones.map(l=>[l.concepto,cantidadVisible(l.cantidad),l.destino,l.fecha]))));
  const pendientes=d.lineas.filter(l=>l.cantidad>l.recibido);
  if(!pendientes.length || config.estados_pedido.slice(5).includes(r.estado))return bloque;
  const cabecera=grupo([id("linea_id","Línea",pendientes.map(l=>[l.id,l.concepto+" · "+cantidadVisible(l.cantidad-l.recibido)+" pendiente"]),true),
      cifra("cantidad","Cantidad a recibir"),sel("destino","Destino",["Sin alta","Inventario","Equipamiento"],true),text("nota","Nota")],
      {destino:"Sin alta",cantidad:"1"});
  const inv=grupo([id("material_id","Material",refs("materiales",x=>x.codigo+" · "+x.nombre),true),
      ...(r.moneda==="EUR" ? []:[dinero("coste_eur","Coste unitario en EUR",true)])]);
  const nuevoMaterial=grupo([text("codigo","Código nuevo",true),text("nombre","Denominación",true),
      sel("categoria","Categoría de material",config.categorias.materiales,true),text("unidad","Unidad",true)]);
  const alta=grupo([check("crear_material","Registrar un material nuevo")]);
  const equipo=grupo([text("nombre","Nombre del equipo",true),text("marca","Marca"),text("modelo","Modelo"),text("serie","Número de serie"),
      sel("categoria","Categoría de equipamiento",config.categorias.equipos,true),text("ubicacion","Ubicación")]);
  const cuerpo=nodo("div");cuerpo.append(cabecera,alta,inv,nuevoMaterial,equipo);
  function destino(){
    const valor=cabecera.querySelector('[name="destino"]').value;
    const crear=alta.querySelector("input").checked;
    for(const [bloque_,activo] of [[alta,valor==="Inventario"],[inv,valor==="Inventario"],
                                  [nuevoMaterial,valor==="Inventario" && crear],[equipo,valor==="Equipamiento"]]){
      bloque_.hidden=!activo;bloque_.classList.toggle("oculto",!activo);
      for(const campo of bloque_.querySelectorAll("[name]"))campo.disabled=!activo;
    }
    inv.querySelector('[name="material_id"]').disabled=valor!=="Inventario" || crear;
  }
  cabecera.querySelector('[name="destino"]').addEventListener("change",destino);
  alta.addEventListener("change",destino);destino();
  let intento=crypto.randomUUID();
  cuerpo.addEventListener("input",()=>{intento=crypto.randomUUID();});
  bloque.append(seccion("Registrar recepción parcial o completa",formulario(cuerpo,async()=>{
    const d_=leer(cabecera);
    await api("pedidos/"+r.id+"/recepciones","POST",{...d_,...leer(inv),material:leer(nuevoMaterial),equipo:leer(equipo),intento});
    await precargar();
    await abrir("pedidos",r.id);cargar();
  },"Confirmar recepción")));
  return bloque;
}
function operacionesMaterial(r,d) {
  const bloque=nodo("div");
  bloque.append(nodo("p","Existencias · "+cantidadVisible(r.stock)+" "+r.unidad+(r.stock<r.minimo ? " · Bajo mínimo" : ""),"mensaje"));
  bloque.append(seccion("Historial de movimientos",tabla(["Fecha","Tipo","Cantidad","Motivo","Usuario","Orden","Autorización"],
    d.movimientos.map(m=>[m.fecha,m.tipo,cantidadVisible(m.cantidad),m.motivo,m.usuario,m.orden_id,m.negativo ? "Saldo negativo autorizado":""]))));
  if(puedeMover()){
    const contenido=grupo([sel("tipo","Movimiento",["Entrada","Salida","Devolución","Ajuste"],true),cifra("cantidad","Cantidad"),
        text("motivo","Motivo",true),text("orden_id","ID de la orden de trabajo",false,"number"),check("reducir","Reducir stock en ajuste o devolución al proveedor"),
        ...(administrador() ? [check("autorizar_negativo","Autorizar saldo negativo para esta operación")] : [])],
        {orden_id:ordenVinculada,tipo:ordenVinculada ? "Salida" : ""});
    let intento=crypto.randomUUID();
    contenido.addEventListener("input",()=>{intento=crypto.randomUUID();});
    bloque.append(seccion("Registrar movimiento",formulario(contenido,async()=>{
      const datos=leer(contenido);
      await api("materiales/"+r.id+"/movimientos","POST",{...datos,orden_id:Number(datos.orden_id)||null,intento});
      await abrir("materiales",r.id);cargar();
    })));
  }
  return bloque;
}
function operacionesFactura(r,d) {
  const bloque=nodo("div");
  bloque.append(nodo("p","Total "+moneda(r.total)+" · "+(r.pagado ? "Pagada" : "Saldo "+moneda(r.total-r.importe_pagado))));
  if(r.archivo)bloque.append(enlace("Documento de Gestión económica","/api/compras/facturas/"+r.id+"/archivo"));
  bloque.append(seccion("Pagos registrados",tabla(["Fecha","Importe","Forma","Referencia"],
    d.pagos.map(p=>[p.fecha,moneda(p.importe),p.forma,p.referencia]))));
  if(!r.pagado){
    const campos_=grupo([text("fecha","Fecha del pago",true,"date"),dinero("importe","Importe en EUR",true),
      text("forma","Forma de pago",true),text("referencia","Referencia")],{fecha:fechaLocal()});
    let intento=crypto.randomUUID();
    campos_.addEventListener("input",()=>{intento=crypto.randomUUID();});
    bloque.append(seccion("Registrar pago",formulario(campos_,async()=>{
      await api("facturas/"+r.id+"/pagos","POST",{...leer(campos_),intento});
      await abrir("facturas",r.id);cargar();
    })));
  }
  return bloque;
}
function adjuntos(a,r,d) {
  const bloque=nodo("div");
  for(const doc of d.documentos){
    if(doc.tipo==="Fotografía"){
      const img=document.createElement("img");img.src="/api/compras/documentos/"+doc.id+"?vista=1";
      img.alt=doc.nombre;img.loading="lazy";bloque.append(img);
    }
    bloque.append(enlace(doc.tipo+" · "+doc.nombre,"/api/compras/documentos/"+doc.id));
  }
  if(!d.documentos.length)bloque.append(nodo("p","Sin documentos.","secundario"));
  if(puedeGestionar() && !["proveedores","materiales"].includes(a)){
    const cuerpo=grupo([sel("tipo","Tipo de documento",["Factura","Fotografía","Manual","Documentación"],true),
      text("archivo","Seleccionar PDF o imagen",true,"file")],{tipo:"Documentación"});
    bloque.append(formulario(cuerpo,async f=>{
      await api(a+"/"+r.id+"/documentos","POST",new FormData(f));await abrir(a,r.id);
    },"Adjuntar documento"));
  }
  return seccion("Documentos y fotografías",bloque);
}
function historial(a,r,d) {
  const bloque=nodo("div");
  bloque.append(tabla(["Fecha","Tipo","Detalle","Usuario"],d.historial.map(h=>[h.fecha,h.tipo,h.detalle,h.usuario])));
  if(puedeGestionar() && !["facturas","materiales"].includes(a)){
    const cuerpo=grupo([sel("tipo","Tipo de anotación",["Mantenimiento","Calibración","Garantía","Incidencia","Devolución","Nota"],true),
      text("detalle","Detalle",true,"textarea")]);
    bloque.append(formulario(cuerpo,async()=>{
      await api(a+"/"+r.id+"/eventos","POST",leer(cuerpo));await abrir(a,r.id);
    },"Registrar anotación"));
  }
  return seccion("Historial, garantías e incidencias",bloque);
}
async function abrir(a,id_) {
  const t=++turnoFicha;
  try{
    const respuesta=id_ ? await api(a+"/"+id_) : null;
    if(t!==turnoFicha)return;
    const d=respuesta,r=d?.registro;
    $c("cmp-ficha-titulo").textContent=r ? textoRegistro(a,r) : "Nuevo registro · "+nombres[a];
    aviso("cmp-ficha-aviso","");
    const c=$c("cmp-ficha-contenido");
    c.replaceChildren();
    if(puedeGestionar()){
      const e=editor(a,r,d);
      if(r)c.append(seccion("Datos de la ficha",e));
      else c.append(e);
    }else if(r)c.append(fichaSimple(a,r));
    if(r){
      if(a==="proveedores"){
        const sumas=Object.entries(d.acumulado).map(([m,v])=>moneda(v,m)).join(" · ");
        c.append(nodo("p","Compras acumuladas · "+(sumas || "Sin compras")));
        for(const [k,titulo] of [["pedidos","Historial de compras"],["facturas","Facturas recibidas"],["equipos","Equipos adquiridos"],["licencias","Licencias"]])
          c.append(seccion(titulo,listaRegistros(k,d[k])));
        c.append(seccion("Pedidos pendientes",listaRegistros("pedidos",d.pedidos.filter(p=>config.estados_pedido.slice(0,5).includes(p.estado)))));
        c.append(seccion("Garantías",tabla(["Equipo","Garantía","Vencimiento"],d.equipos.filter(e=>e.vence || e.garantia)
          .map(e=>[boton(e.nombre,()=>abrir("equipos",e.id),"boton-texto"),e.garantia,e.vence]))));
        c.append(seccion("Incidencias y devoluciones",tabla(["Fecha","Tipo","Detalle"],d.incidencias.map(i=>[i.fecha,i.tipo,i.detalle]))));
      }
      if(a==="pedidos")c.append(operacionesPedido(r,d));
      if(a==="materiales")c.append(operacionesMaterial(r,d));
      if(a==="facturas")c.append(operacionesFactura(r,d));
      if(a==="equipos"){
        c.append(seccion("Accesorios",listaRegistros("equipos",d.accesorios)));
        c.append(seccion("Licencias asociadas",puedeGestionar() ? listaRegistros("licencias",d.licencias) :
          tabla(["Software","Vencimiento","Estado"],d.licencias.map(l=>[l.nombre,l.vence,l.estado]))));
      }
      if(a==="licencias" && r.portal)c.append(enlace("Abrir portal oficial",r.portal));
      if(!["proveedores","materiales"].includes(a))c.append(adjuntos(a,r,d));
      c.append(historial(a,r,d));
    }
    if(!dialogo.open)dialogo.showModal();
    dialogo.scrollTop=0;
  }catch(e){aviso(dialogo.open ? "cmp-ficha-aviso":"cmp-aviso",e.message,true);}
}
$c("cmp-cerrar").addEventListener("click",()=>{
  if(window.EG)EG.proteger(()=>dialogo.close());
  else dialogo.close();
});
dialogo.addEventListener("cancel",e=>{
  if(!window.EG)return;
  e.preventDefault();
  EG.proteger(()=>dialogo.close());
});
dialogo.addEventListener("close",()=>{++turnoFicha;});
api("opciones").then(async d=>{
  config=d;
  await precargar();
  const parametros=new URLSearchParams(location.search);
  const facturas=parametros.get("area")==="facturas" && puedeGestionar();
  cambiarArea(ordenVinculada ? "materiales" : facturas ? "facturas" : "panel");
  for(const boton of nav)boton.disabled=false;
  const factura=Number(parametros.get("factura"));
  if(facturas && Number.isSafeInteger(factura) && factura>0)await abrir("facturas",factura);
  if(facturas && parametros.get("nuevo")==="1")await abrir("facturas");
  if(ordenVinculada){
    const movimientos=await api("ordenes/"+ordenVinculada+"/consumos");
    $c("cmp-filtros").before(seccion("Consumos de la orden #"+ordenVinculada,tabla(["Material","Movimiento","Cantidad","Motivo"],
      movimientos.map(x=>[x.nombre,x.tipo,cantidadVisible(x.cantidad),x.motivo]))));
  }
}).catch(e=>aviso("cmp-aviso",e.message,true));
