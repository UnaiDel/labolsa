import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ejecutar  # noqa: E402
import metricas  # noqa: E402
import puntuacion  # noqa: E402

HOY = date(2026, 11, 29)


def dividendos_trimestrales(inicio=2005, base=0.25, crece=0.06, hasta=2026):
    filas = {}
    for anio in range(inicio, hasta + 1):
        d = base * (1 + crece) ** (anio - inicio)
        for mes in (3, 6, 9, 12):
            if anio == hasta and mes == 12:
                continue
            filas[pd.Timestamp(anio, mes, 15)] = d
    return pd.Series(filas)


def test_ejemplo_del_documento_da_74():
    """Empresa X del documento de criterios."""
    datos = {"tipo": "accion", "financiera": False}
    m = {
        "payout": 0.55, "cobertura_caja": 0.70, "deuda_ebitda": 2.5,
        "anios_subiendo": 30, "crecimiento_5a": 0.06,
        "rentabilidad": 0.036, "rentabilidad_media_5a": 0.030,
        "per": 17, "per_mediano_5a": 20, "caida_maximo": 0.18,
    }
    r = puntuacion.puntuar(datos, m)
    # Con puntuación continua: seguridad 38,5 -> 39 y precio 35,6 -> 36 (antes 39 y 35).
    assert (r["seguridad"], r["precio"], r["total"]) == (39, 36, 75)
    assert r["etiqueta"] == "oportunidad_fuerte"
    assert r["faltan"] == []


def test_trampa_de_dividendo():
    datos = {"tipo": "accion", "financiera": False}
    m = {"payout": 1.2, "cobertura_caja": 1.3, "deuda_ebitda": 5, "anios_subiendo": 6,
         "crecimiento_5a": 0.01, "rentabilidad": 0.09, "rentabilidad_media_5a": 0.05,
         "per": 8, "per_mediano_5a": 15, "caida_maximo": 0.4}
    r = puntuacion.puntuar(datos, m)
    assert r["precio"] == 50 and r["seguridad"] < 30
    assert r["etiqueta"] == "posible_trampa"


def test_anios_subiendo_y_crecimiento():
    divs = dividendos_trimestrales()
    assert metricas.anios_subiendo(divs, HOY) == 20  # 2005..2025: 20 subidas
    assert abs(metricas.crecimiento_dividendo_5a(divs, HOY) - 0.06) < 1e-9


def test_racha_se_rompe_con_recorte():
    divs = dividendos_trimestrales()
    divs[(divs.index.year == 2020)] *= 0.5
    # 2020 recorta; 2021 sube respecto a 2020 y siguen subiendo hasta 2025 => 5
    assert metricas.anios_subiendo(divs, HOY) == 5


def test_rentabilidad_actual_y_media():
    divs = dividendos_trimestrales(base=0.5, crece=0.0)  # 2 $/año
    fechas = pd.bdate_range("2020-11-01", "2026-11-27")
    precios = pd.Series(50.0, index=fechas)
    assert abs(metricas.rentabilidad_actual(divs, 50.0, HOY) - 0.04) < 1e-9
    assert abs(metricas.rentabilidad_media_5a(divs, precios) - 0.04) < 0.002


def test_etf_puntua_sin_balances():
    datos = {"tipo": "etf", "comision": 0.0006, "patrimonio": 6e10, "anio_inicio": 2011}
    m = {"rentabilidad": 0.040, "rentabilidad_media_5a": 0.035, "crecimiento_5a": 0.10, "caida_maximo": 0.08}
    r = puntuacion.puntuar(datos, m)
    assert r["seguridad"] == 50
    esperado = (10 + 8 * (40 / 35 - 1.05) / 0.125) * 35 / 25 + (3 * (0.08 - 0.025) / 0.075) * 15 / 10
    assert r["precio"] == round(esperado)


def test_filtros():
    m = {"rentabilidad": 0.03, "anios_subiendo": 4}
    assert puntuacion.pasa_filtros({"tipo": "accion", "capitalizacion": 5e9}, m) == (False, "menos de 5 años subiendo el dividendo")
    m["anios_subiendo"] = 5
    assert puntuacion.pasa_filtros({"tipo": "accion", "capitalizacion": 5e9}, m) == (True, None)


