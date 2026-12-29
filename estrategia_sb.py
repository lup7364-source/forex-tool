"""
Estrategia 4: Second Break (SB) - "Forex Price Action Scalping", cap. 9.
MODO PRUEBA: solo LEE la tabla candles. No escribe nada.

    python estrategia_sb.py            (AUDUSD M15)
    python estrategia_sb.py EURUSD M15

La vela marcada es la que hace la SEGUNDA ruptura. TP y SL desde su cierre.
"""
import os
import sys
from datetime import datetime, timedelta

PIP = 0.0001
TP_PIPS = 10
SL_PIPS = 10

# El libro no da numeros para casi ninguno. Ajustalos al probar.
MAX_VELAS_TENDENCIA = 20
MIN_TENDENCIA_PIPS = 15     # la tendencia no necesita ser muy marcada
MAX_VELAS_RETROCESO = 20    # desde el extremo hasta la 2a ruptura
MAX_RETROCESO = 0.70
MIN_VELAS_EN_CONTRA = 0.50  # retroceso ordenado
TOL_W_PIPS = 3              # el 2o suelo prueba el 1o (patron W / M)
MAX_DIF_ENTRADAS_PIPS = 5   # la 2a entrada no puede quedar lejos de la 1a
TOL_EMA_PIPS = 3
MAX_GATILLO_PIPS = 7        # para que quepa el stop de 10 pips
UNA_A_LA_VEZ = True         # el libro ignora senales con una operacion abierta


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


def es_compra_sb(velas, media, r):
    """Devuelve los indices de las velas clave, o None."""
    alto = lambda i: velas[i]["high"]
    s2 = r - 1                                   # 2a vela gatillo
    if alto(r) <= alto(s2):
        return None
    if (alto(s2) - velas[s2]["low"]) / PIP > MAX_GATILLO_PIPS + 1e-6:
        return None

    # Extremo de la tendencia
    p = max(range(r, r - MAX_VELAS_RETROCESO - 1, -1), key=alto)
    if p >= s2:
        return None
    # Intentos de ruptura: maximo que supera al anterior (seguidos = uno solo)
    rupturas = [i for i in range(p + 2, r + 1)
                if alto(i) > alto(i - 1) and not (i - 1 > p + 1 and alto(i - 1) > alto(i - 2))]
    if len(rupturas) != 2 or rupturas[1] != r:
        return None
    r1 = rupturas[0]
    s1 = r1 - 1
    if s1 - p < 2:                               # retroceso de al menos 2 velas
        return None

    # Tendencia previa
    o = min(range(p, p - MAX_VELAS_TENDENCIA - 1, -1), key=lambda i: velas[i]["low"])
    tendencia = alto(p) - velas[o]["low"]
    if tendencia / PIP < MIN_TENDENCIA_PIPS or media[p] <= media[o]:
        return None

    # Forma y profundidad del retroceso
    primera = velas[p + 1:r1]
    if sum(v["close"] < v["open"] for v in primera) / len(primera) < MIN_VELAS_EN_CONTRA:
        return None
    suelo1 = min(v["low"] for v in velas[p + 1:r1 + 1])
    suelo2 = min(v["low"] for v in velas[r1 + 1:r])
    suelo = min(suelo1, suelo2)
    if (alto(p) - suelo) / tendencia > MAX_RETROCESO:
        return None

    # Patron W, entradas cercanas y zona de la EMA20
    if abs(suelo2 - suelo1) / PIP > TOL_W_PIPS + 1e-6:
        return None
    if (alto(s2) - alto(s1)) / PIP > MAX_DIF_ENTRADAS_PIPS + 1e-6:
        return None
    if suelo > media[s2] + TOL_EMA_PIPS * PIP:
        return None
    return {"gatillo1": s1, "ruptura1": r1, "gatillo2": s2, "entrada": r}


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
    inicio = MAX_VELAS_RETROCESO + MAX_VELAS_TENDENCIA + 1
    senales, libre_desde = [], 0
    for r in range(inicio, len(velas)):
        tramo = velas[r - inicio:r + 1]
        if any(b["time"] - a["time"] > timedelta(days=3) for a, b in zip(tramo, tramo[1:])):
            continue
        if UNA_A_LA_VEZ and r < libre_desde:
            continue
        for direccion, datos, m in (("buy", velas, media), ("sell", inversas, media_inv)):
            claves = es_compra_sb(datos, m, r)
            if claves:
                resultado, cierre = evaluar(velas, r, direccion)
                senales.append({"direccion": direccion, "resultado": resultado, **claves})
                libre_desde = cierre + 1
                break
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
              "| 1a ruptura:", hora(x["ruptura1"]))
    cerradas = conteo["exitoso"] + conteo["fallido"]
    print(f"\nVelas: {len(velas)} | Senales SB: {len(senales)} | {conteo}")
    if cerradas:
        print(f"Exito: {100 * conteo['exitoso'] / cerradas:.1f}%")