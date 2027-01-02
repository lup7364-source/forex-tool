// Botón "Estrategia Nube oscura" (Nube oscura, solo ventas) de la página principal.
//
// Muestra el porcentaje de éxito y la lista de puntos de la estrategia Nube oscura
// (TP 10 pips / SL 10 pips). Incluye las señales del historial y las nuevas.
//
// Este archivo NO modifica app.js: usa sus funciones (supabaseClient,
// traerPaginado y verDetallePunto), por eso se carga DESPUÉS de app.js.

(function () {
  const CODIGO = "NO";
  const MAX_EN_LISTA = 200;
  const MUESTRA_PEQUENA = 30;

  const boton = document.getElementById("btnEstrategiaNO");
  const panel = document.getElementById("estrategiaNO");
  if (!boton || !panel) return; // el bloque HTML no está en la página: no hace nada

  const contenedor = document.getElementById("noContenedor");
  const mensaje = document.getElementById("noMensaje");

  async function cargar() {
    mensaje.textContent = "Cargando…";
    contenedor.innerHTML = "";

    let puntos;
    try {
      puntos = await traerPaginado(() =>
        supabaseClient
          .from("points")
          .select("id, direccion, resultado, tp, sl, candles(id, symbol, timeframe, timestamp)")
          .eq("estrategia", CODIGO)
          .order("id", { ascending: false })
      );
    } catch (error) {
      mensaje.textContent = "Error trayendo los puntos: " + error.message;
      return;
    }

    const conteo = { exitoso: 0, fallido: 0, pendiente: 0 };
    puntos.forEach((p) => {
      const resultado = p.resultado || "pendiente";
      conteo[resultado] = (conteo[resultado] || 0) + 1;
    });

    const evaluadas = conteo.exitoso + conteo.fallido;
    document.getElementById("noPorcentaje").textContent = evaluadas
      ? ((100 * conteo.exitoso) / evaluadas).toFixed(1) + "%"
      : "sin datos todavía";
    document.getElementById("noDetalle").textContent = evaluadas
      ? `${conteo.exitoso} de ${evaluadas} evaluadas` + (evaluadas < MUESTRA_PEQUENA ? " · muestra pequeña" : "")
      : "0 evaluadas";
    document.getElementById("noExitosos").textContent = conteo.exitoso;
    document.getElementById("noFallidos").textContent = conteo.fallido;
    document.getElementById("noPendientes").textContent = conteo.pendiente;

    if (puntos.length === 0) {
      mensaje.textContent = "Todavía no hay señales de Nube oscura. Aparecerán aquí cuando se detecten.";
      return;
    }

    mensaje.textContent = puntos.length > MAX_EN_LISTA ? `Mostrando los ${MAX_EN_LISTA} más recientes de ${puntos.length}.` : "";

    puntos.slice(0, MAX_EN_LISTA).forEach((p) => {
      const c = p.candles;
      const resultado = p.resultado || "pendiente";
      const fecha = c ? c.timestamp.replace("T", " ").slice(0, 16) : "vela no encontrada";
      const niveles =
        p.tp != null && p.sl != null ? ` · TP ${Number(p.tp).toFixed(5)} / SL ${Number(p.sl).toFixed(5)}` : "";

      const fila = document.createElement("div");
      fila.className = "punto-item punto-" + resultado;
      fila.style.cursor = "pointer";
      fila.dataset.candleId = c ? c.id : "";
      fila.dataset.resultado = resultado;
      fila.innerHTML = `
        <span class="punto-badge">${p.direccion ? p.direccion.toUpperCase() : "?"}</span>
        <span class="punto-fecha">${c ? c.symbol + " " + c.timeframe : ""} — ${fecha}${niveles}</span>
        <span class="punto-resultado">${resultado}</span>
      `;
      contenedor.appendChild(fila);
    });
  }

  boton.addEventListener("click", () => {
    if (panel.style.display === "none") {
      panel.style.display = "block";
      cargar();
    } else {
      panel.style.display = "none";
    }
  });

  // Al tocar un punto se abre el mismo detalle (gráfico + indicadores) que en "Ver puntos marcados".
  contenedor.addEventListener("click", (evento) => {
    const item = evento.target.closest(".punto-item");
    if (item) {
      window.__estrategiaDetalle = "NO"; // para que el gráfico muestre solo las líneas de esta estrategia
      verDetallePunto(item.dataset.candleId, item.dataset.resultado);
    }
  });
})();