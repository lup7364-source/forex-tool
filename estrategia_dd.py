"""
estrategia_dd.py  -  Double Doji Break (DD)
Fuente: "Forex Price Action Scalping", capitulo 7.

Idea del libro (resumen):
  1. Hay una tendencia (EMA 20 inclinada, mayoria de velas en el sentido de la tendencia).
  2. Aparece un pullback (retroceso ~40-60 % del ultimo impulso) que llega a la zona de la EMA.
  3. Al final del pullback hay 2 o mas velas pequenas (dojis) pegadas a la EMA.
  4. La vela del grupo con el extremo mas alto (compras) o mas bajo (ventas) es la "signal bar".
  5. Cuando otra vela (entry bar) supera ese extremo por 1 pip -> entrada a mercado.
  6. Solo se opera si el camino hacia el TP esta libre (sin agrupaciones de velas ni
     numeros redondos 00/50 justo delante).

Este modulo NO depende de la base de datos: recibe una lista de velas (dicts) en orden
cronologico y devuelve senales con entry, TP y SL.  El ENTRY es el CIERRE de la vela de
entrada (la que rompe la signal bar) y TP y SL se miden desde ese cierre (compra: TP arriba
/ SL abajo; venta al reves).  Aqui: TP = 10 pips y SL = 10 pips.

Cada vela debe ser un dict con: timestamp, open, high, low, close, ema
(ema = EMA_21 que ya guardas en candles.variables).

Uso rapido desde linea de comandos (solo LEE la base de datos y muestra estadisticas,
no escribe nada y no reevalua tus puntos guardados):
    python estrategia_dd.py --simbolo AUDUSD --tf M15 --desde 2026-11-28

Para guardar las senales en la base de datos y recibir avisos de Telegram se usa
detectar_dd.py (que importa este modulo).
"""

import math
import sys
import argparse
from dataclasses import dataclass, asdict, field
from typing import Optional, List

# --------------------------------------------------------------------------------------
# PARAMETROS (todo se puede ajustar aqui sin tocar la logica)
# --------------------------------------------------------------------------------------
NOMBRE_ESTRATEGIA = "DD"          # nombre con el que se guarda en points.estrategia

CFG = {
    "pip": 0.0001,                # AUDUSD y la mayoria de pares. JPY = 0.01 (se autodetecta en main)
    "tp_pips": 10,                # take profit desde el cierre de la vela de entrada
    "sl_pips": 10,                # stop loss desde el cierre de la vela de entrada
    "entry_offset_pips": 1.0,     # el libro: la signal bar se rompe cuando el precio va 1 pip mas alla

    # --- dojis ---
    "min_dojis": 2,
    "max_dojis": 5,
    "doji_max_pips": 3.0,         # libro: velas de no mas de 3 pips cuentan como doji
    "doji_body_ratio": 0.35,      # alternativa para M15: cuerpo <= 35 % del rango ...
    "doji_compress_ratio": 0.5,   # ... y rango <= 50 % del rango medio de las 20 velas previas
    "doji_vs_trend_ratio": 0.7,   # rango medio de los dojis <= 70 % del rango medio del impulso
    "max_spread_extremos_pips": 2.0,  # libro: >2 pips entre extremos del lado de la tendencia = descartar

    # --- tendencia / EMA ---
    "ema_zone_pips": 3.0,         # los dojis deben estar a <= 3 pips de la EMA (zona EMA)
    "ema_slope_bars": 10,         # la EMA debe estar inclinada a favor en las ultimas 10 velas ...
    "ema_slope_min_pips": 3.0,    # ... al menos 3 pips
    "trend_lookback": 30,         # velas hacia atras para buscar el impulso
    "swing_min_pips": 8.0,        # tamano minimo del impulso
    "trend_bull_share": 0.55,     # % minimo de velas del impulso en el sentido de la tendencia
    "retrace_min": 0.30,          # libro: ~40-60 %; se deja un rango un poco mas amplio
    "retrace_max": 0.80,          # si retrocede casi todo el impulso, se descarta

    # --- camino libre ---
    "cluster_max_bars": 4,        # pullback con >= 4 cierres dentro de la zona del TP = bloque lateral = resistencia
    "evitar_numero_redondo": True,  # no operar si un nivel .00/.50 esta dentro del camino al TP

    "cooldown_velas": 3,          # evita senales duplicadas pegadas del mismo lado
    "min_historial": 50,
}


