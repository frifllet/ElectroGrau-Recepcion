"use strict";
const $d=id=>document.getElementById(id);
const navDir=[...document.querySelectorAll("[data-vista]")];
const formDir=$d("dir-filtros");
const esAdmin=document.body.dataset.admin==="1";
const eu=new Intl.NumberFormat("es-ES",{style:"currency",currency:"EUR"});
const hoyDir=new Intl.DateTimeFormat("sv-SE").format(new Date());
let vistaDir="cuadro", informeDir, turnoDir=0, consultaDir="";
const indicadores={
  base:"Facturación sin IVA",total:"Facturación con IVA",cobros:"Cobrado",pendiente:"Pendiente de cobro",vencido:"Vencido",
  gastos:"Gastos corrientes",directos:"Costes directos facturados",inversion:"Inversión del periodo",margen_con_datos_completos:"Margen operativo estimado",
  caja:"Flujo de caja registrado",trabajos:"Trabajos realizados",ticket:"Importe medio por trabajo facturado",
  nuevos:"Clientes nuevos",talleres:"Talleres activos",trabajos_pendientes:"Trabajos pendientes",por_facturar:"Trabajos pendientes de facturar"
};
const importes=new Set(["base","total","cobros","pendiente","vencido","gastos","directos","margen_con_datos_completos","caja","ticket"]);
function elDir(tag,texto="",clase){
  const n=document.createElement(tag);n.textContent=texto;if(clase)n.className=clase;return n;
}
const dineroDir=v=>v===null || v===undefined ? "Sin datos" : eu.format(v/100);
const horasDir=v=>v ? (v/3600).toLocaleString("es-ES",{maximumFractionDigits:2})+" h" : "Sin tiempo";
function enlaceDir(texto,url){const a=elDir("a",texto,"boton-texto");a.href=url;return a;}
function detallesDir(label,nodo){const d=elDir("details");d.append(elDir("summary",label),nodo);return d;}
function mensajeDir(texto,error=false){const e=$d("dir-aviso");e.textContent=texto;e.classList.toggle("error",error);}
async function apiDir(ruta,metodo="GET",datos){
  const r=await (window.EG?.peticion || fetch)("/api/direccion/"+ruta,{method:metodo,cache:"no-store",
    headers:datos ? {"Content-Type":"application/json","X-CSRF-Token":document.querySelector('meta[name=csrf-token]').content} : {},
    body:datos ? JSON.stringify(datos) : undefined});
  if(r.status===401)location.replace("/acceso");
  const d=await r.json();if(!r.ok)throw new Error(d.error || "No se pudo completar la operación.");return d;
}
function tablaDir(cols,filas){
  if(!filas.length)return elDir("p","No hay datos disponibles para este periodo.","secundario");
  const wrap=elDir("div","","dir-tabla-wrap"),t=elDir("table","","dir-tabla");
  const head=t.createTHead().insertRow();
  for(const col of cols){const c=elDir("th",col);c.scope="col";head.append(c);}
  const cuerpo=t.createTBody();
  for(const fila of filas){
    const r=cuerpo.insertRow();
    for(const celda of fila){const c=r.insertCell();if(celda instanceof Node)c.append(celda);else c.textContent=celda ?? "—";}
  }
  wrap.append(t);return wrap;
}
function campoDir(nombre,rotulo,tipo="text",opciones=[],valor=""){
  const lab=elDir("label",rotulo);
  const n=document.createElement(tipo==="select"?"select":"input");
  if(tipo==="select")for(const o of opciones)n.append(new Option(o,o));
  else n.type=tipo;
  n.name=nombre;n.value=valor;
  lab.append(n);return lab;
}
const opcionesDir=id=>[...$d(id).content.querySelectorAll("option")].map(e=>e.textContent);
function datosDir(f){return Object.fromEntries(new FormData(f));}
function accionDir(campos,label,accion){
  const f=elDir("form"),grid=elDir("div","","cuadricula"),b=elDir("button",label,"boton-secundario");
  if(campos.length)f.dataset.guardarCambios="";
  b.type="submit";
  grid.append(...campos);f.append(grid,b);
  f.addEventListener("submit",async e=>{
    e.preventDefault();if(b.disabled || window.EG && !EG.comenzar(f))return;b.disabled=true;
    let guardado=false;
    try {await accion(datosDir(f));guardado=true;await cargarDir();mensajeDir("Cambio guardado.");}
    catch(error){mensajeDir(error.message,true);}
    finally{b.disabled=false;window.EG?.terminar(f,guardado);}
  });return f;
}
function celdaIndicador(k,v){
  if(k==="inversion")return Object.entries(v).map(([m,n])=>new Intl.NumberFormat("es-ES",{style:"currency",currency:m}).format(n/100)).join(" · ") || "Sin inversión registrada";
  return importes.has(k) ? dineroDir(v) : v;
}
function cuadroDir(d){
  const b=elDir("div"),tarjetas=elDir("div","","dir-indicadores");
  for(const [k,t] of Object.entries(indicadores)){
    const c=elDir("article","","dir-indicador");
    c.append(elDir("h3",t),elDir("strong",celdaIndicador(k,d.resumen[k])));
    if($d("dir-comparar").checked)c.append(elDir("p","Anterior: "+celdaIndicador(k,d.comparacion[k]),"secundario"));
    if(k==="margen_con_datos_completos" && d.resumen.provisional)c.append(elDir("p","Hay costes o tiempos sin confirmar","dir-provisional"));
    tarjetas.append(c);
  }
  const existencias=elDir("article","","dir-indicador");
  existencias.append(elDir("h3","Valor actual de existencias"),elDir("strong",dineroDir(d.inventario_actual.valor)));
  if(d.inventario_actual.articulos_sin_coste)existencias.append(elDir("p",
    d.inventario_actual.articulos_sin_coste+" artículos con existencias carecen de coste","dir-provisional"));
  tarjetas.append(existencias);
  b.append(tarjetas,elDir("p","La facturación se mide por fecha de factura y los cobros por fecha de pago. Los saldos se calculan al cierre. La caja registrada descuenta únicamente pagos con fecha registrada. El margen operativo utiliza costes directos revisados y gastos corrientes.","secundario"));
  return b;
}
function trabajosDir(d){
  return tablaDir(["Orden","Situación","Base","Coste directo","Tiempo efectivo","Espera","Margen","Margen/hora","Detalle"],
    d.trabajos.map(o=>{
      const b=elDir("div");
      b.append(enlaceDir("Abrir orden","/?orden="+o.id),elDir("p",o.completo?"Costes revisados":"Faltan datos para calcular el margen",o.completo?"detalle":"dir-provisional"));
      if(o.permanencia_dias!==null)b.append(elDir("p","Permanencia: "+o.permanencia_dias+" días","detalle"));
      b.append(tablaDir(["Material","Cantidad","Coste histórico"],o.materiales.map(m=>[m.concepto,m.cantidad_miles/1000,dineroDir(m.importe)])));
      b.append(tablaDir(["Coste directo","Concepto","Importe"],o.costes.map(c=>[c.tipo,c.concepto,dineroDir(c.importe)])));
      if(esAdmin){
        if(o.revisado)b.append(accionDir([],"Reabrir revisión",()=>apiDir("ordenes/"+o.id+"/revision","PUT",{costes:false})));
        else b.append(accionDir([],"Confirmar costes completos",()=>apiDir("ordenes/"+o.id+"/revision","PUT",{costes:true})));
        const formulario=accionDir([campoDir("tipo","Tipo","select",opcionesDir("dir-costes"),opcionesDir("dir-costes")[0]),
          campoDir("fecha","Fecha","date",[],hoyDir),campoDir("importe","Coste sin IVA (€)"),
          campoDir("concepto","Concepto"),campoDir("gasto_id","ID del gasto existente, si corresponde","number")],
          "Imputar coste",x=>apiDir("ordenes/"+o.id+"/costes","POST",{...x,gasto_id:Number(x.gasto_id)||null}));
        b.append(detallesDir("Añadir coste específico",formulario));
      }
      return [o.numero,o.estado,dineroDir(o.valor),dineroDir(o.coste),horasDir(o.segundos),horasDir(o.espera),
        dineroDir(o.margen_con_datos_completos),dineroDir(o.hora_con_datos_completos),detallesDir("Ver trabajo",b)];
    }));
}
function selectorDir(label,opciones,render){
  const select=campoDir("orden",label,"select",opciones,opciones[0]),b=elDir("div"),contenido=elDir("div");
  const s=select.querySelector("select");
  const pintar=()=>contenido.replaceChildren(render(s.value));
  s.addEventListener("change",pintar);b.append(select,contenido);pintar();return b;
}
function clientesDir(d){
  return selectorDir("Tipo de cliente",["Todos","particular","taller","empresa"],tipo=>
    tablaDir(["Cliente","Tipo","Trabajos","Facturación","Importe medio","Entre visitas","Último trabajo","Pendiente","Días de cobro","Margen"],
      d.clientes.filter(c=>tipo==="Todos"||c.tipo===tipo).sort((a,b)=>b.trabajos-a.trabajos)
        .map(c=>[enlaceDir(c.nombre,"/?cliente="+c.id),[c.tipo,c.nuevo?"Nuevo":"",c.recurrente?"Recurrente":""].filter(Boolean).join(" · "),
          c.trabajos,dineroDir(c.facturacion),dineroDir(c.medio),c.frecuencia,c.ultimo,dineroDir(c.pendiente),c.dias_cobro,dineroDir(c.margen)])));
}
function serviciosDir(d){
  const ordenes={"Facturación":"base","Volumen":"trabajos","Margen":"margen_medio","Rentabilidad horaria":"margen_hora"};
  return selectorDir("Ordenar servicios",Object.keys(ordenes),orden=>
    tablaDir(["Categoría / servicio","Tipo","Intervenciones","Facturación","Importe medio","Coste medio","Tiempo medio","Margen medio","Margen/hora","Por mes"],
      [...d.servicios].sort((a,b)=>(b[ordenes[orden]] ?? -Infinity)-(a[ordenes[orden]] ?? -Infinity))
        .map(s=>[s.categoria+" · "+s.codigo+" "+s.nombre,s.tipo,s.trabajos,dineroDir(s.base),dineroDir(s.importe_medio),dineroDir(s.coste_medio),
          horasDir(s.tiempo_medio),dineroDir(s.margen_medio),dineroDir(s.margen_hora),
          detallesDir("Evolución",tablaDir(["Mes","Importe"],Object.entries(s.evolucion).sort().map(([mes,v])=>[mes,dineroDir(v)])))])));
}
function gastosDir(d){
  return tablaDir(["Fecha","Concepto","Categoría","Naturaleza","Base","Imputado","Operativo","Clasificación"],d.gastos.map(g=>{
    const opciones=opcionesDir("dir-categorias");
    const f=esAdmin ? detallesDir("Clasificar gasto #"+g.id,accionDir([
      campoDir("categoria","Categoría","select",opciones,opciones.includes(g.clasificacion)?g.clasificacion:"Otros gastos corrientes"),
      campoDir("naturaleza","Naturaleza","select",["Fijo","Variable"],g.naturaleza || "Variable")],
    "Guardar clasificación",x=>apiDir("gastos/"+g.id,"PUT",x))) : "—";
    return [g.fecha,g.concepto,g.clasificacion,g.naturaleza,dineroDir(g.base),dineroDir(g.imputado),dineroDir(g.operativo),f];
  }));
}
function equiposDir(d){
  const b=elDir("div"),totales=clave=>{
    const grupos=new Map();
    for(const e of d.equipos)if(e.coste!==null){
      const k=(e[clave]||"Sin determinar")+" · "+e.moneda;
      grupos.set(k,(grupos.get(k)||0)+e.coste);
    }
    return [...grupos].map(([k,v])=>[k,(v/100).toLocaleString("es-ES",{minimumFractionDigits:2})]);
  };
  b.append(detallesDir("Inversión acumulada por categoría",tablaDir(["Categoría y moneda","Inversión"],totales("categoria"))),
    detallesDir("Inversión acumulada por proveedor",tablaDir(["Proveedor y moneda","Inversión"],totales("proveedor"))));
  b.append(tablaDir(["Equipo","Compra","Inversión","Mantenimiento","Garantía","Licencias / renovación","Trabajos","Recuperación estimada","Vincular"],d.equipos.map(e=>{
    const f=elDir("div");
    if(esAdmin)f.append(accionDir([campoDir("orden_id","ID de la orden","number")],"Vincular trabajo",
      x=>apiDir("equipos/"+e.id+"/vinculos","POST",{orden_id:Number(x.orden_id)})),
      accionDir([campoDir("gasto_id","ID del gasto de mantenimiento","number")],"Vincular mantenimiento",
        x=>apiDir("equipos/"+e.id+"/vinculos","POST",{gasto_id:Number(x.gasto_id)})));
    return [e.nombre,e.compra ? e.compra+(e.adquirido?" · En el periodo":"") : "—",
      e.coste===null?"Sin datos":new Intl.NumberFormat("es-ES",{style:"currency",currency:e.moneda}).format(e.coste/100),
      dineroDir(e.mantenimiento),e.vence ? e.vence+(e.garantia_proxima?" · Próxima":"") : "—",
      e.licencias.map(l=>[l.nombre,l.vence,l.coste===null?"Coste pendiente":new Intl.NumberFormat("es-ES",{style:"currency",currency:l.moneda}).format(l.coste/100)].filter(Boolean).join(" · ")).join(" / "),
      e.trabajos,dineroDir(e.recuperacion),detallesDir("Vínculos",f)];
  })));
  b.append(elDir("p","La recuperación se estima con márgenes directos completos de los trabajos vinculados y costes registrados. No calcula amortización fiscal.","secundario"));
  return b;
}
async function objetivosDir(){
  const datos=await apiDir("escenarios");
  if(vistaDir!=="objetivos")return;
  const b=elDir("div"),sel=campoDir("escenario","Escenario","select",opcionesDir("dir-escenarios"),"Previsto");
  const f=elDir("form"),g=elDir("div","","cuadricula"),salida=elDir("div");
  const campos=[["fijos","Gastos fijos mensuales (€)"],["variable_pct","Costes variables (% de facturación)"],["remuneracion","Remuneración objetivo (€)"],
    ["facturacion","Facturación objetivo (€)"],["ticket","Importe medio por trabajo (€)"],["dias","Días laborables"],["horas","Horas productivas"]];
  for(const [k,t] of campos){const c=campoDir(k,t);c.querySelector("input").inputMode="decimal";c.querySelector("input").required=true;g.append(c);}
  const calcular=elDir("button","Calcular simulación","boton-principal");f.append(g,calcular);
  const historial=informeDir?.sugerencias;
  if(historial){
    const recuperar=elDir("button","Usar referencias del periodo","boton-secundario");
    recuperar.type="button";
    recuperar.addEventListener("click",()=>{
      for(const k of ["fijos","ticket","variable_pct"]){
        if(historial[k]!=null && (k!=="variable_pct" || historial[k]<10000))f.elements[k].value=(historial[k]/100).toFixed(2);
      }
    });
    f.append(recuperar,elDir("p","Facturación observada "+dineroDir(historial.facturacion_historica)+
      " · Tiempo medio registrado "+horasDir(historial.tiempo_medio),"secundario"));
  }
  if(esAdmin){const guardar=elDir("button","Guardar escenario","boton-secundario");guardar.value="guardar";f.append(guardar);}
  function leer(){for(const [k] of campos)f.elements[k].value=datos[sel.querySelector("select").value]?.[k] ?? "";salida.replaceChildren();}
  sel.addEventListener("change",leer);leer();
  f.addEventListener("submit",async e=>{
    e.preventDefault();const x=datosDir(f),nombre=sel.querySelector("select").value;
    try{
      const guardar=e.submitter.value==="guardar";
      const r=await apiDir(guardar?"escenarios/"+encodeURIComponent(nombre):"simulacion",guardar?"PUT":"POST",x);
      if(guardar)datos[nombre]=x;
      salida.replaceChildren(tablaDir(["Indicador simulado","Resultado"],[["Punto de equilibrio",dineroDir(r.equilibrio)],
        ["Facturación necesaria",dineroDir(r.necesario)],["Trabajos al mes",r.trabajos],["Trabajos al día",r.diarios],
        ["Facturación necesaria por hora productiva",dineroDir(r.hora)]]));
      mensajeDir(guardar?"Escenario guardado.":"");
    }catch(error){mensajeDir(error.message,true);}
  });
  b.append(elDir("p","Simulación independiente de los datos reales.","secundario"),sel,f,salida);
  $d("dir-contenido").replaceChildren(b);
}
function graficoDir(t,series,formato=dineroDir){
  const b=elDir("article","","dir-grafico");b.append(elDir("h3",t));
  const max=Math.max(1,...series.flatMap(s=>s.slice(1).map(v=>Math.abs(v || 0))));
  for(const [label,...valores] of series){
    b.append(elDir("strong",label));
    valores.forEach((v,i)=>{
      if(v===null)return;
      b.append(elDir("span"," "+formato(v)));
      const barra=elDir("div","", "dir-barra"+(v<0?" dir-negativa":i?" secundaria":""));
      barra.style.width=(Math.abs(v)/max*100)+"%";barra.setAttribute("aria-hidden","true");b.append(barra);
    });
  }
  if(!series.length)b.append(elDir("p","Sin datos."));
  return b;
}
function informesDir(d){
  const g=elDir("div","","dir-graficos"),grupos={};
  for(const r of d.gastos)grupos[r.clasificacion]=(grupos[r.clasificacion]||0)+r.operativo;
  const especialidad={},volumen={};
  for(const s of d.servicios){
    if(s.casos)especialidad[s.categoria]=(especialidad[s.categoria]||0)+s.margen;
    volumen[s.nombre]=(volumen[s.nombre]||0)+s.trabajos;
  }
  g.append(graficoDir("Facturación sin IVA y cobros por mes",d.mensual.map(m=>[m.mes,m.base,m.cobros])),
    graficoDir("Gasto operativo por categoría",Object.entries(grupos)),graficoDir("Margen directo por especialidad",Object.entries(especialidad)),
    graficoDir("Trabajos por servicio",Object.entries(volumen),v=>v),
    graficoDir("Facturación sin IVA por tipo de cliente",[["Talleres",d.resumen.talleres_base],["Particulares",d.resumen.particulares_base],["Empresas",d.resumen.empresas_base]]),
    graficoDir("Clientes nuevos por mes",d.mensual.map(m=>[m.mes,m.nuevos]),v=>v),
    graficoDir("Inversión acumulada en EUR",d.mensual.map(m=>[m.mes,m.inversion_acumulada])),
    graficoDir("Cobros pendientes al cierre por mes",d.mensual.map(m=>[m.mes,m.pendiente])));
  const b=elDir("div");
  const formatos=selectorDir("Exportar informe",["Cuadro de mando","Trabajos","Clientes","Servicios","Gastos","Equipos"],nombre=>{
    const id={"Cuadro de mando":"cuadro",Trabajos:"trabajos",Clientes:"clientes",Servicios:"servicios",Gastos:"gastos",Equipos:"equipos"}[nombre];
    const acciones=elDir("div","","acciones-orden");
    for(const [ext,rotulo] of [["pdf","PDF"],["csv","CSV"],["xlsx","Excel"]]){
      const a=enlaceDir("Exportar "+rotulo,"/api/direccion/informe."+ext+"?"+consultaDir+"&seccion="+id);a.className="boton-secundario";acciones.append(a);
    }
    return acciones;
  });b.append(formatos,g);return b;
}
function pintarDir(){
  if(!informeDir)return;
  if(vistaDir==="objetivos"){objetivosDir().catch(e=>mensajeDir(e.message,true));return;}
  const render={cuadro:cuadroDir,trabajos:trabajosDir,clientes:clientesDir,servicios:serviciosDir,gastos:gastosDir,equipos:equiposDir,informes:informesDir};
  $d("dir-contenido").replaceChildren(render[vistaDir](informeDir));
}
async function cargarDir(){
  const t=++turnoDir;
  mensajeDir("");
  try{
    const q=new URLSearchParams(new FormData(formDir));
    const d=await apiDir("informe?"+q);
    if(t!==turnoDir)return;
    informeDir=d;consultaDir=q.toString();
    $d("dir-periodo").textContent=d.desde+" — "+d.hasta+($d("dir-comparar").checked?" · Comparación "+d.comparacion_desde+" — "+d.comparacion_hasta:"");
    pintarDir();
  }catch(error){if(t===turnoDir)mensajeDir(error.message,true);}
}
for(const b of navDir)b.addEventListener("click",()=>{
  vistaDir=b.dataset.vista;
  for(const n of navDir){n.className=n===b?"boton-principal":"boton-secundario";n.setAttribute("aria-pressed",String(n===b));}
  pintarDir();
});
formDir.elements.periodo.addEventListener("change",()=>{
  const custom=formDir.elements.periodo.value==="personalizado";
  for(const id of ["dir-desde","dir-hasta"]){$d(id).hidden=!custom;$d(id).querySelector("input").required=custom;}
});
formDir.addEventListener("submit",e=>{e.preventDefault();cargarDir();});
$d("dir-comparar").addEventListener("change",()=>{
  if(informeDir){$d("dir-periodo").textContent=informeDir.desde+" — "+informeDir.hasta+
    ($d("dir-comparar").checked?" · Comparación "+informeDir.comparacion_desde+" — "+informeDir.comparacion_hasta:"");pintarDir();}
});
navDir[0].click();cargarDir();
