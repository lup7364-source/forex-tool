"""
Busca, para cada estrategia, parámetros que den MÁS señales y MEJOR % de éxito
con TP 10 / SL 10. Solo LEE las velas: no escribe nada ni modifica tus archivos.

    python optimizar.py                 (todas)
    python optimizar.py BB RB           (solo algunas)
    python optimizar.py --spread 1.5    (costo por operación en pips; por defecto 1.0)

Se ajusta con el 70% más antiguo de las velas y se comprueba con el 30% más
reciente, que no se usa para elegir. Solo vale lo que mejora en ambos.
"""
import argparse
import importlib

from dotenv import load_dotenv

import supabase_rest as db
from detectar_puntos_similares import detectar_punto, parsear_timestamp

PIP, TP, SL, MIN_MUESTRA = 0.0001, 10, 10, 30

# Parámetros a probar en cada estrategia (el valor actual siempre se incluye)
REJILLA = {
    "PJ1": {"toque": ["mecha"], "rsi_compra_max": [55, 45], "usar_rsi": [False]},
    "DD": {"doji_max_pips": [4.0, 5.0], "doji_body_ratio": [0.5],
           "ema_zone_pips": [5.0, 8.0], "ema_slope_min_pips": [1.0, 5.0],
           "swing_min_pips": [6.0, 12.0], "retrace_min": [0.2, 0.4], "retrace_max": [0.7, 0.9],
           "evitar_numero_redondo": [False], "max_spread_extremos_pips": [3.0, 4.0]},
    "FB": {"MAX_GATILLO_PIPS": [10, 14], "MIN_IMPULSO_PIPS": [12, 16], "MIN_VELAS_A_FAVOR": [0.6],
           "MIN_EXPANSION": [1.0], "MIN_RETROCESO": [0.25, 0.33], "MAX_RETROCESO": [0.6, 0.8],
           "TOL_EMA_PIPS": [6]},
    "SB": {"MAX_GATILLO_PIPS": [10, 14], "MIN_TENDENCIA_PIPS": [10, 25], "TOL_W_PIPS": [5],
           "MAX_DIF_ENTRADAS_PIPS": [8], "TOL_EMA_PIPS": [6], "MAX_RETROCESO": [0.85],
           "UNA_A_LA_VEZ": [False]},
    "BB": {"MAX_GATILLO_PIPS": [10, 14], "MAX_ALTO_PIPS": [14, 18], "MIN_TOQUES_LINEA": [2],
           "TOL_TOQUE_PIPS": [2], "MAX_DIST_GATILLO_PIPS": [5], "MIN_VELAS_CAJA": [4],
           "EXIGIR_CIERRE_FUERA": [True], "UNA_A_LA_VEZ": [False]},
    "RB": {"MAX_GATILLO_PIPS": [10, 14], "MIN_VELAS_RANGO": [14], "MAX_ALTO_PIPS": [35],
           "TOL_TOQUE_PIPS": [3], "MAX_DIST_PRESION_PIPS": [9], "MAX_DIST_EMA_PIPS": [12],
           "UNA_A_LA_VEZ": [False]},
    "IRB": {"MAX_GATILLO_PIPS": [10, 14], "MAX_ALTO_CAJA": [12], "MIN_TOQUES_LINEA": [2],
            "MAX_ALTO_RANGO": [40], "MIN_ESPACIO_PIPS": [6], "MAX_DIST_EMA_PIPS": [8],
            "MAX_DIST_BARRERA_PIPS": [12], "UNA_A_LA_VEZ": [False]},
}
PJ1_ACTUAL = {"toque": "cruce", "rsi_compra_max": 100, "usar_rsi": True}


def senales_pj1(velas, p):
    salida = []
    for i in range(1, len(velas)):
        a, v = velas[i - 1], velas[i]
        if p["toque"] == "cruce" and p["usar_rsi"]:
            punto = detectar_punto(v, a)
            lado = punto["direccion"] if punto else None
        else:
            x, y = v["variables"] or {}, a["variables"] or {}
            if any(k not in d for d in (x, y) for k in ("BB_UP", "BB_DW", "RSI")):
                continue
            if p["toque"] == "mecha":   # la mecha toca la banda y cierra dentro
                compra = v["low"] <= x["BB_DW"] < v["close"]
                venta = v["high"] >= x["BB_UP"] > v["close"]
            else:
                compra = a["close"] <= y["BB_DW"] and v["close"] > x["BB_DW"]
                venta = a["close"] >= y["BB_UP"] and v["close"] < x["BB_UP"]
            if p["usar_rsi"]:
                compra = compra and x["RSI"] > y["RSI"]
                venta = venta and x["RSI"] < y["RSI"]
            lado = "buy" if compra else "sell" if venta else None
        if not lado:
            continue
        rsi = v["variables"]["RSI"]
        limite = p["rsi_compra_max"]
        if (rsi if lado == "buy" else 100 - rsi) <= limite:
            salida.append((i, lado))
    return salida


