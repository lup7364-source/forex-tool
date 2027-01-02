"""
Estrategia: Patron penetrante (piercing pattern), cap. 4. SOLO COMPRAS.
TP 10 pips y SL 10 pips desde el cierre de la vela de senal.
MODO PRUEBA: solo LEE la tabla candles.
Necesita estrategia_martillo.py y estrategia_nube_oscura.py en la misma carpeta.

    python estrategia_penetrante.py            (AUDUSD M15)
    python estrategia_penetrante.py EURUSD M15
"""
import sys
from datetime import timedelta

from estrategia_martillo import PIP, ema, evaluar, leer_velas, resumen
from estrategia_nube_oscura import VELAS_PENDIENTE, VELAS_PREVIAS, es_nube

TP_PIPS = 10
SL_PIPS = 10

MIN_PENETRACION = 0.50       # libro: MAS de la mitad del cuerpo bajista
PENETRACION_FUERTE = 0.70    # la cifra es mia
MIN_PENETRACION_CONF = 0.25  # penetracion poco profunda: exige confirmacion


def espejo(v):
    """El penetrante es la nube oscura con los precios invertidos."""
    return {"open": -v["open"], "high": -v["low"],
            "low": -v["high"], "close": -v["close"]}


def detectar(velas, filtro_tendencia=True, penetracion_minima=MIN_PENETRACION,
             con_confirmadas=False):
    inv = [espejo(v) for v in velas]
    mayor = ema([v["close"] for v in velas], 200)
    inicio = VELAS_PREVIAS + 3
    if filtro_tendencia:
        inicio = max(inicio, 200 + VELAS_PENDIENTE)
    senales = []
    for r in range(inicio, len(velas)):
        tramo = velas[r - VELAS_PREVIAS - 2:r + 1]
        if any(b["time"] - a["time"] > timedelta(days=3) for a, b in zip(tramo, tramo[1:])):
            continue
        if filtro_tendencia and mayor[r] <= mayor[r - VELAS_PENDIENTE]:
            continue

        patron = None
        if es_nube(inv, r, penetracion_minima):
            patron = r - 1
        elif (con_confirmadas
              and velas[r]["close"] > velas[r - 1]["close"]
              and es_nube(inv, r - 1, MIN_PENETRACION_CONF)
              and not es_nube(inv, r - 1, MIN_PENETRACION)):
            patron = r - 2
        if patron is not None:
            senales.append({"direccion": "buy", "patron": patron, "entrada": r,
                            "resultado": evaluar(velas, r, "buy")})
    return senales


if __name__ == "__main__":
    symbol = sys.argv[1] if len(sys.argv) > 1 else "AUDUSD"
    timeframe = sys.argv[2] if len(sys.argv) > 2 else "M15"
    velas = leer_velas(symbol, timeframe)
    dias = len({v["time"].date() for v in velas}) or 1
    for x in detectar(velas, False)[-20:]:
        hora = velas[x["entrada"]]["timestamp"][:16].replace("T", " ")
        print(hora, "BUY", x["resultado"])
    print("(arriba: ultimas 20 senales sin filtro de tendencia principal)\n")
    for tendencia in (True, False):
        for nombre, minimo, conf in (("mas del 50%", MIN_PENETRACION, False),
                                     ("mas del 70%", PENETRACION_FUERTE, False),
                                     ("50% + confirmadas", MIN_PENETRACION, True)):
            etiqueta = ("CON" if tendencia else "SIN") + " tendencia, " + nombre
            print(f"{etiqueta:34s} {resumen(detectar(velas, tendencia, minimo, conf), dias)}")