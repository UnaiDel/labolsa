"""Puntuación de 0 a 100 según el documento «Criterios de oportunidad por dividendos».

50 puntos de seguridad del dividendo + 50 de precio. Si falta un dato, ese
criterio puntúa 0 y se anota en `faltan`, para que se vea en la web.
"""
from __future__ import annotations

# Filtros del universo (aprobados el 29-11-2026)
CAPITALIZACION_MIN = 2_000_000_000
ANIOS_MIN = 5
RENTABILIDAD_MIN = 0.015
SEGURIDAD_TRAMPA = 30


def _escala(valor, tramos, por_defecto=0):
    """tramos: [(condición, puntos)] evaluados en orden."""
    if valor is None:
        return None
    for cond, pts in tramos:
        if cond(valor):
            return pts
    return por_defecto


def _sumar(partes: dict, faltan: list) -> int:
    total = 0
    for nombre, pts in partes.items():
        if pts is None:
            faltan.append(nombre)
        else:
            total += pts
    return total


def puntos_payout(v, reit=False):
    if reit:
        return _escala(v, [(lambda x: x < 0.75, 10), (lambda x: x < 0.85, 6), (lambda x: x < 0.95, 3)])
    return _escala(v, [(lambda x: x < 0.60, 10), (lambda x: x < 0.75, 6), (lambda x: x < 0.90, 3)])


def puntos_cobertura(v, utility=False):
    if utility:  # dividendos / flujo de caja operativo
        return _escala(v, [(lambda x: x < 0.40, 15), (lambda x: x < 0.55, 10), (lambda x: x < 0.70, 4)])
    return _escala(v, [(lambda x: x < 0.60, 15), (lambda x: x < 0.80, 10), (lambda x: x <= 1.00, 4)])


def puntos_deuda(v, intensivo=False):
    """Deuda neta / EBITDA. Utilities y REITs financian sus activos con deuda
    por la naturaleza del negocio (5-6 veces es lo normal), así que tienen su escala."""
    if intensivo:
        return _escala(v, [(lambda x: x < 4.5, 10), (lambda x: x < 5.5, 6), (lambda x: x < 6.5, 3)])
    return _escala(v, [(lambda x: x < 2, 10), (lambda x: x < 3, 6), (lambda x: x < 4, 3)])


def puntos_historial(anios):
    return _escala(anios, [(lambda x: x >= 25, 10), (lambda x: x >= 15, 7), (lambda x: x >= 10, 5), (lambda x: x >= 5, 2)])


def puntos_crecimiento(v):
    return _escala(v, [(lambda x: x >= 0.07, 5), (lambda x: x >= 0.03, 3), (lambda x: x >= 0, 1)])


def _ratio(a, b):
    if a is None or b is None or b <= 0:
        return None
    return a / b


def puntos_rentabilidad_relativa(ratio, maximo=25):
    base = _escala(ratio, [(lambda x: x >= 1.25, 25), (lambda x: x >= 1.10, 18), (lambda x: x >= 1.00, 10), (lambda x: x >= 0.90, 4)])
    if base is None:
        return None
    return round(base * maximo / 25)


def puntos_per(ratio):
    return _escala(ratio, [(lambda x: x <= 0.80, 15), (lambda x: x <= 0.90, 10), (lambda x: x <= 1.00, 5)])


def puntos_caida(caida, maximo=10):
    base = _escala(caida, [(lambda x: x > 0.25, 10), (lambda x: x >= 0.15, 7), (lambda x: x >= 0.05, 3)])
    if base is None:
        return None
    return round(base * maximo / 10)


def etiqueta(total, seguridad):
    if seguridad < SEGURIDAD_TRAMPA:
        return "posible_trampa"
    if total >= 75:
        return "oportunidad_fuerte"
    if total >= 60:
        return "interesante"
    return "vigilar"


def puntuar_accion(datos: dict, m: dict) -> dict:
    reit = datos["tipo"] == "reit"
    faltan: list = []
    seg = {
        "payout": puntos_payout(m.get("payout"), reit),
        "cobertura_caja": puntos_cobertura(m.get("cobertura_caja"), datos.get("sector") == "Utilities"),
        "historial": puntos_historial(m.get("anios_subiendo")),
        "crecimiento": puntos_crecimiento(m.get("crecimiento_5a")),
    }
    if datos.get("financiera"):
        # Bancos y aseguradoras: el payout de 3 años sustituye a deuda/EBITDA.
        seg["deuda"] = puntos_payout(m.get("payout_3a"))
    else:
        intensivo = reit or datos.get("sector") == "Utilities"
        seg["deuda"] = puntos_deuda(m.get("deuda_ebitda"), intensivo)
    pre = {
        "rentabilidad_relativa": puntos_rentabilidad_relativa(_ratio(m.get("rentabilidad"), m.get("rentabilidad_media_5a"))),
        "per_relativo": puntos_per(_ratio(m.get("per"), m.get("per_mediano_5a"))),
        "caida_maximo": puntos_caida(m.get("caida_maximo")),
    }
    return _resultado(seg, pre, faltan)


def puntuar_etf(datos: dict, m: dict) -> dict:
    faltan: list = []
    anios_fondo = None
    if datos.get("anio_inicio"):
        from datetime import date
        anios_fondo = date.today().year - datos["anio_inicio"]
    seg = {
        "comision": _escala(datos.get("comision"), [(lambda x: x < 0.0010, 15), (lambda x: x <= 0.0035, 8)]),
        "historial_fondo": _escala(anios_fondo, [(lambda x: x >= 10, 10), (lambda x: x >= 5, 5)]),
        "tamano": _escala(datos.get("patrimonio"), [(lambda x: x > 5e9, 10), (lambda x: x > 1e9, 5)]),
        "crecimiento": _escala(m.get("crecimiento_5a"), [(lambda x: x >= 0.07, 15), (lambda x: x >= 0.03, 8)], 2),
    }
    pre = {
        "rentabilidad_relativa": puntos_rentabilidad_relativa(_ratio(m.get("rentabilidad"), m.get("rentabilidad_media_5a")), 35),
        "caida_maximo": puntos_caida(m.get("caida_maximo"), 15),
    }
    return _resultado(seg, pre, faltan)


def _resultado(seg, pre, faltan):
    s = _sumar(seg, faltan)
    p = _sumar(pre, faltan)
    total = s + p
    return {
        "seguridad": s,
        "precio": p,
        "total": total,
        "etiqueta": etiqueta(total, s),
        "detalle": {**seg, **pre},
        "faltan": faltan,
    }


def pasa_filtros(datos: dict, m: dict) -> tuple[bool, str | None]:
    """Filtros del universo. Devuelve (pasa, motivo_si_no)."""
    rent = m.get("rentabilidad")
    if rent is None or rent < RENTABILIDAD_MIN:
        return False, "rentabilidad < 1,5 %"
    if datos["tipo"] == "etf":
        return True, None
    cap = datos.get("capitalizacion")
    if cap is None or cap < CAPITALIZACION_MIN:
        return False, "capitalización < 2.000 M$"
    if (m.get("anios_subiendo") or 0) < ANIOS_MIN:
        return False, "menos de 5 años subiendo el dividendo"
    return True, None


def puntuar(datos: dict, m: dict) -> dict:
    return puntuar_etf(datos, m) if datos["tipo"] == "etf" else puntuar_accion(datos, m)
