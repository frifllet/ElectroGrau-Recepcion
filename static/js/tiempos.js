"use strict";
const tiempo=id=>document.getElementById(id);
const rutaTiempo="/api/direccion/ordenes/"+document.body.dataset.orden+"/tiempos";
let estadoTiempo;
const horaTiempo=new Intl.DateTimeFormat("es-ES",{dateStyle:"short",timeStyle:"short"});
const mostrarHora=v=>horaTiempo.format(new Date(v*1000));
function elementoTiempo(tag,texto=""){
  const n=document.createElement(tag);n.textContent=texto;return n;
}
function duracionTiempo(s){
  return Math.floor(s/3600)+" h "+Math.floor(s%3600/60)+" min "+s%60+" s";
}
async function apiTiempo(datos){
  const r=await (window.EG?.peticion || fetch)(rutaTiempo,datos ? {method:"POST",headers:{"Content-Type":"application/json",
    "X-CSRF-Token":document.querySelector('meta[name=csrf-token]').content},body:JSON.stringify(datos)} : {cache:"no-store"});
  if(r.status===401)location.replace("/acceso");
  const d=await r.json();if(!r.ok)throw new Error(d.error || "No se pudo completar la operación.");
  return d;
}
function errorTiempo(e){tiempo("tiempo-aviso").textContent=e.message;}
async function aplicarTiempo(datos,boton){
  if(boton.disabled)return;
  const form=boton.form;
  if(form && datos.inicio>=datos.fin){
    window.EG?.campoInvalido(form.elements.fin,"El fin debe ser posterior al inicio.");
    return;
  }
  if(window.EG && !window.EG.comenzar(boton))return;
  boton.disabled=true;
  let guardado=false;
  try {
    await apiTiempo(datos);
    guardado=true;
    if(form?.id==="tiempo-manual")form.reset();
    tiempo("tiempo-aviso").textContent="Tiempo registrado.";
  }
  catch(e){errorTiempo(e);}
  finally{
    boton.disabled=false;
    window.EG?.terminar(boton,guardado);
  }
  if(guardado)cargarTiempo().catch(errorTiempo);
}
function indicarTiempo(){
  if(!estadoTiempo)return;
  const d=estadoTiempo;
  const sumas={"Intervención":0,"Espera de recambios":0};
  for(const t of d.tramos)sumas[t.tipo]+=t.fin-t.inicio;
  for(const s of d.sesiones)if(s.estado==="En curso")sumas[s.tipo]+=Math.max(0,Math.floor(Date.now()/1000)-s.actual);
  const diferencia=(a,b)=>{
    const leer=x=>/^\d{2}\/\d{2}\//.test(x) ? new Date(x.slice(0,10).split("/").reverse().join("-")+"T"+x.slice(11)).getTime() : new Date(x).getTime();
    const segundos=Math.floor(((b ? leer(b) : Date.now())-leer(a))/1000);
    return Number.isFinite(segundos) && segundos>=0 ? duracionTiempo(segundos) : "Sin determinar";
  };
  tiempo("tiempo-resumen").replaceChildren(...[
    ["Intervención efectiva",duracionTiempo(sumas.Intervención)],
    ["Espera de recambios",duracionTiempo(sumas["Espera de recambios"])],
    [d.entrega ? "Permanencia hasta la entrega" : "Permanencia hasta ahora",diferencia(d.entrada,d.entrega)]
  ].map(([k,v])=>{const el=elementoTiempo("div");el.className="dir-indicador";el.append(elementoTiempo("h3",k),elementoTiempo("strong",v));return el;}));
}
async function cargarTiempo(){
  const d=estadoTiempo=await apiTiempo();
  indicarTiempo();
  const activa=d.sesiones.find(s=>s.estado!=="Finalizada");
  const acciones=tiempo("tiempo-acciones");
  acciones.replaceChildren();
  tiempo("tiempo-tipo").disabled=Boolean(activa);
  if(activa)tiempo("tiempo-tipo").value=activa.tipo;
  if(activa && activa.usuario_id!==d.usuario && !d.administrar)
    acciones.append(elementoTiempo("p","Otro usuario tiene una sesión abierta en esta orden."));
  else for(const [accion,label] of activa ? [[activa.estado==="En pausa"?"reanudar":"pausar",activa.estado==="En pausa"?"Reanudar":"Pausar"],["finalizar","Finalizar"]] : [["iniciar","Iniciar intervención o espera"]]){
    const b=elementoTiempo("button",label);b.type="button";b.className="boton-principal";
    b.addEventListener("click",()=>aplicarTiempo({accion,tipo:tiempo("tiempo-tipo").value,sesion_id:activa?.id},b));
    acciones.append(b);
  }
  const contenedor=tiempo("tiempo-tramos");
  contenedor.replaceChildren(...d.tramos.map(t=>{
    const el=elementoTiempo("article");el.className="orden";
    el.append(elementoTiempo("strong",t.tipo),elementoTiempo("p",mostrarHora(t.inicio)+" → "+mostrarHora(t.fin)+" · "+duracionTiempo(t.fin-t.inicio)));
    if(d.administrar && d.sesiones.find(s=>s.id===t.sesion_id)?.estado==="Finalizada"){
      const details=elementoTiempo("details"),f=document.createElement("form");
      f.setAttribute("data-guardar-cambios","");
      details.append(elementoTiempo("summary","Corregir tramo"));
      for(const [nombre,label,tipo] of [["inicio","Inicio corregido","datetime-local"],["fin","Fin corregido","datetime-local"],["motivo","Motivo de corrección","text"]]){
        const l=elementoTiempo("label",label),i=document.createElement("input");i.name=nombre;i.type=tipo;i.required=true;l.append(i);f.append(l);
      }
      const b=elementoTiempo("button","Guardar corrección");b.className="boton-secundario";f.append(b);details.append(f);
      f.addEventListener("submit",e=>{e.preventDefault();const x=Object.fromEntries(new FormData(f));
        aplicarTiempo({accion:"corregir",tramo_id:t.id,motivo:x.motivo,inicio:new Date(x.inicio).toISOString(),
          fin:new Date(x.fin).toISOString()},b);});el.append(details);
    }
    return el;
  }));
  if(!d.tramos.length)contenedor.append(elementoTiempo("p","Todavía no hay tramos registrados."));
}
tiempo("tiempo-manual").addEventListener("submit",e=>{
  e.preventDefault();const d=Object.fromEntries(new FormData(e.target));
  aplicarTiempo({accion:"manual",tipo:tiempo("tiempo-tipo").value,inicio:new Date(d.inicio).toISOString(),
    fin:new Date(d.fin).toISOString()},e.submitter);
});
cargarTiempo().catch(errorTiempo);
setInterval(indicarTiempo,1000);
document.addEventListener("visibilitychange",()=>{
  if(!document.hidden && !document.querySelector("#tiempo-tramos details[open]"))cargarTiempo().catch(errorTiempo);
});