def test_motor_completo_sin_internet(tmp_path, monkeypatch):
    fechas = pd.bdate_range("2020-11-01", "2026-11-27")
    precios = pd.Series(100.0, index=fechas)

    def falso(ticker, esperado):
        return {
            "ticker": ticker, "nombre": ticker, "tipo": "reit" if ticker == "O" else "accion",
            "sector": "x", "financiera": False, "capitalizacion": 5e10,
            "precio": 80.0, "maximo_52s": 100.0,
            "dividendos": dividendos_trimestrales(), "precios": precios,
            "anual": [{"fecha": f"{a}-12-31", "bpa": 5.0, "beneficio": 5e9, "fcf": 6e9,
                       "dividendos_pagados": -3e9, "ebitda": 1e10, "deuda_neta": 1.5e10,
                       "ffo": 6e9, "acciones": 1e9} for a in (2025, 2024, 2023, 2022)],
        }

    monkeypatch.setattr(ejecutar, "SALIDA", tmp_path / "ranking.json")
    salida = ejecutar.main(["KO", "O"], descargar=falso)
    assert len(salida["valores"]) == 2 and not salida["errores"]
    assert (tmp_path / "ranking.json").exists()
    for v in salida["valores"]:
        assert v["en_universo"] and 0 <= v["total"] <= 100


def test_racha_con_pagos_mensuales_desplazados():
    """Pagador mensual que sube cada año pero tiene 13 pagos un año y 11 el siguiente."""
    filas = {}
    for anio in range(2010, 2026):
        importe = 0.20 * 1.03 ** (anio - 2010)
        for mes in range(1, 13):
            filas[pd.Timestamp(anio, mes, 1)] = importe
    filas[pd.Timestamp(2023, 12, 30)] = 0.20 * 1.03 ** 14  # pago de enero 2024 adelantado
    del filas[pd.Timestamp(2024, 1, 1)]
    # 2024 queda plano (no suma) pero no rompe la racha: 15 años menos ese = 14
    assert metricas.anios_subiendo(pd.Series(filas), HOY) == 14


def test_deuda_utilities_y_reits():
    assert puntuacion.puntos_deuda(5.0) == 0
    assert puntuacion.puntos_deuda(5.0, intensivo=True) == 6


def test_cobertura_utilities_con_flujo_operativo():
    datos = {"tipo": "accion", "sector": "Utilities", "precio": 50, "maximo_52s": 55,
             "dividendos": dividendos_trimestrales(), "precios": pd.Series(dtype=float),
             "anual": [{"fecha": "2025-12-31", "bpa": 3, "beneficio": 3e9, "fcf": -1e9,
                        "flujo_operativo": 6e9, "dividendos_pagados": -2e9, "ebitda": 8e9, "deuda_neta": 4e10}]}
    m = metricas.calcular(datos, HOY)
    assert abs(m["cobertura_caja"] - 2 / 6) < 1e-9
    assert puntuacion.puntos_cobertura(m["cobertura_caja"], utility=True) > 14.8


def test_puntuacion_continua_sin_saltos():
    assert abs(puntuacion.puntos_payout(0.599) - puntuacion.puntos_payout(0.601)) < 0.1
    assert puntuacion.puntos_payout(0.40) == 10 and puntuacion.puntos_payout(1.2) == 0


BASE_FUERTE = {"payout": 0.45, "cobertura_caja": 0.45, "deuda_ebitda": 1.0, "anios_subiendo": 30,
               "crecimiento_5a": 0.09, "rentabilidad": 0.035, "rentabilidad_media_5a": 0.025,
               "per": 14, "per_mediano_5a": 20, "caida_maximo": 0.30, "tendencia_bpa": 0.1}


def test_cuchillo_que_cae():
    datos = {"tipo": "accion", "financiera": False}
    assert puntuacion.puntuar(datos, BASE_FUERTE)["etiqueta"] == "oportunidad_fuerte"
    r = puntuacion.puntuar(datos, {**BASE_FUERTE, "caida_maximo": 0.55})
    assert r["detalle"]["caida_maximo"] == 0 and "cuchillo" in r["avisos"]
    assert r["etiqueta"] != "oportunidad_fuerte"


def test_rentabilidad_minima_para_fuerte():
    datos = {"tipo": "accion", "financiera": False}
    r = puntuacion.puntuar(datos, {**BASE_FUERTE, "rentabilidad": 0.018, "rentabilidad_media_5a": 0.012})
    assert r["total"] >= 75 and r["etiqueta"] == "interesante"


def test_beneficio_cayendo_resta_seguridad():
    datos = {"tipo": "accion", "financiera": False}
    normal = puntuacion.puntuar(datos, BASE_FUERTE)
    cae = puntuacion.puntuar(datos, {**BASE_FUERTE, "tendencia_bpa": -0.35})
    assert normal["seguridad"] - cae["seguridad"] == 10
    assert "beneficio_cayendo" in cae["avisos"]


def test_chowder():
    assert puntuacion.es_chowder({"rentabilidad": 0.035, "crecimiento_5a": 0.09}, False) is True
    assert puntuacion.es_chowder({"rentabilidad": 0.035, "crecimiento_5a": 0.05}, False) is False
    assert puntuacion.es_chowder({"rentabilidad": 0.045, "crecimiento_5a": 0.04}, True) is True


