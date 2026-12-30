"""
Estrategia 6: Range Break (RB) - "Forex Price Action Scalping", cap. 11.
MODO PRUEBA: solo LEE la tabla candles. No escribe nada.

    python estrategia_rb.py            (AUDUSD M15)
    python estrategia_rb.py EURUSD M15

La vela marcada es la que ROMPE el rango. TP y SL desde su cierre.
"""
import os
import sys
from datetime import datetime, timedelta

PIP = 0.0001
TP_PIPS = 10
SL_PIPS = 10

# El libro no da numeros. Ajustalos al probar.
MIN_VELAS_RANGO = 20
MAX_VELAS_RANGO = 60
MIN_ALTO_PIPS = 10       # menos que esto es una caja (BB)
MAX_ALTO_PIPS = 25
TOL_TOQUE_PIPS = 2
MIN_TOQUES = 2           # toques SEPARADOS en cada barrera
MAX_ROTURAS_FALSAS = 3   # velas que asoman fuera pero cierran dentro
VELAS_PRESION = 4        # acumulacion pegada a la barrera antes de romper
MAX_DIST_PRESION_PIPS = 6
MAX_DIST_EMA_PIPS = 8    # la EMA20 empuja contra la barrera
MIN_RUPTURA_PIPS = 1
MAX_GATILLO_PIPS = 7
UNA_A_LA_VEZ = True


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


def barrera(valores, signo):
    """Nivel mas extremo con toques separados y pocas roturas falsas.
    signo=1 para el techo, -1 para el suelo."""
    tol = TOL_TOQUE_PIPS * PIP + 1e-9
    v = [x * signo for x in valores]
    for nivel in sorted(set(v), reverse=True):
        if sum(x > nivel + tol for x in v) > MAX_ROTURAS_FALSAS:
            return None
        idx = [i for i, x in enumerate(v) if abs(x - nivel) <= tol]
        grupos = 1 + sum(b - a > 2 for a, b in zip(idx, idx[1:]))
        if grupos >= MIN_TOQUES:
            return nivel * signo
    return None


def es_compra_rb(velas, media, r):
    """Devuelve datos del rango si la vela r rompe su techo."""
    ruptura, gatillo = velas[r], velas[r - 1]
    if (gatillo["high"] - gatillo["low"]) / PIP > MAX_GATILLO_PIPS + 1e-6:
        return None
    presion = velas[r - VELAS_PRESION:r]
    tol = TOL_TOQUE_PIPS * PIP + 1e-9

    for n in range(MAX_VELAS_RANGO, MIN_VELAS_RANGO - 1, -1):   # el mas largo
        rango = velas[r - n:r]
        techo = barrera([v["high"] for v in rango], 1)
        suelo = barrera([v["low"] for v in rango], -1)
        if techo is None or suelo is None:
            continue
        if not MIN_ALTO_PIPS - 1e-6 <= (techo - suelo) / PIP <= MAX_ALTO_PIPS + 1e-6:
            continue
        if ruptura["high"] < techo + MIN_RUPTURA_PIPS * PIP - 1e-9:
            continue
        if any(not suelo - tol <= v["close"] <= techo + tol for v in rango):
            continue
        # Acumulacion: ultimas velas pegadas al techo, sin haberlo roto
        if any((techo - v["close"]) / PIP > MAX_DIST_PRESION_PIPS + 1e-6
               or v["high"] > techo + tol for v in presion):
            continue
        if (techo - media[r - 1]) / PIP > MAX_DIST_EMA_PIPS + 1e-6:
            continue
        return {"inicio_rango": r - n, "techo": techo, "suelo": suelo, "entrada": r}
    return None


def evaluar(velas, r, direccion):
    """Resultado y vela donde se cierra la operacion."""
    entrada = velas[r]["close"]
    signo = 1 if direccion == "buy" else -1
    tp = entrada + signo * TP_PIPS * PIP
    sl = entrada - signo * SL_PIPS * PIP
    for i in range(r + 1, len(velas)):
        v = velas[i]
        if (v["low"] <= sl) if signo == 1 else (v["high"] >= sl):
            return "fallido", i          # si toca ambos, cuenta como fallido
        if (v["high"] >= tp) if signo == 1 else (v["low"] <= tp):
            return "exitoso", i
    return "pendiente", len(velas)


def detectar(velas):
    inversas = [espejo(v) for v in velas]
    media = ema([v["close"] for v in velas])
    media_inv = [-m for m in media]
    inicio = MAX_VELAS_RANGO
    senales, libre_desde = [], 0
    for r in range(inicio, len(velas)):
        tramo = velas[r - inicio:r + 1]
        if any(b["time"] - a["time"] > timedelta(days=3) for a, b in zip(tramo, tramo[1:])):
            continue
        if UNA_A_LA_VEZ and r < libre_desde:
            continue
        halladas = [(d, c) for d, c in (("buy", es_compra_rb(velas, media, r)),
                                        ("sell", es_compra_rb(inversas, media_inv, r))) if c]
        if len(halladas) != 1:
            continue
        direccion, rango = halladas[0]
        if direccion == "sell":   # devolver niveles reales
            rango["techo"], rango["suelo"] = -rango["suelo"], -rango["techo"]
        resultado, cierre = evaluar(velas, r, direccion)
        senales.append({"direccion": direccion, "resultado": resultado, **rango})
        libre_desde = cierre + 1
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


if __name__ == "__main__":
    symbol = sys.argv[1] if len(sys.argv) > 1 else "AUDUSD"
    timeframe = sys.argv[2] if len(sys.argv) > 2 else "M15"
    velas = leer_velas(symbol, timeframe)
    senales = detectar(velas)
    conteo = {"exitoso": 0, "fallido": 0, "pendiente": 0}
    hora = lambda i: velas[i]["timestamp"][:16].replace("T", " ")
    for x in senales:
        conteo[x["resultado"]] += 1
        print(hora(x["entrada"]), x["direccion"].upper(), x["resultado"],
              f"| rango desde {hora(x['inicio_rango'])} | {x['suelo']:.5f}-{x['techo']:.5f}")
    cerradas = conteo["exitoso"] + conteo["fallido"]
    print(f"\nVelas: {len(velas)} | Senales RB: {len(senales)} | {conteo}")
    if cerradas:
        print(f"Exito: {100 * conteo['exitoso'] / cerradas:.1f}%")