# Etapas por las que pasa cada vela candidata (sirven para el diagnostico: se cuenta en
# cual se descarta; no cambian el comportamiento de la estrategia).
ETAPAS = [
    "1 Menos de 2 dojis seguidos antes de la vela",
    "2 Extremos de los dojis muy separados",
    "3 La vela no rompe la signal bar",
    "4 EMA sin inclinacion a favor",
    "5 Dojis lejos de la EMA",
    "6 Sin impulso previo suficiente",
    "7 Retroceso fuera del rango",
    "8 Impulso de mala calidad",
    "9 Dojis grandes frente al impulso",
    "10 Bloque lateral en el camino al TP",
    "11 Numero redondo en el camino al TP",
]
ETAPA_OK = "OK Senal valida"


def _no(diag, etapa):
    """Descarta la vela; si hay diagnostico, anota en que etapa se descarto."""
    if diag is not None:
        diag[etapa] = diag.get(etapa, 0) + 1
    return None


# --------------------------------------------------------------------------------------
# ESTRUCTURAS
# --------------------------------------------------------------------------------------
@dataclass
class Senal:
    estrategia: str
    lado: str            # "buy" o "sell"  (columna points.direccion)
    indice: int          # indice de la vela de entrada (entry bar) en la lista
    timestamp: str
    entry: float
    tp: float
    sl: float
    tp_pips: float
    sl_pips: float
    n_dojis: int
    retroceso: float     # fraccion del impulso retrocedida (0.5 = 50 %)
    dojis: list = field(default_factory=list)  # indices de las velas doji del grupo
    indice_senal: int = -1                     # indice de la signal bar (la que se rompe)

    def a_dict(self):
        return asdict(self)

    def a_point(self, candle_id):
        """Campos listos para insertar en points (ajusta nombres si tu tabla cambia)."""
        return {
            "candle_id": candle_id,
            "tipo": "auto",
            "direccion": self.lado,
            "estrategia": self.estrategia,
            "tp": round(self.tp, 5),
            "sl": round(self.sl, 5),
            "tp_pips": self.tp_pips,
            "nota": f"{self.estrategia} {self.n_dojis} dojis, retroceso {self.retroceso:.0%}",
            # Velas que forman la senal, en posiciones RELATIVAS a la vela de entrada
            # (-1 = la vela justo antes). La pagina las pinta en el grafico.
            "detalle": {
                "dojis": [d - self.indice for d in self.dojis],
                "senal": self.indice_senal - self.indice,
            },
        }


# --------------------------------------------------------------------------------------
# UTILIDADES
# --------------------------------------------------------------------------------------
def _pips(x, p):
    return round(x / p, 6)


def _rango_medio(v, j, n):
    ini = max(0, j - n)
    xs = [b["high"] - b["low"] for b in v[ini:j]]
    return sum(xs) / len(xs) if xs else 0.0


def _espejo(velas):
    """Invierte los precios para reutilizar la logica de compra como logica de venta."""
    out = []
    for b in velas:
        out.append({
            "timestamp": b["timestamp"],
            "open": -b["open"],
            "high": -b["low"],
            "low": -b["high"],
            "close": -b["close"],
            "ema": None if b["ema"] is None else -b["ema"],
        })
    return out


def _es_doji(v, j, cfg):
    p = cfg["pip"]
    b = v[j]
    rango = b["high"] - b["low"]
    cuerpo = abs(b["close"] - b["open"])
    if _pips(rango, p) <= cfg["doji_max_pips"]:
        return True
    medio = _rango_medio(v, j, 20)
    return (
        medio > 0
        and rango <= cfg["doji_compress_ratio"] * medio
        and cuerpo <= cfg["doji_body_ratio"] * rango
    )


