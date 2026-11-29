"""Puntuación de 0 a 100 según el documento «Criterios de oportunidad por dividendos».

50 puntos de seguridad del dividendo + 50 de precio. Si falta un dato, ese
criterio puntúa 0 y se anota en `faltan`, para que se vea en la web.

Revisión del comité (29-11-2026):
- Puntuación continua: entre tramos se interpola en línea recta, así un payout
  del 59,9 % y uno del 60,1 % ya no se llevan 4 puntos de diferencia. Los anclajes
  están en el centro de cada tramo original, de modo que las notas medias no cambian.
- Tendencia del beneficio a 3 años: si cae más de un 15 % resta 5 puntos de
  seguridad, y si cae más de un 30 % resta 10.
- Cuchillo que cae: con una caída de más del 40 % desde máximos, la caída no
  suma puntos y el valor se marca para revisar.
- «Oportunidad fuerte» exige además una rentabilidad mínima del 2 %.
- Regla Chowder (rentabilidad + crecimiento del dividendo a 5 años ≥ 12 %,
  ≥ 8 % en utilities y REITs) como señal adicional.
"""
from __future__ import annotations

# Filtros del universo (aprobados el 29-11-2026)
CAPITALIZACION_MIN = 2_000_000_000
ANIOS_MIN = 5
RENTABILIDAD_MIN = 0.015
SEGURIDAD_TRAMPA = 30
RENTABILIDAD_MIN_FUERTE = 0.02
CAIDA_CUCHILLO = 0.40


def _escala(valor, tramos, por_defecto=0):
    """Escala por tramos (se mantiene para datos discretos de los ETFs)."""
    if valor is None:
        return None
    for cond, pts in tramos:
        if cond(valor):
            return pts
    return por_defecto


def _lineal(valor, anclas):
    """Interpolación lineal entre anclas [(x, puntos)] ordenadas por x.

    Fuera del rango se mantiene el valor del extremo.
    """
    if valor is None:
        return None
    if valor <= anclas[0][0]:
        return float(anclas[0][1])
    for (x0, y0), (x1, y1) in zip(anclas, anclas[1:]):
        if valor <= x1:
            return y0 + (y1 - y0) * (valor - x0) / (x1 - x0)
    return float(anclas[-1][1])


def _sumar(partes: dict, faltan: list) -> float:
    total = 0.0
    for nombre, pts in partes.items():
        if pts is None:
            faltan.append(nombre)
        else:
            total += pts
    return total


def puntos_payout(v, reit=False):
    if reit:
        return _lineal(v, [(0.65, 10), (0.80, 6), (0.90, 3), (1.00, 0)])
    return _lineal(v, [(0.50, 10), (0.675, 6), (0.825, 3), (0.95, 0)])


def puntos_cobertura(v, utility=False):
    if utility:  # dividendos / flujo de caja operativo
        return _lineal(v, [(0.33, 15), (0.475, 10), (0.625, 4), (0.75, 0)])
    return _lineal(v, [(0.50, 15), (0.70, 10), (0.90, 4), (1.05, 0)])


def puntos_deuda(v, intensivo=False):
    """Deuda neta / EBITDA. Utilities y REITs financian sus activos con deuda
    por la naturaleza del negocio (5-6 veces es lo normal), así que tienen su escala."""
    if intensivo:
        return _lineal(v, [(4.0, 10), (5.0, 6), (6.0, 3), (7.0, 0)])
    return _lineal(v, [(1.5, 10), (2.5, 6), (3.5, 3), (4.5, 0)])


def puntos_historial(anios):
    return _lineal(anios, [(5, 2), (12, 5), (19.5, 7), (27, 10)])


def puntos_crecimiento(v):
    return _lineal(v, [(-0.01, 0), (0.015, 1), (0.05, 3), (0.08, 5)])


def penalizacion_tendencia(v):
    """Puntos que se restan a la seguridad si el beneficio por acción cae en 3 años."""
    if v is None:
        return 0
    if v < -0.30:
        return -10
    if v < -0.15:
        return -5
    return 0


def _ratio(a, b):
    if a is None or b is None or b <= 0:
        return None
    return a / b


def puntos_rentabilidad_relativa(ratio, maximo=25):
    base = _lineal(ratio, [(0.85, 0), (0.95, 4), (1.05, 10), (1.175, 18), (1.30, 25)])
    return None if base is None else base * maximo / 25


def puntos_per(ratio):
    return _lineal(ratio, [(0.75, 15), (0.85, 10), (0.95, 5), (1.05, 0)])


def puntos_caida(caida, maximo=10):
    if caida is None:
        return None
    if caida > CAIDA_CUCHILLO:
        return 0.0  # cuchillo que cae: no se premia
    return _lineal(caida, [(0.025, 0), (0.10, 3), (0.20, 7), (0.30, 10)]) * maximo / 10


def es_chowder(m: dict, intensivo: bool) -> bool | None:
    r, c = m.get("rentabilidad"), m.get("crecimiento_5a")
    if r is None or c is None:
        return None
    return bool(r + c >= (0.08 if intensivo else 0.12))


def avisos_de(m: dict) -> list[str]:
    avisos = []
    if (m.get("caida_maximo") or 0) > CAIDA_CUCHILLO:
        avisos.append("cuchillo")
    t = m.get("tendencia_bpa")
    if t is not None and t < -0.15:
        avisos.append("beneficio_cayendo")
    return avisos


def etiqueta(total, seguridad, rentabilidad=None, avisos=()):
    if seguridad < SEGURIDAD_TRAMPA:
        return "posible_trampa"
    if total >= 75:
        if "cuchillo" in avisos or (rentabilidad is not None and rentabilidad < RENTABILIDAD_MIN_FUERTE):
            return "interesante"
        return "oportunidad_fuerte"
    if total >= 60:
        return "interesante"
    return "vigilar"


def puntuar_accion(datos: dict, m: dict) -> dict:
    reit = datos["tipo"] == "reit"
    intensivo = reit or datos.get("sector") == "Utilities"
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
        seg["deuda"] = puntos_deuda(m.get("deuda_ebitda"), intensivo)
    pre = {
        "rentabilidad_relativa": puntos_rentabilidad_relativa(_ratio(m.get("rentabilidad"), m.get("rentabilidad_media_5a"))),
        "per_relativo": puntos_per(_ratio(m.get("per"), m.get("per_mediano_5a"))),
        "caida_maximo": puntos_caida(m.get("caida_maximo")),
    }
    return _resultado(seg, pre, faltan, m, intensivo, penalizacion_tendencia(m.get("tendencia_bpa")))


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
    return _resultado(seg, pre, faltan, m, False, 0)


def _resultado(seg, pre, faltan, m, intensivo, penalizacion):
    s = max(0.0, _sumar(seg, faltan) + penalizacion)
    p = _sumar(pre, faltan)
    s, p = round(s), round(p)
    total = s + p
    avisos = avisos_de(m)
    detalle = {k: (None if v is None else round(v, 1)) for k, v in {**seg, **pre}.items()}
    if penalizacion:
        detalle["tendencia_beneficio"] = penalizacion
    return {
        "seguridad": s,
        "precio": p,
        "total": total,
        "etiqueta": etiqueta(total, s, m.get("rentabilidad"), avisos),
        "detalle": detalle,
        "faltan": faltan,
        "avisos": avisos,
        "chowder": es_chowder(m, intensivo),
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
