// Herramientas de dibujo sobre el gráfico del detalle de un punto:
//   * Regla: mide pips (y número de velas) entre dos puntos.
//   * Línea: línea recta entre dos puntos.
//   * Horizontal: línea de precio (con su valor).
//   * Rectángulo: zona entre dos esquinas (con su altura en pips).
// Los dibujos se guardan con el botón "Guardar cambios" en la tabla chart_drawings
// de Supabase y reaparecen al abrir de nuevo la misma vela (con cualquier punto).
//
// Este archivo NO modifica app.js: envuelve a verDetallePunto, agrega una barra de
// botones encima del gráfico y una capa transparente encima de las velas.
// Debe cargarse DESPUÉS de app.js y de resolucion_puntos.js.
//
// Cómo se usa:
//   1. Elige una herramienta. Toca/clic en el primer punto y luego en el segundo
//      (también sirve arrastrar). La horizontal solo necesita un clic.
//   2. Tras dibujar, vuelve solo a "Mover" (así no dibujas sin querer al desplazar).
//   3. En "Mover" toca un dibujo para seleccionarlo y bórralo con "Borrar".
//   4. Pulsa "Guardar cambios" para conservarlo.
//
// Los dibujos se anclan a las velas (posición en velas respecto a la vela de entrada
// y precio), por eso siguen en su lugar al desplazar o hacer zoom.

