"""Descarga de datos desde Yahoo Finance (librería yfinance) y normalización.

Es la única parte que necesita internet. Devuelve el formato descrito en
metricas.py para que el resto del motor no dependa de la fuente.
"""
from __future__ import annotations

import math
import time
from datetime import datetime, timezone

import pandas as pd
import yfinance as yf

FILAS = {
    "bpa": ["Diluted EPS", "Basic EPS"],
    "beneficio": ["Net Income Common Stockholders", "Net Income"],
    "ebitda": ["EBITDA", "Normalized EBITDA"],
    "fcf": ["Free Cash Flow"],
    "flujo_operativo": ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"],
    "dividendos_pagados": ["Cash Dividends Paid", "Common Stock Dividend Paid"],
    "amortizacion": ["Depreciation And Amortization", "Depreciation Amortization Depletion"],
    "ganancia_venta_activos": ["Gain On Sale Of Ppe", "Gain On Sale Of Business"],
    "deuda_neta": ["Net Debt"],
    "deuda_total": ["Total Debt"],
    "caja": ["Cash And Cash Equivalents"],
    "acciones": ["Diluted Average Shares", "Ordinary Shares Number", "Share Issued"],
}


def _fila(df: pd.DataFrame, nombres, col):
    if df is None or df.empty:
        return None
    for n in nombres:
        if n in df.index:
            v = df.loc[n, col] if col in df.columns else None
            if v is not None and not (isinstance(v, float) and math.isnan(v)):
                return float(v)
    return None


def _anual(t: yf.Ticker, reit: bool):
    cuenta, caja, balance = t.income_stmt, t.cashflow, t.balance_sheet
    if cuenta is None or cuenta.empty:
        return []
    filas = []
    for col in sorted(cuenta.columns, reverse=True):
        f = {"fecha": pd.Timestamp(col).date().isoformat()}
        for clave in ("bpa", "beneficio", "ebitda"):
            f[clave] = _fila(cuenta, FILAS[clave], col)
        f["acciones"] = _fila(cuenta, FILAS["acciones"], col) or _fila(balance, FILAS["acciones"], col)
        for clave in ("fcf", "flujo_operativo", "dividendos_pagados", "amortizacion", "ganancia_venta_activos"):
            f[clave] = _fila(caja, FILAS[clave], col)
        deuda = _fila(balance, FILAS["deuda_neta"], col)
        if deuda is None:
            total, efectivo = _fila(balance, FILAS["deuda_total"], col), _fila(balance, FILAS["caja"], col)
            if total is not None:
                deuda = total - (efectivo or 0)
        f["deuda_neta"] = deuda
        if reit and f["beneficio"] is not None and f["amortizacion"] is not None:
            # FFO aproximado = beneficio + amortizaciones - plusvalías por venta de inmuebles.
            # Yahoo no publica el AFFO; el FFO es la mejor aproximación gratuita.
            f["ffo"] = f["beneficio"] + f["amortizacion"] - (f["ganancia_venta_activos"] or 0)
        filas.append(f)
    return filas


def _tipo(info: dict, esperado: str) -> str:
    if info.get("quoteType") == "ETF":
        return "etf"
    if (info.get("industry") or "").upper().startswith("REIT") or info.get("sector") == "Real Estate":
        return "reit"
    return "accion" if esperado != "etf" else "etf"


def descargar(ticker: str, esperado: str) -> dict:
    t = yf.Ticker(ticker)
    info = t.info or {}
    tipo = _tipo(info, esperado)
    precios = t.history(period="6y", auto_adjust=False)["Close"]
    precio = info.get("regularMarketPrice") or info.get("currentPrice") or (float(precios.iloc[-1]) if len(precios) else None)
    datos = {
        "ticker": ticker,
        "nombre": info.get("longName") or info.get("shortName") or ticker,
        "tipo": tipo,
        "sector": info.get("sector") or ("ETF" if tipo == "etf" else None),
        "industria": info.get("industry"),
        "financiera": info.get("sector") == "Financial Services",
        "capitalizacion": info.get("marketCap"),
        "precio": precio,
        "maximo_52s": info.get("fiftyTwoWeekHigh"),
        "dividendos": t.dividends,
        "precios": precios,
        "anual": [] if tipo == "etf" else _anual(t, tipo == "reit"),
    }
    if tipo == "etf":
        comision = info.get("netExpenseRatio")
        datos["comision"] = comision / 100 if comision is not None else None  # Yahoo lo da en %
        datos["patrimonio"] = info.get("totalAssets")
        inicio = info.get("fundInceptionDate")
        datos["anio_inicio"] = datetime.fromtimestamp(inicio, timezone.utc).year if inicio else None
    return datos


def descargar_con_reintentos(ticker, esperado, intentos=3, pausa=2.0):
    ultimo = None
    for i in range(intentos):
        try:
            return descargar(ticker, esperado)
        except Exception as e:  # yfinance lanza errores variados ante límites de Yahoo
            ultimo = e
            time.sleep(pausa * (i + 1))
    raise ultimo