def preparar(codigo, filas, velas):
    """Devuelve (parámetros actuales, función que genera [(índice, lado)])."""
    if codigo == "PJ1":
        return dict(PJ1_ACTUAL), lambda p: senales_pj1(velas, p)

    m = importlib.import_module("estrategia_" + codigo.lower())
    if codigo == "DD":
        velas_dd = m.velas_desde_filas(filas)
        actual = {k: m.CFG[k] for k in REJILLA["DD"]}

        def generar(p):
            m.CFG.update(p)
            return [(s.indice, s.lado) for s in m.buscar_senales(velas_dd)]
        return actual, generar

    actual = {k: getattr(m, k) for k in REJILLA[codigo]}

    def generar(p):
        for k, valor in p.items():
            setattr(m, k, valor)
        return [(s["entrada"], s["direccion"]) if isinstance(s, dict) else s for s in m.detectar(velas)]
    return actual, generar


def resultado(velas, i, lado):
    signo = 1 if lado == "buy" else -1
    entrada = velas[i]["close"]
    tp, sl = entrada + signo * TP * PIP, entrada - signo * SL * PIP
    for v in velas[i + 1:]:
        if (v["low"] <= sl) if signo == 1 else (v["high"] >= sl):
            return False
        if (v["high"] >= tp) if signo == 1 else (v["low"] <= tp):
            return True
    return None


def medir(velas, senales, desde, hasta, spread):
    r = [resultado(velas, i, l) for i, l in senales if desde <= i < hasta]
    r = [x for x in r if x is not None]
    dias = len({v["time"].date() for v in velas[desde:hasta]}) or 1
    n, ok = len(r), sum(r)
    return {"n": n, "dia": n / dias, "exito": 100 * ok / n if n else 0,
            "neto": ok * (TP - spread) - (n - ok) * (SL + spread)}


def mejora(nuevo, base):
    """Más señales, sin peor % de éxito y con más pips netos."""
    return (nuevo["n"] >= max(MIN_MUESTRA, base["n"]) and nuevo["exito"] >= base["exito"]
            and nuevo["neto"] > base["neto"])


def texto(m):
    return f"{m['n']:4d} señales | {m['dia']:.2f}/día | éxito {m['exito']:5.1f}% | neto {m['neto']:+8.1f} pips"


def optimizar(codigo, filas, velas, spread):
    print(f"\n===== {codigo} =====", flush=True)
    actual, generar = preparar(codigo, filas, velas)
    corte = int(len(velas) * 0.7)

    s0 = generar(actual)
    base, base_prueba = medir(velas, s0, 0, corte, spread), medir(velas, s0, corte, len(velas), spread)
    mejores, marca, s_mejor = dict(actual), base, s0

    for _ in range(4):  # en cada ronda se acepta el cambio que más pips netos suma
        candidatos = []
        for clave, valores in REJILLA[codigo].items():
            for valor in valores:
                if mejores[clave] == valor:
                    continue
                p = {**mejores, clave: valor}
                try:
                    s = generar(p)
                except Exception as error:
                    print(f"  (se omite {clave}={valor}: {error})")
                    continue
                m = medir(velas, s, 0, corte, spread)
                # con muestra pequeña se permite avanzar solo ganando señales y éxito
                sirve = mejora(m, marca) or (marca["n"] < MIN_MUESTRA and m["n"] > marca["n"]
                                             and m["exito"] >= marca["exito"])
                if sirve:
                    candidatos.append((m["neto"], m["n"], p, m, s))
        if not candidatos:
            break
        _, _, mejores, marca, s_mejor = max(candidatos, key=lambda c: c[:2])
    generar(actual)  # restaura los valores originales

    prueba = medir(velas, s_mejor, corte, len(velas), spread)
    print("Actual    ajuste:", texto(base))
    print("Actual    prueba:", texto(base_prueba))
    cambios = {k: v for k, v in mejores.items() if v != actual[k]}
    if not cambios:
        print("Ningún cambio probado mejora las dos cosas a la vez.")
        return
    print("Propuesta ajuste:", texto(marca))
    print("Propuesta prueba:", texto(prueba))
    print("Cambios:", cambios)
    equilibrio = 100 * (SL + spread) / (TP + SL)
    if mejora(prueba, base_prueba) and prueba["exito"] > equilibrio:
        print("VEREDICTO: candidata (también mejora con datos no usados).")
    else:
        print(f"VEREDICTO: NO aplicar (no se confirma, o no supera {equilibrio:.0f}% de equilibrio).")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("codigos", nargs="*", default=list(REJILLA))
    parser.add_argument("--spread", type=float, default=1.0)
    args = parser.parse_args()
    load_dotenv()

    filas = db.seleccionar_todo("candles", {
        "select": "id,timestamp,open,high,low,close,variables",
        "symbol": "eq.AUDUSD", "timeframe": "eq.M15", "order": "timestamp.asc"})
    velas = []
    for f in filas:
        v = {**f, "time": parsear_timestamp(f["timestamp"])}
        for c in ("open", "high", "low", "close"):
            v[c] = float(v[c])
        velas.append(v)
    print(f"{len(velas)} velas cargadas.")

    for codigo in [c.upper() for c in args.codigos]:
        try:
            optimizar(codigo, filas, velas, args.spread)
        except Exception as error:
            print(f"{codigo}: no se pudo probar ({type(error).__name__}: {error})")


if __name__ == "__main__":
    main()