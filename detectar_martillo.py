"""
Estrategia Martillo / Hombre colgado: guarda sus señales en points y avisa por Telegram.
La lógica está en estrategia_martillo.py.

    python detectar_martillo.py               últimas velas (lo hace el workflow)
    python detectar_martillo.py --historial   todo el historial, sin avisos
"""
import argparse
import sys
from datetime import timedelta

from dotenv import load_dotenv

import estrategia_martillo as mt
import supabase_rest as db
from detectar_puntos_similares import ahora_en_broker, enviar_telegram, parsear_timestamp

SYMBOL = "AUDUSD"
TIMEFRAME = "M15"
CODIGO = "MT"

VENTANA_VELAS = 1000  # amplia por la regla "una operación a la vez"
REVISAR_ULTIMAS = 8
EDAD_MAXIMA_AVISO_MIN = 90
MUESTRA_PEQUENA = 30


def traer_velas(limite=None):
    base = {"select": "id,timestamp,open,high,low,close",
            "symbol": f"eq.{SYMBOL}", "timeframe": f"eq.{TIMEFRAME}"}
    if limite is None:
        velas = db.seleccionar_todo("candles", {**base, "order": "timestamp.asc"})
    else:
        filas = db.seleccionar("candles", {**base, "order": "timestamp.desc", "limit": limite})
        velas = list(reversed(filas))
    for v in velas:
        for c in ("open", "high", "low", "close"):
            v[c] = float(v[c])
        v["time"] = parsear_timestamp(v["timestamp"])
    return velas


def niveles(vela, direccion):
    signo = 1 if direccion == "buy" else -1
    tp = vela["close"] + signo * mt.TP_PIPS * mt.PIP
    sl = vela["close"] - signo * mt.SL_PIPS * mt.PIP
    return round(tp, 5), round(sl, 5)


def punto(vela, direccion, detalle):
    tp, sl = niveles(vela, direccion)
    return {
        "candle_id": vela["id"],
        "tipo": "auto",
        "direccion": direccion,
        "nota": f"AUTO · Estrategia Martillo (TP {mt.TP_PIPS} / SL {mt.SL_PIPS})",
        "estrategia": CODIGO,
        "tp": tp,
        "sl": sl,
        "tp_pips": float(mt.TP_PIPS),
        "detalle": detalle,
    }


def senales_mt(velas):
    """Lista de (índice de entrada, dirección, posición del patrón respecto a la entrada)."""
    return [(s["entrada"], s["direccion"], {"patron": s["patron"] - s["entrada"]})
            for s in mt.detectar(velas)
            if s["direccion"] == "buy"]  # las ventas son de la estrategia Hombre colgado


def puntos_existentes():
    filas = db.seleccionar_todo(
        "points",
        {"select": "id,candle_id,direccion", "estrategia": f"eq.{CODIGO}", "order": "id.asc"},
    )
    return {(p["candle_id"], p["direccion"]) for p in filas}


def texto_exito():
    try:
        filas = db.seleccionar_todo(
            "points",
            {"select": "id,resultado", "estrategia": f"eq.{CODIGO}",
             "resultado": "in.(exitoso,fallido)"},
        )
    except Exception as error:  # el aviso nunca se bloquea por esto
        print(f"No se pudo calcular el porcentaje de éxito: {error}")
        return "Éxito Martillo: no disponible"
    if not filas:
        return "Éxito Martillo: sin datos todavía"
    ok = sum(1 for f in filas if f["resultado"] == "exitoso")
    texto = f"Éxito Martillo: {100 * ok / len(filas):.1f}% ({ok} de {len(filas)} evaluadas)"
    return texto + (" · muestra pequeña" if len(filas) < MUESTRA_PEQUENA else "")


def texto_aviso(vela, direccion):
    tp, sl = niveles(vela, direccion)
    emoji, tipo = ("🟢", "COMPRA") if direccion == "buy" else ("🔴", "VENTA")
    return (
        f"{emoji} Estrategia Martillo detectada ({tipo})\n"
        f"{SYMBOL} {TIMEFRAME} — {vela['time']:%Y-%m-%d %H:%M}\n"
        f"Entry: {vela['close']:.5f}\nTP: {tp:.5f}\nSL: {sl:.5f}\n"
        f"ETP: {mt.TP_PIPS:.1f} pips\nESL: {mt.SL_PIPS:.1f} pips\n"
        f"{texto_exito()}"
    )


def historial():
    velas = traer_velas()
    existentes = puntos_existentes()
    senales = senales_mt(velas)
    nuevas = [punto(velas[r], d, det) for r, d, det in senales if (velas[r]["id"], d) not in existentes]
    db.insertar("points", nuevas)
    print(f"Velas: {len(velas)} | señales Martillo: {len(senales)} | nuevas guardadas: {len(nuevas)}")


def normal():
    velas = traer_velas(VENTANA_VELAS)
    primera = len(velas) - REVISAR_ULTIMAS
    senales = [s for s in senales_mt(velas) if s[0] >= primera]
    if not senales:
        print("Sin señales Martillo nuevas.")
        return True
    existentes = puntos_existentes()
    ahora = ahora_en_broker()
    todo_bien = True
    for r, d, det in senales:
        vela = velas[r]
        if (vela["id"], d) in existentes:
            continue
        try:
            db.insertar("points", [punto(vela, d, det)])
            existentes.add((vela["id"], d))
            print(f"Punto Martillo guardado: {d} en {vela['timestamp']}")
        except Exception as error:
            print(f"ERROR guardando {vela['timestamp']}: {error}")
            todo_bien = False
            continue
        if ahora - vela["time"] <= timedelta(minutes=EDAD_MAXIMA_AVISO_MIN):
            enviar_telegram(texto_aviso(vela, d))
    return todo_bien


if __name__ == "__main__":
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--historial", action="store_true")
    if parser.parse_args().historial:
        historial()
    elif not normal():
        sys.exit(1)