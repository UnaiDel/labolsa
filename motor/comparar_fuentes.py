"""Compara Yahoo Finance con otras fuentes gratuitas para ver si sus datos coinciden.

Fuentes:
- Yahoo Finance (yfinance): la que usa el motor.
- Stooq: cierres diarios, sin clave.
- SEC EDGAR: los datos oficiales que las empresas de EE. UU. presentan a la SEC (10-K), sin clave.
- Financial Modeling Prep: solo si existe la variable de entorno FMP_API_KEY (plan gratuito).

Uso:
    python comparar_fuentes.py            # cartera + muestra del universo
    python comparar_fuentes.py KO PEP O   # solo esos
Escribe un informe en Markdown por la salida estándar (y en $GITHUB_STEP_SUMMARY si existe).
"""
from __future__ import annotations

import io
import json
import os
import sys
import time

import pandas as pd
import requests
import yfinance as yf

import universo

UA = {"User-Agent": "labolsa-dividendos research bot admin@labolsa.invalid"}
MUESTRA = "KO PEP JNJ PG MCD ABT KMB GIS PRU O MAIN NKE XOM CVX ABBV TXN HD LOW ADP ITW NEE DUK SO AWK VICI PLD MSFT AAPL NVDA META".split()


def pct(a, b):
    if a is None or b is None or b == 0:
        return None
    return (a / b - 1) * 100


# ---------- Yahoo ----------
def yahoo(t):
    tk = yf.Ticker(t)
    precio = float(tk.history(period="5d")["Close"].iloc[-1])
    cuenta, caja = tk.income_stmt, tk.cashflow

    def ultimo(df, filas):
        if df is None or df.empty:
            return None, None
        col = sorted(df.columns)[-1]
        for f in filas:
            if f in df.index and pd.notna(df.loc[f, col]):
                return float(df.loc[f, col]), pd.Timestamp(col).date()
        return None, None

    bpa, fecha = ultimo(cuenta, ["Diluted EPS"])
    ocf, _ = ultimo(caja, ["Operating Cash Flow"])
    div, _ = ultimo(caja, ["Cash Dividends Paid", "Common Stock Dividend Paid"])
    d = tk.dividends
    if getattr(d.index, "tz", None) is not None:
        d.index = d.index.tz_localize(None)
    anio = pd.Timestamp.today().year - 1
    dps = float(d[d.index.year == anio].sum()) if len(d) else None
    return {"precio": precio, "bpa": bpa, "ocf": ocf, "div_pagados": abs(div) if div else None,
            "fecha_cuentas": str(fecha) if fecha else None, "dps_anio": dps, "anio": anio}


# ---------- Stooq ----------
def stooq(t):
    simbolo = t.lower().replace(".", "-") + ".us"
    r = requests.get(f"https://stooq.com/q/d/l/?s={simbolo}&i=d", headers=UA, timeout=20)
    if r.status_code != 200 or not r.text.startswith("Date"):
        raise RuntimeError(f"Stooq no devolvió CSV ({r.status_code}): {r.text[:60]!r}")
    df = pd.read_csv(io.StringIO(r.text))
    return {"precio": float(df["Close"].iloc[-1]), "fecha": df["Date"].iloc[-1]}


# ---------- SEC EDGAR ----------
_CIK = None


def cik(t):
    global _CIK
    if _CIK is None:
        datos = requests.get("https://www.sec.gov/files/company_tickers.json", headers=UA, timeout=30).json()
        _CIK = {v["ticker"].upper(): int(v["cik_str"]) for v in datos.values()}
    return _CIK.get(t.upper().replace(".", "-"))


def sec(t):
    c = cik(t)
    if not c:
        raise RuntimeError("no está en la SEC (¿extranjera o ETF?)")
    hechos = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{c:010d}.json", headers=UA, timeout=30).json()
    gaap = hechos.get("facts", {}).get("us-gaap", {})

    def anual(conceptos, unidad, fecha=None):
        for con in conceptos:
            filas = gaap.get(con, {}).get("units", {}).get(unidad, [])
            filas = [f for f in filas if f.get("form") == "10-K" and f.get("fp") == "FY" and "start" in f
                     and 330 <= (pd.Timestamp(f["end"]) - pd.Timestamp(f["start"])).days <= 380]
            if fecha:
                filas = [f for f in filas if abs((pd.Timestamp(f["end"]) - pd.Timestamp(fecha)).days) <= 10]
            if filas:
                f = max(filas, key=lambda f: (f["end"], f.get("filed", "")))
                return float(f["val"]), f["end"]
        return None, None

    time.sleep(0.15)  # la SEC pide no pasar de 10 peticiones por segundo
    return {
        "bpa": anual(["EarningsPerShareDiluted"], "USD/shares"),
        "ocf": anual(["NetCashProvidedByUsedInOperatingActivities"], "USD"),
        "div_pagados": anual(["PaymentsOfDividendsCommonStock", "PaymentsOfDividends"], "USD"),
        "dps": anual(["CommonStockDividendsPerShareDeclared", "CommonStockDividendsPerShareCashPaid"], "USD/shares"),
    }


