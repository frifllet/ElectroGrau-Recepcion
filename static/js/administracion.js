"use strict";

const elemento = id => document.getElementById(id);
const fecha = valor => valor ? new Date(valor).toLocaleString("es-ES",{hour12:false}) : "Sin registro";
const bytes = valor => valor >= 1024**3 ? (valor / 1024**3).toLocaleString("es-ES",{maximumFractionDigits:2})+" GiB" :
  (valor / 1024**2).toLocaleString("es-ES",{maximumFractionDigits:2})+" MiB";
const navegacion = [...document.querySelectorAll("[data-apartado]")];
const formularioUsuario = elemento("admin-usuario-form");
const formularioPermisos = elemento("admin-permisos-form");
let permisosAsignables = null;
let cuentas = [];
let apartado = "";
let turno = 0;
let actividad = Date.now();
let enviada = actividad;

function comprobarInactividad() {
  if (Date.now()-actividad < Number(document.body.dataset.inactividad)*1000) return false;
  document.body.style.visibility="hidden";
  location.replace("/acceso");
  return true;
}

for (const evento of ["pointerdown","keydown"]) document.addEventListener(evento,e=>{
  if (!e.isTrusted || comprobarInactividad()) return;
  actividad=Date.now();
  if (actividad-enviada>=15000) {
    enviada=actividad;
    pedir("/sesion/actividad","POST",{}).catch(()=>{enviada=0;});
  }
},{passive:true});
setInterval(comprobarInactividad,5000);
document.addEventListener("visibilitychange",comprobarInactividad);

async function pedir(url, metodo = "GET", contenido) {
  const headers = {"Accept":"application/json"};
  if (contenido) {
    headers["Content-Type"]="application/json";
    headers["X-CSRF-Token"]=document.querySelector('meta[name="csrf-token"]').content;
  }
  const respuesta=await (window.EG?.peticion || fetch)(url,{method:metodo,headers,cache:"no-store",
                                   body:contenido ? JSON.stringify(contenido) : undefined});
  if (respuesta.status === 401) location.replace("/acceso");
  const datos=await respuesta.json().catch(()=>({}));
  if (!respuesta.ok) throw new Error(datos.error || "No se pudo completar la operación.");
  return datos;
}

function aviso(texto, error = false) {
  const salida=elemento("admin-aviso");
  salida.textContent=texto;
  salida.className="mensaje "+(error ? "error" : "exito");
}

function pintar(id, lineas, etiqueta) {
  const destino=elemento(id);
  destino.replaceChildren();
  for (const linea of lineas) {
    const fila=document.createElement(etiqueta);
    fila.textContent=linea;
    destino.append(fila);
  }
}

function estadoTarea(tarea) {
  if (!tarea.registrada) return tarea.estado;
  return tarea.estado + (tarea.operativa ? " · Última ejecución correcta" : " · Sin ejecución correcta confirmada");
}

function ajustarUsuario() {
  const formulario=formularioUsuario;
  const accion=formulario.accion.value;
  const nueva=accion==="alta";
  elemento("admin-elegir-cuenta").hidden=nueva;
  formulario.usuario.disabled=nueva;
  formulario.usuario.required=!nueva;
  elemento("admin-alta").hidden=!nueva;
  formulario.nombre.required=nueva;
  elemento("admin-elegir-perfil").hidden=!nueva && accion!=="perfil";
  elemento("admin-nueva-clave").hidden=!nueva && accion!=="clave";
  formulario.clave.required=nueva || accion==="clave";
}

function pintarUsuarios(datos) {
  cuentas=datos;
  pintar("admin-lista-usuarios",cuentas.map(c =>
    (c.nombre_visible ? c.nombre_visible+" ("+c.nombre+")" : c.nombre)+" · "+c.perfil+" · "+(c.activo ? "Activa" : "Desactivada")+" · Último acceso: "+fecha(c.ultimo_acceso)+
    (c.perfil==="administrador" ? " · Acceso completo" : " · Permisos adicionales: "+(c.permisos?.join(", ") || "Ninguno"))),"li");
  const selector=elemento("admin-usuario");
  const anterior=selector.value;
  selector.replaceChildren(new Option("Selecciona una cuenta",""), ...cuentas.map(c=>new Option(c.nombre,String(c.id))));
  selector.value=cuentas.some(c=>String(c.id)===anterior) ? anterior : "";
  ajustarUsuario();
}

