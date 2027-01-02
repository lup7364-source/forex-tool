// Resalta en el gráfico del detalle cómo terminó cada punto:
//   * VERDE: la vela que alcanzó el Take Profit.
//   * ROJO:  la vela que tocó el Stop Loss (la que paró la operación).
// Sirve para compras y ventas, y para todas las estrategias (PJ1, DD y los puntos
// antiguos). La vela de entrada sigue en amarillo.
//
// Este archivo NO modifica app.js: envuelve a verDetallePunto (la función que abre el
// detalle), deja que app.js dibuje todo como siempre y después colorea las velas.
// Debe cargarse DESPUÉS de app.js.
//
// Cómo se decide, igual que en evaluar_resultados.py:
//   * Se revisan las velas siguientes a la de entrada (hasta 200), de una en una.
//   * Compra: TP si el máximo llega al TP; SL si el mínimo llega al SL.
//     Venta: TP si el mínimo llega al TP; SL si el máximo llega al SL.
//   * Si una misma vela toca TP y SL a la vez: en PJ1 y DD cuenta como SL (rojo);
//     en los puntos antiguos se deja sin resolver.
//   * Puntos nuevos usan el TP y SL guardados; los antiguos, la regla de Bollinger.
//
// Estrategia DD: las velas que forman la señal se pintan en otro color (los dojis en violeta y la
// signal bar, la que se rompe, en naranja).
//
// PJ1 y DD: el TP y el SL se miden SIEMPRE desde el cierre de la vela de señal, a 10 pips
// (compra: TP arriba y SL abajo; venta: TP abajo y SL arriba). Si un punto antiguo tiene
// guardados otros valores, se dibujan los de 10 pips y se avisa en la leyenda.
//
// Si abres el punto desde el botón de PJ1 o de DD, solo se dibujan las líneas y la leyenda de
// esa estrategia (una misma vela puede tener puntos de las dos).
// En el gráfico se dibujan además tres líneas por punto: Entry (gris, punteada), TP (verde)
// y SL (rojo), para ver exactamente a qué precio se evaluó. La leyenda de debajo indica
// el precio del Entry, el máximo y el mínimo de la vela que cerró el punto, y los pips: el resultado
// (+TP o -SL, medido desde el Entry) y hasta dónde llegó la vela que tocó el TP o el
// SL (cuántos pips a favor o en contra alcanzó en total esa vela).

