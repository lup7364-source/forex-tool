// Búsqueda de puntos similares sobre TODO el historial, pero sin dejar que las velas
// vecinas en el tiempo ocupen la lista.
//
// El problema: los indicadores cambian poco de una vela a la siguiente, así que las
// velas de la hora anterior o posterior siempre salen como "las más parecidas" y no
// dicen nada nuevo. Esta versión:
//   1. IGNORA las velas a menos de N días del punto comparado (por defecto, 3 días).
//   2. NO REPITE EL MISMO EPISODIO: entre dos resultados debe haber como mínimo M horas
//      (por defecto, 24 h). De cada episodio se queda la vela más parecida.
//   3. Ordena la lista, a tu elección, con las más antiguas primero (por defecto) o con
//      las más parecidas primero. Siempre se eligen las 15 más parecidas que cumplan 1 y 2.
//   4. Opcionalmente, solo velas anteriores al punto.
// Cada resultado indica cuántos días antes o después del punto está.
//
// Se aplica a "Buscar puntos similares" (detalle de un punto) y a la Calculadora.
// Los ajustes se ven encima de cada botón y se recuerdan en este navegador.
//
// Este archivo NO modifica app.js: usa sus funciones (traerPaginado, calcularMinMax,
// compararVariables, etc.) y toma el control de esos dos botones. Debe cargarse DESPUÉS
// de app.js.

