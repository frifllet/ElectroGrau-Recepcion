(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const campos = [
    ["titulo","Título del expediente",200],["marca","Marca",80],
    ["modelo","Modelo",100],["plataforma","Plataforma / generación",80],
    ["motor","Motor",100],["modulo","Sistema / módulo",100],
    ["referencia","Referencias OEM y fabricante",150],["fabricante","Fabricante",100],
    ["dtc","Códigos de avería",300],["sintomas","Síntomas e hipótesis",4000],
    ["herramientas","Equipos, software y versiones",2000],
    ["procedimiento","Procedimiento, dificultades y pruebas fallidas",12000],
    ["mediciones","Mediciones y evidencias",8000],
    ["resultado","Resultado, solución y verificación",8000],
    ["etiquetas","Etiquetas y términos alternativos",1000],["fuente","Origen de la información",500],["documentacion_pendiente","Documentación pendiente de completar",4000]
  ];
  let editando = null, secuencia = 0, guardando = false;
  const aviso = texto => { $("lab-aviso").textContent = texto; };
  for (const [clave, etiqueta, limite] of campos) {
    const div = document.createElement("div");
    const label = document.createElement("label");
    label.htmlFor = "lab-c-" + clave;
    label.textContent = etiqueta + (clave === "titulo" ? " *" : "");
    const input = document.createElement(limite >= 1000 ? "textarea" : "input");
    input.id = label.htmlFor;
    input.maxLength = limite;
    input.required = clave === "titulo";
    if (limite >= 1000) { input.rows = 4; div.className = "campo-ancho"; }
    div.append(label,input);
    $("lab-campos").append(div);
  }
  function abrir(datos = {}, id = null) {
    editando = id;
    $("lab-titulo-form").textContent = id ? "Editar " + datos.numero : "Nuevo expediente técnico";
    for (const [clave] of campos) $("lab-c-"+clave).value = datos[clave] || "";
    $("lab-estado").value = datos.estado || "pendiente";
    $("lab-form").classList.remove("oculto");
    $("lab-form").scrollIntoView({block:"start"});
  }
  async function api(url, opciones) {
    const r = await fetch(url, opciones);
    const datos = await r.json();
    if (!r.ok) throw new Error(datos.error || "Error de comunicación.");
    return datos;
  }
  async function buscar() {
    const turno = ++secuencia;
    try {
      const datos = await api("/api/laboratorio/expedientes?q="+encodeURIComponent($("lab-q").value));
      if (turno !== secuencia) return;
      const lista = $("lab-lista");
      lista.replaceChildren();
      const visibles = $("lab-pendientes").checked ? datos.filter(item => item.documentacion_pendiente?.trim()) : datos;
      for (const item of visibles) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "boton-secundario";
        b.textContent = [item.numero,item.titulo,item.marca,item.modelo,item.referencia,item.estado,item.documentacion_pendiente?.trim() ? "Documentación pendiente" : ""].filter(Boolean).join(" · ");
        b.addEventListener("click", () => abrir(item,item.id));
        lista.append(b);
      }
      if (!visibles.length) lista.textContent = "No hay expedientes coincidentes.";
    } catch (e) { if (turno === secuencia) aviso(e.message); }
  }
  $("lab-nuevo").addEventListener("click", () => abrir());
  $("lab-cancelar").addEventListener("click", () => $("lab-form").classList.add("oculto"));
  $("lab-q").addEventListener("input", buscar);
  $("lab-pendientes").addEventListener("change", buscar);
  for (const id of ["btn-laboratorio","logo-laboratorio"]) $(id).addEventListener("click", buscar);
  $("lab-form").addEventListener("submit", async e => {
    e.preventDefault();
    if (guardando) return;
    guardando = true;
    const datos = Object.fromEntries(campos.map(([k]) => [k,$("lab-c-"+k).value]));
    datos.estado = $("lab-estado").value;
    try {
      const item = await api("/api/laboratorio/expedientes"+(editando ? "/"+editando : ""), {
        method:editando ? "PUT" : "POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(datos)
      });
      $("lab-form").classList.add("oculto");
      aviso("Guardado: "+item.numero);
      await buscar();
    } catch(e) { aviso(e.message); } finally { guardando = false; }
  });
  $("lab-importar").addEventListener("click", () => $("lab-archivo").click());
  $("lab-archivo").addEventListener("change", async () => {
    const input = $("lab-archivo");
    try {
      const archivo = input.files[0];
      if (!archivo) return;
      if (archivo.size > 200000) throw new Error("Ficha demasiado grande.");
      const paquete = JSON.parse(await archivo.text());
      if (paquete.esquema !== "electrograu.lab.v1" || !paquete.expediente || typeof paquete.expediente !== "object" || Array.isArray(paquete.expediente)) throw new Error("Formato de ficha no compatible.");
      const datos = paquete.expediente;
      const permitidos = new Set([...campos.map(([k]) => k),"estado"]);
      for (const k of Object.keys(datos)) if (!permitidos.has(k)) throw new Error("Campo desconocido: "+k);
      for (const [k,,limite] of campos) if (k in datos && (typeof datos[k] !== "string" || datos[k].length > limite)) throw new Error("Campo no válido: "+k);
      if (!datos.titulo?.trim()) throw new Error("Falta el título.");
      if (datos.estado && !["pendiente","en investigación","resuelto","verificado"].includes(datos.estado)) throw new Error("Estado no válido.");
      abrir(datos);
      aviso("Ficha cargada. Revisa los datos antes de guardar.");
    } catch(e) { aviso(e.message); } finally { input.value = ""; }
  });
})();