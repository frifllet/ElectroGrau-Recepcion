"use strict";

const raizPrueba = "/api/facturacion-pruebas";
const formularioPrueba = document.getElementById("prueba-borrador");
const lineasPrueba = document.getElementById("prueba-lineas");
const filtrosPrueba = document.getElementById("prueba-filtros");
const avisoPrueba = document.getElementById("facturacion-aviso");
const monedaPrueba = new Intl.NumberFormat("es-ES",{style:"currency",currency:"EUR"});
let editandoPrueba = null;
let peticionPrueba = 0;

async function facturaApi(ruta="", metodo="GET", datos) {
  const cabeceras = {Accept:"application/json"};
  if (datos !== undefined) {
    cabeceras["Content-Type"]="application/json";
    cabeceras["X-CSRF-Token"]=document.querySelector('meta[name="csrf-token"]').content;
  }
  const r=await (window.EG?.peticion || fetch)(raizPrueba+ruta,{method:metodo,headers:cabeceras,cache:"no-store",
    body:datos===undefined ? undefined : JSON.stringify(datos)});
  if(r.status===401) location.replace("/acceso");
  const resultado=await r.json();
  if(!r.ok) throw new Error(resultado.error || "La operación de prueba no se pudo completar.");
  return resultado;
}

function nodoPrueba(tipo, texto, clase) {
  const nodo=document.createElement(tipo);
  nodo.textContent=texto;
  if(clase)nodo.className=clase;
  return nodo;
}

function botonPrueba(texto, operacion) {
  const boton=nodoPrueba("button",texto,"boton-secundario");
  boton.type="button";
  boton.addEventListener("click",async()=>{
    boton.disabled=true;
    avisoPrueba.textContent="";
    try { await operacion(); }
    catch(e){avisoPrueba.textContent=e.message;}
    finally{boton.disabled=false;}
  });
  return boton;
}

function agregarPrueba(datos={}) {
  const fila=nodoPrueba("fieldset","","cuadricula");
  const tipos=["servicio","mano de obra","material","externo"];
  for(const [nombre,titulo,valor] of [["tipo","Tipo",datos.tipo || tipos[0]],
                                      ["concepto","Concepto",datos.concepto || ""],
                                      ["cantidad","Cantidad",datos.cantidad || "1"],
                                      ["precio","Precio sin IVA",datos.precio ?? ""],
                                      ["descuento","Descuento %",datos.descuento ?? "0"],
                                      ["tasa","IVA %",datos.tasa ?? "21"]]){
    const etiqueta=nodoPrueba("label",titulo);
    const campo=document.createElement(nombre==="tipo" ? "select" : "input");
    if(nombre==="tipo")campo.append(...tipos.map(t=>new Option(t,t)));
    else campo.inputMode=nombre==="concepto" ? "text" : "decimal";
    campo.dataset.linea=nombre;
    campo.value=valor;
    campo.required=true;
    etiqueta.append(campo);
    fila.append(etiqueta);
  }
  fila.append(botonPrueba("Quitar concepto",()=>fila.remove()));
  lineasPrueba.append(fila);
}

function rellenarPrueba(parte, valores) {
  for(const campo of ["nombre","nif","domicilio"]){
    formularioPrueba.elements.namedItem(parte+"-"+campo).value=valores?.[campo] || "";
  }
}

function elegirPrueba(datos=null) {
  editandoPrueba=datos;
  formularioPrueba.reset();
  lineasPrueba.replaceChildren();
  if(datos){
    for(const campo of ["fecha","forma","plazo","ordenes","tipo_cliente"]){
      if(datos[campo]!==undefined)formularioPrueba.elements.namedItem(campo).value=datos[campo];
    }
    rellenarPrueba("cliente",datos.cliente);
    rellenarPrueba("emisor",datos.emisor);
    datos.lineas.forEach(agregarPrueba);
  } else {
    formularioPrueba.elements.fecha.value=new Date().toLocaleDateString("sv-SE");
    formularioPrueba.elements.ordenes.value=new URLSearchParams(location.search).get("orden") || "";
    agregarPrueba();
  }
  formularioPrueba.hidden=false;
}

function ordenesPrueba() {
  return formularioPrueba.elements.ordenes.value.split(",").map(s=>s.trim()).filter(Boolean).map(Number);
}

