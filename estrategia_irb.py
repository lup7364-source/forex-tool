"""
Estrategia 7: Inside Range Break (IRB) - "Forex Price Action Scalping", cap. 12.
MODO PRUEBA: solo LEE la tabla candles. No escribe nada.

    python estrategia_irb.py            (AUDUSD M15)
    python estrategia_irb.py EURUSD M15

Caja pequena DENTRO de un rango, pegada a una barrera, que rompe alejandose
de ella. La vela marcada es la que rompe la caja. TP y SL desde su cierre.
"""
import os
import sys
from datetime import datetime, timedelta

PIP = 0.0001
TP_PIPS = 10
SL_PIPS = 10

# El libro no da numeros. Ajustalos al probar.
# Rango grande
MIN_VELAS_RANGO = 20
MAX_VELAS_RANGO = 60
MIN_ALTO_RANGO = 15
MAX_ALTO_RANGO = 30
TOL_RANGO_PIPS = 2
MAX_ROTURAS_FALSAS = 3
# Caja interior
MIN_VELAS_CAJA = 5
MAX_VELAS_CAJA = 15
MAX_ALTO_CAJA = 8
TOL_LINEA_PIPS = 1
MIN_TOQUES_LINEA = 3
MAX_ASOMOS_LINEA = 1       # se ignora una ruptura "tease"
MAX_DIST_BARRERA_PIPS = 8  # la caja esta pegada al suelo / techo del rango
MIN_ESPACIO_PIPS = 8       # sitio libre desde la linea hasta la otra barrera
MAX_DIST_GATILLO_PIPS = 3
MAX_DIST_EMA_PIPS = 5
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
    """Nivel mas extremo con 2 toques separados. signo=1 techo, -1 suelo."""
    tol = TOL_RANGO_PIPS * PIP + 1e-9
    v = [x * signo for x in valores]
    for nivel in sorted(set(v), reverse=True):
        if sum(x > nivel + tol for x in v) > MAX_ROTURAS_FALSAS:
            return None
        idx = [i for i, x in enumerate(v) if abs(x - nivel) <= tol]
        if any(b - a > 2 for a, b in zip(idx, idx[1:])):
            return nivel * signo
    return None


def linea_senal(caja):
    """Maximo repetido de la caja (puede asomar alguna vela suelta)."""
    tol = TOL_LINEA_PIPS * PIP + 1e-9
    for nivel in sorted({v["high"] for v in caja}, reverse=True):
        if sum(v["high"] > nivel + tol for v in caja) > MAX_ASOMOS_LINEA:
            return None
        if sum(abs(v["high"] - nivel) <= tol for v in caja) >= MIN_TOQUES_LINEA:
            return nivel
    return None


def es_compra_irb(velas, media, r):
    """Caja apoyada en el suelo del rango y rota hacia arriba."""
    ruptura, gatillo = velas[r], velas[r - 1]
    if (gatillo["high"] - gatillo["low"]) / PIP > MAX_GATILLO_PIPS + 1e-6:
        return None

    caja_ok = None
    for n in range(MAX_VELAS_CAJA, MIN_VELAS_CAJA - 1, -1):
        caja = velas[r - n:r]
        linea = linea_senal(caja)
        if linea is None or ruptura["high"] < linea + MIN_RUPTURA_PIPS * PIP - 1e-9:
            continue
        piso = min(v["low"] for v in caja)
        if (linea - piso) / PIP > MAX_ALTO_CAJA + 1e-6:
            continue
        if (linea - gatillo["close"]) / PIP > MAX_DIST_GATILLO_PIPS + 1e-6:
            continue
        if abs(linea - media[r - 1]) / PIP > MAX_DIST_EMA_PIPS + 1e-6:
            continue
        caja_ok = (n, linea, piso)
        break
    if caja_ok is None:
        return None
    n, linea, piso = caja_ok

    for m in range(MAX_VELAS_RANGO, MIN_VELAS_RANGO - 1, -1):
        rango = velas[r - m:r]
        techo = barrera([v["high"] for v in rango], 1)
        suelo = barrera([v["low"] for v in rango], -1)
        if techo is None or suelo is None:
            continue
        if not MIN_ALTO_RANGO - 1e-6 <= (techo - suelo) / PIP <= MAX_ALTO_RANGO + 1e-6:
            continue
        cerca = -TOL_RANGO_PIPS - 1e-6 <= (piso - suelo) / PIP <= MAX_DIST_BARRERA_PIPS + 1e-6
        mitad_baja = linea <= (techo + suelo) / 2 + 1e-9
        if not (cerca and mitad_baja):
            continue
        if (techo - linea) / PIP < MIN_ESPACIO_PIPS - 1e-6:
            continue
        return {"inicio_rango": r - m, "inicio_caja": r - n, "linea": linea,
                "techo": techo, "suelo": suelo, "entrada": r}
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
        halladas = [(d, c) for d, c in (("buy", es_compra_irb(velas, media, r)),
                                        ("sell", es_compra_irb(inversas, media_inv, r))) if c]
        if len(halladas) != 1:
            continue
        direccion, datos = halladas[0]
        if direccion == "sell":   # devolver niveles reales
            datos["linea"] = -datos["linea"]
            datos["techo"], datos["suelo"] = -datos["suelo"], -datos["techo"]
        resultado, cierre = evaluar(velas, r, direccion)
        senales.append({"direccion": direccion, "resultado": resultado, **datos})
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
              f"| caja desde {hora(x['inicio_caja'])} | rango {x['suelo']:.5f}-{x['techo']:.5f}")
    cerradas = conteo["exitoso"] + conteo["fallido"]
    print(f"\nVelas: {len(velas)} | Senales IRB: {len(senales)} | {conteo}")
    if cerradas:
        print(f"Exito: {100 * conteo['exitoso'] / cerradas:.1f}%")