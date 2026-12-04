"""
Estrategia DD (Double Doji Break) sobre las velas guardadas en Supabase.

La lógica de la estrategia está en estrategia_dd.py (TP y SL de 10 pips desde el
Entry). Este script la conecta con la base de datos y con Telegram.

Dos modos:

  python detectar_dd.py
      Uso normal (lo hace el workflow cada 15 min): revisa las últimas velas,
      guarda en points las señales nuevas y avisa por Telegram
      ("Estrategia DD detectada" + su porcentaje de éxito), solo si la vela es
      reciente.

  python detectar_dd.py --historial
      Recorre TODAS las velas guardadas y guarda en points las señales del
      historial (sin avisos de Telegram). Se puede repetir sin problema:
      no duplica señales que ya existan.

Cada punto se guarda con estrategia "DD", su TP y su SL. Después,
evaluar_resultados.py lo marca como exitoso o fallido.
Los puntos de otras estrategias no se tocan.

Requiere:
    pip install requests python-dotenv

Variables de entorno (además de las de Supabase):
    TELEGRAM_BOT_TOKEN=...
    TELEGRAM_CHAT_ID=...
"""

import argparse
import sys
from datetime import timedelta

from dotenv import load_dotenv

import estrategia_dd as dd
import supabase_rest as db
from detectar_puntos_similares import ahora_en_broker, enviar_telegram, parsear_timestamp

SYMBOL = "AUDUSD"
TIMEFRAME = "M15"

CODIGO = dd.NOMBRE_ESTRATEGIA  # "DD": se guarda en points.estrategia
NOMBRE = "Estrategia DD"

VENTANA_VELAS = 160            # velas que se traen en el modo normal
REVISAR_ULTIMAS = 8            # se buscan señales en las últimas 8 velas (2 horas)
EDAD_MAXIMA_AVISO_MIN = 90     # solo se avisa por Telegram si la vela tiene menos de esto
MUESTRA_PEQUENA = 30           # con menos evaluadas que esto, el aviso lo indica

COLUMNAS_VELA = "id,timestamp,open,high,low,close,variables"


def traer_filas(limite=None):
    """Velas guardadas en orden cronológico. Con `limite`, solo las últimas N."""
    base = {"select": COLUMNAS_VELA, "symbol": f"eq.{SYMBOL}", "timeframe": f"eq.{TIMEFRAME}"}
    if limite is None:
        return db.seleccionar_todo("candles", {**base, "order": "timestamp.asc"})
    filas = db.seleccionar("candles", {**base, "order": "timestamp.desc", "limit": limite})
    return list(reversed(filas))


def puntos_existentes():
    """(candle_id, dirección) de los puntos DD ya guardados, para no duplicar."""
    filas = db.seleccionar_todo(
        "points",
        {"select": "id,candle_id,direccion", "estrategia": f"eq.{CODIGO}", "order": "id.asc"},
    )
    return {(p["candle_id"], p["direccion"]) for p in filas}


def texto_exito():
    """Porcentaje de éxito de DD según los puntos DD ya resueltos (exitoso/fallido)."""
    try:
        filas = db.seleccionar_todo(
            "points",
            {"select": "id,resultado", "estrategia": f"eq.{CODIGO}", "resultado": "in.(exitoso,fallido)"},
        )
    except Exception as error:  # el aviso es lo prioritario: nunca debe bloquearse por esto
        print(f"Aviso: no se pudo calcular el porcentaje de éxito: {error}")
        return f"Éxito {CODIGO}: no disponible"

    evaluadas = len(filas)
    if evaluadas == 0:
        return f"Éxito {CODIGO}: sin datos todavía (0 evaluadas)"

    exitosas = sum(1 for f in filas if f["resultado"] == "exitoso")
    texto = f"Éxito {CODIGO}: {100 * exitosas / evaluadas:.1f}% ({exitosas} de {evaluadas} evaluadas)"
    if evaluadas < MUESTRA_PEQUENA:
        texto += " · muestra pequeña"
    return texto


def texto_aviso(senal, fecha_hora, exito):
    emoji = "🟢" if senal.lado == "buy" else "🔴"
    tipo = "COMPRA" if senal.lado == "buy" else "VENTA"
    return (
        f"{emoji} {NOMBRE} detectada ({tipo})\n"
        f"{SYMBOL} {TIMEFRAME} — {fecha_hora}\n"
        f"Entry: {senal.entry:.5f}\n"
        f"TP: {senal.tp:.5f}\n"
        f"SL: {senal.sl:.5f}\n"
        f"ETP: {senal.tp_pips:.1f} pips\n"
        f"ESL: {senal.sl_pips:.1f} pips\n"
        f"Dojis: {senal.n_dojis} · Retroceso: {senal.retroceso:.0%}\n"
        f"{exito}"
    )