(function () {
  if (typeof verDetallePunto !== "function") return;

  const TABLA = "chart_drawings";
  const COLORES = ["#2563EB", "#EA580C", "#7C3AED", "#111827"];
  const COLOR_SUBE = "#0D9488";
  const COLOR_BAJA = "#E11D48";
  const RADIO_CLIC = 9; // píxeles de tolerancia para seleccionar un dibujo
  const MIN_ARRASTRE = 8; // píxeles para considerar que fue un arrastre y no un toque

  const HERRAMIENTAS = [
    { id: "mover", texto: "✋ Mover" },
    { id: "regla", texto: "📏 Regla" },
    { id: "linea", texto: "╱ Línea" },
    { id: "horizontal", texto: "― Horizontal" },
    { id: "rect", texto: "▭ Rectángulo" },
  ];

  const estado = {
    dibujos: [],
    herramienta: "mover",
    color: COLORES[0],
    enCurso: null, // dibujo que se está trazando (con a y b)
    arrastrando: false,
    inicio: null, // posición del último pointerdown en modo "mover"
    seleccionado: -1,
    sinGuardar: false,
    entrada: null, // vela de entrada del detalle abierto
    errorTabla: false,
  };

  let ui = null; // referencias al DOM (se crean la primera vez)
  let firma = "";
  const original = verDetallePunto;

  window.verDetallePunto = async function () {
    const resultado = await original.apply(this, arguments);
    try {
      await abrirHerramientas(arguments[0]);
    } catch (error) {
      console.error("No se pudieron preparar las herramientas del gráfico:", error);
    }
    return resultado;
  };

  // ------------------------------------------------------------------ utilidades

  function infoGrafico() {
    return typeof chartsPorContenedor !== "undefined" ? chartsPorContenedor["chartDetalle"] : null;
  }

  function tamanoPip() {
    const simbolo = estado.entrada && estado.entrada.symbol ? String(estado.entrada.symbol).toUpperCase() : "";
    return simbolo.includes("JPY") ? 0.01 : 0.0001;
  }

  function indiceEntrada() {
    if (!estado.entrada || typeof rangoVelasDetalle === "undefined") return 0;
    const i = rangoVelasDetalle.findIndex((c) => c.timestamp === estado.entrada.timestamp);
    return i < 0 ? 0 : i;
  }

  function paginaAbierta() {
    const pagina = document.getElementById("paginaDetalle");
    return !!pagina && pagina.classList.contains("abierto");
  }

  function anchoGrafico() {
    const info = infoGrafico();
    let precio = 56;
    try {
      precio = info.chart.priceScale("right").width() || 56;
    } catch (e) {}
    return Math.max(0, ui.contenedor.clientWidth - precio);
  }

  function altoGrafico() {
    const info = infoGrafico();
    let eje = 26;
    try {
      eje = info.chart.timeScale().height() || 26;
    } catch (e) {}
    return Math.max(0, ui.contenedor.clientHeight - eje);
  }

  // Conversión entre el dibujo guardado (x = velas desde la entrada, y = precio) y píxeles.
  function aPixel(p) {
    const info = infoGrafico();
    const x = info.chart.timeScale().logicalToCoordinate(indiceEntrada() + p.x);
    const y = info.serie.priceToCoordinate(p.y);
    if (x === null || x === undefined || y === null || y === undefined) return null;
    return { x, y };
  }

  function dePixel(pos) {
    const info = infoGrafico();
    const logico = info.chart.timeScale().coordinateToLogical(pos.x);
    const precio = info.serie.coordinateToPrice(pos.y);
    if (logico === null || logico === undefined || precio === null || precio === undefined) return null;
    return { x: Math.round(logico - indiceEntrada()), y: Number(precio.toFixed(5)) };
  }

  // ------------------------------------------------------------------ interfaz

  function crearInterfaz() {
    const info = infoGrafico();
    const contenedor = document.getElementById("chartDetalle");
    if (!info || !contenedor || !contenedor.parentElement) return false;

    const estilo = document.createElement("style");
    estilo.textContent = `
      .hg-barra{display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:6px 6px 8px;}
      .hg-btn{background:#FFFFFF;color:#111827;border:1px solid #D1D5DB;border-radius:6px;padding:6px 9px;
        font-size:12px;font-weight:500;min-height:34px;cursor:pointer;font-family:inherit;touch-action:manipulation;}
      .hg-btn:disabled{opacity:.4;cursor:default;}
      .hg-activo{background:#111827;color:#FFFFFF;border-color:#111827;}
      .hg-guardar{background:#0D9488;color:#FFFFFF;border-color:#0D9488;font-weight:600;}
      .hg-color{width:22px;height:22px;border-radius:50%;border:2px solid #FFFFFF;box-shadow:0 0 0 1px #9CA3AF;
        padding:0;cursor:pointer;}
      .hg-color.hg-activo{box-shadow:0 0 0 2px #111827;}
      .hg-sep{width:1px;height:22px;background:#E5E7EB;margin:0 2px;}
      .hg-estado{font-size:12px;color:#6B7280;margin-left:2px;}
    `;
    document.head.appendChild(estilo);

    const barra = document.createElement("div");
    barra.className = "hg-barra";
    barra.id = "barraHerramientas";

    const botones = {};
    HERRAMIENTAS.forEach((h) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "hg-btn";
      b.textContent = h.texto;
      b.addEventListener("click", () => elegirHerramienta(h.id));
      barra.appendChild(b);
      botones[h.id] = b;
    });

    const sep1 = document.createElement("span");
    sep1.className = "hg-sep";
    barra.appendChild(sep1);

    const colores = COLORES.map((c) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "hg-color";
      b.style.background = c;
      b.title = "Color";
      b.addEventListener("click", () => elegirColor(c));
      barra.appendChild(b);
      return b;
    });

    const sep2 = document.createElement("span");
    sep2.className = "hg-sep";
    barra.appendChild(sep2);

    function boton(texto, accion, clase) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "hg-btn" + (clase ? " " + clase : "");
      b.textContent = texto;
      b.addEventListener("click", accion);
      barra.appendChild(b);
      return b;
    }
    const btnDeshacer = boton("↶ Deshacer", deshacer);
    const btnBorrar = boton("🗑 Borrar", borrarSeleccionado);
    const btnTodo = boton("Borrar todo", borrarTodo);
    const btnGuardar = boton("Guardar cambios", guardar, "hg-guardar");

    const texto = document.createElement("span");
    texto.className = "hg-estado";
    barra.appendChild(texto);

    contenedor.parentElement.insertBefore(barra, contenedor);

    contenedor.style.position = "relative";
    const canvas = document.createElement("canvas");
    canvas.style.cssText = "position:absolute;left:0;top:0;pointer-events:none;z-index:5;";
    contenedor.appendChild(canvas);

    ui = { contenedor, canvas, ctx: canvas.getContext("2d"), barra, botones, colores, btnDeshacer, btnBorrar, btnTodo, btnGuardar, texto };

    contenedor.addEventListener("pointerdown", alPresionar);
    contenedor.addEventListener("pointermove", alMover);
    contenedor.addEventListener("pointerup", alSoltar);

    info.chart.timeScale().subscribeVisibleLogicalRangeChange(() => requestAnimationFrame(dibujar));
    window.addEventListener("resize", () => requestAnimationFrame(dibujar));
    setInterval(revisarCambios, 120);

    document.addEventListener("keydown", (e) => {
      if (!paginaAbierta()) return;
      const enCampo = /^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement || {}).tagName || "");
      if (e.key === "Escape") {
        estado.enCurso = null;
        estado.arrastrando = false;
        elegirHerramienta("mover");
      } else if ((e.key === "Delete" || e.key === "Backspace") && !enCampo) {
        borrarSeleccionado();
      }
    });

    // Al cerrar con cambios sin guardar, pide confirmación (se ejecuta antes que el cierre de app.js).
    const cerrar = document.getElementById("btnCerrarDetalle");
    if (cerrar) {
      cerrar.addEventListener(
        "click",
        (e) => {
          if (estado.sinGuardar && !confirm("Tienes cambios sin guardar en el gráfico. ¿Salir sin guardar?")) {
            e.stopImmediatePropagation();
            e.preventDefault();
          }
        },
        true
      );
    }
    return true;
  }

  function mostrarEstado(texto, color) {
    if (!ui) return;
    ui.texto.textContent = texto || "";
    ui.texto.style.color = color || "#6B7280";
  }

  function refrescarInterfaz() {
    if (!ui) return;
    HERRAMIENTAS.forEach((h) => ui.botones[h.id].classList.toggle("hg-activo", h.id === estado.herramienta));
    ui.colores.forEach((b, i) => b.classList.toggle("hg-activo", COLORES[i] === estado.color));
    ui.btnDeshacer.disabled = estado.dibujos.length === 0;
    ui.btnTodo.disabled = estado.dibujos.length === 0;
    ui.btnBorrar.disabled = estado.seleccionado < 0;
    if (estado.errorTabla) return;
    if (estado.sinGuardar) mostrarEstado("● Cambios sin guardar", "#B45309");
  }

  function elegirHerramienta(id) {
    estado.herramienta = id;
    estado.enCurso = null;
    estado.arrastrando = false;
    const info = infoGrafico();
    const dibujando = id !== "mover";
    if (info) info.chart.applyOptions({ handleScroll: !dibujando, handleScale: !dibujando });
    if (ui) {
      ui.contenedor.style.cursor = dibujando ? "crosshair" : "";
      ui.contenedor.style.touchAction = dibujando ? "none" : "";
    }
    refrescarInterfaz();
    dibujar();
  }

  function elegirColor(color) {
    estado.color = color;
    if (estado.seleccionado >= 0) {
      estado.dibujos[estado.seleccionado].color = color;
      marcarCambios();
    }
    refrescarInterfaz();
    dibujar();
  }

  function marcarCambios() {
    estado.sinGuardar = true;
    refrescarInterfaz();
  }

  function deshacer() {
    if (estado.dibujos.length === 0) return;
    estado.dibujos.pop();
    estado.seleccionado = -1;
    marcarCambios();
    dibujar();
  }

  function borrarSeleccionado() {
    if (estado.seleccionado < 0) return;
    estado.dibujos.splice(estado.seleccionado, 1);
    estado.seleccionado = -1;
    marcarCambios();
    dibujar();
  }

  function borrarTodo() {
    if (estado.dibujos.length === 0) return;
    if (!confirm("¿Borrar todos los dibujos de este gráfico? (Se aplica al pulsar Guardar cambios)")) return;
    estado.dibujos = [];
    estado.seleccionado = -1;
    marcarCambios();
    dibujar();
  }

  // ------------------------------------------------------------------ guardar / cargar

  function esErrorDeTabla(error) {
    const t = `${error && error.code} ${error && error.message}`.toLowerCase();
    return t.includes("chart_drawings") || t.includes("42p01") || t.includes("pgrst205") || t.includes("does not exist");
  }

  async function cargar() {
    estado.errorTabla = false;
    const e = estado.entrada;
    const { data, error } = await supabaseClient
      .from(TABLA)
      .select("drawings")
      .eq("symbol", e.symbol)
      .eq("timeframe", e.timeframe)
      .eq("timestamp", e.timestamp)
      .maybeSingle();

    if (error) {
      estado.dibujos = [];
      if (esErrorDeTabla(error)) {
        estado.errorTabla = true;
        mostrarEstado("Falta crear la tabla chart_drawings en Supabase (corre el SQL paso_dibujos.sql).", "#B91C1C");
      } else {
        mostrarEstado("No se pudieron cargar los dibujos: " + error.message, "#B91C1C");
      }
      return;
    }
    estado.dibujos = data && Array.isArray(data.drawings) ? data.drawings : [];
    mostrarEstado(estado.dibujos.length ? `${estado.dibujos.length} dibujo(s) cargado(s)` : "", "#6B7280");
  }

  async function guardar() {
    if (!estado.entrada) return;
    const e = estado.entrada;
    mostrarEstado("Guardando…", "#6B7280");
    ui.btnGuardar.disabled = true;

    const { error } = await supabaseClient.from(TABLA).upsert(
      {
        symbol: e.symbol,
        timeframe: e.timeframe,
        timestamp: e.timestamp,
        drawings: estado.dibujos,
        updated_at: new Date().toISOString(),
      },
      { onConflict: "symbol,timeframe,timestamp" }
    );

    ui.btnGuardar.disabled = false;
    if (error) {
      if (esErrorDeTabla(error)) {
        estado.errorTabla = true;
        mostrarEstado("Falta crear la tabla chart_drawings en Supabase (corre el SQL paso_dibujos.sql).", "#B91C1C");
      } else {
        mostrarEstado("Error al guardar: " + error.message, "#B91C1C");
      }
      return;
    }
    estado.sinGuardar = false;
    mostrarEstado("✓ Guardado", "#047857");
  }

  async function abrirHerramientas(candleId) {
    const info = infoGrafico();
    if (typeof velaDetalleActual === "undefined" || !velaDetalleActual || !info) return;
    if (String(velaDetalleActual.id) !== String(candleId)) return; // el detalle no se abrió

    if (!ui && !crearInterfaz()) return;

    estado.entrada = velaDetalleActual;
    estado.dibujos = [];
    estado.enCurso = null;
    estado.arrastrando = false;
    estado.seleccionado = -1;
    estado.sinGuardar = false;
    elegirHerramienta("mover");
    mostrarEstado("", "#6B7280");
    dibujar();

    const abierta = estado.entrada;
    await cargar();
    if (estado.entrada !== abierta) return; // se abrió otro detalle mientras tanto
    refrescarInterfaz();
    dibujar();
  }

  // ------------------------------------------------------------------ interacción

  function posicion(e) {
    const r = ui.contenedor.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  function dentroDelGrafico(pos) {
    return pos.x >= 0 && pos.y >= 0 && pos.x <= anchoGrafico() && pos.y <= altoGrafico();
  }

  function distancia(a, b) {
    return Math.hypot(a.x - b.x, a.y - b.y);
  }

  function alPresionar(e) {
    if (!ui || (e.button !== undefined && e.button > 0)) return;
    const pos = posicion(e);
    if (!dentroDelGrafico(pos)) return;

    if (estado.herramienta === "mover") {
      estado.inicio = pos;
      return;
    }

    const punto = dePixel(pos);
    if (!punto) return;

    if (estado.herramienta === "horizontal") {
      agregar({ tipo: "horizontal", color: estado.color, a: { x: 0, y: punto.y }, b: { x: 0, y: punto.y } });
      return;
    }

    if (!estado.enCurso) {
      estado.enCurso = { tipo: estado.herramienta, color: estado.color, a: punto, b: punto, pixelA: pos };
      estado.arrastrando = true;
    } else {
      estado.enCurso.b = punto;
      terminarTrazo();
    }
    dibujar();
  }

  function alMover(e) {
    if (!ui || !estado.enCurso) return;
    const pos = posicion(e);
    const punto = dePixel(pos);
    if (!punto) return;
    estado.enCurso.b = punto;
    dibujar();
  }

  function alSoltar(e) {
    if (!ui) return;
    const pos = posicion(e);

    if (estado.herramienta === "mover") {
      if (estado.inicio && distancia(estado.inicio, pos) < MIN_ARRASTRE && dentroDelGrafico(pos)) {
        seleccionarEn(pos);
      }
      estado.inicio = null;
      return;
    }

    if (estado.arrastrando && estado.enCurso) {
      estado.arrastrando = false;
      if (distancia(estado.enCurso.pixelA, pos) >= MIN_ARRASTRE) {
        const punto = dePixel(pos);
        if (punto) estado.enCurso.b = punto;
        terminarTrazo();
        dibujar();
      }
    }
  }

  function terminarTrazo() {
    const t = estado.enCurso;
    estado.enCurso = null;
    estado.arrastrando = false;
    if (t.a.x === t.b.x && t.a.y === t.b.y) return; // un toque doble sin mover no dibuja nada
    agregar({ tipo: t.tipo, color: t.color, a: t.a, b: t.b });
  }

  function agregar(dibujo) {
    dibujo.id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
    estado.dibujos.push(dibujo);
    estado.seleccionado = -1; // sin selección: así elegir un color afecta al siguiente dibujo
    marcarCambios();
    elegirHerramienta("mover"); // vuelve solo a "Mover"
  }

  // ------------------------------------------------------------------ selección

  function distanciaASegmento(p, a, b) {
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const largo2 = dx * dx + dy * dy;
    if (largo2 === 0) return distancia(p, a);
    let t = ((p.x - a.x) * dx + (p.y - a.y) * dy) / largo2;
    t = Math.max(0, Math.min(1, t));
    return distancia(p, { x: a.x + t * dx, y: a.y + t * dy });
  }

  function tocaDibujo(d, pos) {
    if (d.tipo === "horizontal") {
      const a = aPixel({ x: 0, y: d.a.y });
      return !!a && Math.abs(pos.y - a.y) <= RADIO_CLIC;
    }
    const a = aPixel(d.a);
    const b = aPixel(d.b);
    if (!a || !b) return false;
    if (d.tipo === "rect") {
      const dentroX = pos.x >= Math.min(a.x, b.x) - RADIO_CLIC && pos.x <= Math.max(a.x, b.x) + RADIO_CLIC;
      const dentroY = pos.y >= Math.min(a.y, b.y) - RADIO_CLIC && pos.y <= Math.max(a.y, b.y) + RADIO_CLIC;
      return dentroX && dentroY;
    }
    return distanciaASegmento(pos, a, b) <= RADIO_CLIC;
  }

  function seleccionarEn(pos) {
    let encontrado = -1;
    for (let i = estado.dibujos.length - 1; i >= 0; i--) {
      if (tocaDibujo(estado.dibujos[i], pos)) {
        encontrado = i;
        break;
      }
    }
    estado.seleccionado = encontrado;
    refrescarInterfaz();
    dibujar();
  }

  // ------------------------------------------------------------------ dibujo

  function etiqueta(ctx, texto, x, y, fondo) {
    ctx.font = "600 11px Inter, -apple-system, sans-serif";
    const ancho = ctx.measureText(texto).width + 12;
    const alto = 18;
    const izq = x - ancho / 2;
    const arriba = y - alto / 2;
    ctx.fillStyle = fondo;
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(izq, arriba, ancho, alto, 4);
    else ctx.rect(izq, arriba, ancho, alto);
    ctx.fill();
    ctx.fillStyle = "#FFFFFF";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(texto, x, y + 0.5);
  }

  function textoVelas(n) {
    return `${n} ${n === 1 ? "vela" : "velas"}`;
  }

  function pintar(d, seleccionado, previa) {
    const ctx = ui.ctx;
    const grosor = seleccionado ? 3 : 2;
    ctx.lineWidth = grosor;
    ctx.setLineDash(previa ? [6, 4] : []);

    if (d.tipo === "horizontal") {
      const p = aPixel({ x: 0, y: d.a.y });
      if (!p) return;
      const ancho = anchoGrafico();
      ctx.strokeStyle = d.color;
      ctx.beginPath();
      ctx.moveTo(0, p.y);
      ctx.lineTo(ancho, p.y);
      ctx.stroke();
      etiqueta(ctx, d.a.y.toFixed(5), ancho - 42, p.y, d.color);
      return;
    }

    const a = aPixel(d.a);
    const b = aPixel(d.b);
    if (!a || !b) return;
    const pips = (d.b.y - d.a.y) / tamanoPip();
    const velas = Math.abs(Math.round(d.b.x - d.a.x));

    if (d.tipo === "rect") {
      const x = Math.min(a.x, b.x);
      const y = Math.min(a.y, b.y);
      const w = Math.abs(b.x - a.x);
      const h = Math.abs(b.y - a.y);
      ctx.fillStyle = d.color + "26";
      ctx.fillRect(x, y, w, h);
      ctx.strokeStyle = d.color;
      ctx.setLineDash(previa ? [6, 4] : []);
      ctx.strokeRect(x, y, w, h);
      etiqueta(ctx, `${Math.abs(pips).toFixed(1)} pips · ${textoVelas(velas)}`, x + w / 2, y - 12 < 8 ? y + 12 : y - 12, d.color);
      return;
    }

    if (d.tipo === "regla") {
      const color = pips >= 0 ? COLOR_SUBE : COLOR_BAJA;
      ctx.strokeStyle = color;
      ctx.setLineDash([6, 4]);
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();
      ctx.setLineDash([]);
      [a, b].forEach((p) => {
        ctx.fillStyle = "#FFFFFF";
        ctx.beginPath();
        ctx.arc(p.x, p.y, 4, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      });
      const signo = pips >= 0 ? "+" : "";
      etiqueta(ctx, `${signo}${pips.toFixed(1)} pips · ${textoVelas(velas)}`, (a.x + b.x) / 2, (a.y + b.y) / 2 - 14, color);
      return;
    }

    // línea recta
    ctx.strokeStyle = d.color;
    ctx.beginPath();
    ctx.moveTo(a.x, a.y);
    ctx.lineTo(b.x, b.y);
    ctx.stroke();
    if (seleccionado) {
      [a, b].forEach((p) => {
        ctx.fillStyle = "#FFFFFF";
        ctx.beginPath();
        ctx.arc(p.x, p.y, 4, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      });
    }
  }

  function dibujar() {
    if (!ui || !infoGrafico()) return;
    const { canvas, ctx, contenedor } = ui;
    const ancho = contenedor.clientWidth;
    const alto = contenedor.clientHeight;
    const dpr = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(ancho * dpr) || canvas.height !== Math.round(alto * dpr)) {
      canvas.width = Math.round(ancho * dpr);
      canvas.height = Math.round(alto * dpr);
      canvas.style.width = ancho + "px";
      canvas.style.height = alto + "px";
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, ancho, alto);

    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, anchoGrafico(), altoGrafico());
    ctx.clip();
    estado.dibujos.forEach((d, i) => pintar(d, i === estado.seleccionado, false));
    if (estado.enCurso) pintar(estado.enCurso, false, true);
    ctx.restore();
  }

  // Redibuja si cambió la escala (por ejemplo al arrastrar el eje de precios).
  function revisarCambios() {
    if (!ui || !paginaAbierta() || !estado.entrada) return;
    const info = infoGrafico();
    if (!info) return;
    const ref = Number(estado.entrada.close) || 0.7;
    const f = [
      ui.contenedor.clientWidth,
      ui.contenedor.clientHeight,
      info.serie.priceToCoordinate(ref),
      info.serie.priceToCoordinate(ref + 0.001),
      info.chart.timeScale().logicalToCoordinate(0),
      info.chart.timeScale().logicalToCoordinate(1),
    ].join("|");
    if (f !== firma) {
      firma = f;
      dibujar();
    }
  }
})();