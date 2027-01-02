"""
Estrategia 8: Martillo (compra) y Hombre colgado (venta).
Libro de velas japonesas, cap. 4 "Reversal Patterns".
MODO PRUEBA: solo LEE la tabla candles. No escribe nada.

    python estrategia_martillo.py            (AUDUSD M15)
    python estrategia_martillo.py EURUSD M15

Compra: al cierre del martillo.
Venta: al cierre de la vela que CONFIRMA el hombre colgado.
TP 10 pips y SL 10 pips desde el cierre de la vela de senal.
"""
import os
import sys
from datetime import datetime, timedelta

PIP = 0.0001
TP_PIPS = 10
SL_PIPS = 10

# Forma (libro)
MIN_MECHA_VS_CUERPO = 2.0      # mecha inferior >= 2 veces el cuerpo
# El libro dice "corta" o "pequeno" sin cifras; estas son mias
MAX_MECHA_SUPERIOR = 0.15      # fraccion del rango
MIN_MECHA_INFERIOR = 0.60      # fraccion del rango (cuerpo en la parte alta)
MIN_RANGO_PIPS = 4             # ignora velas diminutas
# Martillo: basta una caida corta
VELAS_CAIDA = 6
MIN_CAIDA_PIPS = 8
# Hombre colgado: subida extendida y en maximos
VELAS_SUBIDA = 20
MIN_SUBIDA_PIPS = 15
# Tendencia mayor (EMA200 subiendo o bajando)
VELAS_PENDIENTE = 20


def ema(valores, periodo):
    k = 2 / (periodo + 1)
    salida = [valores[0]]
    for v in valores[1:]:
        salida.append(v * k + salida[-1] * (1 - k))
    return salida


def forma_paraguas(v):
    rango = v["high"] - v["low"]
    if rango / PIP < MIN_RANGO_PIPS - 1e-6:
        return False
    cuerpo = abs(v["close"] - v["open"])
    inferior = min(v["open"], v["close"]) - v["low"]
    superior = v["high"] - max(v["open"], v["close"])
    return (inferior >= MIN_MECHA_VS_CUERPO * cuerpo - 1e-9
            and inferior >= MIN_MECHA_INFERIOR * rango - 1e-9
            and superior <= MAX_MECHA_SUPERIOR * rango + 1e-9)


def es_martillo(velas, i):
    v = velas[i]
    antes = velas[i - VELAS_CAIDA:i]
    caida = (antes[0]["close"] - antes[-1]["close"]) / PIP
    return (forma_paraguas(v)
            and caida >= MIN_CAIDA_PIPS - 1e-6
            and v["low"] <= min(x["low"] for x in antes))


def es_colgado(velas, i):
    v = velas[i]
    antes = velas[i - VELAS_SUBIDA:i]
    subida = (v["high"] - min(x["low"] for x in antes)) / PIP
    return (forma_paraguas(v)
            and subida >= MIN_SUBIDA_PIPS - 1e-6
            and v["high"] >= max(x["high"] for x in antes))


def evaluar(velas, r, direccion):
    entrada = velas[r]["close"]
    signo = 1 if direccion == "buy" else -1
    tp = entrada + signo * TP_PIPS * PIP
    sl = entrada - signo * SL_PIPS * PIP
    for v in velas[r + 1:]:
        if (v["low"] <= sl + 1e-9) if signo == 1 else (v["high"] >= sl - 1e-9):
            return "fallido"             # si toca ambos, cuenta como fallido
        if (v["high"] >= tp - 1e-9) if signo == 1 else (v["low"] <= tp + 1e-9):
            return "exitoso"
    return "pendiente"


def detectar(velas, filtro_tendencia=True):
    mayor = ema([v["close"] for v in velas], 200)
    inicio = VELAS_SUBIDA + 1
    if filtro_tendencia:
        inicio = max(inicio, 200 + VELAS_PENDIENTE)
    senales = []
    for r in range(inicio, len(velas)):
        tramo = velas[r - VELAS_SUBIDA - 1:r + 1]
        if any(b["time"] - a["time"] > timedelta(days=3) for a, b in zip(tramo, tramo[1:])):
            continue
        pendiente = mayor[r] - mayor[r - VELAS_PENDIENTE] if filtro_tendencia else 0
        senal = None
        if es_martillo(velas, r) and (not filtro_tendencia or pendiente > 0):
            senal = ("buy", r)
        else:
            colgado = velas[r - 1]
            confirma = velas[r]["close"] < min(colgado["open"], colgado["close"])
            if confirma and es_colgado(velas, r - 1) and (not filtro_tendencia or pendiente < 0):
                senal = ("sell", r - 1)
        if senal:
            direccion, patron = senal
            senales.append({"direccion": direccion, "patron": patron, "entrada": r,
                            "resultado": evaluar(velas, r, direccion)})
    return senales


def leer_velas(symbol, timeframe):
    import requests
    from dotenv import load_dotenv
    load_dotenv()
    url = os.environ["SUPABASE_URL"].rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SERVICE_KEY") \
        or os.environ["SUPABASE_KEY"]
    velas = []
    while True:
        res = requests.get(
            f"{url}/rest/v1/candles",
            params={"select": "id,timestamp,open,high,low,close",
                    "symbol": f"eq.{symbol}", "timeframe": f"eq.{timeframe}",
                    "order": "timestamp.asc", "limit": 1000, "offset": len(velas)},
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            timeout=30)
        res.raise_for_status()
        lote = res.json()
        if not lote:
            return velas
        for f in lote:
            for c in ("open", "high", "low", "close"):
                f[c] = float(f[c])
            f["time"] = datetime.fromisoformat(f["timestamp"].replace("Z", "+00:00"))
        velas += lote


def resumen(senales, dias):
    ganadas = sum(x["resultado"] == "exitoso" for x in senales)
    cerradas = ganadas + sum(x["resultado"] == "fallido" for x in senales)
    exito = f"{100 * ganadas / cerradas:.1f}%" if cerradas else "-"
    return (f"{len(senales):4d} senales | {len(senales) / dias:4.1f} por dia | "
            f"exito {exito} | neto {10 * (2 * ganadas - cerradas):+d} pips")


if __name__ == "__main__":
    symbol = sys.argv[1] if len(sys.argv) > 1 else "AUDUSD"
    timeframe = sys.argv[2] if len(sys.argv) > 2 else "M15"
    velas = leer_velas(symbol, timeframe)
    dias = len({v["time"].date() for v in velas}) or 1
    for x in detectar(velas)[-30:]:
        hora = velas[x["entrada"]]["timestamp"][:16].replace("T", " ")
        print(hora, x["direccion"].upper(), x["resultado"])
    print(f"\nVelas: {len(velas)} (arriba, las ultimas 30 senales con filtro)")
    for nombre, filtro in (("CON tendencia", True), ("SIN tendencia", False)):
        todas = detectar(velas, filtro)
        print(f"\n{nombre}:  {resumen(todas, dias)}")
        for direccion, patron in (("buy", "Martillo"), ("sell", "Hombre colgado")):
            grupo = [x for x in todas if x["direccion"] == direccion]
            print(f"  {patron:15s} {resumen(grupo, dias)}")