(function () {
  if (typeof verDetallePunto !== "function") return;

  const MAX_VELAS_ADELANTE = 200;
  const VELAS_EXTRA_DESPUES = 3; // velas que se muestran después de la que cerró el punto
  const AMBIGUO_ES_SL = ["PJ1", "DD", "FB", "SB", "BB", "RB", "IRB", "MT", "HC", "EV", "NO", "PE"];
  const ESTRATEGIAS_10_PIPS = ["PJ1", "DD", "FB", "SB", "BB", "RB", "IRB", "MT", "HC", "EV", "NO", "PE"]; // TP y SL fijos desde el cierre de la vela de señal
  const PIPS_OBJETIVO = 10;

  const VERDE = { relleno: "#16A34A", borde: "#15803D" };
  const ROJO = { relleno: "#DC2626", borde: "#B91C1C" };
  const AMARILLO = "#F5C518";
  const VIOLETA = { relleno: "#8B5CF6", borde: "#6D28D9" }; // dojis de la señal DD
  const NARANJA = { relleno: "#F97316", borde: "#C2410C" }; // signal bar de la señal DD

  const original = verDetallePunto;
  let lineasPrecio = []; // líneas Entry/TP/SL dibujadas en el gráfico

  window.verDetallePunto = async function () {
    const resultado = await original.apply(this, arguments);
    try {
      await resaltarResolucion(arguments[0]);
    } catch (error) {
      console.error("No se pudo resaltar el TP/SL en el gráfico:", error);
    }
    return resultado;
  };

  function escapar(texto) {
    return String(texto).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function formatoHora(timestamp) {
    return timestamp.replace("T", " ").slice(0, 16);
  }

  function nivelesDelPunto(punto, entrada) {
    // PJ1 y DD: 10 pips desde el CIERRE de la vela de señal (la definición correcta).
    if (ESTRATEGIAS_10_PIPS.includes(punto.estrategia)) {
      const cierre = Number(entrada.close);
      const dist = PIPS_OBJETIVO * tamanoPip(entrada);
      const compra = punto.direccion === "buy";
      const tp = compra ? cierre + dist : cierre - dist;
      const sl = compra ? cierre - dist : cierre + dist;
      const tolerancia = 0.05 * tamanoPip(entrada);
      const guardadoOk =
        punto.tp != null && punto.sl != null &&
        Math.abs(Number(punto.tp) - tp) < tolerancia && Math.abs(Number(punto.sl) - sl) < tolerancia;
      return { tp, sl, antiguo: false, desviado: !guardadoOk, tpGuardado: punto.tp, slGuardado: punto.sl };
    }
    // Otros puntos con TP y SL guardados.
    if (punto.tp != null && punto.sl != null) {
      return { tp: Number(punto.tp), sl: Number(punto.sl), antiguo: false };
    }
    // Puntos antiguos: regla original con las bandas de Bollinger de su vela.
    const v = entrada.variables || {};
    if (v.BB_UP == null || v.BB_MID == null || v.BB_DW == null) return null;
    const cierre = Number(entrada.close);
    const banda = punto.direccion === "buy" ? Number(v.BB_DW) : Number(v.BB_UP);
    const dist = (banda - Number(v.BB_MID)) * 0.5;
    return { tp: cierre - dist, sl: cierre + dist, antiguo: true };
  }

  function tamanoPip(entrada) {
    return String(entrada.symbol || "").toUpperCase().includes("JPY") ? 0.01 : 0.0001;
  }

  // Precio de entrada: siempre el CIERRE de la vela de señal (la vela del punto); el TP y el
  // SL se miden desde ahí.
  function precioEntrada(punto, entrada, tp) {
    return Number(entrada.close);
  }

  function resolverPunto(punto, entrada, futuras) {
    const niveles = nivelesDelPunto(punto, entrada);
    if (!niveles) return null;
    const { tp, sl, antiguo } = niveles;
    const aviso = { desviado: !!niveles.desviado, tpGuardado: niveles.tpGuardado, slGuardado: niveles.slGuardado };
    const compra = punto.direccion === "buy";
    const pip = tamanoPip(entrada);
    const entry = precioEntrada(punto, entrada, tp);
    const pipsTp = Math.abs(tp - entry) / pip;
    const pipsSl = Math.abs(sl - entry) / pip;

    for (let i = 0; i < futuras.length; i++) {
      const c = futuras[i];
      const alto = Number(c.high);
      const bajo = Number(c.low);
      const tocoTp = compra ? alto >= tp : bajo <= tp;
      const tocoSl = compra ? bajo <= sl : alto >= sl;

      // Hasta dónde llegó esa vela, en pips, a favor y en contra de la operación.
      const aFavor = (compra ? alto - entry : entry - bajo) / pip;
      const enContra = (compra ? entry - bajo : alto - entry) / pip;
      const extra = { ...aviso, tp, sl, entry, indice: i, vela: c, pipsTp, pipsSl, aFavor, enContra };

      if (tocoTp && tocoSl) {
        const comoSl = !antiguo && AMBIGUO_ES_SL.includes(punto.estrategia);
        return { ...extra, tipo: comoSl ? "sl" : "ambiguo", ambiguo: true };
      }
      if (tocoTp) return { ...extra, tipo: "tp" };
      if (tocoSl) return { ...extra, tipo: "sl" };
    }
    return { ...aviso, tp, sl, entry, pipsTp, pipsSl, indice: -1, vela: null, tipo: "pendiente" };
  }

  function datosDeVelas(rango, entrada, colores, patron) {
    return rango.map((c) => {
      const dato = {
        time: Math.floor(new Date(c.timestamp).getTime() / 1000),
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      };
      const marca = colores.get(c.timestamp);
      const velaSenal = patron ? patron.get(c.timestamp) : null;
      if (marca) {
        const paleta = marca === "tp" ? VERDE : ROJO;
        dato.color = paleta.relleno;
        dato.borderColor = paleta.borde;
        dato.wickColor = paleta.borde;
      } else if (velaSenal) {
        const paleta = velaSenal === "senal" ? NARANJA : VIOLETA;
        dato.color = paleta.relleno;
        dato.borderColor = paleta.borde;
        dato.wickColor = paleta.borde;
      } else if (c.timestamp === entrada.timestamp) {
        dato.color = AMARILLO;
        dato.borderColor = AMARILLO;
        dato.wickColor = AMARILLO;
      }
      return dato;
    });
  }

  function mostrarLeyenda(lineas) {
    const grafico = document.getElementById("chartDetalle");
    if (!grafico || !grafico.parentElement) return;
    let el = document.getElementById("leyendaResolucion");
    if (!el) {
      el = document.createElement("div");
      el.id = "leyendaResolucion";
      el.style.cssText = "font-size:12px;color:#374151;padding:6px 8px 2px;line-height:1.6;";
      grafico.parentElement.appendChild(el);
    }
    el.innerHTML = lineas.join("<br>");
  }

  function limpiarLineas(info) {
    if (info) {
      lineasPrecio.forEach((linea) => {
        try {
          info.serie.removePriceLine(linea);
        } catch (e) {}
      });
    }
    lineasPrecio = [];
  }

  function dibujarLineas(info, etiqueta, r) {
    [
      { precio: r.entry, color: "#6B7280", estilo: 2, titulo: `${etiqueta} Entry` },
      { precio: r.tp, color: VERDE.relleno, estilo: 0, titulo: `${etiqueta} TP +${r.pipsTp.toFixed(1)}` },
      { precio: r.sl, color: ROJO.relleno, estilo: 0, titulo: `${etiqueta} SL -${r.pipsSl.toFixed(1)}` },
    ].forEach((l) => {
      lineasPrecio.push(
        info.serie.createPriceLine({
          price: l.precio,
          color: l.color,
          lineWidth: 1,
          lineStyle: l.estilo,
          axisLabelVisible: true,
          title: l.titulo,
        })
      );
    });
  }

  function limpiarLeyenda() {
    const el = document.getElementById("leyendaResolucion");
    if (el) el.innerHTML = "";
  }

  async function resaltarResolucion(candleId) {
    limpiarLeyenda();
    const info = typeof chartsPorContenedor !== "undefined" ? chartsPorContenedor["chartDetalle"] : null;
    limpiarLineas(info);

    if (typeof velaDetalleActual === "undefined" || !velaDetalleActual) return;
    if (String(velaDetalleActual.id) !== String(candleId)) return; // el detalle no se abrió
    const entrada = velaDetalleActual;

    const { data: puntos, error: errorPuntos } = await supabaseClient
      .from("points")
      .select("id, direccion, estrategia, tp, sl, tp_pips, detalle, resultado")
      .eq("candle_id", entrada.id)
      .order("id", { ascending: true });
    if (errorPuntos || !puntos || puntos.length === 0) return;

    // Si se abrió desde el botón de PJ1 o de DD, se muestran solo los puntos de esa estrategia.
    const filtro = window.__estrategiaDetalle || null;
    window.__estrategiaDetalle = null;
    const aMostrar = filtro && puntos.some((p) => p.estrategia === filtro) ? puntos.filter((p) => p.estrategia === filtro) : puntos;

    const { data: futuras, error: errorVelas } = await supabaseClient
      .from("candles")
      .select("timestamp, open, high, low, close, volume, variables")
      .eq("symbol", entrada.symbol)
      .eq("timeframe", entrada.timeframe)
      .gt("timestamp", entrada.timestamp)
      .order("timestamp", { ascending: true })
      .limit(MAX_VELAS_ADELANTE);
    if (errorVelas || !futuras) return;

    if (velaDetalleActual !== entrada) return; // se abrió otro detalle mientras tanto

    const colores = new Map(); // timestamp de la vela -> "tp" | "sl"
    const patron = new Map(); // timestamp de la vela -> "doji" | "senal" (velas de la señal DD)
    const lineas = [];
    let indiceMaximo = -1;
    const indiceEntrada = rangoVelasDetalle.findIndex((c) => c.timestamp === entrada.timestamp);

    for (const punto of aMostrar) {
      const r = resolverPunto(punto, entrada, futuras);
      const nombre = `${punto.estrategia || "Antiguo"} ${String(punto.direccion || "?").toUpperCase()}`;
      if (!r) {
        lineas.push(`${escapar(nombre)}: sin datos suficientes para marcar el TP/SL.`);
        continue;
      }

      const niveles = `Entry (cierre) ${r.entry.toFixed(5)} · TP ${r.tp.toFixed(5)} · SL ${r.sl.toFixed(5)}`;
      if (r.desviado) {
        const guardado = r.tpGuardado != null ? `TP ${Number(r.tpGuardado).toFixed(5)} / SL ${Number(r.slGuardado).toFixed(5)}` : "sin TP/SL";
        lineas.push(
          `⚠ ${escapar(nombre)}: este punto tiene guardado ${guardado}, que no son 10 pips desde el cierre (versión anterior). ` +
            `Aquí se dibujan los de 10 pips. Para corregirlo: DD → ejecuta el workflow con dd_historial; PJ1 → corre paso_tp_sl_10.sql.`
        );
      }

      // FB: la vela gatillo es la anterior a la marcada (la que rompe)
      if (punto.estrategia === "FB" && indiceEntrada > 0) {
        patron.set(rangoVelasDetalle[indiceEntrada - 1].timestamp, "senal");
        lineas.push(
          `<span style="color:${NARANJA.relleno}">■</span> ${escapar(nombre)}: vela gatillo (naranja); la vela amarilla es la que la rompe.`
        );
      }

      // SB: las dos velas gatillo (naranja) y la primera ruptura (violeta)
      if (punto.estrategia === "SB" && punto.detalle && indiceEntrada >= 0) {
        const marcar = (off, tipo) => {
          const v = rangoVelasDetalle[indiceEntrada + off];
          if (v) patron.set(v.timestamp, tipo);
        };
        marcar(punto.detalle.gatillo1, "senal");
        marcar(punto.detalle.ruptura1, "doji");
        marcar(punto.detalle.gatillo2, "senal");
        lineas.push(
          `<span style="color:${NARANJA.relleno}">■</span> ${escapar(nombre)}: velas gatillo (naranja) · ` +
            `<span style="color:${VIOLETA.relleno}">■</span> primera ruptura (violeta); la vela amarilla es la segunda ruptura.`
        );
      }

      // BB: velas de la caja (violeta) y vela gatillo (naranja)
      if (punto.estrategia === "BB" && punto.detalle && indiceEntrada >= 0) {
        const d = punto.detalle;
        for (let off = d.inicio_caja; off <= d.fin_caja; off++) {
          const v = rangoVelasDetalle[indiceEntrada + off];
          if (v) patron.set(v.timestamp, off === d.fin_caja ? "senal" : "doji");
        }
        lineas.push(
          `<span style="color:${VIOLETA.relleno}">■</span> ${escapar(nombre)}: caja (violeta) · línea rota ${Number(d.linea).toFixed(5)} · ` +
            `<span style="color:${NARANJA.relleno}">■</span> vela gatillo (naranja); la vela amarilla rompe la caja.`
        );
      }

      // RB: velas que tocan el techo o el suelo (violeta) y vela gatillo (naranja)
      if (punto.estrategia === "RB" && punto.detalle && indiceEntrada >= 0) {
        const d = punto.detalle;
        for (let off = d.inicio_rango; off < 0; off++) {
          const v = rangoVelasDetalle[indiceEntrada + off];
          if (!v) continue; // el rango puede empezar antes de lo que muestra el gráfico
          if (off === -1) patron.set(v.timestamp, "senal");
          else if (Math.abs(v.high - d.techo) <= 0.000201 || Math.abs(v.low - d.suelo) <= 0.000201)
            patron.set(v.timestamp, "doji");
        }
        lineas.push(
          `<span style="color:${VIOLETA.relleno}">■</span> ${escapar(nombre)}: toques del rango (violeta) · ` +
            `${Number(d.suelo).toFixed(5)} – ${Number(d.techo).toFixed(5)} · ` +
            `<span style="color:${NARANJA.relleno}">■</span> vela gatillo (naranja); la vela amarilla rompe el rango.`
        );
      }

      // IRB: velas de la caja interior (violeta) y vela gatillo (naranja)
      if (punto.estrategia === "IRB" && punto.detalle && indiceEntrada >= 0) {
        const d = punto.detalle;
        for (let off = d.inicio_caja; off < 0; off++) {
          const v = rangoVelasDetalle[indiceEntrada + off];
          if (v) patron.set(v.timestamp, off === -1 ? "senal" : "doji");
        }
        lineas.push(
          `<span style="color:${VIOLETA.relleno}">■</span> ${escapar(nombre)}: caja interior (violeta) · línea rota ${Number(d.linea).toFixed(5)} · ` +
            `rango ${Number(d.suelo).toFixed(5)} – ${Number(d.techo).toFixed(5)} · ` +
            `<span style="color:${NARANJA.relleno}">■</span> vela gatillo (naranja); la vela amarilla rompe la caja.`
        );
      }

      // Martillo: en compras es la propia vela de entrada; en ventas, la anterior (hombre colgado)
      if ((punto.estrategia === "MT" || punto.estrategia === "HC") && punto.detalle && indiceEntrada >= 0) {
        if (punto.detalle.patron === -1) {
          const v = rangoVelasDetalle[indiceEntrada - 1];
          if (v) patron.set(v.timestamp, "senal");
          lineas.push(
            `<span style="color:${NARANJA.relleno}">■</span> ${escapar(nombre)}: hombre colgado (naranja); la vela amarilla lo confirma.`
          );
        } else {
          lineas.push(`${escapar(nombre)}: la vela amarilla es el martillo.`);
        }
      }

      // Envolvente: la 1.ª vela del patrón es la anterior a la de entrada
      if (punto.estrategia === "EV" && indiceEntrada > 0) {
        patron.set(rangoVelasDetalle[indiceEntrada - 1].timestamp, "senal");
        lineas.push(
          `<span style="color:${NARANJA.relleno}">■</span> ${escapar(nombre)}: 1.ª vela (naranja); la vela amarilla la envuelve.`
        );
      }

      // Nube oscura: la vela alcista es la anterior a la de entrada
      if (punto.estrategia === "NO" && indiceEntrada > 0) {
        patron.set(rangoVelasDetalle[indiceEntrada - 1].timestamp, "senal");
        lineas.push(
          `<span style="color:${NARANJA.relleno}">■</span> ${escapar(nombre)}: vela alcista (naranja); la vela amarilla es la nube oscura.`
        );
      }

      // Penetrante: detalle.patron indica la 2.ª vela del patrón o la 1.ª si hubo confirmación
      if (punto.estrategia === "PE" && indiceEntrada > 0) {
        const inicio = indiceEntrada + ((punto.detalle && punto.detalle.patron) || -1);
        if (rangoVelasDetalle[inicio]) patron.set(rangoVelasDetalle[inicio].timestamp, "senal");
        lineas.push(
          `<span style="color:${NARANJA.relleno}">■</span> ${escapar(nombre)}: vela bajista (naranja); la vela amarilla penetra más de la mitad de su cuerpo.`
        );
      }

      // Velas que formaron la señal DD
      if (punto.estrategia === "DD") {
        const det = punto.detalle;
        if (det && Array.isArray(det.dojis) && indiceEntrada >= 0) {
          det.dojis.forEach((off) => {
            const v = rangoVelasDetalle[indiceEntrada + off];
            if (v) patron.set(v.timestamp, "doji");
          });
          const vs = rangoVelasDetalle[indiceEntrada + det.senal];
          if (vs) patron.set(vs.timestamp, "senal");
          lineas.push(
            `<span style="color:${VIOLETA.relleno}">■</span><span style="color:${NARANJA.relleno}">■</span> ${escapar(nombre)}: velas de la señal — ` +
              `${det.dojis.length} dojis (violeta) y la signal bar que se rompió (naranja); la vela amarilla es la que la rompe.`
          );
        } else {
          lineas.push(`${escapar(nombre)}: las velas de la señal todavía no están guardadas para este punto (ejecuta el workflow con dd_historial).`);
        }
      }
      const velaHL = r.vela ? ` · Vela: máx ${Number(r.vela.high).toFixed(5)} / mín ${Number(r.vela.low).toFixed(5)}` : "";
      if (info) dibujarLineas(info, punto.estrategia || "Antiguo", r);
      const despues = `${r.indice + 1} ${r.indice === 0 ? "vela" : "velas"} después`;
      if (r.tipo === "tp") {
        colores.set(r.vela.timestamp, colores.get(r.vela.timestamp) === "sl" ? "sl" : "tp");
        lineas.push(
          `<span style="color:${VERDE.relleno}">■</span> ${escapar(nombre)}: TP alcanzado el ${formatoHora(r.vela.timestamp)} (${despues}) · ${niveles}` +
            ` · Resultado: +${r.pipsTp.toFixed(1)} pips · la vela llegó a +${r.aFavor.toFixed(1)} pips${velaHL}`
        );
      } else if (r.tipo === "sl") {
        colores.set(r.vela.timestamp, "sl");
        const detalle = r.ambiguo
          ? `la vela llegó a +${r.aFavor.toFixed(1)} pips a favor y -${r.enContra.toFixed(1)} pips en contra (tocó TP y SL a la vez; cuenta como SL)`
          : `la vela llegó a -${r.enContra.toFixed(1)} pips`;
        lineas.push(
          `<span style="color:${ROJO.relleno}">■</span> ${escapar(nombre)}: SL tocado el ${formatoHora(r.vela.timestamp)} (${despues}) · ${niveles}` +
            ` · Resultado: -${r.pipsSl.toFixed(1)} pips · ${detalle}${velaHL}`
        );
      } else if (r.tipo === "ambiguo") {
        lineas.push(`${escapar(nombre)}: una misma vela (${formatoHora(r.vela.timestamp)}) tocó TP y SL; sin resolver · ${niveles}`);
      } else {
        lineas.push(`${escapar(nombre)}: todavía sin resolver · ${niveles}`);
      }
      if (r.indice > indiceMaximo) indiceMaximo = r.indice;
    }

    if (!info) return;

    // Si la vela que cerró el punto queda más allá de lo que muestra el gráfico, se amplía.
    let ampliado = false;
    if (indiceMaximo >= 0 && rangoVelasDetalle.length > 0) {
      const ultimoMostrado = rangoVelasDetalle[rangoVelasDetalle.length - 1].timestamp;
      const extras = futuras
        .slice(0, indiceMaximo + 1 + VELAS_EXTRA_DESPUES)
        .filter((c) => c.timestamp > ultimoMostrado);
      if (extras.length > 0) {
        rangoVelasDetalle = rangoVelasDetalle.concat(extras);
        ampliado = true;
      }
    }

    if (colores.size > 0 || patron.size > 0 || ampliado) {
      info.serie.setData(datosDeVelas(rangoVelasDetalle, entrada, colores, patron));
      if (ampliado) info.chart.timeScale().fitContent();
    }

    mostrarLeyenda(lineas);
  }
})();