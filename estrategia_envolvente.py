"""
Estrategia: Patron envolvente (engulfing), cap. 4 "Reversal Patterns".
Compra: envolvente alcista tras una caida. Venta: bajista tras una subida.
TP 10 pips y SL 10 pips desde el cierre de la 2a vela (vela de senal).
MODO PRUEBA: solo LEE la tabla candles.
Necesita estrategia_martillo.py en la misma carpeta.

    python estrategia_envolvente.py            (AUDUSD M15)
    python estrategia_envolvente.py EURUSD M15
"""
import sys
from datetime import timedelta

from estrategia_martillo import PIP, ema, evaluar, leer_velas, resumen

TP_PIPS = 10
SL_PIPS = 10

# El libro no da cifras. Ajustalas al probar.
VELAS_PREVIAS = 6          # "aunque la tendencia sea de corto plazo"
MIN_MOVIMIENTO_PIPS = 8
MIN_CUERPO2_PIPS = 3
MAX_CUERPO_DOJI = 0.10     # fraccion del rango: la 1a vela es un doji
MIN_CUERPO2_TRAS_DOJI = 6  # el doji solo vale con una envolvente muy grande
TOL_APERTURA_PIPS = 0.5    # en forex casi no hay huecos entre velas
# Factores que, segun el libro, refuerzan la senal
FUERTE_RATIO_CUERPOS = 2.0     # 2o cuerpo mucho mayor que el 1o
FUERTE_MOVIMIENTO_PIPS = 15    # movimiento previo extendido
VELAS_PENDIENTE = 20           # tendencia principal: pendiente de la EMA200


def es_envolvente(velas, i, signo, solo_fuertes):
    """signo=1 alcista (compra), -1 bajista (venta)."""
    a, b = velas[i - 1], velas[i]
    cuerpo1 = (a["close"] - a["open"]) * signo     # debe ser negativo
    cuerpo2 = (b["close"] - b["open"]) * signo     # debe ser positivo
    if cuerpo2 / PIP < MIN_CUERPO2_PIPS - 1e-6:
        return False

    doji = abs(cuerpo1) <= MAX_CUERPO_DOJI * (a["high"] - a["low"]) + 1e-9
    if doji:
        if cuerpo2 / PIP < MIN_CUERPO2_TRAS_DOJI - 1e-6:
            return False
    elif cuerpo1 >= 0:
        return False

    # El cuerpo 2 envuelve al cuerpo 1 (las mechas no importan)
    arriba1 = max(a["open"] * signo, a["close"] * signo)
    abajo1 = min(a["open"] * signo, a["close"] * signo)
    if b["close"] * signo <= arriba1 + 1e-9:
        return False
    if b["open"] * signo > abajo1 + TOL_APERTURA_PIPS * PIP + 1e-9:
        return False

    # Tendencia previa (hasta la 1a vela del patron)
    antes = velas[i - VELAS_PREVIAS - 1:i]
    movimiento = (antes[0]["close"] - antes[-1]["close"]) * signo / PIP
    if movimiento < MIN_MOVIMIENTO_PIPS - 1e-6:
        return False
    if signo == 1:   # el patron marca el minimo del movimiento
        if min(a["low"], b["low"]) > min(v["low"] for v in antes):
            return False
    elif max(a["high"], b["high"]) < max(v["high"] for v in antes):
        return False

    if solo_fuertes:
        if cuerpo2 < FUERTE_RATIO_CUERPOS * abs(cuerpo1) - 1e-9:
            return False
        if movimiento < FUERTE_MOVIMIENTO_PIPS - 1e-6:
            return False
    return True


def detectar(velas, filtro_tendencia=True, solo_fuertes=False):
    mayor = ema([v["close"] for v in velas], 200)
    inicio = VELAS_PREVIAS + 2
    if filtro_tendencia:
        inicio = max(inicio, 200 + VELAS_PENDIENTE)
    senales = []
    for r in range(inicio, len(velas)):
        tramo = velas[r - VELAS_PREVIAS - 1:r + 1]
        if any(b["time"] - a["time"] > timedelta(days=3) for a, b in zip(tramo, tramo[1:])):
            continue
        for direccion, signo in (("buy", 1), ("sell", -1)):
            if filtro_tendencia and (mayor[r] - mayor[r - VELAS_PENDIENTE]) * signo <= 0:
                continue
            if es_envolvente(velas, r, signo, solo_fuertes):
                senales.append({"direccion": direccion, "patron": r - 1, "entrada": r,
                                "resultado": evaluar(velas, r, direccion)})
    return senales


if __name__ == "__main__":
    symbol = sys.argv[1] if len(sys.argv) > 1 else "AUDUSD"
    timeframe = sys.argv[2] if len(sys.argv) > 2 else "M15"
    velas = leer_velas(symbol, timeframe)
    dias = len({v["time"].date() for v in velas}) or 1
    for x in detectar(velas)[-20:]:
        hora = velas[x["entrada"]]["timestamp"][:16].replace("T", " ")
        print(hora, x["direccion"].upper(), x["resultado"])
    print("(arriba: ultimas 20 senales con tendencia principal)\n")
    for tendencia in (True, False):
        for fuertes in (False, True):
            nombre = (("CON" if tendencia else "SIN") + " tendencia, "
                      + ("solo fuertes" if fuertes else "todas"))
            print(f"{nombre:30s} {resumen(detectar(velas, tendencia, fuertes), dias)}")