# --------------------------------------------------------------------------------------
# LOGICA PRINCIPAL (version COMPRA; la venta usa el espejo)
# --------------------------------------------------------------------------------------
def _detectar_buy(v, i, cfg, diag=None):
    p = cfg["pip"]
    if i < cfg["min_historial"]:
        return None

    # 1) grupo de dojis consecutivos justo antes de la vela de entrada
    idx = []
    j = i - 1
    while j >= 0 and len(idx) < cfg["max_dojis"] and _es_doji(v, j, cfg):
        idx.append(j)
        j -= 1
    if len(idx) < cfg["min_dojis"]:
        return _no(diag, ETAPAS[0])
    idx.reverse()
    first = idx[0]

    # 2) signal bar = doji con el maximo mas alto; extremos cercanos entre si
    highs = sorted((v[k]["high"] for k in idx), reverse=True)
    signal_high = highs[0]
    if _pips(highs[0] - highs[1], p) > cfg["max_spread_extremos_pips"]:
        return _no(diag, ETAPAS[1])

    # 3) la vela i rompe la signal bar por 1 pip (entry bar)
    nivel = signal_high + cfg["entry_offset_pips"] * p
    if _pips(v[i]["high"] - nivel, p) < 0:
        return _no(diag, ETAPAS[2])

    # 4) EMA inclinada a favor
    k0 = first - 1 - cfg["ema_slope_bars"]
    if k0 < 0:
        return _no(diag, ETAPAS[3])
    e1, e0 = v[first - 1]["ema"], v[k0]["ema"]
    if e1 is None or e0 is None:
        return _no(diag, ETAPAS[3])
    if _pips(e1 - e0, p) < cfg["ema_slope_min_pips"]:
        return _no(diag, ETAPAS[3])

    # 5) dojis dentro de la zona de la EMA
    zona = cfg["ema_zone_pips"] * p
    en_zona = any(
        v[k]["ema"] is not None and v[k]["low"] - zona <= v[k]["ema"] <= v[k]["high"] + zona
        for k in idx
    )
    if not en_zona:
        return _no(diag, ETAPAS[4])

    # 6) impulso previo (swing low -> swing high) y retroceso
    ini = max(0, first - cfg["trend_lookback"])
    ih = max(range(ini, first), key=lambda k: (v[k]["high"], k))
    if ih == ini:
        return _no(diag, ETAPAS[5])
    il = min(range(ini, ih + 1), key=lambda k: (v[k]["low"], -k))
    swing_h, swing_l = v[ih]["high"], v[il]["low"]
    tam = swing_h - swing_l
    if tam <= 0 or _pips(tam, p) < cfg["swing_min_pips"]:
        return _no(diag, ETAPAS[5])
    pb_low = min(v[k]["low"] for k in range(ih + 1, i))
    retr = (swing_h - pb_low) / tam
    if not (cfg["retrace_min"] <= retr <= cfg["retrace_max"]):
        return _no(diag, ETAPAS[6])

    # 7) calidad del impulso: mayoria de velas a favor y dojis comprimidos frente al impulso
    leg = v[il:ih + 1]
    if len(leg) < 3:
        return _no(diag, ETAPAS[7])
    a_favor = sum(1 for b in leg if b["close"] > b["open"])
    if a_favor / len(leg) < cfg["trend_bull_share"]:
        return _no(diag, ETAPAS[7])
    rango_leg = sum(b["high"] - b["low"] for b in leg) / len(leg)
    rango_doj = sum(v[k]["high"] - v[k]["low"] for k in idx) / len(idx)
    if rango_leg <= 0 or rango_doj > cfg["doji_vs_trend_ratio"] * rango_leg:
        return _no(diag, ETAPAS[8])

    # 8) TP / SL desde el CIERRE de la vela de entrada (la vela que rompe la signal bar).
    #    Compra: TP 10 pips arriba del cierre y SL 10 pips abajo. Venta: al reves.
    entry = v[i]["close"]
    tp = entry + cfg["tp_pips"] * p
    sl = entry - cfg["sl_pips"] * p

    # 9) camino libre: el pullback no debe ser un bloque lateral dentro de la zona del TP
    #    (un pullback diagonal cruza la zona con 1-3 velas; un bloque lateral deja muchas)
    zona_tp = tp + p
    cierres = sum(1 for b in v[ih + 1:first] if entry < b["close"] <= zona_tp)
    if cierres >= cfg["cluster_max_bars"]:
        return _no(diag, ETAPAS[9])

    # 10) sin numero redondo (.00 / .50) dentro del camino al TP
    if cfg["evitar_numero_redondo"]:
        paso = 50 * p
        nivel_r = math.ceil(entry / paso - 1e-9) * paso
        if _pips(nivel_r - entry, p) <= cfg["tp_pips"]:
            return _no(diag, ETAPAS[10])

    # signal bar: el doji con el maximo mas alto (en la venta, espejo: el del minimo mas bajo)
    signal = max(idx, key=lambda k: (v[k]["high"], k))

    return {"entry": entry, "tp": tp, "sl": sl, "n_dojis": len(idx), "retroceso": retr,
            "dojis": list(idx), "senal": signal}


