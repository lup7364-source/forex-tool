"""
Estrategia 5: Block Break (BB) - "Forex Price Action Scalping", cap. 10.
MODO PRUEBA: solo LEE la tabla candles. No escribe nada.

    python estrategia_bb.py            (AUDUSD M15)
    python estrategia_bb.py EURUSD M15

La vela marcada es la que ROMPE la caja. TP y SL desde su cierre.
"""
import os
import sys
from datetime import datetime, timedelta

PIP = 0.0001
TP_PIPS = 10
SL_PIPS = 10

# El libro no da numeros. Ajustalos al probar.
MIN_VELAS_CAJA = 5
MAX_VELAS_CAJA = 20
MAX_ALTO_PIPS = 10       # caja estrecha, cabe en el stop
TOL_TOQUE_PIPS = 1       # maximos "iguales"
MIN_TOQUES_LINEA = 3     # toques en la linea de senal
MIN_TOQUES_OTRO = 2      # toques en el otro lado
MIN_RUPTURA_PIPS = 1     # la ruptura supera la linea al menos 1 pip
MAX_DIST_GATILLO_PIPS = 3  # tension: la ultima vela cierra pegada a la linea
MAX_GATILLO_PIPS = 7
VELAS_CONTEXTO = 20      # para ver si hay suelos mas altos / techos mas bajos
EXIGIR_CIERRE_FUERA = False  # True = descarta rupturas que cierran dentro
UNA_A_LA_VEZ = True


def espejo(v):
    """Invierte precios para evaluar ventas con la misma logica de compras."""
    return {"open": -v["open"], "high": -v["low"],
            "low": -v["high"], "close": -v["close"]}


def es_compra_bb(velas, r):
    """Devuelve datos de la caja si la vela r la rompe hacia arriba."""
    tol = TOL_TOQUE_PIPS * PIP + 1e-9
    ruptura, gatillo = velas[r], velas[r - 1]
    if (gatillo["high"] - gatillo["low"]) / PIP > MAX_GATILLO_PIPS + 1e-6:
        return None

    for n in range(MAX_VELAS_CAJA, MIN_VELAS_CAJA - 1, -1):   # la caja mas larga
        caja = velas[r - n:r]
        altos = sorted(v["high"] for v in caja)
        suelo = min(v["low"] for v in caja)
        if (altos[-1] - suelo) / PIP > MAX_ALTO_PIPS + 1e-6:
            continue
        # Linea de senal: se tolera UN maximo que sobresalga 1 pip
        linea = altos[-2] if altos[-1] - altos[-2] <= tol else altos[-1]
        if ruptura["high"] < linea + MIN_RUPTURA_PIPS * PIP - 1e-9 or ruptura["low"] < suelo:
            continue
        if sum(abs(v["high"] - linea) <= tol for v in caja) < MIN_TOQUES_LINEA:
            continue
        if sum(v["low"] - suelo <= tol for v in caja) < MIN_TOQUES_OTRO:
            continue
        if (linea - gatillo["close"]) / PIP > MAX_DIST_GATILLO_PIPS + 1e-6:
            continue
        # Presion a favor: el suelo de la caja es mas alto que el anterior
        if suelo <= min(v["low"] for v in velas[r - n - VELAS_CONTEXTO:r - n]):
            continue
        if EXIGIR_CIERRE_FUERA and ruptura["close"] <= linea:
            return None
        return {"inicio_caja": r - n, "fin_caja": r - 1, "linea": linea,
                "otro_lado": suelo, "entrada": r}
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
    inicio = MAX_VELAS_CAJA + VELAS_CONTEXTO
    senales, libre_desde = [], 0
    for r in range(inicio, len(velas)):
        tramo = velas[r - inicio:r + 1]
        if any(b["time"] - a["time"] > timedelta(days=3) for a, b in zip(tramo, tramo[1:])):
            continue
        if UNA_A_LA_VEZ and r < libre_desde:
            continue
        halladas = [(d, c) for d, c in (("buy", es_compra_bb(velas, r)),
                                        ("sell", es_compra_bb(inversas, r))) if c]
        if len(halladas) != 1:       # nada, o rompe ambos lados
            continue
        direccion, caja = halladas[0]
        if direccion == "sell":
            caja["linea"], caja["otro_lado"] = -caja["linea"], -caja["otro_lado"]
        resultado, cierre = evaluar(velas, r, direccion)
        senales.append({"direccion": direccion, "resultado": resultado, **caja})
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
              f"| caja desde {hora(x['inicio_caja'])} | linea {x['linea']:.5f}")
    cerradas = conteo["exitoso"] + conteo["fallido"]
    print(f"\nVelas: {len(velas)} | Senales BB: {len(senales)} | {conteo}")
    if cerradas:
        print(f"Exito: {100 * conteo['exitoso'] / cerradas:.1f}%")