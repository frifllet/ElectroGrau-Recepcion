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
  let ficha = null, configuracion, turnoAdjuntos = 0;
  let vistaZip = null, procesandoZip = false;
  let borrado = null;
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
    if (editando !== id) $("lab-subir").reset();
    editando = id;
    ficha = id ? datos : null;
    $("lab-titulo-form").textContent = id ? "Editar " + datos.numero : "Nuevo expediente técnico";
    for (const [clave] of campos) $("lab-c-"+clave).value = datos[clave] || "";
    $("lab-estado").value = datos.estado || "pendiente";
    $("lab-form").classList.remove("oculto");
    $("lab-adjuntos").classList.toggle("oculto", !id);
    $("lab-eliminar-expediente").classList.toggle("oculto", !id);
    $("lab-aviso-ficha").textContent = "";
    destinoZip();
    $("lab-aviso-adjuntos").textContent = "";
    if (id) cargarAdjuntos(id);
    $("lab-form").scrollIntoView({block:"start"});
  }
  async function api(url, opciones) {
    const r = await peticionSegura(url, opciones);
    const datos = await r.json().catch(() => ({}));
    if (!r.ok) {
      const error = new Error(datos.error || "Error de comunicación.");
      error.codigo = datos.codigo;
      throw error;
    }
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
  $("lab-cancelar").addEventListener("click", () => {
    ficha = editando = null;
    $("lab-form").classList.add("oculto");
    $("lab-adjuntos").classList.add("oculto");
    destinoZip();
  });
  $("lab-q").addEventListener("input", buscar);
  $("lab-pendientes").addEventListener("change", buscar);
  for (const id of ["btn-laboratorio","logo-laboratorio"]) $(id).addEventListener("click", buscar);
  $("lab-form").addEventListener("submit", async e => {
    e.preventDefault();
    if (guardando) return;
    const formulario=e.currentTarget;
    if(window.EG && !EG.comenzar(formulario))return;
    let guardado=false;
    guardando = true;
    const datos = Object.fromEntries(campos.map(([k]) => [k,$("lab-c-"+k).value]));
    datos.estado = $("lab-estado").value;
    try {
      const item = await api("/api/laboratorio/expedientes"+(editando ? "/"+editando : ""), {
        method:editando ? "PUT" : "POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(datos)
      });
      guardado=true;
      abrir(item, item.id);
      aviso("Guardado: "+item.numero);
      await buscar();
    } catch(e) { aviso(e.message); }
    finally { guardando = false; window.EG?.terminar(formulario,guardado); }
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

  const adjuntosUrl = id => "/api/laboratorio/expedientes/" + id + "/archivos";
  const mb = bytes => (bytes / (1024 ** 2)).toLocaleString("es-ES", {maximumFractionDigits: 2}) + " MiB";
  const estadoAdjuntos = texto => { $("lab-aviso-adjuntos").textContent = texto; };

  function texto(etiqueta, valor) {
    const el = document.createElement(etiqueta);
    el.textContent = valor;
    return el;
  }

  function camposAdjunto(contenedor, valores = {}) {
    for (const [clave, etiqueta, max] of [
      ["titulo", "Título", 200], ["categoria", "Categoría técnica", 80],
      ["descripcion", "Descripción técnica", 4000]
    ]) {
      const label = texto("label", etiqueta);
      const campo = document.createElement(clave === "categoria" ? "select" : clave === "descripcion" ? "textarea" : "input");
      campo.name = clave;
      if (clave === "categoria") {
        campo.add(new Option("Seleccionar para fotografías", ""));
        for (const categoria of configuracion.categorias) campo.add(new Option(categoria, categoria));
      } else {
        campo.maxLength = max;
      }
      campo.value = valores[clave] || "";
      label.append(campo);
      contenedor.append(label);
    }
  }

  function tarjetaAdjunto(id, archivo) {
    const url = adjuntosUrl(id) + "/" + archivo.id;
    const tarjeta = document.createElement("article");
    tarjeta.className = "modulo-interno lab-archivo";
    if (archivo.mime.startsWith("image/")) {
      const boton = document.createElement("button");
      boton.type = "button";
      boton.className = "lab-miniatura";
      boton.setAttribute("aria-label", "Ampliar " + archivo.titulo);
      const foto = document.createElement("img");
      foto.src = url + "/miniatura";
      foto.alt = "";
      foto.loading = "lazy";
      boton.append(foto);
      boton.addEventListener("click", () => {
        $("lab-foto-ampliada").alt = archivo.titulo;
        $("lab-foto-ampliada").src = url + "/original";
        $("lab-pie-foto").textContent = [archivo.titulo, archivo.categoria, archivo.descripcion].filter(Boolean).join(" · ");
        $("lab-visor").showModal();
      });
      tarjeta.append(boton);
    }
    const enlace = texto("a", archivo.mime.startsWith("image/") ? "Abrir original" : archivo.nombre);
    enlace.href = url + "/original";
    enlace.target = "_blank";
    enlace.rel = "noopener";
    tarjeta.append(texto("h4", archivo.titulo));
    if (archivo.categoria) tarjeta.append(texto("p", archivo.categoria));
    if (archivo.descripcion) tarjeta.append(texto("p", archivo.descripcion));
    tarjeta.append(enlace, texto("p", mb(archivo.tamano)));
    const detalles = document.createElement("details");
    const form = document.createElement("form");
    form.dataset.guardarCambios="";
    camposAdjunto(form, archivo);
    const guardar = texto("button", "Guardar metadatos");
    guardar.type="submit";
    guardar.className = "boton-secundario";
    form.append(guardar);
    detalles.append(texto("summary", "Editar metadatos"), form);
    form.addEventListener("submit", async e => {
      e.preventDefault();
      if(guardar.disabled || window.EG && !EG.comenzar(form))return;
      let guardado=false;
      guardar.disabled = true;
      try {
        await api(url, {
          method: "PUT", headers: {"Content-Type": "application/json"},
          body: JSON.stringify(Object.fromEntries(new FormData(form)))
        });
        guardado=true;
        if (editando === id) {
          estadoAdjuntos("Metadatos guardados.");
          await cargarAdjuntos(id);
        }
        await buscar();
      } catch (error) {
        if (editando === id) estadoAdjuntos(error.message);
      } finally {
        guardar.disabled = false;
        window.EG?.terminar(form,guardado);
      }
    });
    const eliminar = texto("button", "Eliminar adjunto");
    eliminar.type = "button";
    eliminar.className = "boton-secundario";
    eliminar.addEventListener("click", () => confirmarBorrado(url, archivo.titulo, eliminar, archivo.huella));
    tarjeta.append(detalles, eliminar);
    return tarjeta;
  }

  async function cargarAdjuntos(id) {
    const turno = ++turnoAdjuntos;
    const galeria = $("lab-galeria"), documentos = $("lab-documentos");
    galeria.replaceChildren();
    documentos.replaceChildren();
    try {
      const [ajustes, archivos] = await Promise.all([api("/api/laboratorio/configuracion"), api(adjuntosUrl(id))]);
      if (id !== editando || turno !== turnoAdjuntos) return;
      configuracion = ajustes;
      if (!$("lab-meta-subida").childElementCount) camposAdjunto($("lab-meta-subida"));
      $("lab-limites").textContent = "Máximo por archivo: " + mb(ajustes.max_archivo) + ".";
      for (const archivo of archivos) {
        (archivo.mime.startsWith("image/") ? galeria : documentos).append(tarjetaAdjunto(id, archivo));
      }
    } catch (error) {
      if (id === editando && turno === turnoAdjuntos) estadoAdjuntos(error.message);
    }
  }

  $("lab-visor").addEventListener("close", () => $("lab-foto-ampliada").removeAttribute("src"));
  $("lab-subir").addEventListener("submit", async e => {
    e.preventDefault();
    const id = editando, form = e.currentTarget;
    if (!id) return;
    const boton = form.querySelector("button");
    if(boton.disabled || window.EG && !EG.comenzar(form))return;
    let guardado=false;
    boton.disabled = true;
    try {
      await api(adjuntosUrl(id), {method: "POST", body: new FormData(form)});
      guardado=true;
      if (id === editando) {
        form.reset();
        estadoAdjuntos("Archivo disponible en el expediente.");
        await cargarAdjuntos(id);
      }
      await buscar();
    } catch (error) {
      if (id === editando) estadoAdjuntos(error.message);
    } finally {
      boton.disabled = false;
      window.EG?.terminar(form,guardado);
    }
  });

  function reiniciarVistaZip() {
    vistaZip = null;
    $("lab-aplicar-zip").disabled = true;
    $("lab-vista-zip").replaceChildren();
  }

  function destinoZip() {
    $("lab-usar-destino").disabled = !ficha;
    $("lab-usar-destino").checked = false;
    $("lab-destino").textContent = ficha ? ficha.numero + " · UUID " + ficha.uuid : "";
    reiniciarVistaZip();
  }

  function mostrarVistaZip(vista) {
    const salida = $("lab-vista-zip");
    salida.replaceChildren(texto("p", (vista.expediente || "Nuevo expediente") + " · " + vista.titulo));
    const lista = document.createElement("ul");
    for (const [clave, cambio] of Object.entries(vista.cambios)) {
      const etiqueta = campos.find(([campo]) => campo === clave)?.[1] || "Estado";
      lista.append(texto("li", etiqueta + ": " + (cambio.antes || "(vacío)") + " → " + (cambio.despues || "(vacío)")));
    }
    for (const archivo of vista.archivos) {
      lista.append(texto("li", "Añadir " + [archivo.nombre, archivo.titulo, archivo.categoria, archivo.descripcion].filter(Boolean).join(" · ")));
    }
    if (lista.childElementCount) salida.append(lista);
    else salida.append(texto("p", "Sin cambios."));
    if (vista.repetidos) salida.append(texto("p", "Archivos ya presentes: " + vista.repetidos));
  }

  async function importarZip(accion) {
    if (procesandoZip) return;
    const aplicando = accion === "aplicar";
    const vista = vistaZip;
    const archivo = aplicando ? null : $("lab-paquete").files[0];
    if (aplicando ? !vista : !archivo) return;
    const fichaAlIniciar = ficha;
    const destino = $("lab-usar-destino").checked ? editando : null;
    const alta = $("lab-alta").checked;
    const tituloNuevo = $("lab-titulo-importacion").hidden ? "" : $("lab-titulo-nuevo").value.trim();
    reiniciarVistaZip();
    $("lab-vista-zip").textContent = aplicando ? "Aplicando importación…" : "Preparando vista previa…";
    procesandoZip = true;
    const controles = [...$("lab-zip").querySelectorAll("input, button")];
    controles.forEach(el => { el.disabled = true; });
    try {
      const datos = aplicando ? vista.datos : new FormData();
      if (aplicando) {
        datos.set("token", vista.token);
      } else {
        const ajustes = configuracion ?? await api("/api/laboratorio/configuracion");
        if (archivo.size > ajustes.max_zip) throw new Error("El ZIP supera el límite de " + mb(ajustes.max_zip) + ".");
        // El selector puede perder acceso al archivo original después de la vista previa.
        let contenido;
        try {
          contenido = await archivo.arrayBuffer();
        } catch {
          throw new Error("El navegador no pudo leer el ZIP. Vuelve a seleccionarlo.");
        }
        datos.set("archivo", new Blob([contenido], {type: "application/zip"}), archivo.name);
        if (destino) datos.set("destino", destino);
        if (alta) datos.set("alta", "1");
        if (tituloNuevo) datos.set("titulo_nuevo", tituloNuevo);
      }
      const resultado = await api("/api/laboratorio/importar/" + accion, {method: "POST", body: datos});
      if (!aplicando) {
        if (ficha !== fichaAlIniciar) return;
        mostrarVistaZip(resultado);
        vistaZip = {datos, token: resultado.token};
      } else {
        $("lab-zip").reset();
        $("lab-titulo-importacion").hidden = true;
        abrir(resultado.expediente, resultado.expediente.id);
        const mensaje = "Importación completada. Archivos añadidos: " + resultado.archivos_anadidos;
        $("lab-vista-zip").textContent = mensaje;
        $("lab-aviso-ficha").textContent = mensaje;
        await buscar();
      }
    } catch (error) {
      if (error.codigo === "falta_titulo_alta") $("lab-titulo-importacion").hidden = false;
      $("lab-vista-zip").textContent = error instanceof TypeError
        ? "Se interrumpió la comunicación. Vuelve a generar la vista previa para comprobar el estado del expediente."
        : error.message;
    } finally {
      procesandoZip = false;
      controles.forEach(el => { el.disabled = false; });
      $("lab-usar-destino").disabled = !ficha;
      $("lab-aplicar-zip").disabled = !vistaZip;
    }
  }

  $("lab-abrir-zip").addEventListener("click", () => $("lab-zip").classList.toggle("oculto"));
  $("lab-paquete").addEventListener("change", () => {
    $("lab-titulo-importacion").hidden = true;
    $("lab-titulo-nuevo").value = "";
  });
  $("lab-zip").addEventListener("change", reiniciarVistaZip);
  $("lab-zip").addEventListener("submit", e => {
    e.preventDefault();
    importarZip("previsualizar");
  });
  $("lab-aplicar-zip").addEventListener("click", () => importarZip("aplicar"));

  const dialogoBorrado = $("lab-confirmar-borrado");
  function confirmarBorrado(url, titulo, boton, huella) {
    if (!ficha || dialogoBorrado.open) return;
    borrado = {url, titulo, numero: ficha.numero, id: editando, boton, huella};
    $("lab-destino-borrado").textContent = (huella ? "Adjunto de " : "Expediente ") + ficha.numero + " · " + titulo;
    dialogoBorrado.returnValue = "";
    dialogoBorrado.showModal();
  }

  $("lab-eliminar-expediente").addEventListener("click", e => {
    if (ficha) confirmarBorrado("/api/laboratorio/expedientes/" + editando, ficha.titulo, e.currentTarget);
  });
  dialogoBorrado.addEventListener("close", async () => {
    const seleccionado = borrado;
    borrado = null;
    if (!seleccionado || dialogoBorrado.returnValue !== "eliminar") return;
    const {url, titulo, numero, id, boton, huella} = seleccionado;
    const adjunto = Boolean(huella);
    boton.disabled = true;
    try {
      await api(url, {
        method: "DELETE", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({titulo, numero, huella})
      });
      if (editando === id) {
        if (adjunto) {
          estadoAdjuntos("Adjunto eliminado tras verificar su respaldo.");
          await cargarAdjuntos(id);
        } else {
          $("lab-cancelar").click();
        }
      }
      aviso(adjunto ? "Adjunto eliminado." : "Expediente " + numero + " eliminado.");
      await buscar();
    } catch (error) {
      if (editando === id && adjunto) estadoAdjuntos(error.message);
      else if (editando === id) $("lab-aviso-ficha").textContent = error.message;
      else aviso(error.message);
    } finally {
      boton.disabled = false;
    }
  });
})();
