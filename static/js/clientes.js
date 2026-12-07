"use strict";

class SelectorCliente {
  constructor(campo, {seleccionar, cambiar, nuevo, permitirNuevo, tipo, obligatorio = false, registrado = false} = {}) {
    this.campo = campo;
    this.seleccionar = seleccionar;
    this.cambiar = cambiar;
    this.nuevo = nuevo;
    this.permitirNuevo = permitirNuevo;
    this.tipo = tipo;
    this.obligatorio = obligatorio;
    this.registrado = registrado;
    this.turno = 0;
    this.activo = -1;
    this.raiz = document.createElement("div");
    this.raiz.className = "selector-cliente";
    campo.before(this.raiz);
    this.raiz.append(campo);
    this.lista = document.createElement("div");
    this.lista.className = "selector-cliente-lista";
    this.lista.id = campo.id + "-coincidencias";
    this.lista.setAttribute("role", "listbox");
    this.lista.hidden = true;
    this.raiz.append(this.lista);
    this.estado = document.createElement("small");
    this.estado.className = "selector-cliente-estado";
    this.estado.setAttribute("role", "status");
    this.raiz.append(this.estado);
    campo.setAttribute("role", "combobox");
    campo.setAttribute("aria-autocomplete", "list");
    campo.setAttribute("aria-controls", this.lista.id);
    campo.setAttribute("aria-expanded", "false");
    campo.autocomplete = "off";
    campo.addEventListener("input", e => {
      const anterior = this.cliente;
      this.cliente = null;
      if (anterior) cambiar?.();
      this.marcar();
      if (!e.isComposing) this.buscar();
    });
    campo.addEventListener("compositionend", () => this.buscar());
    campo.addEventListener("focus", () => { if (!this.cliente) this.buscar(); });
    campo.addEventListener("keydown", e => this.tecla(e));
    document.addEventListener("pointerdown", e => { if (!this.raiz.contains(e.target)) this.cerrar(); });
    campo.form?.addEventListener("reset", () => this.fijar());
    this.marcar();
  }

  fijar(cliente = null, valor = cliente?.nombre || "") {
    this.cerrar();
    this.cliente = cliente;
    this.campo.value = valor;
    this.marcar();
  }

  marcar() {
    this.campo.setCustomValidity(!this.cliente && (this.obligatorio || this.registrado && this.campo.value.trim())
      ? "Selecciona un cliente registrado de la lista." : "");
    this.estado.textContent = this.cliente ? "Cliente registrado · CL-" + this.cliente.id : "";
  }

  cerrar() {
    ++this.turno;
    clearTimeout(this.temporizador);
    this.peticion?.abort();
    this.lista.hidden = true;
    this.lista.replaceChildren();
    this.campo.setAttribute("aria-expanded", "false");
    this.campo.removeAttribute("aria-activedescendant");
    this.activo = -1;
  }

  buscar() {
    this.cerrar();
    const termino = this.campo.value.trim();
    if (!termino || this.campo.readOnly) return;
    const turno = this.turno;
    this.temporizador = setTimeout(async () => {
      this.peticion = new AbortController();
      try {
        const q = new URLSearchParams({q: termino, tipo: this.tipo?.() || ""});
        const respuesta = await fetch("/api/buscar?" + q, {signal: this.peticion.signal, cache: "no-store"});
        if (turno !== this.turno) return;
        if (respuesta.status === 401) { location.replace("/acceso"); return; }
        if (!respuesta.ok) throw new Error();
        const clientes = await respuesta.json();
        if (turno !== this.turno || !this.campo.getClientRects().length) return;
        for (const cliente of clientes) {
          const etiqueta = [cliente.nombre, "CL-" + cliente.id, cliente.nif, cliente.telefono, cliente.pista]
            .filter(Boolean).join(" · ");
          this.opcion(etiqueta, () => {
            this.fijar(cliente);
            this.seleccionar(cliente);
          });
        }
        if (this.nuevo && (!this.permitirNuevo || this.permitirNuevo())) this.opcion("Continuar como nuevo cliente: " + termino, () => {
          this.fijar(null, termino);
          this.nuevo(termino);
        });
        if (!this.lista.childElementCount) this.estado.textContent = "No hay clientes que coincidan.";
        else this.estado.textContent = clientes.length ? "" : "No hay clientes registrados que coincidan.";
        this.lista.hidden = !this.lista.childElementCount;
        this.campo.setAttribute("aria-expanded", String(!this.lista.hidden));
      } catch {
        if (turno === this.turno) this.estado.textContent = "No se pudo consultar la lista de clientes.";
      }
    }, 100);
  }

  opcion(etiqueta, elegir) {
    const boton = document.createElement("button");
    boton.type = "button";
    boton.tabIndex = -1;
    boton.id = this.lista.id + "-" + this.lista.childElementCount;
    boton.setAttribute("role", "option");
    boton.setAttribute("aria-selected", "false");
    boton.textContent = etiqueta;
    boton.addEventListener("mousedown", e => e.preventDefault());
    boton.addEventListener("click", elegir);
    this.lista.append(boton);
  }

  tecla(e) {
    if (e.isComposing) return;
    if (e.key === "Escape" || e.key === "Tab") {
      if (e.key === "Escape" && !this.lista.hidden) e.preventDefault();
      this.cerrar();
    } else if (e.key === "Enter" && this.activo >= 0) {
      e.preventDefault();
      this.lista.children[this.activo].click();
    } else if (["ArrowDown", "ArrowUp"].includes(e.key) && !this.lista.hidden) {
      e.preventDefault();
      const opciones = [...this.lista.children];
      const paso = e.key === "ArrowDown" ? 1 : -1;
      this.activo = this.activo < 0 && paso < 0 ? opciones.length - 1
        : (this.activo + paso + opciones.length) % opciones.length;
      opciones.forEach((opcion, i) => opcion.setAttribute("aria-selected", String(i === this.activo)));
      const actual = opciones[this.activo];
      this.campo.setAttribute("aria-activedescendant", actual.id);
      actual.scrollIntoView({block: "nearest"});
    }
  }
}
