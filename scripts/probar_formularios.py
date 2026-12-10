"""Prueba de geometría con Playwright. Ejecutar desde la raíz con python -m scripts.probar_formularios."""
import os
import re
import sys
from contextlib import closing
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server
from werkzeug.security import generate_password_hash


GEOMETRIA = """() => {
  const fallos = [];
  const modal = document.querySelector('dialog:modal');
  const visible = e => e.getClientRects().length && !e.closest('[inert],details:not([open]) > :not(summary)') &&
                       (!modal || modal.contains(e));
  const selector = 'input:not([type=hidden]), select, textarea';
  const nombre = e => e.id || e.name || e.tagName;
  const controles = [...document.querySelectorAll(selector)].filter(visible);
  const solapa = (a,b) => Math.min(a.right,b.right)-Math.max(a.left,b.left)>1 &&
                         Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1;
  for (const grupo of document.querySelectorAll('.cuadricula,.formulario-adaptable')) {
    if (!visible(grupo)) continue;
    const celdas = [...grupo.children].filter(visible);
    for (const [i,celda] of celdas.entries()) {
      const r = celda.getBoundingClientRect();
      if(celdas.slice(i+1).some(x => solapa(r,x.getBoundingClientRect()))) fallos.push('celdas: '+nombre(grupo));
      if (grupo.matches('.filtros-adaptables') && matchMedia('(max-width:1100px), (pointer:coarse)').matches &&
          i>0 && r.top-celdas[i-1].getBoundingClientRect().bottom<12) fallos.push('filtros sin separación: '+nombre(grupo));
      const campos = celda.matches(selector) ? [celda] : [...celda.querySelectorAll(selector)].filter(visible);
      for (const campo of campos) {
        const c = campo.getBoundingClientRect();
        if (c.right>r.right+1 || c.left<r.left-1 || c.bottom>r.bottom+1) fallos.push('fuera de su celda: '+nombre(campo));
      }
    }
  }
  for(const [i,campo] of controles.entries()) {
    const r=campo.getBoundingClientRect();
    if(r.left < -1 || r.right > document.documentElement.clientWidth+1) fallos.push('fuera de pantalla: '+nombre(campo));
    for (const otro of controles.slice(i+1)) {
      if(solapa(r,otro.getBoundingClientRect())) fallos.push('controles solapados: '+nombre(campo)+' / '+nombre(otro));
    }
  }
  if(document.documentElement.scrollWidth>document.documentElement.clientWidth+1) fallos.push('desbordamiento horizontal del documento');
  return {controles:controles.length, fallos};
}"""


def revisar(pagina, nombre, minimo=0):
    pagina.evaluate("document.fonts.ready")
    pagina.evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    resultado = pagina.evaluate(GEOMETRIA)
    assert resultado["controles"] >= minimo, (nombre, resultado)
    assert not resultado["fallos"], (nombre, list(dict.fromkeys(resultado["fallos"])))


def visitar(pagina, base, ruta):
    respuesta = pagina.goto(base + ruta, wait_until="load")
    assert respuesta and respuesta.ok and "/acceso" not in pagina.url, ruta


def revisar_periodo(p, formulario):
    p.fill(f"{formulario} [name=desde]", "2026-09-01")
    p.fill(f"{formulario} [name=hasta]", "2026-12-10")
    assert p.locator(formulario).evaluate("""form => {
      const desde = form.elements.desde.getBoundingClientRect();
      const hasta = form.elements.hasta.getBoundingClientRect();
      return hasta.top - desde.bottom >= 12 || hasta.left - desde.right >= 12;
    }"""), formulario


def revisar_cabecera_agenda(p, base):
    visitar(p, base, "/?vista=agenda")
    meses = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
             "agosto", "septiembre", "octubre", "noviembre", "diciembre")
    titulo = p.locator("#agenda-mes-titulo")
    for vista in ("mes", "semana"):
        p.fill("#agenda-fecha", "2026-01-15")
        p.click(f"[data-vista-agenda={vista}]")
        for mes in meses:
            expect(titulo).to_have_text(re.compile(f"^{mes} de 2026$", re.I))
            assert titulo.evaluate("""titulo => {
              const cabecera = titulo.parentElement;
              const calendario = cabecera.closest('.agenda-dia');
              const [anterior,siguiente] = [...cabecera.querySelectorAll('button')]
                .map(b => b.getBoundingClientRect());
              const centro = titulo.getBoundingClientRect();
              const marco = calendario.getBoundingClientRect();
              const rango = document.createRange();
              rango.selectNodeContents(titulo);
              const [texto,...otrasLineas] = rango.getClientRects();
              return anterior.left >= marco.left && siguiente.right <= marco.right &&
                     anterior.right <= centro.left && centro.right <= siguiente.left &&
                     getComputedStyle(titulo).whiteSpace === 'nowrap' && texto && !otrasLineas.length &&
                     texto.left >= centro.left - 1 && texto.right <= centro.right + 1 &&
                     Math.abs((centro.left+centro.right)/2-(marco.left+marco.right)/2)<1 &&
                     [anterior,siguiente].every(b=>b.width>=22 && b.width<44 && b.height>=44);
            }"""), (vista, mes, p.viewport_size)
            p.click("#agenda-mes-siguiente")
        expect(titulo).to_have_text(re.compile("enero.*2027", re.I))
        p.click("#agenda-mes-anterior")
        expect(titulo).to_have_text(re.compile("diciembre.*2026", re.I))