# --------------------------------------------------------------------------------------
# API PUBLICA
# --------------------------------------------------------------------------------------
def _armar(lado, i, velas, r, cfg):
    signo = 1 if lado == "buy" else -1
    return Senal(
        estrategia=NOMBRE_ESTRATEGIA,
        lado=lado,
        indice=i,
        timestamp=str(velas[i]["timestamp"]),
        entry=round(signo * r["entry"], 5),
        tp=round(signo * r["tp"], 5),
        sl=round(signo * r["sl"], 5),
        tp_pips=cfg["tp_pips"],
        sl_pips=cfg["sl_pips"],
        n_dojis=r["n_dojis"],
        retroceso=round(r["retroceso"], 3),
        dojis=r["dojis"],
        indice_senal=r["senal"],
    )


def buscar_senales(velas, cfg=None, desde=0) -> List[Senal]:
    """Recorre las velas (cerradas, orden cronologico) y devuelve todas las senales DD."""
    cfg = {**CFG, **(cfg or {})}
    esp = _espejo(velas)
    senales: List[Senal] = []
    ultimo = {"buy": -10**9, "sell": -10**9}
    for i in range(max(desde, cfg["min_historial"]), len(velas)):
        for lado, serie in (("buy", velas), ("sell", esp)):
            if i - ultimo[lado] <= cfg["cooldown_velas"]:
                continue
            r = _detectar_buy(serie, i, cfg)
            if r:
                senales.append(_armar(lado, i, velas, r, cfg))
                ultimo[lado] = i
    return senales


def detectar_ultima(velas, cfg=None) -> List[Senal]:
    """Para uso en vivo: revisa solo la ULTIMA vela cerrada de la lista."""
    cfg = {**CFG, **(cfg or {})}
    if len(velas) < cfg["min_historial"] + 1:
        return []
    ventana = velas[-(cfg["min_historial"] + 60):]
    return buscar_senales(ventana, cfg, desde=len(ventana) - 1)


def embudo(velas, cfg=None):
    """Diagnostico: de todas las velas candidatas (compra y venta), cuantas se descartan en
    cada etapa. Sirve para ver que regla elimina mas senales. No guarda nada."""
    cfg = {**CFG, **(cfg or {})}
    esp = _espejo(velas)
    diag = {}
    candidatas = 0
    for i in range(cfg["min_historial"], len(velas)):
        for serie in (velas, esp):
            candidatas += 1
            if _detectar_buy(serie, i, cfg, diag):
                diag[ETAPA_OK] = diag.get(ETAPA_OK, 0) + 1
    return candidatas, diag