# ---------- FMP (opcional) ----------
def fmp(t):
    clave = os.environ.get("FMP_API_KEY")
    if not clave:
        return None
    r = requests.get(f"https://financialmodelingprep.com/stable/quote?symbol={t}&apikey={clave}", timeout=20).json()
    return {"precio": float(r[0]["price"])} if r else None


def comparar(t):
    fila = {"ticker": t}
    try:
        y = yahoo(t)
    except Exception as e:
        return {**fila, "error": f"Yahoo: {e}"}
    fila["yahoo"] = y
    for nombre, f in (("stooq", stooq), ("fmp", fmp)):
        try:
            fila[nombre] = f(t)
        except Exception as e:
            fila[nombre] = {"error": str(e)[:120]}
    try:
        s = sec(t)
        # Repetimos la consulta alineada con el cierre fiscal que usa Yahoo.
        fila["sec"] = {k: v[0] for k, v in s.items()}
        fila["sec_fecha"] = s["bpa"][1]
    except Exception as e:
        fila["sec"] = {"error": str(e)[:120]}
    fila["dif"] = {
        "precio_stooq": pct(y["precio"], (fila.get("stooq") or {}).get("precio")),
        "precio_fmp": pct(y["precio"], (fila.get("fmp") or {}).get("precio")),
        "bpa_sec": pct(y["bpa"], fila["sec"].get("bpa")),
        "ocf_sec": pct(y["ocf"], fila["sec"].get("ocf")),
        "div_pagados_sec": pct(y["div_pagados"], fila["sec"].get("div_pagados")),
    }
    return fila


def fmt(x):
    return "–" if x is None else f"{x:+.1f} %"


def informe(filas):
    lineas = ["# Comparación de fuentes gratuitas", "",
              "Diferencia de Yahoo respecto a cada fuente (0 % = coinciden). Cuentas: último ejercicio anual.", "",
              "| Valor | Precio vs Stooq | Precio vs FMP | BPA vs SEC | Flujo operativo vs SEC | Dividendos pagados vs SEC | Fecha cuentas Yahoo / SEC |",
              "|---|---|---|---|---|---|---|"]
    resumen = {k: [] for k in ("precio_stooq", "precio_fmp", "bpa_sec", "ocf_sec", "div_pagados_sec")}
    for f in filas:
        if "error" in f:
            lineas.append(f"| {f['ticker']} | {f['error']} | | | | | |")
            continue
        d = f["dif"]
        for k, v in d.items():
            if v is not None:
                resumen[k].append(abs(v))
        lineas.append(f"| {f['ticker']} | {fmt(d['precio_stooq'])} | {fmt(d['precio_fmp'])} | {fmt(d['bpa_sec'])} | "
                      f"{fmt(d['ocf_sec'])} | {fmt(d['div_pagados_sec'])} | {f['yahoo']['fecha_cuentas']} / {f.get('sec_fecha') or '–'} |")
    lineas += ["", "## Resumen", "", "| Dato | Comparados | Coinciden (±1 %) | Coinciden (±5 %) |", "|---|---|---|---|"]
    nombres = {"precio_stooq": "Precio vs Stooq", "precio_fmp": "Precio vs FMP", "bpa_sec": "BPA vs SEC",
               "ocf_sec": "Flujo operativo vs SEC", "div_pagados_sec": "Dividendos pagados vs SEC"}
    for k, v in resumen.items():
        if v:
            lineas.append(f"| {nombres[k]} | {len(v)} | {sum(x <= 1 for x in v)} | {sum(x <= 5 for x in v)} |")
        else:
            lineas.append(f"| {nombres[k]} | 0 | – | – |")
    errores = [(f["ticker"], n, f[n]["error"]) for f in filas for n in ("stooq", "fmp", "sec")
               if isinstance(f.get(n), dict) and "error" in f[n]]
    if errores:
        lineas += ["", "## Avisos", ""] + [f"- {t} ({n}): {e}" for t, n, e in errores[:40]]
    return "\n".join(lineas)


def main(args):
    lista = args or list(dict.fromkeys(MUESTRA + [t for t in universo.CARTERA if "." not in t]))
    filas = [comparar(t) for t in lista]
    md = informe(filas)
    print(md)
    resumen = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumen:
        with open(resumen, "a") as fh:
            fh.write(md + "\n")
    with open("comparacion.json", "w") as fh:
        json.dump(filas, fh, default=str, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(sys.argv[1:])
