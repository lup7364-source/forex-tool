"""
Estrategia 3: First Break (FB) - "Forex Price Action Scalping", cap. 8.
MODO PRUEBA: solo LEE la tabla candles. No escribe nada.

    python estrategia_fb.py            (AUDUSD M15)
    python estrategia_fb.py EURUSD M15

La vela marcada es la que ROMPE la vela gatillo. TP y SL se miden desde su cierre.
"""
import os
import sys
from datetime import datetime, timedelta

PIP = 0.0001
TP_PIPS = 10
SL_PIPS = 10

# Umbrales: el libro no da numeros para todos. Ajustalos al probar.
MAX_VELAS_IMPULSO = 12     # impulso rapido
MIN_IMPULSO_PIPS = 20      # impulso fuerte
MIN_VELAS_A_FAVOR = 0.70   # proporcion de velas del color del impulso
MIN_EXPANSION = 1.3        # velas del impulso vs. las 20 anteriores
VELAS_LATERAL = 20         # consolidacion previa
MIN_VELAS_RETROCESO = 3
MAX_VELAS_RETROCESO = 15
MIN_VELAS_EN_CONTRA = 0.60
MIN_RETROCESO = 0.40       # libro: 40% a 60%
MAX_RETROCESO = 0.70       # 70% o mas es peligroso
TOL_EMA_PIPS = 3           # la EMA20 es "zona", no barrera
MAX_GATILLO_PIPS = 7       # regla del libro


def ema(valores, periodo=20):
    k = 2 / (periodo + 1)
    salida = [valores[0]]
    for v in valores[1:]:
        salida.append(v * k + salida[-1] * (1 - k))
    return salida


def espejo(v):
    """Invierte precios para evaluar ventas con la misma logica de compras."""
    return {"open": -v["open"], "high": -v["low"],
            "low": -v["high"], "close": -v["close"]}


def es_compra_fb(velas, media, r):
    s = r - 1                                   # vela gatillo
    gatillo, ruptura = velas[s], velas[r]
    if ruptura["high"] <= gatillo["high"]:
        return False
    if (gatillo["high"] - gatillo["low"]) / PIP > MAX_GATILLO_PIPS + 1e-6:
        return False

    # Extremo del impulso y retroceso
    p = max(range(s - MAX_VELAS_RETROCESO, s + 1), key=lambda i: velas[i]["high"])
    retro = velas[p + 1:s + 1]
    if len(retro) < MIN_VELAS_RETROCESO:
        return False
    # Primera ruptura: ninguna vela del retroceso supero a la anterior
    if any(b["high"] > a["high"] for a, b in zip(retro, retro[1:])):
        return False

    # Impulso
    o = min(range(p, p - MAX_VELAS_IMPULSO - 1, -1), key=lambda i: velas[i]["low"])
    tramo = velas[o:p + 1]
    impulso = velas[p]["high"] - velas[o]["low"]
    if impulso / PIP < MIN_IMPULSO_PIPS:
        return False
    if sum(v["close"] > v["open"] for v in tramo) / len(tramo) < MIN_VELAS_A_FAVOR:
        return False

    previas = velas[o - VELAS_LATERAL:o]
    rango_previo = sum(v["high"] - v["low"] for v in previas) / len(previas)
    rango_tramo = sum(v["high"] - v["low"] for v in tramo) / len(tramo)
    if rango_tramo < MIN_EXPANSION * rango_previo:
        return False
    # Sale de una zona lateral (menos alta que el impulso)
    if max(v["high"] for v in previas) - min(v["low"] for v in previas) > impulso:
        return False

    # Primer retroceso: no hubo otro grande dentro del impulso
    maximo = tramo[0]["high"]
    for v in tramo[1:]:
        if maximo - v["low"] >= MIN_RETROCESO * impulso and v["high"] < maximo:
            return False
        maximo = max(maximo, v["high"])

    # Forma y profundidad del retroceso
    if sum(v["close"] < v["open"] for v in retro) / len(retro) < MIN_VELAS_EN_CONTRA:
        return False
    minimo = min(v["low"] for v in retro)
    profundidad = (velas[p]["high"] - minimo) / impulso
    if not MIN_RETROCESO <= profundidad <= MAX_RETROCESO:
        return False
    return minimo <= media[s] + TOL_EMA_PIPS * PIP


def detectar(velas):
    """velas: lista ordenada de dicts con timestamp, open, high, low, close."""
    inversas = [espejo(v) for v in velas]
    media = ema([v["close"] for v in velas])
    media_inv = [-m for m in media]
    inicio = MAX_VELAS_RETROCESO + MAX_VELAS_IMPULSO + VELAS_LATERAL + 2
    senales = []
    for r in range(inicio, len(velas)):
        # descarta ventanas con huecos raros (mas largos que un fin de semana)
        tramo = velas[r - inicio:r + 1]
        if any(b["time"] - a["time"] > timedelta(days=3) for a, b in zip(tramo, tramo[1:])):
            continue
        if es_compra_fb(velas, media, r):
            senales.append((r, "buy"))
        if es_compra_fb(inversas, media_inv, r):
            senales.append((r, "sell"))
    return senales


def evaluar(velas, r, direccion):
    entrada = velas[r]["close"]
    signo = 1 if direccion == "buy" else -1
    tp = entrada + signo * TP_PIPS * PIP
    sl = entrada - signo * SL_PIPS * PIP
    for v in velas[r + 1:]:
        toca_sl = v["low"] <= sl if signo == 1 else v["high"] >= sl
        toca_tp = v["high"] >= tp if signo == 1 else v["low"] <= tp
        if toca_sl:                 # si toca ambos, cuenta como fallido
            return "fallido"
        if toca_tp:
            return "exitoso"
    return "pendiente"


def leer_velas(symbol, timeframe):
    import requests
    from dotenv import load_dotenv
    load_dotenv()
    url = os.environ["SUPABASE_URL"].rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SERVICE_KEY") \
        or os.environ["SUPABASE_KEY"]
    velas, desde = [], 0
    while True:
        res = requests.get(
            f"{url}/rest/v1/candles",
            params={"select": "id,timestamp,open,high,low,close",
                    "symbol": f"eq.{symbol}", "timeframe": f"eq.{timeframe}",
                    "order": "timestamp.asc", "limit": 1000, "offset": desde},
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
        desde += len(lote)


if __name__ == "__main__":
    symbol = sys.argv[1] if len(sys.argv) > 1 else "AUDUSD"
    timeframe = sys.argv[2] if len(sys.argv) > 2 else "M15"
    velas = leer_velas(symbol, timeframe)
    senales = detectar(velas)
    conteo = {"exitoso": 0, "fallido": 0, "pendiente": 0}
    for r, direccion in senales:
        resultado = evaluar(velas, r, direccion)
        conteo[resultado] += 1
        print(velas[r]["timestamp"][:16].replace("T", " "), direccion.upper(), resultado)
    cerradas = conteo["exitoso"] + conteo["fallido"]
    print(f"\nVelas: {len(velas)} | Senales FB: {len(senales)} | {conteo}")
    if cerradas:
        print(f"Exito: {100 * conteo['exitoso'] / cerradas:.1f}%")