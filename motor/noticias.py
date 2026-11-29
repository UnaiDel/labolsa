"""Noticias recientes de cada valor, clasificadas como positivas, negativas o neutras.

Fuente: el feed de noticias de Yahoo Finance (titulares de Reuters, Barron's,
Motley Fool, Zacks…). La clasificación usa una lista de expresiones financieras
en inglés con pesos: lo relacionado con el dividendo pesa el triple, porque es
lo que más importa a esta cartera. Es una primera aproximación: lee siempre el
titular antes de actuar.

Uso:
    python noticias.py            # todos los valores de datos/ranking.json
    python noticias.py KO O       # solo esos
Escribe datos/noticias.json.
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import patrones
import traduccion

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "datos" / "noticias.json"
DIAS = 14
POR_VALOR = 5

# (expresión regular, peso, motivo en español)
REGLAS = [
    # Dividendo: lo más importante para esta estrategia
    (r"\b(raises?|raised|hikes?|hiked|boosts?|boosted|increases?|increased|lifts?)\b[^.]{0,40}\bdividend", 3, "sube el dividendo"),
    (r"\bdividend (increase|hike|raise)\b", 3, "sube el dividendo"),
    (r"\bspecial dividend\b", 2, "dividendo extraordinario"),
    (r"\b(cuts?|slash(es|ed)?|reduces?|reduced|lowers?|lowered)\b[^.]{0,40}\bdividend", -3, "recorta el dividendo"),
    (r"\bdividend (cut|reduction)\b", -3, "recorta el dividendo"),
    (r"\b(suspends?|suspended|eliminates?|eliminated|halts?|halted|pauses?|paused)\b[^.]{0,40}\bdividend", -3, "suspende el dividendo"),
    (r"\b(dividend (at risk|in danger|safety concerns?)|unsustainable dividend)\b", -2, "dudas sobre el dividendo"),
    # Resultados y previsiones
    (r"\b(beats?|topped|tops|surpass(es|ed)?|exceeds?|exceeded)\b[^.]{0,30}\b(estimates?|expectations|forecasts?|consensus)\b", 1, "supera previsiones"),
    (r"\b(misses|missed|miss|falls short|fell short|below)\b[^.]{0,30}\b(estimates?|expectations|forecasts?|consensus)\b", -1, "no alcanza previsiones"),
    (r"\b(raises?|raised|lifts?|boosts?|ups)\b[^.]{0,25}\b(guidance|outlook|forecast)\b", 1.5, "mejora previsiones"),
    (r"\b(cuts?|lowers?|lowered|slash(es|ed)?|reduces?|withdraws?)\b[^.]{0,25}\b(guidance|outlook|forecast)\b", -1.5, "rebaja previsiones"),
    (r"\bprofit warning\b", -1.5, "aviso de beneficios"),
    (r"\brecord (revenue|sales|profit|earnings|quarter)\b", 1, "resultados récord"),
    # Analistas y crédito
    (r"\bupgrade[sd]?\b", 1, "mejora de recomendación"),
    (r"\bdowngrade[sd]?\b", -1, "rebaja de recomendación"),
    (r"\b(credit|rating)\b[^.]{0,20}\b(cut|downgrade[sd]?|lowered)\b", -1.5, "rebaja de rating"),
    # Capital
    (r"\b(buyback|share repurchase|repurchase program)\b", 1, "recompra de acciones"),
    (r"\b(stock offering|share offering|dilut)", -0.5, "ampliación de capital"),
    # Riesgos
    (r"\b(bankruptcy|chapter 11|insolvency|default(s|ed)?)\b", -3, "riesgo de quiebra"),
    (r"\b(fraud|accounting (issues|irregularities)|restatement)\b", -2.5, "problemas contables"),
    (r"\b(investigation|probe|subpoena|sec charges)\b", -1.5, "investigación"),
    (r"\b(lawsuit|sued|class action|litigation)\b", -1, "demanda"),
    (r"\brecall(s|ed)?\b", -1, "retirada de producto"),
    (r"\b(layoffs?|job cuts|cuts jobs|restructuring)\b", -0.5, "despidos o reestructuración"),
    (r"\bceo (resigns|steps down|ousted|exits)\b", -1, "salida del CEO"),
    # Movimiento del precio
    (r"\b(plunges?|plummets?|tumbles?|sinks?|craters?|slumps?|nosedives?)\b", -1, "caída fuerte"),
    (r"\b(soars?|surges?|skyrockets?|jumps?|rallies|rally)\b", 1, "subida fuerte"),
    # Operaciones
    (r"\b(fda approval|approved by the fda|wins? (a |an )?(contract|deal)|awarded)\b", 1, "aprobación o contrato"),
]
_COMPILADAS = [(re.compile(p, re.I), w, m) for p, w, m in REGLAS]


def clasificar(texto: str) -> tuple[str, float, list[str]]:
    puntos, motivos = 0.0, []
    for patron, peso, motivo in _COMPILADAS:
        if patron.search(texto):
            puntos += peso
            if motivo not in motivos:
                motivos.append(motivo)
    if puntos >= 1:
        tono = "positiva"
    elif puntos <= -1:
        tono = "negativa"
    else:
        tono = "neutra"
    return tono, puntos, motivos


SUFIJOS = re.compile(r"[,.]|\b(inc|incorporated|corp|corporation|company|co|plc|ltd|limited|n\.?v|s\.?a|ag|se|holdings?|group|trust|the|class [a-c])\b", re.I)
GENERICAS = {"american", "general", "united", "first", "home", "public", "real", "international", "national",
             "southern", "eastern", "western", "global", "applied", "main", "street", "realty", "kimberly"}


def claves_empresa(ticker: str, nombre: str | None) -> list[re.Pattern]:
    """Formas de reconocer que un titular habla de esta empresa."""
    base = ticker.split(".")[0]
    claves = [re.compile(rf"(?<![A-Za-z]){re.escape(base)}(?![A-Za-z])")]  # ticker en mayúsculas
    if nombre:
        limpio = " ".join(SUFIJOS.sub(" ", nombre).split())
        if limpio:
            claves.append(re.compile(rf"\b{re.escape(limpio)}", re.I))
            primera = limpio.split()[0]
            if len(primera) >= 4 and primera.lower() not in GENERICAS:
                claves.append(re.compile(rf"\b{re.escape(primera)}", re.I))
    return claves


def evaluar(titulo: str, ticker: str, nombre: str | None) -> tuple[str, float, list[str]]:
    """Clasifica solo con el titular y solo si el titular habla de la empresa.

    Los artículos generales («una cartera de 600.000 $ en...») mencionan muchas
    empresas y su tono no dice nada de cada una, así que se dejan como neutros.
    """
    if not any(c.search(titulo) for c in claves_empresa(ticker, nombre)):
        return "neutra", 0.0, []
    if re.search(r"\b(climb|rise|rebound) or (sink|fall|drop)\b", titulo, re.I):
        return "neutra", 0.0, []  # pregunta abierta, no una noticia
    return clasificar(titulo)


def _normalizar(item: dict) -> dict | None:
    """yfinance ha cambiado el formato de las noticias; aceptamos el viejo y el nuevo."""
    c = item.get("content") or item
    titulo = c.get("title")
    if not titulo:
        return None
    fecha = c.get("pubDate") or c.get("displayTime")
    if not fecha and item.get("providerPublishTime"):
        fecha = datetime.fromtimestamp(item["providerPublishTime"], timezone.utc).isoformat()
    url = ((c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url")
           or item.get("link"))
    fuente = (c.get("provider") or {}).get("displayName") or item.get("publisher")
    return {"titulo": titulo, "resumen": (c.get("summary") or "")[:300], "fecha": fecha, "url": url, "fuente": fuente}


def noticias_de(ticker: str, nombre: str | None = None) -> list[dict]:
    import yfinance as yf

    limite = datetime.now(timezone.utc) - timedelta(days=DIAS)
    salida = []
    for item in yf.Ticker(ticker).news or []:
        n = _normalizar(item)
        if not n or not n["fecha"]:
            continue
        try:
            f = datetime.fromisoformat(n["fecha"].replace("Z", "+00:00"))
        except ValueError:
            continue
        if f < limite:
            continue
        tono, puntos, motivos = evaluar(n["titulo"], ticker, nombre)
        n["sobre_empresa"] = any(c.search(n["titulo"]) for c in claves_empresa(ticker, nombre))
        salida.append({**n, "ticker": ticker, "fecha": f.isoformat(timespec="minutes"),
                       "tono": tono, "puntos": puntos, "motivos": motivos})
    salida.sort(key=lambda n: n["fecha"], reverse=True)
    return salida[:POR_VALOR]


HISTORIAL = RAIZ / "datos" / "historial_noticias.json"
PATRONES = RAIZ / "datos" / "patrones.json"


def descargar_precios(tickers: list[str]) -> tuple[dict, "pd.Series | None"]:
    """Cierres diarios de los últimos 3 meses (una sola descarga para todos)."""
    import pandas as pd
    import yfinance as yf

    lista = sorted(set(tickers) | {"SPY"})
    precios = {}
    for i in range(0, len(lista), 100):
        df = yf.download(lista[i:i + 100], period="3mo", auto_adjust=True, progress=False, threads=True)["Close"]
        if isinstance(df, pd.Series):
            df = df.to_frame(lista[i])
        for t in df.columns:
            s = df[t].dropna()
            if len(s):
                precios[t] = patrones._serie(s)
    return precios, precios.pop("SPY", None)


def enriquecer(todas: list[dict]) -> None:
    """Traduce, mide el movimiento del precio y actualiza historial y patrón."""
    try:
        historial = json.loads(HISTORIAL.read_text())
    except Exception:
        historial = []
    # Traducción
    cache = traduccion.cargar()
    titulos = [n["titulo"] for n in todas] + [n["titulo"] for n in historial]
    cache = traduccion.traducir(titulos, cache)
    for n in todas + historial:
        if n["titulo"] in cache:
            n["titulo_es"] = cache[n["titulo"]]
    traduccion.guardar(cache, set(titulos))
    # Movimientos del precio
    try:
        pendientes = [n["ticker"] for n in todas] + [n["ticker"] for n in historial if n.get("mov3") is None]
        precios, mercado = descargar_precios(pendientes)
    except Exception as e:
        print(f"No se pudieron descargar precios para el patrón: {e}")
        return
    for n in todas:
        n.update(patrones.medir(n, precios, mercado))
        n["grande"] = n["grande"] and n.get("sobre_empresa", True)
    historial = patrones.actualizar_historial(historial, todas, precios, mercado)
    HISTORIAL.write_text(json.dumps(historial, ensure_ascii=False, indent=0))
    ranking = json.loads((RAIZ / "datos" / "ranking.json").read_text())
    excluir = set()
    for v in ranking["valores"]:
        excluir |= patrones._palabras(f'{v["ticker"]} {v["nombre"]}')
        excluir.add(v["ticker"].lower())
    nombres = {v["ticker"]: v["nombre"] for v in ranking["valores"]}
    for n in historial:
        if "sobre_empresa" not in n:
            n["sobre_empresa"] = any(c.search(n["titulo"]) for c in claves_empresa(n["ticker"], nombres.get(n["ticker"])))
    HISTORIAL.write_text(json.dumps(historial, ensure_ascii=False, indent=0))
    resultado = patrones.calcular(historial, excluir)
    palabras = [f["palabra"] for k in ("palabras_subidas", "palabras_bajadas") for f in resultado[k]]
    cache = traduccion.traducir(palabras, cache)
    for k in ("palabras_subidas", "palabras_bajadas"):
        for f in resultado[k]:
            f["es"] = cache.get(f["palabra"])
    traduccion.guardar(cache, set(titulos) | set(palabras))
    resultado["actualizado"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    PATRONES.write_text(json.dumps(resultado, ensure_ascii=False, indent=1))
    print(f"Patrón: {resultado['noticias_medidas']} noticias medidas, {resultado['grandes_movimientos']} grandes movimientos")


def main(args):
    ranking = json.loads((RAIZ / "datos" / "ranking.json").read_text())
    nombres = {v["ticker"]: v["nombre"] for v in ranking["valores"]}
    tickers = [t.upper() for t in args] if args else list(nombres)
    todas, errores, vistas = [], [], set()
    for i, t in enumerate(tickers, 1):
        try:
            for n in noticias_de(t, nombres.get(t)):
                clave = n["url"] or n["titulo"]
                if (t, clave) not in vistas:
                    vistas.add((t, clave))
                    todas.append(n)
        except Exception as e:
            errores.append({"ticker": t, "error": str(e)[:200]})
        if i % 25 == 0:
            print(f"{i}/{len(tickers)} valores, {len(todas)} noticias")
        time.sleep(0.2)
    todas.sort(key=lambda n: n["fecha"], reverse=True)
    enriquecer(todas)
    SALIDA.write_text(json.dumps({
        "actualizado": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "noticias": todas, "errores": errores,
    }, ensure_ascii=False, indent=1))
    tonos = {k: sum(n["tono"] == k for n in todas) for k in ("positiva", "negativa", "neutra")}
    print(f"Guardado {SALIDA}: {len(todas)} noticias {tonos}, {len(errores)} errores")


if __name__ == "__main__":
    main(sys.argv[1:])
