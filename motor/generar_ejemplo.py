"""Genera datos/ranking.json con empresas INVENTADAS para ver la web sin internet.

Los tickers (EJA, EJB...) no existen. En cuanto el motor real se ejecute,
este archivo se sobrescribe con datos de verdad.
"""
import json
import random

import pandas as pd

import ejecutar

random.seed(7)
FECHAS = pd.bdate_range("2020-11-01", "2026-11-27")
SECTORES = ["Consumo básico", "Salud", "Industria", "Tecnología", "Energía", "Utilities", "Financiero"]


def divs(base, crece, inicio, meses):
    s = {}
    for a in range(inicio, 2027):
        for m in meses:
            if a == 2026 and m > 11:
                continue
            s[pd.Timestamp(a, m, 10)] = base * (1 + crece) ** (a - inicio)
    return pd.Series(s)


def falso(ticker, esperado):
    r = random.Random(ticker)
    tipo = esperado
    meses = list(range(1, 13)) if tipo == "reit" else [r.choice([[1, 4, 7, 10], [2, 5, 8, 11], [3, 6, 9, 12]])][0]
    crece = r.uniform(0.01, 0.10)
    base = r.uniform(0.1, 0.6) if tipo != "reit" else r.uniform(0.15, 0.3)
    d = divs(base, crece, r.choice([1995, 2005, 2012, 2017]), meses)
    anual_div = d[d.index.year == 2025].sum()
    rent_media = r.uniform(0.02, 0.05)
    precio_medio = anual_div / rent_media
    precio = precio_medio * r.uniform(0.7, 1.2)
    precios = pd.Series([precio_medio * (1 + 0.1 * r.uniform(-1, 1)) for _ in FECHAS], index=FECHAS)
    precios.iloc[-1] = precio
    datos = {
        "ticker": ticker, "nombre": f"Empresa de ejemplo {ticker}", "tipo": tipo,
        "sector": "ETF" if tipo == "etf" else ("Inmobiliario" if tipo == "reit" else r.choice(SECTORES)),
        "financiera": False, "capitalizacion": r.uniform(3e9, 3e11),
        "precio": precio, "maximo_52s": max(precio, precio_medio) * r.uniform(1.0, 1.3),
        "dividendos": d, "precios": precios,
    }
    if tipo == "etf":
        datos.update(comision=r.choice([0.0006, 0.0008, 0.0035, 0.006]), patrimonio=r.uniform(5e8, 7e10), anio_inicio=r.choice([2006, 2011, 2016, 2020]))
        datos["anual"] = []
    else:
        acciones = 1e9
        bpa = anual_div / r.uniform(0.4, 1.1)
        per_medio = precio_medio / bpa
        datos["anual"] = [{
            "fecha": f"{a}-12-31", "bpa": bpa, "beneficio": bpa * acciones,
            "fcf": anual_div * acciones / r.uniform(0.4, 1.1), "dividendos_pagados": -anual_div * acciones,
            "ebitda": bpa * acciones * 2, "deuda_neta": bpa * acciones * 2 * r.uniform(0.5, 4.5),
            "ffo": anual_div * acciones / r.uniform(0.65, 1.0), "acciones": acciones,
        } for a in (2025, 2024, 2023, 2022)]
        _ = per_medio
    return datos


if __name__ == "__main__":
    lista = [f"EJ{c}" for c in "ABCDEFGHIJKLMNOPQR"]
    tipos = {t: "accion" for t in lista}
    for t in ("EJP", "EJQ"):
        tipos[t] = "reit"
    for t in ("ETFA", "ETFB", "ETFC"):
        tipos[t] = "etf"
    import universo
    universo.todos = lambda: list(tipos.items())
    salida = ejecutar.main([], descargar=falso)
    salida["ejemplo"] = True
    ejecutar.SALIDA.write_text(json.dumps(salida, ensure_ascii=False, indent=1))
