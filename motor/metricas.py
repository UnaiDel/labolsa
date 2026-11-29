"""Cálculo de métricas a partir de los datos brutos normalizados.

Funciones puras: reciben pandas Series / dicts y devuelven números (o None si
falta el dato). No hacen llamadas de red, así se pueden probar sin internet.

Formato de los datos brutos de un valor (lo produce descarga.py):
    {
      "ticker", "nombre", "tipo": "accion" | "reit" | "etf", "sector",
      "financiera": bool, "capitalizacion", "precio", "maximo_52s",
      "dividendos": Series(fecha -> importe por acción),
      "precios": Series(fecha -> cierre diario, 5 años),
      "anual": [ {"fecha", "bpa", "beneficio", "fcf", "dividendos_pagados",
                  "ebitda", "deuda_neta", "ffo", "acciones"} ... ]  (más reciente primero)
      # solo ETFs:
      "comision", "patrimonio", "anio_inicio"
    }
"""
from __future__ import annotations

import math
from datetime import date

import pandas as pd


def _ok(x):
    return x is not None and not (isinstance(x, float) and math.isnan(x))


def dividendos_anuales(divs: pd.Series, hoy: date | None = None) -> pd.Series:
    """Suma de dividendos por año natural, solo años completos."""
    if divs is None or divs.empty:
        return pd.Series(dtype=float)
    hoy = hoy or date.today()
    idx = pd.to_datetime(divs.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    s = pd.Series(divs.values, index=idx)
    anual = s.groupby(s.index.year).sum()
    return anual[anual.index < hoy.year]


def _serie(divs: pd.Series) -> pd.Series:
    idx = pd.to_datetime(divs.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    return pd.Series(divs.values, index=idx)


def anios_subiendo(divs: pd.Series, hoy: date | None = None) -> int:
    """Años naturales seguidos (hasta el último completo) en que la empresa subió el dividendo.

    Un año cuenta como subida si sube la suma anual o si sube el pago más alto
    del año. Así no fallan los casos en que un pago cae en otro año por
    calendario (por ejemplo, 13 pagos mensuales un año y 11 el siguiente).
    La racha solo se rompe si ambas cosas bajan más de un 1 %.
    """
    anual = dividendos_anuales(divs, hoy)
    if len(anual) < 2:
        return 0
    hoy = hoy or date.today()
    s = _serie(divs)
    maximo = s[s.index.year < hoy.year].groupby(s.index.year[s.index.year < hoy.year]).max()
    anios = sorted(anual.index)
    racha = 0
    for i in range(len(anios) - 1, 0, -1):
        a, b = anios[i], anios[i - 1]
        if b != a - 1 or anual[a] <= 0:
            break  # un año sin pagos rompe la racha
        sube = anual[a] > anual[b] * 1.001 or maximo[a] > maximo[b] * 1.001
        cae = anual[a] < anual[b] * 0.99 and maximo[a] < maximo[b] * 0.99
        if sube:
            racha += 1
        elif cae:
            break
    return racha


def crecimiento_dividendo_5a(divs: pd.Series, hoy: date | None = None):
    """Crecimiento medio anual (CAGR) del dividendo en los últimos 5 años completos."""
    anual = dividendos_anuales(divs, hoy).sort_index()
    if len(anual) < 6:
        return None
    fin, ini = anual.iloc[-1], anual.iloc[-6]
    if ini <= 0 or fin <= 0:
        return None
    return (fin / ini) ** (1 / 5) - 1


def dividendo_12m(divs: pd.Series, en: pd.Timestamp) -> float:
    if divs is None or divs.empty:
        return 0.0
    idx = pd.to_datetime(divs.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    s = pd.Series(divs.values, index=idx)
    return float(s[(s.index > en - pd.Timedelta(days=365)) & (s.index <= en)].sum())


def serie_rentabilidad(divs: pd.Series, precios: pd.Series) -> pd.Series:
    """Rentabilidad por dividendo diaria (dividendos de los 12 meses previos / precio).

    Se muestrea semanalmente para que sea rápido.
    """
    if precios is None or precios.empty:
        return pd.Series(dtype=float)
    idx = pd.to_datetime(precios.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    p = pd.Series(precios.values, index=idx).resample("W").last().dropna()
    valores = {f: dividendo_12m(divs, f) / v for f, v in p.items() if v > 0}
    return pd.Series(valores)


def meses_de_pago(divs: pd.Series, hoy: date | None = None) -> list[int]:
    """Meses (1-12) en los que pagó dividendo en los últimos 12 meses."""
    if divs is None or divs.empty:
        return []
    fin = pd.Timestamp(hoy or date.today())
    idx = pd.to_datetime(divs.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    recientes = idx[(idx > fin - pd.Timedelta(days=365)) & (idx <= fin)]
    return sorted({int(f.month) for f in recientes})


def rentabilidad_actual(divs, precio, hoy=None):
    if not _ok(precio) or precio <= 0:
        return None
    hoy = pd.Timestamp(hoy or date.today())
    d = dividendo_12m(divs, hoy)
    return d / precio if d > 0 else None


def rentabilidad_media_5a(divs, precios):
    """Media de la rentabilidad por dividendo en los 5 años de precios disponibles.

    Se descarta el primer año de la serie porque su ventana de 12 meses de
    dividendos aún está incompleta.
    """
    serie = serie_rentabilidad(divs, precios)
    if serie.empty:
        return None
    inicio = serie.index.min() + pd.Timedelta(days=365)
    serie = serie[serie.index >= inicio]
    serie = serie[serie > 0]
    if len(serie) < 52:
        return None
    return float(serie.mean())


def per_actual(precio, anual):
    if not anual or not _ok(precio):
        return None
    bpa = anual[0].get("bpa")
    if not _ok(bpa) or bpa <= 0:
        return None
    return precio / bpa


def per_mediano_historico(precios: pd.Series, anual, campo="bpa"):
    """PER en cada cierre fiscal (precio de ese día / BPA del año) y su mediana.

    Con `campo="ffo_por_accion"` sirve para el precio/FFO de las REITs.
    """
    if precios is None or precios.empty or not anual:
        return None
    idx = pd.to_datetime(precios.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    p = pd.Series(precios.values, index=idx).sort_index()
    ratios = []
    for fila in anual:
        valor = fila.get(campo)
        f = pd.Timestamp(fila["fecha"])
        if not _ok(valor) or valor <= 0:
            continue
        previos = p[p.index <= f]
        if previos.empty:
            continue
        ratios.append(previos.iloc[-1] / valor)
    if len(ratios) < 2:
        return None
    return float(pd.Series(ratios).median())


def tendencia(anual, campo="bpa", anios=3):
    """Variación del BPA (o FFO por acción) del último año frente al de hace `anios`.

    Si el valor antiguo es negativo o cero no se puede calcular una variación con sentido.
    """
    validos = [f.get(campo) for f in anual]
    if len(validos) <= anios - 1 or len(validos) < 3:
        return None
    reciente, antiguo = validos[0], validos[min(anios, len(validos) - 1)]
    if not _ok(reciente) or not _ok(antiguo) or antiguo <= 0:
        return None
    return reciente / antiguo - 1


def ffo_por_accion(fila):
    ffo, acc = fila.get("ffo"), fila.get("acciones")
    if _ok(ffo) and _ok(acc) and acc > 0:
        return ffo / acc
    return None


def calcular(datos: dict, hoy: date | None = None) -> dict:
    """Devuelve todas las métricas que usa la puntuación."""
    divs, precios, anual = datos.get("dividendos"), datos.get("precios"), datos.get("anual") or []
    precio = datos.get("precio")
    m = {
        "rentabilidad": rentabilidad_actual(divs, precio, hoy),
        "rentabilidad_media_5a": rentabilidad_media_5a(divs, precios),
        "anios_subiendo": anios_subiendo(divs, hoy),
        "crecimiento_5a": crecimiento_dividendo_5a(divs, hoy),
        "caida_maximo": None,
        "dividendo_12m": dividendo_12m(divs, pd.Timestamp(hoy or date.today())),
        "meses_pago": meses_de_pago(divs, hoy),
    }
    maximo = datos.get("maximo_52s")
    if _ok(maximo) and maximo > 0 and _ok(precio):
        m["caida_maximo"] = max(0.0, 1 - precio / maximo)

    if datos["tipo"] == "etf":
        return m

    ultimo = anual[0] if anual else {}
    beneficio, fcf, pagados = ultimo.get("beneficio"), ultimo.get("fcf"), ultimo.get("dividendos_pagados")
    pagados = abs(pagados) if _ok(pagados) else None

    if datos["tipo"] == "reit":
        for fila in anual:
            fila["ffo_por_accion"] = ffo_por_accion(fila)
        ffo = ultimo.get("ffo")
        m["payout"] = pagados / ffo if _ok(ffo) and ffo > 0 and pagados else None
        fpa = ultimo.get("ffo_por_accion")
        m["per"] = precio / fpa if _ok(fpa) and fpa > 0 and _ok(precio) else None
        m["per_mediano_5a"] = per_mediano_historico(precios, anual, "ffo_por_accion")
    else:
        m["payout"] = pagados / beneficio if _ok(beneficio) and beneficio > 0 and pagados else None
        m["per"] = per_actual(precio, anual)
        m["per_mediano_5a"] = per_mediano_historico(precios, anual)

    if datos.get("sector") == "Utilities":
        # Las utilities invierten más de lo que generan y lo financian con deuda,
        # así que su caja libre suele ser negativa. Se mide contra el flujo operativo.
        ocf = ultimo.get("flujo_operativo")
        m["cobertura_caja"] = pagados / ocf if _ok(ocf) and ocf > 0 and pagados else None
    else:
        m["cobertura_caja"] = pagados / fcf if _ok(fcf) and fcf > 0 and pagados else None
    m["tendencia_bpa"] = tendencia(anual, "ffo_por_accion" if datos["tipo"] == "reit" else "bpa")
    ebitda, deuda = ultimo.get("ebitda"), ultimo.get("deuda_neta")
    m["deuda_ebitda"] = deuda / ebitda if _ok(ebitda) and ebitda > 0 and _ok(deuda) else None

    # Payout medio de 3 años: sustituye a la deuda en bancos y aseguradoras.
    payouts = []
    for fila in anual[:3]:
        b, d = fila.get("beneficio"), fila.get("dividendos_pagados")
        if _ok(b) and b > 0 and _ok(d):
            payouts.append(abs(d) / b)
    m["payout_3a"] = sum(payouts) / len(payouts) if payouts else None
    return m
