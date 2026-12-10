"use strict";

window.EG = (() => {
  const dialogo = document.getElementById("dialogo-cambios");
  const aviso = document.getElementById("aviso-global");
  const origenes = new Map();
  const ocupados = new Set();
  let salida = null;
  let saltar = false;
  let forzarSalida = false;
  let ocultarAviso;
  let validacionEnCurso = false;

  function anunciar(texto, error = false) {
    aviso.textContent = texto;
    aviso.hidden = false;
    aviso.classList.toggle("error", error);
    clearTimeout(ocultarAviso);
    ocultarAviso = setTimeout(() => { aviso.hidden = true; }, error ? 8500 : 3500);
  }

  function valores(area) {
    return JSON.stringify([...area.querySelectorAll("input:not([type=search],[type=password]),select,textarea")].map(campo => {
      if (campo.type === "file") return [...campo.files].map(f => [f.name, f.size, f.lastModified]);
      if (["radio","checkbox"].includes(campo.type)) return campo.checked;
      return campo.value;
    }));
  }

  const areaDe = nodo => nodo?.closest("[data-guardar-cambios]");
  const visible = nodo => nodo.isConnected && nodo.getClientRects().length > 0;
  const pendientes = () => [...origenes].filter(([area, original]) => visible(area) && original !== valores(area))
    .map(([area]) => area);

  function tomar(e) {
    if (e.target.type === "search") return;
    const area = areaDe(e.target);
    if (area && !origenes.has(area)) origenes.set(area,valores(area));
  }
  document.addEventListener("focusin", tomar);
  document.addEventListener("pointerdown", tomar, true);
  document.addEventListener("input", e => {
    e.target.removeAttribute?.("aria-invalid");
  });
  document.addEventListener("reset", e => {
    origenes.delete(e.target);
  });
  document.addEventListener("invalid", e => {
    const campo = e.target;
    if (!areaDe(campo)) return;
    salida = null;
    campo.setAttribute("aria-invalid","true");
    if (validacionEnCurso) return;
    validacionEnCurso = true;
    queueMicrotask(() => { validacionEnCurso = false; });
    const etiqueta = campo.labels?.[0]?.textContent.trim();
    anunciar([etiqueta, campo.validationMessage].filter(Boolean).join(" · "),true);
  },true);

  function comenzar(elemento) {
    const area = areaDe(elemento);
    if (!area) return true;
    if (ocupados.has(area)) return false;
    ocupados.add(area);
    return true;
  }

  function limpiar(elemento) {
    const area = areaDe(elemento);
    if (area) origenes.delete(area);
  }

  function terminar(elemento, ok) {
    const area = areaDe(elemento);
    if (!area) return;
    ocupados.delete(area);
    if (ok) {
      limpiar(area);
      if (!area.querySelector('[role="status"]')) anunciar("Cambios guardados.");
    }
    if (!salida || salida.area !== area) return;
    const destino = salida.destino;
    salida = null;
    if (ok) proteger(destino);
  }

  function ejecutar(destino) {
    saltar = true;
    try { destino(); }
    finally { saltar = false; }
  }

  function proteger(destino) {
    if (saltar) { destino(); return; }
    if ([...ocupados].some(visible)) { anunciar("El guardado sigue en curso."); return; }
    const [area] = pendientes();
    if (!area) { ejecutar(destino); return; }
    if (dialogo.open) return;
    dialogo.returnValue = "";
    dialogo.showModal();
    dialogo.addEventListener("close", () => {
      if (dialogo.returnValue === "descartar") {
        limpiar(area);
        proteger(destino);
      }
      if (dialogo.returnValue !== "guardar") return;
      salida = {destino,area};
      if (area instanceof HTMLFormElement) {
        const boton = [...area.querySelectorAll('button, input[type=submit]')].find(b => b.type === "submit" && !b.disabled && visible(b));
        if (boton) { area.requestSubmit(boton); return; }
      } else {
        const boton = document.getElementById(area.dataset.guardarCambios);
        if (boton && !boton.disabled && visible(boton)) { boton.click(); return; }
      }
      salida = null;
      anunciar("Abre el formulario y revisa sus datos para poder guardar.",true);
    }, {once:true});
  }

  document.addEventListener("click", e => {
    if (saltar || e.defaultPrevented || e.button !== 0 || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const enlace = e.target.closest("a[href],.volver,[data-tab],#orden-volver,#cerrar,#cerrar-consultas,#volver-clientes,#abrir-agenda,#logo-laboratorio,#rf-inicio,#rf-trabajar");
    if (!enlace || enlace.matches('[target="_blank"],[download]')) return;
    if (enlace.id === "abrir-agenda" && document.getElementById("agenda")?.getClientRects().length) return;
    if (enlace.id === "logo-laboratorio" && document.getElementById("laboratorio-panel")?.getClientRects().length) return;
    if (enlace instanceof HTMLAnchorElement) {
      const url = new URL(enlace.href, location.href);
      if (url.origin !== location.origin || url.pathname.startsWith("/api/") || enlace.getAttribute("href").startsWith("#")) return;
    }
    if (!pendientes().length && ![...ocupados].some(visible)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    proteger(() => enlace.click());
  },true);

  document.addEventListener("submit", e => {
    const form=e.target, desde=form.elements.desde, hasta=form.elements.hasta;
    if (desde?.type!=="date" || hasta?.type!=="date" || !desde.value || !hasta.value || desde.value<=hasta.value) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    salida=null;
    hasta.setAttribute("aria-invalid","true");
    hasta.focus();
    anunciar("La fecha final debe ser igual o posterior a la inicial.",true);
  },true);

  function campoInvalido(campo, texto) {
    salida=null;
    campo.setAttribute("aria-invalid","true");
    campo.focus();
    anunciar(texto,true);
  }

  async function peticion(...args) {
    try {
      const respuesta = await fetch(...args);
      if (respuesta.status === 401) omitirSalida();
      return respuesta;
    }
    catch(e) {
      if (e instanceof TypeError) throw new Error("No hay conexión con ElectroGrau. Revisa la conexión antes de repetir la operación.");
      throw e;
    }
  }

  function omitirSalida() { forzarSalida=true; }
  document.addEventListener("submit",e=>{
    if (e.target.matches(".salir-sesion,form[action='/bloquear'],form[action='/salir']")) omitirSalida();
  });
  window.addEventListener("beforeunload", e => {
    if (!forzarSalida && (pendientes().length || [...ocupados].some(visible))) {
      e.preventDefault();
      e.returnValue = "";
    }
  });

  return {comenzar, terminar, limpiar, anunciar, proteger, campoInvalido, peticion, omitirSalida, salidaAprobada: () => saltar};
})();
