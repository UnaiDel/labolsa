"""Patrón de noticias: qué tipo de noticia acompaña a las grandes subidas y bajadas.

Para cada noticia se mide cuánto se movió la acción después de publicarse,
descontando lo que hizo el mercado (SPY) en esos mismos días:

- mov1: del último cierre antes de la noticia al cierre siguiente.
- mov3: lo mismo, a 3 sesiones.

Solo se usan las noticias cuyo titular nombra a la empresa.
Una noticia es de «gran movimiento» si mov1 ajustado supera ±5 % o mov3 ajustado ±8 %.

Como Yahoo solo da las noticias de los últimos días, cada ejecución añade las
nuevas a un historial (datos/historial_noticias.json). El patrón se calcula
sobre ese historial, así que gana fiabilidad con las semanas.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import pandas as pd

UMBRAL_1D = 0.05
UMBRAL_3D = 0.08
DIAS_HISTORIAL = 365
DIAS_TODO = 45  # las noticias sin tono ni gran movimiento solo se guardan este tiempo
CIERRE_NY_UTC = 21  # 16:00 en Nueva York en horario de invierno; con horario de verano es 20 UTC

PALABRAS_VACIAS = set("""
about above after again against also among amid because been before being below between both but
could does doing down during each from further have having here into itself just like more most
much only other over said says same should since some still such than that their them then there
these they this those through under until very were what when where which while will with would
your year years stock stocks shares share company companies inc corp investors investor buy sell
today week month time first could than right here now why how is are the and for its it's new
""".split())


def _serie(precios) -> pd.Series:
    s = pd.Series(precios).dropna()
    idx = pd.to_datetime(s.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    s.index = idx.normalize()
    return s.sort_index()


def indice_base(serie: pd.Series, fecha: datetime) -> int | None:
    """Posición del último cierre conocido antes de que el mercado pudiera reaccionar."""
    f = pd.Timestamp(fecha)
    if f.tzinfo is not None:
        f = f.tz_convert("UTC").tz_localize(None)
    dia = f.normalize()
    # Publicada después del cierre: la base es el cierre de ese mismo día.
    limite = dia if f.hour >= CIERRE_NY_UTC else dia - pd.Timedelta(days=1)
    previos = serie.index[serie.index <= limite]
    if len(previos) == 0:
        return None
    return serie.index.get_loc(previos[-1])


def movimiento(serie: pd.Series, fecha, sesiones: int):
    if serie is None or serie.empty:
        return None
    i = indice_base(serie, fecha)
    if i is None or i + sesiones >= len(serie):
        return None
    base = serie.iloc[i]
    return float(serie.iloc[i + sesiones] / base - 1) if base else None


def medir(noticia: dict, precios: dict, mercado: pd.Series | None) -> dict:
    s = precios.get(noticia["ticker"])
    fecha = noticia["fecha"]
    salida = {}
    for k, ses in (("mov1", 1), ("mov3", 3)):
        m = movimiento(s, fecha, ses) if s is not None else None
        mk = movimiento(mercado, fecha, ses) if mercado is not None else None
        salida[k] = None if m is None else round(m, 4)
        salida[k + "_aj"] = None if m is None else round(m - (mk or 0.0), 4)
    salida["grande"] = es_grande(salida)
    return salida


def es_grande(n: dict) -> bool:
    m1, m3 = n.get("mov1_aj"), n.get("mov3_aj")
    return bool((m1 is not None and abs(m1) >= UMBRAL_1D) or (m3 is not None and abs(m3) >= UMBRAL_3D))


def clave(n: dict) -> str:
    return f'{n["ticker"]}|{n.get("url") or n["titulo"]}'


def actualizar_historial(historial: list[dict], nuevas: list[dict], precios: dict, mercado, ahora=None) -> list[dict]:
    """Añade las noticias nuevas, recalcula los movimientos pendientes y poda lo viejo."""
    ahora = ahora or datetime.now(timezone.utc)
    por_clave = {clave(n): n for n in historial}
    for n in nuevas:
        k = clave(n)
        if k in por_clave:
            # Conservamos lo ya medido y refrescamos tono y traducción.
            viejo = por_clave[k]
            viejo.update({c: n[c] for c in ("tono", "motivos", "puntos", "titulo_es") if c in n})
        else:
            por_clave[k] = dict(n)
    salida = []
    for n in por_clave.values():
        f = datetime.fromisoformat(n["fecha"])
        if f.tzinfo is None:
            f = f.replace(tzinfo=timezone.utc)
        edad = (ahora - f).days
        if n.get("mov3") is None and n["ticker"] in precios:
            n.update(medir(n, precios, mercado))
        relevante = n.get("grande") or n.get("tono") in ("positiva", "negativa")
        if edad <= DIAS_TODO or (relevante and edad <= DIAS_HISTORIAL):
            salida.append(n)
    salida.sort(key=lambda n: n["fecha"], reverse=True)
    return salida


def _media(xs):
    xs = [x for x in xs if x is not None and not math.isnan(x)]
    return round(sum(xs) / len(xs), 4) if xs else None


def _palabras(texto: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z'\-]{3,}", texto.lower()) if w not in PALABRAS_VACIAS}


def calcular(historial: list[dict], excluir: set[str] | None = None) -> dict:
    """`excluir`: palabras que no cuentan para el patrón (nombres de empresas y tickers)."""
    excluir = excluir or set()
    # Solo cuentan las noticias cuyo titular habla de la empresa: Yahoo mezcla en el
    # feed de cada valor artículos de otras empresas o del mercado en general.
    medidas = [n for n in historial if n.get("mov1_aj") is not None and n.get("sobre_empresa", True)]
    grandes = [n for n in medidas if n.get("grande")]

    # 1. Por tipo de noticia (motivo de la clasificación)
    grupos = defaultdict(list)
    for n in medidas:
        for m in (n.get("motivos") or ["sin clasificar"]):
            grupos[m].append(n)
    por_motivo = []
    for m, ns in grupos.items():
        tono = Counter(n["tono"] for n in ns).most_common(1)[0][0]
        con_dir = [n for n in ns if n["tono"] in ("positiva", "negativa") and n["mov1_aj"]]
        aciertos = sum((n["mov1_aj"] > 0) == (n["tono"] == "positiva") for n in con_dir)
        por_motivo.append({
            "motivo": m, "tono": tono, "n": len(ns),
            "mov1_medio": _media([n["mov1_aj"] for n in ns]),
            "mov3_medio": _media([n.get("mov3_aj") for n in ns]),
            "pct_grandes": round(sum(bool(n.get("grande")) for n in ns) / len(ns), 3),
            "acierto": round(aciertos / len(con_dir), 3) if con_dir else None,
        })
    por_motivo.sort(key=lambda r: (r["motivo"] == "sin clasificar", -r["n"]))

    # 2. Palabras que aparecen mucho más en las grandes subidas o bajadas que en el resto
    def palabras_clave(subconjunto):
        if len(subconjunto) < 3 or not medidas:
            return []
        en_todas = Counter(w for n in medidas for w in _palabras(n["titulo"]) - excluir)
        en_sub = Counter(w for n in subconjunto for w in _palabras(n["titulo"]) - excluir)
        filas = []
        for w, c in en_sub.items():
            if c < 2:
                continue
            lift = (c / len(subconjunto)) / (en_todas[w] / len(medidas))
            if lift >= 1.5:
                filas.append({"palabra": w, "veces": c, "lift": round(lift, 1)})
        filas.sort(key=lambda r: (-r["lift"] * math.log1p(r["veces"])))
        return filas[:15]

    subidas = [n for n in grandes if (n.get("mov1_aj") or n.get("mov3_aj") or 0) > 0]
    bajadas = [n for n in grandes if (n.get("mov1_aj") or n.get("mov3_aj") or 0) < 0]
    clasificadas = [n for n in grandes if n.get("tono") in ("positiva", "negativa")]
    return {
        "noticias_medidas": len(medidas),
        "grandes_movimientos": len(grandes),
        "grandes_con_tono": len(clasificadas),
        "umbral_1d": UMBRAL_1D, "umbral_3d": UMBRAL_3D,
        "desde": min((n["fecha"] for n in medidas), default=None),
        "por_motivo": por_motivo,
        "palabras_subidas": palabras_clave(subidas),
        "palabras_bajadas": palabras_clave(bajadas),
        "grandes": [{k: n.get(k) for k in ("ticker", "fecha", "titulo", "titulo_es", "url", "fuente", "tono",
                                           "motivos", "mov1", "mov1_aj", "mov3", "mov3_aj")}
                    for n in sorted(grandes, key=lambda n: n["fecha"], reverse=True)[:150]],
    }