def revisar_pantallas(p, base):
    visitar(p, base, "/?vista=agenda")
    for fecha in ("2026-12-10", "2026-09-30", "2099-12-31"):
        p.fill("#agenda-fecha", fecha)
        assert p.locator("#agenda-fecha").evaluate("""campo => {
          const caja = campo.getBoundingClientRect();
          const calendario = campo.closest('.agenda-dia');
          const borde = calendario.getBoundingClientRect();
          const estilo = getComputedStyle(calendario);
          return caja.left >= borde.left + parseFloat(estilo.paddingLeft) - 1 &&
                 caja.right <= borde.right - parseFloat(estilo.paddingRight) + 1;
        }"""), fecha
    p.click("#agenda-nueva")
    revisar(p, "Agenda / cita", 5)
    for vista in ("semana", "mes", "dia"):
        p.click(f"[data-vista-agenda={vista}]")
        revisar(p, "Agenda / " + vista)
    for boton in ("btn-vehiculo", "btn-modulo"):
        visitar(p, base, "/")
        p.click("#" + boton)
        revisar(p, "Recepción / " + boton, 1)
        p.click("#mostrar-alta-cliente")
        revisar(p, "Recepción / alta de cliente", 7)
    visitar(p, base, "/?vista=clientes")
    revisar(p, "Banco de clientes", 1)
    cliente, orden = p.evaluate("""async () => {
      const crear = (url, datos) => solicitar(url,{method:'POST',
          headers:{'Content-Type':'application/json'},body:JSON.stringify(datos)});
      const cliente = await crear('/api/clientes',{nombre:'Cliente de pruebas '+crypto.randomUUID()});
      const orden = await crear('/api/ordenes',{cliente_id:cliente.id,tipo:'modulo',descripcion:'Diagnóstico de prueba'});
      return [cliente.id,orden.id];
    }""")
    visitar(p, base, f"/?cliente={cliente}")
    p.click("#ficha-editar")
    revisar(p, "Banco de clientes / editar ficha", 6)
    visitar(p, base, f"/?orden={orden}")
    p.click("#orden-editar")
    revisar(p, "Órdenes / editar", 3)
    visitar(p, base, f"/?orden={orden}")
    for tab in ("diario", "archivos", "cierre", "valoracion"):
        p.click(f"[data-tab={tab}]")
        revisar(p, "Órdenes / " + tab)
    p.click("[data-tab=entrada]")
    p.click("#orden-firmar")
    p.select_option("#rf-presupuesto", "cerrado")
    revisar(p, "Recepción / firma y presupuesto", 5)
    visitar(p, base, f"/ordenes/{orden}/tiempos")
    revisar(p, "Órdenes / tiempos", 3)
    visitar(p, base, "/?vista=laboratorio")
    revisar(p, "Laboratorio / búsqueda", 1)
    p.click("#lab-nuevo")
    revisar(p, "Laboratorio / nuevo expediente", 5)
    visitar(p, base, "/administracion")
    for apartado in p.locator("[data-apartado]").all():
        apartado.click()
        revisar(p, "Administración / " + apartado.inner_text())
    p.click("[data-apartado=actividad]")
    revisar_periodo(p, "#admin-filtros")
    p.fill("#admin-filtro-operacion", "modificacion")
    assert p.locator("#admin-filtro-hasta").bounding_box()["width"] <= 257
    revisar(p, "Registro de actividad / fechas y operación", 6)
    visitar(p, base, "/economia")
    for apartado in p.locator("[data-economia]").all():
        apartado.click()
        revisar(p, "Economía / " + apartado.inner_text())
    p.click("[data-economia=informes]")
    for campo, valor in {
        "#informe-mes":"2026-09", "#informe-semana":"2026-W37",
        "#informe-desde":"2026-09-01", "#informe-hasta":"2026-09-30",
    }.items():
        p.fill(campo, valor)
    p.evaluate("""() => {
        const select = document.querySelector('#informe-tipo');
        select.add(new Option('Denominación larga de ' + 'referencia'.repeat(30), 'demo', true, true));
      select.previousElementSibling.append(' ' + 'DenominaciónExtraordinariamenteLarga'.repeat(6));
    }""")
    revisar(p, "Economía / fechas y opción larga", 10)
    visitar(p, base, "/facturacion-pruebas")
    revisar_periodo(p, "#prueba-filtros")
    p.click("#prueba-filtros summary")
    revisar(p, "Facturación / histórico y filtros abiertos", 12)
    visitar(p, base, "/precios-unitarios")
    revisar(p, "Tarifa de venta al público", 1)
    p.click("[data-tarifa=taller]")
    revisar(p, "Tarifa de talleres", 1)
    p.click("#catalogo-nuevo")
    revisar(p, "Precios / nuevo servicio", 5)
    visitar(p, base, "/compras-inventario")
    for apartado in p.locator("[data-area]").all():
        area = apartado.get_attribute("data-area")
        apartado.click()
        p.wait_for_selector(f"[data-area={area}][aria-pressed=true]")
        revisar(p, "Compras / " + apartado.inner_text())
        if area != "panel":
            p.get_by_role("button", name="Nuevo registro").click()
            revisar(p, "Compras / formulario de " + apartado.inner_text(), 2)
            p.click("#cmp-cerrar")
    visitar(p, base, "/direccion")
    p.select_option("#dir-filtros [name=periodo]", "personalizado")
    for apartado in p.locator("[data-vista]").all():
        apartado.click()
        revisar(p, "Dirección / " + apartado.inner_text(), 3)