def modo_historial():
    """Recorre TODAS las velas guardadas y guarda las señales DD que aún no existan."""
    print("Trayendo todas las velas guardadas...")
    filas = traer_filas()
    print(f"{len(filas)} velas cargadas.")
    if len(filas) <= dd.CFG["min_historial"]:
        print("Hay muy pocas velas para buscar señales.")
        return

    velas = dd.velas_desde_filas(filas)
    senales = dd.buscar_senales(velas)
    print(f"{len(senales)} señal(es) {CODIGO} encontradas en todo el historial.")

    existentes = puntos_existentes()
    nuevas = []
    for s in senales:
        clave = (filas[s.indice]["id"], s.lado)
        if clave in existentes:
            continue
        nuevas.append(s.a_point(filas[s.indice]["id"]))
        existentes.add(clave)

    db.insertar("points", nuevas)
    print(f"{len(nuevas)} punto(s) nuevo(s) guardado(s) en points (sin avisos de Telegram).")

    # Resumen de lectura rápida (el resultado oficial lo guarda evaluar_resultados.py)
    resultados = {"exitoso": 0, "fallido": 0, "pendiente": 0}
    for s in senales:
        resultados[dd.evaluar(velas, s)] += 1
    cerradas = resultados["exitoso"] + resultados["fallido"]
    print(f"Resumen del historial: {resultados}")
    if cerradas:
        tp, sl = dd.CFG["tp_pips"], dd.CFG["sl_pips"]
        print(f"% de éxito: {resultados['exitoso'] / cerradas:.1%}")
        print(f"% mínimo para no perder (TP {tp} / SL {sl}, sin costos): {sl / (tp + sl):.1%}")

    # Diagnóstico: en qué regla se descartan las velas (para ver qué filtro elimina más señales)
    print(dd.texto_embudo(velas))


def modo_normal():
    """Revisa las últimas velas, guarda las señales nuevas y avisa por Telegram."""
    filas = traer_filas(VENTANA_VELAS)
    if len(filas) <= dd.CFG["min_historial"]:
        print("Hay muy pocas velas para buscar señales.")
        return True

    velas = dd.velas_desde_filas(filas)
    primera_revisada = len(velas) - REVISAR_ULTIMAS
    senales = [s for s in dd.buscar_senales(velas) if s.indice >= primera_revisada]
    if not senales:
        print(f"Sin señales {CODIGO} nuevas en las últimas {REVISAR_ULTIMAS} velas.")
        return True

    existentes = puntos_existentes()
    ahora = ahora_en_broker()
    todo_bien = True

    for s in senales:
        fila = filas[s.indice]
        clave = (fila["id"], s.lado)
        if clave in existentes:
            continue  # ya guardada (y avisada) en una corrida anterior

        try:
            db.insertar("points", [s.a_point(fila["id"])])
            existentes.add(clave)
            print(f"Punto guardado: {NOMBRE} {s.lado} en {fila['timestamp']}")
        except Exception as error:
            print(f"ERROR guardando el punto de {fila['timestamp']}: {error}")
            todo_bien = False
            continue

        ts = parsear_timestamp(fila["timestamp"])
        if ahora - ts <= timedelta(minutes=EDAD_MAXIMA_AVISO_MIN):
            if enviar_telegram(texto_aviso(s, ts.strftime("%Y-%m-%d %H:%M"), texto_exito())):
                print(f"Aviso enviado: {NOMBRE} {s.lado} en {fila['timestamp']}")
        else:
            print(f"{NOMBRE} {s.lado} en {fila['timestamp']} es una vela vieja: se guarda sin aviso.")

    return todo_bien


def main():
    load_dotenv()

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--historial",
        action="store_true",
        help="Guarda en points las señales DD de TODAS las velas guardadas (sin avisos de Telegram).",
    )
    args = parser.parse_args()

    if args.historial:
        modo_historial()
        return

    if not modo_normal():
        sys.exit(1)  # que el workflow quede en rojo y te enteres


if __name__ == "__main__":
    main()