def texto_embudo(velas, cfg=None) -> str:
    candidatas, diag = embudo(velas, cfg)
    lineas = [f"Embudo de descarte ({candidatas} evaluaciones: cada vela como compra y como venta):"]
    for etapa in ETAPAS + [ETAPA_OK]:
        n = diag.get(etapa, 0)
        lineas.append(f"  {etapa}: {n}  ({100 * n / candidatas:.1f}%)" if candidatas else f"  {etapa}: {n}")
    return "\n".join(lineas)


def evaluar(velas, senal: Senal) -> str:
    """
    'exitoso' si el precio toca el TP antes que el SL, 'fallido' si toca el SL primero
    (o ambos en la misma vela: criterio conservador), 'pendiente' si aun no toca ninguno.
    La vela de entrada no se evalua (no se sabe el orden de los ticks dentro de ella).
    """
    eps = 1e-9
    for k in range(senal.indice + 1, len(velas)):
        b = velas[k]
        if senal.lado == "buy":
            tp_hit, sl_hit = b["high"] >= senal.tp - eps, b["low"] <= senal.sl + eps
        else:
            tp_hit, sl_hit = b["low"] <= senal.tp + eps, b["high"] >= senal.sl - eps
        if sl_hit:
            return "fallido"
        if tp_hit:
            return "exitoso"
    return "pendiente"


# --------------------------------------------------------------------------------------
# LECTURA DE VELAS DESDE SUPABASE (solo lectura) Y BACKTEST
# --------------------------------------------------------------------------------------
def velas_desde_filas(filas) -> list:
    """Convierte filas de la tabla candles (con variables jsonb) al formato del modulo."""
    out = []
    for f in filas:
        var = f.get("variables") or {}
        ema = var.get("EMA_21", var.get("ema_21"))
        out.append({
            "timestamp": f["timestamp"],
            "open": float(f["open"]),
            "high": float(f["high"]),
            "low": float(f["low"]),
            "close": float(f["close"]),
            "ema": None if ema is None else float(ema),
        })
    return out


def cargar_velas(simbolo, tf):
    """Lee TODAS las velas guardadas (solo lectura) con supabase_rest, el mismo modulo
    que usan los demas scripts (variables SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY)."""
    import supabase_rest as db
    filas = db.seleccionar_todo(
        "candles",
        {
            "symbol": f"eq.{simbolo}",
            "timeframe": f"eq.{tf}",
            "select": "timestamp,open,high,low,close,variables",
            "order": "timestamp.asc",
        },
    )
    return velas_desde_filas(filas)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--simbolo", default="AUDUSD")
    ap.add_argument("--tf", default="M15")
    ap.add_argument("--desde", default=None, help="AAAA-MM-DD: solo cuenta senales desde esa fecha")
    ap.add_argument("--diagnostico", action="store_true",
                    help="Muestra en que regla se descartan las velas (no guarda nada)")
    a = ap.parse_args()

    cfg = dict(CFG)
    cfg["pip"] = 0.01 if "JPY" in a.simbolo.upper() else 0.0001

    velas = cargar_velas(a.simbolo, a.tf)
    print(f"{len(velas)} velas cargadas")
    if a.diagnostico:
        print(texto_embudo(velas, cfg))
    senales = buscar_senales(velas, cfg)
    if a.desde:
        senales = [s for s in senales if s.timestamp >= a.desde]

    res = {"exitoso": 0, "fallido": 0, "pendiente": 0}
    for s in senales:
        res[evaluar(velas, s)] += 1
    cerradas = res["exitoso"] + res["fallido"]
    print(f"Senales {NOMBRE_ESTRATEGIA}: {len(senales)}  ->  {res}")
    if cerradas:
        print(f"% de exito: {res['exitoso'] / cerradas:.1%}")
        be = cfg["sl_pips"] / (cfg["tp_pips"] + cfg["sl_pips"])
        print(f"% minimo para no perder (TP {cfg['tp_pips']} / SL {cfg['sl_pips']}, sin spread): {be:.1%}")
    for s in senales[-10:]:
        print(s.timestamp, s.lado, "entry", s.entry, "tp", s.tp, "sl", s.sl)


if __name__ == "__main__":
    sys.exit(main())