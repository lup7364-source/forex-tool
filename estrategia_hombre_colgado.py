"""
Estrategia: Hombre colgado (solo ventas), cap. 4 "Reversal Patterns".
Usa las reglas de estrategia_martillo.py (debe estar en la misma carpeta).
MODO PRUEBA: solo LEE la tabla candles.

    python estrategia_hombre_colgado.py            (AUDUSD M15)
    python estrategia_hombre_colgado.py EURUSD M15
"""
import sys

import estrategia_martillo as base

TP_PIPS = base.TP_PIPS   # 10
SL_PIPS = base.SL_PIPS   # 10
leer_velas = base.leer_velas


def detectar(velas, filtro_tendencia=True):
    return [x for x in base.detectar(velas, filtro_tendencia) if x["direccion"] == "sell"]


if __name__ == "__main__":
    symbol = sys.argv[1] if len(sys.argv) > 1 else "AUDUSD"
    timeframe = sys.argv[2] if len(sys.argv) > 2 else "M15"
    velas = leer_velas(symbol, timeframe)
    dias = len({v["time"].date() for v in velas}) or 1
    hora = lambda i: velas[i]["timestamp"][:16].replace("T", " ")
    for nombre, filtro in (("CON tendencia", True), ("SIN tendencia", False)):
        senales = detectar(velas, filtro)
        print(f"\n{nombre}: {base.resumen(senales, dias)}")
        for x in senales[-15:]:
            print(f"  colgado {hora(x['patron'])} | venta {hora(x['entrada'])} | {x['resultado']}")