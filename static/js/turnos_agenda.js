"use strict";

const formTurnos = document.getElementById("configurar-turnos-agenda");
formTurnos.addEventListener("submit", async evento => {
  evento.preventDefault();
  const aviso = document.getElementById("aviso-turnos-agenda");
  const datos = Object.fromEntries(new FormData(formTurnos));
  const {manana_desde, manana_hasta, tarde_desde, tarde_hasta} = datos;
  const campo = manana_desde >= manana_hasta ? "manana_hasta"
    : manana_hasta > tarde_desde ? "tarde_desde"
    : tarde_desde >= tarde_hasta ? "tarde_hasta" : null;
  if (campo) {
    EG.campoInvalido(formTurnos.elements[campo],"Revisa el orden de las horas. Los turnos no pueden solaparse.");
    return;
  }
  if (!EG.comenzar(formTurnos)) return;
  const boton = evento.submitter;
  boton.disabled = true;
  let guardado = false;
  try {
    const respuesta = await EG.peticion("/api/agenda/turnos", {
      method:"PUT",
      headers:{"Content-Type":"application/json","X-CSRF-Token":document.querySelector('meta[name=csrf-token]').content},
      body:JSON.stringify(datos)
    });
    if (respuesta.status === 401) {
      location.replace("/acceso");
      return;
    }
    const resultado = await respuesta.json();
    if (!respuesta.ok) throw new Error(resultado.error || "No se pudieron guardar los horarios.");
    aviso.textContent = "Horarios guardados.";
    aviso.className = "mensaje exito";
    guardado = true;
  } catch (error) {
    aviso.textContent = error.message;
    aviso.className = "mensaje error";
  } finally {
    boton.disabled = false;
    EG.terminar(formTurnos,guardado);
  }
});
