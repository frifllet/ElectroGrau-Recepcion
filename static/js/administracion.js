"use strict";

const elemento = id => document.getElementById(id);
const fecha = valor => valor ? new Date(valor).toLocaleString("es-ES",{hour12:false}) : "Sin registro";
const bytes = valor => (valor / 1024**2).toLocaleString("es-ES",{maximumFractionDigits:2})+" MiB";
const navegacion = [...document.querySelectorAll("[data-apartado]")];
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
  const respuesta=await fetch(url,{method:metodo,headers,cache:"no-store",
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
  const formulario=elemento("admin-usuario-form");
  const nueva=!formulario.usuario.value;
  const accion=formulario.accion.value;
  elemento("admin-alta").hidden=!nueva;
  formulario.nombre.required=nueva;
  elemento("admin-operacion-usuario").hidden=nueva;
  elemento("admin-elegir-perfil").hidden=!nueva && accion!=="perfil";
  elemento("admin-nueva-clave").hidden=!nueva && accion!=="clave";
  formulario.clave.required=nueva || accion==="clave";
}

function pintarUsuarios(datos) {
  cuentas=datos;
  pintar("admin-lista-usuarios",cuentas.map(c =>
    c.nombre+" · "+c.perfil+" · "+(c.activo ? "Activa" : "Desactivada")+" · Último acceso: "+fecha(c.ultimo_acceso)),"li");
  const selector=elemento("admin-usuario");
  const anterior=selector.value;
  selector.replaceChildren(new Option("Crear cuenta",""), ...cuentas.map(c=>new Option(c.nombre,String(c.id))));
  selector.value=cuentas.some(c=>String(c.id)===anterior) ? anterior : "";
  ajustarUsuario();
}

async function cargar() {
  const actual=apartado, consulta=++turno;
  try {
    switch (actual) {
      case "usuarios": {
        const datos=await pedir("/api/admin/usuarios");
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
        const correcta=datos.actividad.find(a=>a.resultado==="correcta" && a.operacion!=="verificar" &&
                                               datos.archivos.some(f=>f.id===a.archivo));
        pintar("admin-resumen-copias",["Destino: "+datos.destino,
          "Última copia correcta: "+fecha(correcta?.fecha_utc), "Tarea diaria: "+estadoTarea(datos.tarea),
          "Próxima ejecución: "+fecha(datos.tarea.proxima),"Sincronización con Dropbox: "+datos.sincronizacion],"p");
        pintar("admin-lista-copias",datos.archivos.map(c=>c.id+" · "+fecha(c.fecha)+" · "+bytes(c.bytes)+
          (c.cifrada ? " · Cifrada" : " · Copia anterior sin cifrar")),"li");
        pintar("admin-historial-copias",datos.actividad.map(a=>fecha(a.fecha_utc)+" · "+a.operacion+" · "+a.resultado+
          (a.archivo ? " · "+a.archivo : "")),"li");
        elemento("admin-copia").replaceChildren(new Option("Crear copia cifrada",""),
          ...datos.archivos.map(c=>new Option("Verificar "+c.id,c.id)));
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
        pintar("admin-rutas",["Adjuntos técnicos: "+datos.almacen_lab,"Copias: "+datos.destino,
          "Espacio disponible en destino: "+bytes(datos.espacio),"Sincronización con Dropbox: "+datos.sincronizacion],"p");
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

function gestionarFormulario(id, guardar) {
  elemento(id).addEventListener("submit",async e=>{
    e.preventDefault();
    const formulario=e.currentTarget;
    const boton=formulario.querySelector('button[type="submit"]');
    const datos=Object.fromEntries(new FormData(formulario));
    for (const campo of formulario.querySelectorAll('input[type="password"]')) campo.value="";
    boton.disabled=true;
    aviso("Operación en curso…");
    try {
      await guardar(datos);
      aviso("Operación completada.");
      await cargar();
    } catch (error) {
      aviso(error.message,true);
    } finally {
      boton.disabled=false;
    }
  });
}

elemento("admin-usuario").addEventListener("change",e=>{
  const elegida=cuentas.find(c=>String(c.id)===e.target.value);
  if (elegida) elemento("admin-perfil").value=elegida.perfil;
  ajustarUsuario();
});
elemento("admin-accion").addEventListener("change",ajustarUsuario);
gestionarFormulario("admin-usuario-form",datos=>{
  const {usuario,accion,...campos}=datos;
  const estado=accion==="activar" || accion==="desactivar";
  return pedir("/api/admin/usuarios"+(usuario ? "/"+usuario : ""),"POST",
    {...campos,accion:estado ? "cuenta" : accion,activo:accion==="activar"});
});
gestionarFormulario("admin-copia-form",({copia,clave_admin})=>pedir(
  "/api/admin/copias"+(copia ? "/"+encodeURIComponent(copia)+"/verificar" : ""),"POST",{clave_admin}));
gestionarFormulario("admin-seguridad-form",async ({plazo,clave_admin})=>{
  const datos=await pedir("/api/admin/seguridad","PUT",{inactividad:Number(plazo)*60,clave_admin});
  document.body.dataset.inactividad=datos.inactividad;
});
elemento("admin-filtros").addEventListener("submit",e=>{e.preventDefault();cargar();});
navegacion[0].click();