async function cargar() {
  const actual=apartado, consulta=++turno;
  try {
    switch (actual) {
      case "usuarios": {
        const datos=await pedir("/api/admin/usuarios?permisos=1");
        if (consulta===turno) pintarUsuarios(datos);
        break;
      }
      case "actividad": {
        const filtros=new URLSearchParams(new FormData(elemento("admin-filtros")));
        const datos=await pedir("/api/seguridad/actividad?"+filtros);
        if (consulta===turno) pintar("admin-eventos",datos.length ? datos.map(f=>
          fecha(f.fecha_utc)+" · "+(f.usuario || "Sistema")+" · "+f.operacion+" · "+f.recurso+
          (f.recurso_id===null ? "" : " #"+f.recurso_id)) : ["Sin resultados para estos filtros."],"li");
        break;
      }
      case "copias": {
        const datos=await pedir("/api/admin/copias");
        if (consulta!==turno) break;
        const correcta=datos.actividad.find(a=>a.resultado==="correcta" && ["crear","diaria"].includes(a.operacion) &&
                                               datos.archivos.some(f=>f.id===a.archivo));
        const verificada=datos.actividad.find(a=>a.resultado==="correcta" && datos.archivos.some(f=>f.id===a.archivo));
        pintar("admin-resumen-copias",["Destino: "+datos.destino,
          "Última copia verificada: "+fecha(verificada?.fecha_utc),
          "Última copia correcta: "+fecha(correcta?.fecha_utc), "Tarea diaria: "+estadoTarea(datos.tarea),
          "Próxima ejecución: "+fecha(datos.tarea.proxima),"Sincronización con Dropbox: "+datos.sincronizacion],"p");
        pintar("admin-lista-copias",datos.archivos.map(c=>c.id+" · "+fecha(c.fecha)+" · "+bytes(c.bytes)+
          (c.cifrada ? " · Cifrada" : " · Copia anterior sin cifrar")),"li");
        pintar("admin-historial-copias",datos.actividad.map(a=>fecha(a.fecha_utc)+" · "+a.operacion+" · "+a.resultado+
          (a.archivo ? " · "+a.archivo : "")),"li");
        elemento("admin-copia").replaceChildren(new Option("Crear copia cifrada",""),
          ...datos.archivos.map(c=>new Option("Verificar "+c.id,c.id)));
        elemento("admin-restaurar-copia").replaceChildren(new Option("Selecciona una copia",""),
          ...datos.archivos.map(c=>new Option(c.id,c.id)));
        break;
      }
      case "seguridad": {
        const datos=await pedir("/api/admin/seguridad");
        if (consulta===turno) elemento("admin-plazo").value=datos.inactividad/60;
        break;
      }
      default: {
        const datos=await pedir("/api/admin/estado");
        if (consulta!==turno) break;
        elemento("admin-capacidad").value=datos.volumen ? (datos.volumen-datos.espacio)/datos.volumen : 0;
        pintar("admin-rutas",[
          bytes(datos.espacio)+" disponibles de "+bytes(datos.volumen),
          ...(datos.espacio<5*1024**3 ? ["Aviso: quedan menos de 5 GiB en el volumen de copias."] : []),
          ...datos.almacenes.map(a=>a.titulo+" · "+bytes(a.bytes)+" · "+a.ruta),
          "Sincronización con Dropbox: "+datos.sincronizacion],"p");
        pintar("admin-diagnostico",["Versión: "+datos.version,"SQLite: "+datos.sqlite,
          "HTTPS: "+(datos.https ? "Detectado" : "No detectado en esta conexión"),
          "Espacio disponible: "+bytes(datos.espacio),"Última copia verificada: "+fecha(datos.ultima?.fecha_utc),
          "Tarea diaria: "+estadoTarea(datos.tarea),"Próxima ejecución: "+fecha(datos.tarea.proxima),
          "Cifrado: "+(datos.clave_configurada ? "Clave externa disponible" : "Pendiente configurar clave externa"),
          ...(datos.errores.length ? datos.errores.map(f=>fecha(f.fecha_utc)+" · Falló: "+f.operacion) : ["Sin errores de copia registrados."])],"p");
      }
    }
  } catch (error) {
    if (consulta===turno) aviso(error.message,true);
  }
}

