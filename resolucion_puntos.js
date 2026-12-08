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
// En el gráfico se dibujan además tres líneas por punto: Entry (gris, punteada), TP (verde)
// y SL (rojo), para ver exactamente a qué precio se evaluó. La leyenda de debajo indica
// el precio del Entry, el máximo y el mínimo de la vela que cerró el punto, y los pips: el resultado
// (+TP o -SL, medido desde el Entry) y hasta dónde llegó la vela que tocó el TP o el
// SL (cuántos pips a favor o en contra alcanzó en total esa vela).

(function () {
  if (typeof verDetallePunto !== "function") return;

  const MAX_VELAS_ADELANTE = 200;
  const VELAS_EXTRA_DESPUES = 3; // velas que se muestran después de la que cerró el punto
  const AMBIGUO_ES_SL = ["PJ1", "DD"];

  const VERDE = { relleno: "#16A34A", borde: "#15803D" };
  const ROJO = { relleno: "#DC2626", borde: "#B91C1C" };
  const AMARILLO = "#F5C518";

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
    // Puntos nuevos: TP y SL guardados.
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

  // Precio de entrada: en los puntos nuevos se deduce del TP guardado y de su distancia
  // en pips (en DD el Entry no es el cierre de la vela); en los antiguos, el cierre.
  function precioEntrada(punto, entrada, tp) {
    if (punto.tp_pips != null && punto.tp != null) {
      const dist = Number(punto.tp_pips) * tamanoPip(entrada);
      return punto.direccion === "buy" ? tp - dist : tp + dist;
    }
    return Number(entrada.close);
  }

  function resolverPunto(punto, entrada, futuras) {
    const niveles = nivelesDelPunto(punto, entrada);
    if (!niveles) return null;
    const { tp, sl, antiguo } = niveles;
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
      const extra = { tp, sl, entry, indice: i, vela: c, pipsTp, pipsSl, aFavor, enContra };

      if (tocoTp && tocoSl) {
        const comoSl = !antiguo && AMBIGUO_ES_SL.includes(punto.estrategia);
        return { ...extra, tipo: comoSl ? "sl" : "ambiguo", ambiguo: true };
      }
      if (tocoTp) return { ...extra, tipo: "tp" };
      if (tocoSl) return { ...extra, tipo: "sl" };
    }
    return { tp, sl, entry, indice: -1, vela: null, tipo: "pendiente" };
  }

  function datosDeVelas(rango, entrada, colores) {
    return rango.map((c) => {
      const dato = {
        time: Math.floor(new Date(c.timestamp).getTime() / 1000),
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      };
      const marca = colores.get(c.timestamp);
      if (marca) {
        const paleta = marca === "tp" ? VERDE : ROJO;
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
      { precio: r.tp, color: VERDE.relleno, estilo: 0, titulo: `${etiqueta} TP` },
      { precio: r.sl, color: ROJO.relleno, estilo: 0, titulo: `${etiqueta} SL` },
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
      .select("id, direccion, estrategia, tp, sl, tp_pips, resultado")
      .eq("candle_id", entrada.id)
      .order("id", { ascending: true });
    if (errorPuntos || !puntos || puntos.length === 0) return;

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
    const lineas = [];
    let indiceMaximo = -1;

    for (const punto of puntos) {
      const r = resolverPunto(punto, entrada, futuras);
      const nombre = `${punto.estrategia || "Antiguo"} ${String(punto.direccion || "?").toUpperCase()}`;
      if (!r) {
        lineas.push(`${escapar(nombre)}: sin datos suficientes para marcar el TP/SL.`);
        continue;
      }

      const niveles = `Entry ${r.entry.toFixed(5)} · TP ${r.tp.toFixed(5)} · SL ${r.sl.toFixed(5)}`;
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

    if (colores.size > 0 || ampliado) {
      info.serie.setData(datosDeVelas(rangoVelasDetalle, entrada, colores));
      if (ampliado) info.chart.timeScale().fitContent();
    }

    mostrarLeyenda(lineas);
  }
})();