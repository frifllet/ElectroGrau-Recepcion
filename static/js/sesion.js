"use strict";

(() => {
  const segundos=Number(document.body.dataset.inactividad);
  const csrf=document.querySelector('meta[name="csrf-token"]')?.content;
  if(!(segundos>0) || !csrf)return;
  let ultima=Date.now(), ultimoEnvio=ultima;
  const bloquear=()=>{
    window.EG?.omitirSalida();
    document.body.style.visibility="hidden";
    location.replace("/acceso");
  };
  function inactiva(){
    if(Date.now()-ultima<segundos*1000)return false;
    bloquear();
    return true;
  }
  for(const evento of ["pointerdown","keydown"])document.addEventListener(evento,e=>{
    if(!e.isTrusted || inactiva())return;
    ultima=Date.now();
    if(ultima-ultimoEnvio>15000){
      ultimoEnvio=ultima;
      fetch("/sesion/actividad",{method:"POST",headers:{"X-CSRF-Token":csrf}}).then(r=>{
        if(r.status===401)bloquear();
      }).catch(()=>{ultimoEnvio=0;});
    }
  },{passive:true});
  setInterval(inactiva,5000);
  document.addEventListener("visibilitychange",inactiva);
})();