for (const boton of navegacion) boton.addEventListener("click",()=>{
  cerrarEditorUsuario();
  formularioPermisos.hidden=true;
  apartado=boton.dataset.apartado;
  for (const opcion of navegacion) {
    const actual=opcion===boton;
    opcion.setAttribute("aria-pressed",actual);
    opcion.classList.toggle("boton-principal",actual);
    opcion.classList.toggle("boton-secundario",!actual);
    elemento("admin-"+opcion.dataset.apartado).classList.toggle("oculto",!actual);
  }
  for (const campo of document.querySelectorAll('input[type="password"]')) campo.value="";
  aviso("");
  cargar();
});

function cerrarEditorUsuario() {
  formularioUsuario.reset();
  formularioUsuario.hidden=true;
}

for (const boton of document.querySelectorAll("[data-accion-usuario]")) boton.addEventListener("click",()=>{
  formularioPermisos.hidden=true;
  formularioUsuario.reset();
  formularioUsuario.accion.value=boton.dataset.accionUsuario;
  elemento("admin-usuario-titulo").textContent=boton.textContent;
  ajustarUsuario();
  formularioUsuario.hidden=false;
  (formularioUsuario.usuario.disabled ? formularioUsuario.nombre : formularioUsuario.usuario).focus();
});
elemento("admin-cancelar-usuario").addEventListener("click",cerrarEditorUsuario);
function pintarPermisosAsignados() {
  const cuenta=permisosAsignables?.cuentas.find(c=>String(c.id)===formularioPermisos.usuario.value);
  const contenedor=elemento("admin-permisos-alcances");
  contenedor.replaceChildren();
  if(!cuenta)return;
  for(const permiso of permisosAsignables.alcances){
    const restriccion=permiso.startsWith("bloquear_");
    if(restriccion && !permisosAsignables.bloqueos_por_perfil[cuenta.perfil]?.includes(permiso))continue;
    if(!restriccion && cuenta.perfil==="laboratorio" && permiso!=="inventario_movimientos")continue;
    const etiqueta=document.createElement("label");
    const control=document.createElement("input");
    control.type="checkbox";
    control.name="permiso";
    control.value=permiso;
    control.checked=cuenta.permisos.includes(permiso);
    etiqueta.append(control," "+permiso.replaceAll("_"," "));
    contenedor.append(etiqueta);
  }
}
elemento("admin-permisos-abrir").addEventListener("click",async()=>{
  try {
    permisosAsignables=await pedir("/api/economia/permisos");
    if(apartado!=="usuarios")return;
    cerrarEditorUsuario();
    formularioPermisos.reset();
    formularioPermisos.usuario.replaceChildren(new Option("Selecciona una cuenta",""),
      ...permisosAsignables.cuentas.map(c=>new Option(c.nombre,String(c.id))));
    pintarPermisosAsignados();
    formularioPermisos.hidden=false;
    formularioPermisos.usuario.focus();
  }catch(error){aviso(error.message,true);}
});
formularioPermisos.usuario.addEventListener("change",pintarPermisosAsignados);
elemento("admin-permisos-cancelar").addEventListener("click",()=>{
  formularioPermisos.reset();
  formularioPermisos.hidden=true;
});