def ejecutar():
    raiz = Path.cwd()
    (raiz / "backups").mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="ui-", dir=raiz / "backups", ignore_cleanup_errors=True) as tmp:
        temporal = Path(tmp)
        os.environ.update(
            ELECTROGRAU_DATABASE=str(temporal / "demo.sqlite3"),
            ELECTROGRAU_LAB_ARCHIVOS=str(temporal / "archivos"),
            ELECTROGRAU_COPIAS=str(temporal / "copias"),
            ELECTROGRAU_CLAVE_COPIAS=str(temporal / "copias.key"),
            ELECTROGRAU_SECRET_KEY=token_urlsafe(32),
            ELECTROGRAU_HOSTS="localhost,127.0.0.1",
        )
        from app import app, conexion, inicializar

        inicializar()
        clave = token_urlsafe(24)
        with closing(conexion()) as db, db:
            db.execute("INSERT INTO seg_usuarios(nombre,clave,perfil) VALUES(?,?,?)",
                       ("prueba", generate_password_hash(clave), "administrador"))
        http = make_server("127.0.0.1", 0, app, threaded=True, ssl_context="adhoc")
        hilo = Thread(target=http.serve_forever)
        hilo.start()
        base = f"https://127.0.0.1:{http.server_port}"
        try:
            with sync_playwright() as pw:
                for motor, opciones in ((pw.chromium, {"channel":"msedge"}), (pw.webkit, {})):
                    if os.environ.get("ELECTROGRAU_PRUEBA_MOTOR", motor.name) != motor.name:
                        continue
                    navegador = motor.launch(**opciones)
                    solo_agenda = "--agenda" in sys.argv
                    dimensiones = ((1194,834),(834,1194),(1024,768),(768,1024)) if solo_agenda else (
                        (1366,820),(1194,834),(834,1194),(390,844))
                    for w,h in dimensiones:
                        contexto = navegador.new_context(viewport={"width":w,"height":h}, has_touch=w<1300,
                                                        is_mobile=w<1300, ignore_https_errors=True)
                        p = contexto.new_page()
                        p.set_default_timeout(5000)
                        p.goto(base+"/acceso")
                        revisar(p, "Acceso", 2)
                        p.fill("[name=usuario]", "prueba")
                        p.fill("[name=clave]", clave)
                        p.locator("form").evaluate("(form) => form.requestSubmit()")
                        p.wait_for_url(base + "/")
                        if solo_agenda:
                            revisar_cabecera_agenda(p, base)
                        else:
                            revisar_pantallas(p,base)
                        contexto.close()
                        print(f"{motor.name} {w}×{h}: validación completada",flush=True)
                    navegador.close()
        finally:
            http.shutdown()
            hilo.join()
            http.server_close()


if __name__ == "__main__":
    ejecutar()