async function refrescarPrueba() {
  const turno=++peticionPrueba;
  const consulta=new URLSearchParams(new FormData(filtrosPrueba));
  const datos=await facturaApi("?"+consulta);
  if(turno!==peticionPrueba)return;
  const destino=document.getElementById("prueba-documentos");
  destino.replaceChildren();
  const enlaces=nodoPrueba("div","","acciones-orden");
  for(const [extension,titulo] of [["csv","CSV"],["xlsx","Excel"],["zip","ZIP con PDF originales"]]){
    const enlace=nodoPrueba("a",titulo,"boton-secundario");
    enlace.href=raizPrueba+"/historico."+extension+"?"+consulta;
    enlaces.append(enlace);
  }
  destino.append(enlaces);
  const emitidas=datos.filter(d=>d.numero!==null);
  const importes=["base","iva","total","cobrado","saldo"].map(k=>
    k+" "+monedaPrueba.format(emitidas.reduce((suma,d)=>suma+d[k],0)/100));
  destino.append(nodoPrueba("p",emitidas.length+" documentos emitidos en pruebas · "+importes.join(" · ")));
  if(!datos.length)destino.append(nodoPrueba("p","No hay documentos de prueba."));
  for(const d of datos){
    const bloque=nodoPrueba("article","","orden");
    const referencias=nodoPrueba("div","","acciones-orden");
    bloque.append(nodoPrueba("strong",d.referencia+" · "+d.cliente.nombre),
      nodoPrueba("p",d.fecha+" · "+monedaPrueba.format(d.total/100)+" · Cobrado en pruebas "+monedaPrueba.format(d.cobrado/100)));
    const ver=nodoPrueba("a","Ver documento","boton-secundario");
    ver.href="/facturacion-pruebas/"+d.id+"/documento";
    const pdf=nodoPrueba("a","PDF de prueba","boton-secundario");
    pdf.href=raizPrueba+"/"+d.id+".pdf";
    referencias.append(ver,pdf);
    if(d.numero===null){
      if(!d.rectifica)referencias.append(botonPrueba("Editar borrador",()=>elegirPrueba(d)));
      for(const cobrar of d.rectifica ? [false] : [false,true]){
        referencias.append(botonPrueba(cobrar ? "Emitir y cobrar en pruebas" : "Emitir en pruebas",async()=>{
          if(!confirm("¿Confirmas la emisión de "+d.referencia+" en pruebas?"))return;
          await facturaApi("/"+d.id+"/emitir","POST",{revision:d.revision,cobrar});
          await refrescarPrueba();
        }));
      }
    } else if(!d.rectifica){
      referencias.append(botonPrueba("Rectificar en pruebas",async()=>{
        const motivo=prompt("Motivo de la rectificación de prueba");
        if(!motivo?.trim())return;
        await facturaApi("/"+d.id+"/rectificar","POST",{motivo});
        await refrescarPrueba();
      }));
    }
    bloque.append(referencias);
    destino.append(bloque);
  }
}

document.getElementById("prueba-nueva").addEventListener("click",()=>elegirPrueba());
document.getElementById("prueba-cerrar").addEventListener("click",()=>{formularioPrueba.hidden=true;});
document.getElementById("prueba-linea").addEventListener("click",()=>agregarPrueba());
document.getElementById("prueba-recuperar").addEventListener("click",async()=>{
  try {
    const ordenes=ordenesPrueba();
    const datos=await facturaApi("/ordenes","POST",{ordenes});
    if(ordenes.join()!==ordenesPrueba().join())return;
    rellenarPrueba("cliente",datos.cliente);
    formularioPrueba.elements.tipo_cliente.value=datos.tipo_cliente;
    lineasPrueba.replaceChildren();
    datos.lineas.forEach(agregarPrueba);
    avisoPrueba.textContent="Recuperadas: "+datos.referencias.join(", ");
  }catch(e){avisoPrueba.textContent=e.message;}
});
formularioPrueba.addEventListener("submit",async e=>{
  e.preventDefault();
  const boton=e.submitter;
  if(boton.disabled)return;
  if(window.EG && !EG.comenzar(formularioPrueba))return;
  let guardado=false;
  boton.disabled=true;
  const datos=Object.fromEntries(new FormData(formularioPrueba));
  const parte=nombre=>Object.fromEntries(["nombre","nif","domicilio"].map(k=>[k,datos[nombre+"-"+k]]));
  const lineas=[...lineasPrueba.children].map(fila=>Object.fromEntries(
    [...fila.querySelectorAll("[data-linea]")].map(c=>[c.dataset.linea,c.value])));
  try {
    const d=editandoPrueba;
    await facturaApi(d ? "/"+d.id : "",d ? "PUT" : "POST",{
      emisor:parte("emisor"),cliente:parte("cliente"),ordenes:ordenesPrueba(),lineas,
      tipo_cliente:datos.tipo_cliente,revision:d?.revision,fecha:datos.fecha,forma:datos.forma,plazo:Number(datos.plazo)
    });
    guardado=true;
    formularioPrueba.hidden=true;
    avisoPrueba.textContent="Borrador de prueba guardado.";
    await refrescarPrueba();
  }catch(error){avisoPrueba.textContent=error.message;}
  finally{boton.disabled=false;window.EG?.terminar(formularioPrueba,guardado);}
});
filtrosPrueba.addEventListener("submit",e=>{
  e.preventDefault();
  refrescarPrueba().catch(error=>{avisoPrueba.textContent=error.message;});
});
refrescarPrueba().catch(error=>{avisoPrueba.textContent=error.message;});
