"""
Estrategia: Nube oscura (dark-cloud cover), cap. 4. SOLO VENTAS.
TP 10 pips y SL 10 pips desde el cierre de la 2a vela (vela de senal).
MODO PRUEBA: solo LEE la tabla candles.
Necesita estrategia_martillo.py en la misma carpeta.

    python estrategia_nube_oscura.py            (AUDUSD M15)
    python estrategia_nube_oscura.py EURUSD M15
"""
import sys
from datetime import timedelta

from estrategia_martillo import PIP, ema, evaluar, leer_velas, resumen

TP_PIPS = 10
SL_PIPS = 10

# Del libro
MIN_PENETRACION = 0.50     # la 2a vela cierra bajo la mitad del 1er cuerpo
PENETRACION_FUERTE = 0.70  # "cuanto mas penetra, mejor" (la cifra es mia)
# El libro no da estas cifras
VELAS_PREVIAS = 6
MIN_SUBIDA_PIPS = 8
MIN_CUERPO1_PIPS = 5       # "vela blanca fuerte"
MIN_CUERPO1_RANGO = 0.60
TOL_APERTURA_PIPS = 0.5    # forex: casi no hay huecos
VELAS_PENDIENTE = 20       # tendencia principal: pendiente de la EMA200


def es_nube(velas, i, penetracion_minima):
    a, b = velas[i - 1], velas[i]
    cuerpo1 = a["close"] - a["open"]
    if cuerpo1 / PIP < MIN_CUERPO1_PIPS - 1e-6:
        return False
    if cuerpo1 < MIN_CUERPO1_RANGO * (a["high"] - a["low"]) - 1e-9:
        return False

    # Abre al menos en el cierre anterior (variante que admite el autor)
    if b["open"] < a["close"] - TOL_APERTURA_PIPS * PIP - 1e-9:
        return False
    # Cierra dentro del cuerpo anterior; si lo cubre entero es un envolvente
    if b["close"] <= a["open"] + 1e-9:
        return False
    if (a["close"] - b["close"]) / cuerpo1 <= penetracion_minima + 1e-9:
        return False

    # Subida previa y el patron marca el maximo
    antes = velas[i - VELAS_PREVIAS - 1:i - 1]
    if (a["close"] - antes[0]["close"]) / PIP < MIN_SUBIDA_PIPS - 1e-6:
        return False
    return max(a["high"], b["high"]) >= max(v["high"] for v in antes)


def detectar(velas, filtro_tendencia=True, penetracion_minima=MIN_PENETRACION):
    mayor = ema([v["close"] for v in velas], 200)
    inicio = VELAS_PREVIAS + 2
    if filtro_tendencia:
        inicio = max(inicio, 200 + VELAS_PENDIENTE)
    senales = []
    for r in range(inicio, len(velas)):
        tramo = velas[r - VELAS_PREVIAS - 1:r + 1]
        if any(b["time"] - a["time"] > timedelta(days=3) for a, b in zip(tramo, tramo[1:])):
            continue
        if filtro_tendencia and mayor[r] >= mayor[r - VELAS_PENDIENTE]:
            continue
        if es_nube(velas, r, penetracion_minima):
            senales.append({"direccion": "sell", "patron": r - 1, "entrada": r,
                            "resultado": evaluar(velas, r, "sell")})
    return senales


if __name__ == "__main__":
    symbol = sys.argv[1] if len(sys.argv) > 1 else "AUDUSD"
    timeframe = sys.argv[2] if len(sys.argv) > 2 else "M15"
    velas = leer_velas(symbol, timeframe)
    dias = len({v["time"].date() for v in velas}) or 1
    for x in detectar(velas, False)[-20:]:
        hora = velas[x["entrada"]]["timestamp"][:16].replace("T", " ")
        print(hora, "SELL", x["resultado"])
    print("(arriba: ultimas 20 senales sin filtro de tendencia principal)\n")
    for tendencia in (True, False):
        for nombre, minimo in (("mas del 50%", MIN_PENETRACION),
                               ("mas del 70%", PENETRACION_FUERTE)):
            etiqueta = ("CON" if tendencia else "SIN") + " tendencia, " + nombre
            print(f"{etiqueta:30s} {resumen(detectar(velas, tendencia, minimo), dias)}")