def test_tendencia_bpa():
    anual = [{"bpa": 2.0}, {"bpa": 2.5}, {"bpa": 2.8}, {"bpa": 3.0}]
    assert abs(metricas.tendencia(anual) - (2.0 / 3.0 - 1)) < 1e-9
    assert metricas.tendencia([{"bpa": 2.0}]) is None


def test_clasificar_noticias():
    import noticias
    assert noticias.clasificar("Realty Income raises monthly dividend for the 130th time")[0] == "positiva"
    assert noticias.clasificar("Kraft Heinz slashes dividend as sales slump")[0] == "negativa"
    assert noticias.clasificar("3M cuts outlook, shares tumble")[0] == "negativa"
    assert noticias.clasificar("PepsiCo beats estimates and raises guidance")[0] == "positiva"
    assert noticias.clasificar("Coca-Cola to present at investor conference")[0] == "neutra"
    n = noticias._normalizar({"content": {"title": "T", "pubDate": "2026-11-28T10:00:00Z",
                                          "provider": {"displayName": "Reuters"},
                                          "canonicalUrl": {"url": "https://x"}}})
    assert n["fuente"] == "Reuters" and n["url"] == "https://x"


def test_noticias_solo_si_hablan_de_la_empresa():
    import noticias
    assert noticias.evaluar("A $600,000 portfolio in Simon Property and Dominion that raises dividends",
                            "NEE", "NextEra Energy, Inc.")[0] == "neutra"
    assert noticias.evaluar("Kroger Just Raised Its Dividend 11%", "KR", "The Kroger Co.")[0] == "positiva"
    assert noticias.evaluar("Cisco (CSCO) Upgraded to Strong Buy", "CSCO", "Cisco Systems, Inc.")[0] == "positiva"
    assert noticias.evaluar("Are Analysts Predicting Parker-Hannifin Stock Will Climb or Sink?",
                            "PH", "Parker-Hannifin Corporation")[0] == "neutra"


def test_movimiento_tras_noticia():
    import patrones
    fechas = pd.bdate_range("2026-11-02", "2026-11-13")
    s = pd.Series([100.0] * 5 + [90.0, 88.0, 87.0, 87.0, 87.0], index=fechas)
    # Noticia el viernes 6 tras el cierre (22:00 UTC): base = cierre del viernes (100), lunes = 90
    n = {"ticker": "X", "fecha": "2026-11-06T22:00:00+00:00", "titulo": "X cuts dividend"}
    m = patrones.medir(n, {"X": patrones._serie(s)}, None)
    assert abs(m["mov1"] - (-0.10)) < 1e-9 and abs(m["mov3"] - (-0.13)) < 1e-9 and m["grande"]
    # Antes de la apertura del lunes 9: base = viernes, reacción el mismo lunes
    n2 = {**n, "fecha": "2026-11-09T12:00:00+00:00"}
    assert abs(patrones.medir(n2, {"X": patrones._serie(s)}, None)["mov1"] - (-0.10)) < 1e-9
    # Descontando el mercado
    spy = patrones._serie(pd.Series([100.0] * 5 + [95.0] * 5, index=fechas))
    assert abs(patrones.medir(n, {"X": patrones._serie(s)}, spy)["mov1_aj"] - (-0.05)) < 1e-9


def test_patron_por_motivo_y_palabras():
    import patrones
    hist = []
    for i in range(6):
        hist.append({"ticker": f"A{i}", "fecha": f"2026-11-0{i+1}T10:00:00+00:00", "titulo": f"A{i} slashes dividend amid probe",
                     "tono": "negativa", "motivos": ["recorta el dividendo"], "mov1_aj": -0.07, "mov3_aj": -0.09, "grande": True})
        hist.append({"ticker": f"B{i}", "fecha": f"2026-11-0{i+1}T10:00:00+00:00", "titulo": f"B{i} presents at conference",
                     "tono": "neutra", "motivos": [], "mov1_aj": 0.001, "mov3_aj": 0.0, "grande": False})
    r = patrones.calcular(hist)
    fila = next(f for f in r["por_motivo"] if f["motivo"] == "recorta el dividendo")
    assert fila["n"] == 6 and fila["acierto"] == 1.0 and fila["pct_grandes"] == 1.0
    assert {"slashes", "probe"} <= {p["palabra"] for p in r["palabras_bajadas"]}
    assert r["grandes_movimientos"] == 6


def test_traduccion_con_cache():
    import traduccion
    llamadas = []
    def falso(texto):
        llamadas.append(texto)
        return "\n".join(f"ES:{t}" for t in texto.split("\n"))
    cache = traduccion.traducir(["Hello", "World", "Hello", "Good  news"], {"World": "Mundo"}, traductor=falso)
    assert cache["Hello"] == "ES:Hello" and cache["World"] == "Mundo" and cache["Good  news"] == "ES:Good news"
    assert len(llamadas) == 1  # un solo bloque