function gestionarFormulario(id, guardar) {
  elemento(id).addEventListener("submit",async e=>{
    e.preventDefault();
    const formulario=e.currentTarget;
    const boton=formulario.querySelector('button[type="submit"]');
    if (boton.disabled || window.EG && !EG.comenzar(formulario)) return;
    let guardado=false;
    const datos=Object.fromEntries(new FormData(formulario));
    for (const campo of formulario.querySelectorAll('input[type="password"]')) campo.value="";
    boton.disabled=true;
    aviso("Operación en curso…");
    try {
      guardado=(await guardar(datos))!==false;
      if(!guardado)return;
      aviso("Operación completada.");
      await cargar();
    } catch (error) {
      aviso(error.message,true);
    } finally {
      boton.disabled=false;
      window.EG?.terminar(formulario,guardado);
    }
  });
}

elemento("admin-usuario").addEventListener("change",e=>{
  const elegida=cuentas.find(c=>String(c.id)===e.target.value);
  elemento("admin-nombre-visible").value=elegida?.nombre_visible || "";
  if (elegida) elemento("admin-perfil").value=elegida.perfil;
  ajustarUsuario();
});
gestionarFormulario("admin-usuario-form",async datos=>{
  const {usuario,accion,...campos}=datos;
  const estado=accion==="activar" || accion==="desactivar";
  if (["desactivar","revocar"].includes(accion) &&
      !window.confirm(accion==="desactivar" ? "¿Desactivar esta cuenta y cerrar sus sesiones?" : "¿Cerrar las sesiones de esta cuenta?")) return false;
  await pedir("/api/admin/usuarios"+(usuario ? "/"+usuario : ""),"POST",
    {...campos,accion:estado ? "cuenta" : accion,activo:accion==="activar"});
  cerrarEditorUsuario();
});
gestionarFormulario("admin-permisos-form",async datos=>{
  const permisos=[...formularioPermisos.querySelectorAll("input[name=permiso]:checked")].map(c=>c.value);
  await pedir("/api/economia/permisos","PUT",{usuario:Number(datos.usuario),permisos,clave_admin:datos.clave_admin});
  formularioPermisos.reset();
  formularioPermisos.hidden=true;
});
gestionarFormulario("admin-copia-form",({copia,clave_admin})=>pedir(
  "/api/admin/copias"+(copia ? "/"+encodeURIComponent(copia)+"/verificar" : ""),"POST",{clave_admin}));
gestionarFormulario("admin-restaurar-form",({copia,clave_admin})=>pedir(
  "/api/admin/copias/"+encodeURIComponent(copia)+"/restaurar-prueba","POST",{clave_admin}));
gestionarFormulario("admin-seguridad-form",async ({plazo,clave_admin})=>{
  const datos=await pedir("/api/admin/seguridad","PUT",{inactividad:Number(plazo)*60,clave_admin});
  document.body.dataset.inactividad=datos.inactividad;
});
elemento("admin-filtros").addEventListener("submit",e=>{e.preventDefault();cargar();});
elemento("admin-filtros").addEventListener("reset",()=>setTimeout(cargar,0));
for (const boton of document.querySelectorAll("[data-periodo-actividad]")) boton.addEventListener("click",()=>{
  const desde=elemento("admin-filtro-desde"),hasta=elemento("admin-filtro-hasta");
  const hoy=new Date();
  const fechaLocal=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,"0"),String(d.getDate()).padStart(2,"0")].join("-");
  const inicial=new Date(hoy), final=new Date(hoy);
  switch (boton.dataset.periodoActividad) {
    case "semana": inicial.setDate(hoy.getDate()-(hoy.getDay()+6)%7); final.setDate(inicial.getDate()+6); break;
    case "mes": inicial.setDate(1); final.setMonth(hoy.getMonth()+1,0); break;
    case "anterior": inicial.setMonth(hoy.getMonth()-1,1); final.setDate(0); break;
    case "personalizado": desde.focus(); return;
  }
  desde.value=fechaLocal(inicial);
  hasta.value=fechaLocal(final);
  cargar();
});
navegacion[0].click();