(function () {
  if (typeof compararVariables !== "function" || typeof traerPaginado !== "function") return;

  const CLAVE = "opcionesSimilaresLejanos";
  const MAX_RESULTADOS = 15;
  const MS_DIA = 86400000;
  const MS_HORA = 3600000;
  const DEFECTO = { excluirDias: 3, separacionHoras: 24, orden: "antiguas", soloAnteriores: "no" };

  function leerGuardado() {
    try {
      return JSON.parse(localStorage.getItem(CLAVE) || "{}") || {};
    } catch (e) {
      return {};
    }
  }
  const opciones = Object.assign({}, DEFECTO, leerGuardado());

  function guardarOpciones() {
    try {
      localStorage.setItem(CLAVE, JSON.stringify(opciones));
    } catch (e) {}
  }

  // ------------------------------------------------------------------ ajustes en pantalla

  function crearAjustes(idBoton, textoReferencia) {
    const boton = document.getElementById(idBoton);
    if (!boton || !boton.parentElement) return;
    const caja = document.createElement("div");
    caja.id = "ajustes_" + idBoton;
    caja.style.marginBottom = "10px";
    caja.innerHTML = `
      <div class="field-row">
        <div class="field">
          <label>Ignorar velas a menos de (días) ${textoReferencia}</label>
          <input type="number" min="0" step="1" data-op="excluirDias">
        </div>
        <div class="field">
          <label>Separación mínima entre resultados (horas)</label>
          <input type="number" min="0" step="1" data-op="separacionHoras">
        </div>
      </div>
      <div class="field-row">
        <div class="field">
          <label>Orden de la lista</label>
          <select data-op="orden">
            <option value="antiguas">Más antiguas primero</option>
            <option value="parecidas">Más parecidas primero</option>
          </select>
        </div>
        <div class="field">
          <label>Fechas a buscar</label>
          <select data-op="soloAnteriores">
            <option value="no">Todo el historial</option>
            <option value="si">Solo anteriores</option>
          </select>
        </div>
      </div>`;
    boton.parentElement.insertBefore(caja, boton);

    caja.querySelectorAll("[data-op]").forEach((el) => {
      el.value = opciones[el.dataset.op];
      el.addEventListener("change", () => {
        const clave = el.dataset.op;
        opciones[clave] = el.type === "number" ? Math.max(0, Number(el.value) || 0) : el.value;
        guardarOpciones();
        // mantiene sincronizados los ajustes de las dos pantallas
        document.querySelectorAll(`[data-op="${clave}"]`).forEach((otro) => {
          if (otro !== el) otro.value = opciones[clave];
        });
      });
    });
  }

  // ------------------------------------------------------------------ selección

  // Devuelve { lista, mejor }: hasta 15 resultados, sin velas cercanas a la referencia y
  // sin repetir el mismo episodio.
  function seleccionar(candidatas, actual, referenciaMs, idExcluido, resultadoPorId) {
    const minMax = calcularMinMax(candidatas);
    const excluirMs = opciones.excluirDias * MS_DIA;
    const separacionMs = opciones.separacionHoras * MS_HORA;
    const soloAnteriores = opciones.soloAnteriores === "si";

    const puntuadas = [];
    for (const c of candidatas) {
      if (idExcluido !== null && idExcluido !== undefined && c.id === idExcluido) continue;
      const t = new Date(c.timestamp).getTime();
      if (Math.abs(t - referenciaMs) < excluirMs) continue;
      if (soloAnteriores && t >= referenciaMs) continue;
      const { promedio } = compararVariables(actual, c.variables || {}, minMax);
      puntuadas.push({ candle: c, promedio, estado: resultadoPorId.get(c.id) || "no evaluado", t });
    }

    puntuadas.sort((a, b) => a.promedio - b.promedio);

    const elegidas = [];
    for (const p of puntuadas) {
      if (elegidas.every((e) => Math.abs(e.t - p.t) >= separacionMs)) {
        elegidas.push(p);
        if (elegidas.length >= MAX_RESULTADOS) break;
      }
    }

    const mejor = elegidas.length ? Math.min(...elegidas.map((e) => e.promedio)) : null;
    if (opciones.orden === "antiguas") elegidas.sort((a, b) => a.t - b.t);
    return { lista: elegidas, mejor };
  }

  function textoDistancia(t, referenciaMs, referenciaEsAhora) {
    const diff = referenciaMs - t; // positivo: la vela es anterior a la referencia
    const abs = Math.abs(diff);
    const cantidad = abs >= MS_DIA ? `${Math.round(abs / MS_DIA)} días` : `${Math.round(abs / MS_HORA)} h`;
    if (diff >= 0) return referenciaEsAhora ? `hace ${cantidad}` : `${cantidad} antes del punto`;
    return `${cantidad} después del punto`;
  }

  function agregarDistancias(idContenedor, lista, referenciaMs, referenciaEsAhora) {
    const contenedor = document.getElementById(idContenedor);
    if (!contenedor) return;
    const porId = new Map(lista.map((e) => [String(e.candle.id), e]));
    contenedor.querySelectorAll(".similar-item").forEach((item) => {
      const e = porId.get(String(item.dataset.candleId));
      const fecha = item.querySelector(".sim-fecha");
      if (e && fecha) fecha.textContent += " · " + textoDistancia(e.t, referenciaMs, referenciaEsAhora);
    });
  }

  function avisoSinResultados(idContenedor) {
    const contenedor = document.getElementById(idContenedor);
    if (contenedor) {
      contenedor.innerHTML =
        '<p class="msg msg-loading">Ninguna vela cumple los ajustes. Reduce los días ignorados o la separación entre resultados.</p>';
    }
  }

  // ------------------------------------------------------------------ detalle de un punto

  async function buscarSimilaresLejanos() {
    if (typeof velaDetalleActual === "undefined" || !velaDetalleActual) return;
    const referencia = velaDetalleActual;
    const cargando = document.getElementById("cargandoSimilaresGlobal");
    const resultado = document.getElementById("resultadoSimilaresGlobal");
    cargando.style.display = "block";
    resultado.style.display = "none";

    let candidatas, puntosExistentes;
    try {
      candidatas = await traerPaginado(() =>
        supabaseClient
          .from("candles")
          .select("id, symbol, timeframe, timestamp, variables")
          .eq("symbol", referencia.symbol)
          .eq("timeframe", referencia.timeframe)
          .order("timestamp", { ascending: true })
      );
      puntosExistentes = await traerPaginado(() =>
        supabaseClient
          .from("points")
          .select("id, candle_id, resultado, candles!inner(symbol, timeframe)")
          .eq("candles.symbol", referencia.symbol)
          .eq("candles.timeframe", referencia.timeframe)
          .order("id", { ascending: true })
      );
    } catch (error) {
      cargando.style.display = "none";
      alert("Error trayendo datos para comparar: " + error.message);
      return;
    }

    const referenciaMs = new Date(referencia.timestamp).getTime();
    const { lista, mejor } = seleccionar(
      candidatas,
      referencia.variables || {},
      referenciaMs,
      referencia.id,
      mapaResultadoPorVela(puntosExistentes)
    );

    mostrarListaSimilaresGlobal(lista); // función de app.js: dibuja la lista
    document.getElementById("porcentajeGlobalTop").textContent = mejor === null ? "sin resultados" : mejor.toFixed(2) + "%";
    if (lista.length === 0) avisoSinResultados("listaSimilaresGlobal");
    else agregarDistancias("listaSimilaresGlobal", lista, referenciaMs, false);
  }

  // ------------------------------------------------------------------ Calculadora

  async function calcularYBuscarSimilarLejanos() {
    const mensaje = document.getElementById("mensajeCalculadora");
    const resultado = document.getElementById("resultadoCalculadora");
    mensaje.textContent = "";
    resultado.style.display = "none";

    const valoresBase = parsearTextoCalculadora(document.getElementById("calcTexto").value);
    const camposRequeridos = [
      "OPEN", "HIGH", "LOW", "CLOSE",
      "RSI", "ATR", "EMA_21", "SMMA_21", "SMMA_50", "SMMA_200",
      "MACD_MAIN", "MACD_SIGNAL", "BB_UP", "BB_MID", "BB_DW",
    ];
    const faltantes = camposRequeridos.filter((c) => valoresBase[c] === undefined);
    if (faltantes.length > 0) {
      mensaje.textContent = "Faltan estos datos: " + faltantes.join(", ");
      return;
    }

    const variablesCompletas = { ...valoresBase, ...calcularVariablesDerivadas(valoresBase) };
    ["OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"].forEach((k) => delete variablesCompletas[k]);

    mensaje.textContent = "Buscando puntos parecidos…";

    let candidatas, puntosExistentes;
    try {
      candidatas = await traerPaginado(() =>
        supabaseClient
          .from("candles")
          .select("id, symbol, timeframe, timestamp, variables")
          .order("id", { ascending: true })
      );
      puntosExistentes = await traerPaginado(() =>
        supabaseClient.from("points").select("id, candle_id, resultado").order("id", { ascending: true })
      );
    } catch (error) {
      mensaje.textContent = "Error trayendo datos para comparar: " + error.message;
      return;
    }

    // La referencia es "ahora": la vela más reciente guardada.
    const referenciaMs = candidatas.reduce((m, c) => Math.max(m, new Date(c.timestamp).getTime()), 0);
    const { lista, mejor } = seleccionar(candidatas, variablesCompletas, referenciaMs, null, mapaResultadoPorVela(puntosExistentes));

    mensaje.textContent = "";
    if (lista.length === 0) {
      mensaje.textContent = "Ninguna vela cumple los ajustes. Reduce los días ignorados o la separación entre resultados.";
      return;
    }

    mostrarResultadoCalculadora(lista); // función de app.js: dibuja la lista
    document.getElementById("porcentajeCalculadora").textContent = mejor.toFixed(2) + "%";
    agregarDistancias("listaCalculadora", lista, referenciaMs, true);
  }

  // ------------------------------------------------------------------ conexión con los botones

  // Se intercepta el clic (fase de captura) para que no se ejecute la búsqueda original.
  function tomarControl(idBoton, funcion) {
    const boton = document.getElementById(idBoton);
    if (!boton) return;
    boton.addEventListener(
      "click",
      (e) => {
        e.stopImmediatePropagation();
        funcion();
      },
      true
    );
  }

  crearAjustes("btnSimilaresGlobal", "del punto");
  crearAjustes("btnCalcularSimilar", "de la vela actual");
  tomarControl("btnSimilaresGlobal", buscarSimilaresLejanos);
  tomarControl("btnCalcularSimilar", calcularYBuscarSimilarLejanos);

  // "Traer última vela cerrada y buscar similar" llama a esta función por su nombre.
  window.calcularYBuscarSimilar = calcularYBuscarSimilarLejanos;
})();