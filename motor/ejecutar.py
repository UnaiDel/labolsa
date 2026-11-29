"""Ejecuta el motor completo y escribe datos/ranking.json.

Uso:
    python ejecutar.py                 # todo el universo
    python ejecutar.py KO PEP O SCHD   # solo esos tickers (para probar)
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import metricas
import puntuacion
import universo

SALIDA = Path(__file__).resolve().parent.parent / "datos" / "ranking.json"


def _limpio(v):
    if isinstance(v, float):
        return None if v != v else round(v, 4)
    return v


def analizar(ticker, esperado, descargar):
    datos = descargar(ticker, esperado)
    m = metricas.calcular(datos)
    pasa, motivo = puntuacion.pasa_filtros(datos, m)
    fila = {
        "ticker": datos["ticker"],
        "nombre": datos["nombre"],
        "tipo": datos["tipo"],
        "sector": datos.get("sector"),
        "moneda_original": datos.get("moneda_original"),
        "cotizacion": _limpio(datos.get("precio")),
        "metricas": {k: _limpio(v) for k, v in m.items()},
        "en_universo": pasa,
        "descartado_por": motivo,
    }
    fila.update(puntuacion.puntuar(datos, m))
    return fila


def main(args, descargar=None):
    if descargar is None:
        from descarga import descargar_con_reintentos as descargar
    lista = [(t.upper(), "accion") for t in args] if args else universo.todos()
    filas, errores = [], []
    for i, (t, esperado) in enumerate(lista, 1):
        try:
            filas.append(analizar(t, esperado, descargar))
            print(f"[{i}/{len(lista)}] {t}: {filas[-1]['total']} ({filas[-1]['etiqueta']})")
        except Exception as e:
            errores.append({"ticker": t, "error": str(e)[:200]})
            print(f"[{i}/{len(lista)}] {t}: ERROR {e}")
        if descargar.__module__ == "descarga":
            time.sleep(0.3)  # no saturar a Yahoo
    filas.sort(key=lambda f: (f["en_universo"], f["total"]), reverse=True)
    try:
        import descarga as _d
        cambios = {k: round(v, 6) for k, v in _d._CAMBIOS.items()}
    except Exception:
        cambios = {}
    salida = {
        "actualizado": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "cambios": cambios,  # 1 unidad de moneda = X dólares
        "valores": filas,
        "errores": errores,
    }
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(salida, ensure_ascii=False, indent=1))
    print(f"Guardado {SALIDA} con {len(filas)} valores y {len(errores)} errores")
    return salida


if __name__ == "__main__":
    main(sys.argv[1:])
